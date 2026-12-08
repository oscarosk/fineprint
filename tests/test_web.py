"""The buyer's page: same answers as the command line, plain-language refusals, nothing kept, no paths leaked."""
import json
import threading
import urllib.request
import uuid
from http.server import ThreadingHTTPServer
from pathlib import Path

from fineprint import specialists as sp
from fineprint import web

BIDS = Path(__file__).resolve().parent.parent / "data" / "sample" / "bids"


def _files(*names):
    return [("quotes", n, (BIDS / n).read_bytes()) for n in names]


def test_sample_matches_the_specialists():
    d = web.sample("SWGR-1")
    lv = sp.level_true_cost(str(web.SAMPLE), "SWGR-1").model_dump(mode="json")
    assert d["level"]["result"]["ranking"] == lv["result"]["ranking"]
    for k in ("recommended", "too_close_to_call", "ranking_withheld"):
        assert d["level"]["result"].get(k) == lv["result"].get(k)
    assert d["brief"]["result"]["concessions_that_change_the_award"] and d["scope"]["result"]["matrix"]
    assert "level" not in d["brief"]["result"] and d["sheet_md"].startswith("# Deal risk sheet")
    assert web.sample("NOPE")["error"]


def test_upload_compares_and_keeps_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    d = web.compare(_files("xfmr_a.md", "xfmr_b.md"), {"vendors": "A, B", "need_by": "2027-09-01"})
    assert not d.get("error"), d
    assert {r["vendor"] for r in d["level"]["result"]["ranking"]} == {"A", "B"}
    assert "fineprint_web_" not in json.dumps(d)  # no server path in the answer
    assert not list(tmp_path.glob("fineprint_web_*"))  # the uploaded files are gone


def test_rfq_is_read_for_scope_not_as_a_bid():
    rfq = ("rfq_file", "rfq.txt", b"Request for quotation. Scope: freight to site, start-up and commissioning, training, spare parts.")
    d = web.compare(_files("bid_a_northvolt.md", "bid_b_kestrel.md") + [rfq], {})
    assert not d.get("error"), d
    assert len(d["level"]["result"]["ranking"]) == 2
    assert d["scope"]["result"]["checklist_given"]


def test_refusals_are_words():
    assert "not supported" in web.compare([("quotes", "x.exe", b"MZ")], {})["problems"][0]
    assert "no readable text" in web.compare([("quotes", "blank.txt", b" ")], {})["problems"][0]
    assert "vendor names" in web.compare(_files("xfmr_a.md", "xfmr_b.md"), {"vendors": "only one"})["error"]
    assert "YYYY-MM-DD" in web.compare(_files("xfmr_a.md"), {"need_by": "next week"})["error"]
    assert web.compare([], {})["error"]


def test_http_round_trip():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler())
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        page = urllib.request.urlopen(base + "/").read().decode()
        assert '"live": true' in page and "Compare the quotes" in page
        assert json.loads(urllib.request.urlopen(base + "/api/sample?package=XFMR-1").read())["level"]["result"]["recommended"]
        b = uuid.uuid4().hex
        parts = []
        for field, name, data in _files("xfmr_a.md", "xfmr_b.md"):
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n\r\n'.encode() + data + b"\r\n")
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="vendors"\r\n\r\nAlpha, Beta\r\n--{b}--\r\n'.encode())
        req = urllib.request.Request(base + "/api/compare", data=b"".join(parts), method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={b}"})
        d = json.loads(urllib.request.urlopen(req).read())
        assert {r["vendor"] for r in d["level"]["result"]["ranking"]} == {"Alpha", "Beta"}
    finally:
        httpd.shutdown()


def test_static_demo_is_built_from_this_page():
    demo = Path(__file__).resolve().parent.parent / "docs" / "demo" / "index.html"
    html = demo.read_text(encoding="utf-8")
    assert '"live": false' in html and "SWGR-1" in html and "Compare the quotes" in html


def test_what_if_curves_agree_with_the_breaking_point():
    """The page's slider uses the engine's own curves: they cross where the engine says, and the history is the same count."""
    r = sp.level_true_cost(str(web.SAMPLE), "SWGR-1").result
    w, bp = r["what_if"], r["breaking_point"]
    a, b = (w["costs"][x["vendor"]] for x in r["ranking"][:2])
    crossings = [(x0, x1) for x0, x1, p, q, p2, q2 in zip(w["x"], w["x"][1:], a, b, a[1:], b[1:]) if (p - q) * (p2 - q2) <= 0]
    assert len(crossings) == 1 and crossings[0][0] <= bp["index_move_pct"] <= crossings[0][1]
    assert sum(c > bp["index_move_pct"] for c in w["history"]["changes"]) == bp["history"]["above"]
    assert len(w["history"]["changes"]) == bp["history"]["periods"]


def test_documents_carry_their_own_lines():
    d = web.sample("SWGR-1")
    for doc in d["documents"]:
        for t in doc["terms"]:
            line = next(p for p in doc["pages"] if p["n"] == t["page"])["lines"][t["line"] - 1]
            assert t["quote"].strip()[:20] in line or line.strip()[:20] in t["quote"]


_INR_A = b"""# Shakti Switchgear - Quotation
Total price: Rs. 1,04,00,000/- (Rupees One Crore Four Lakh only), exclusive of GST @ 18%.
Freight: Ex-works Pune; freight extra at actuals.
Payment: 30% advance, 70% before dispatch.
"""
_INR_B = b"""# Bharat Electricals - Offer
Total offer value: INR 98,50,000.00 inclusive of packing.
Delivery: 14 weeks.
"""


def test_rupee_package_is_ranked_in_rupees():
    d = web.compare([("files", "a.md", _INR_A), ("files", "b.md", _INR_B)], {})
    assert not d.get("error"), d
    r = d["level"]["result"]
    assert r["currency"] == "INR"
    assert [x["vendor"] for x in r["ranking"]][0] == "B"  # 98.5 lakh beats 1.04 crore before any extras
    s = json.dumps(d, ensure_ascii=False)
    assert "₹98,50,000" in s and "₹1,04,00,000" in s and "₹5,50,000" in s  # lakh grouping, never dollars
    assert "$9,850,000" not in s and "$10,400,000" not in s and "$550,000" not in s
    assert "WPU1175" not in " ".join(r["assumptions"])  # US indices are not applied to rupee prices
    assert "₹" in d["sheet_md"] and "$9" not in d["sheet_md"]


def test_ieema_clause_ceiling_and_indian_dates():
    from fineprint.docs import Document, Page
    from fineprint.extract import rules
    doc = Document("q.md", [Page(1, ["Date: 02-12-2026", "Total price: Rs. 1,04,00,000/- exclusive of GST @ 18%.",
                                     "Price variation: as per IEEMA price variation clause, base date 01-11-2026, ceiling 10%.",
                                     "Freight: Ex-works Pune; freight extra at actuals.", "Delivery: 16-18 weeks from receipt of techno-commercially clear purchase order."])])
    t = {x.type.value: x for x in rules.extract(doc)}
    assert t["quote_date"].value["date"] == "2026-12-02"  # day first in an Indian quote
    assert t["escalation_index"].value["cap_pct"] == 10 and "IEEMA" in t["escalation_index"].value["scheme"]
    assert t["taxes_excluded"].value["excluded"] and t["freight_term"].value["freight_payer"] == "buyer"
    assert t["lead_time"].value["max_weeks"] == 18


def test_us_dates_stay_month_first():
    from fineprint.docs import Document, Page
    from fineprint.extract import rules
    doc = Document("q.md", [Page(1, ["Quote date: 02/12/2026", "Total price: $100,000"])])
    t = {x.type.value: x for x in rules.extract(doc)}
    assert t["quote_date"].value["date"] == "2026-02-12"


def test_letters_never_ask_for_a_past_reply_date():
    d = web.compare([("files", "a.md", _INR_A), ("files", "b.md", _INR_B)], {})
    for text in d["brief"]["result"]["letters"].values():
        assert "Please reply by [date]" in text


def test_mixed_currencies_rank_only_the_dollar_bids():
    d = web.compare(_files("bid_b_kestrel.md") + [("files", "a.md", _INR_A)], {})
    r = d["level"]["result"]
    assert [x["vendor"] for x in r["ranking"]] == ["Bid B Kestrel"]
    assert r["not_compared"] == ["A"] and "INR" in r["not_compared_why"]["A"]
    assert "$10,400,000" not in json.dumps(d)


def test_bids_far_apart_are_flagged_without_blocking_the_leader():
    lo = b"Quotation\nTotal price: $80,000\nPrice is firm.\n"
    hi = b"Quotation\nTotal price: $330,000\nPrice is firm.\n"
    mid = b"Quotation\nTotal price: $100,000\nPrice is firm.\n"
    d = web.compare([("files", "a.md", lo), ("files", "b.md", hi), ("files", "c.md", mid)], {})
    f = [x for x in d["level"]["findings"] if x["code"] == "prices_far_apart"]
    assert f and "B" in f[0]["message"] and "C" not in f[0]["message"].split("lowest")[0]
    assert d["level"]["result"]["ranking"][0]["vendor"] == "A"  # a warning, not a block


def test_rfq_with_ratings_adds_a_spec_check():
    rfq = ("rfq_file", "rfq.txt", b"Request for quotation. Scope: freight to site.\nSwitchgear shall be listed to UL 1558.\nBus rated at least 1200 A.")
    d = web.compare(_files("bid_a_northvolt.md", "bid_b_kestrel.md") + [rfq], {})
    assert not d.get("error"), d
    c = d["compliance"]["result"]
    assert {q["says"] for q in c["requirements"]} >= {"meets UL 1558", "bus rating at least 1200 A"}
    assert set(c["matrix"]) == set(d["vendors"]) and "Meets the specification?" in d["sheet_md"]


def test_award_memo_ships_with_the_sample():
    from fineprint import web
    d = web.sample("SWGR-1")
    assert d["award_memo_md"].startswith("# Award memo")
    assert "Harbor" in d["award_memo_md"]


def test_award_memo_names_the_same_leader_as_the_page():
    from fineprint import web
    for k in web.SAMPLES:
        d = web.sample(k)
        if not d["award_memo_md"]:
            continue  # no memo where it cannot price what the page prices (transformer losses)
        first = d["level"]["result"]["ranking"][0]["vendor"]
        assert f"Cost leader: {first}" in d["award_memo_md"], k
