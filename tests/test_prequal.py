import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fineprint.docs import load
from fineprint.prequal import exceptions, prequalify_vendor, screen, terms_position

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample"


def _w(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_whose_terms_govern(tmp_path):
    own = _w(tmp_path, "own.md", "Quote 1182\nAll sales are subject to Acme's Terms & Conditions of Sale in effect at the time.")
    acc = _w(tmp_path, "acc.md", "The Materialman agrees to the terms and conditions of the Document 00531 - MATERIALS CONTRACT.")
    qual = _w(tmp_path, "qual.md", "The Materialman agrees to the terms and conditions of the Document 00531. *per attached")
    both = _w(tmp_path, "both.md", "The bidder agrees to the terms and conditions of the contract.\nTERMS & CONDITIONS\nOur standard terms apply.")
    none = _w(tmp_path, "none.md", "Price $10,000. Lead time 12 weeks.\nI,_______________ (printed name) accept the above terms and")
    assert terms_position(load(own))["position"] == "own"
    assert terms_position(load(acc))["position"] == "accepts_buyer"
    assert terms_position(load(qual))["position"] == "both"  # an acceptance with an asterisk or 'per attached' is qualified
    assert terms_position(load(both))["position"] == "both"
    assert terms_position(load(none))["position"] == "silent"  # a blank acceptance line for the buyer is not the seller's terms


def test_owner_form_text_is_not_a_vendor_exception(tmp_path):
    form = _w(tmp_path, "form.md", "EXCEPTIONS: Any and all exceptions that the Materialman takes to the attached specifications\n"
                                   "shall be itemized on this PROPOSAL FORM. All items or exceptions not listed on this BID FORM")
    real = _w(tmp_path, "real.md", "EXCEPTIONS / CLARIFICATIONS:\n1. Painting to manufacturer standard.")
    assert exceptions(load(form)) == []
    assert exceptions(load(real))


def test_screening_normalises_names():
    listed = ["WESCO DISTRIBUTION, INC.", "Acme Trading LLC", "Northvolt Electric Co."]
    assert screen("Acme Trading", listed)[0]["listed_as"] == "Acme Trading LLC"
    assert screen("Northvolt Electric", listed)
    assert screen("Wesco", listed)  # a one-word trade name against the listed legal name: a person clears it
    assert screen("Harbor Switchgear", listed) == []


def test_holds_and_asks(tmp_path):
    a = _w(tmp_path, "a.md", "Quotation date: 2026-01-05\nThis quote is valid until 2026-02-01.\nAll sales are subject to our standard terms.\n"
                             "Contact: sales@a-co.example, (555) 123-4567")
    b = _w(tmp_path, "b.md", "Quotation date: 2026-01-05\nThis quote is valid until 2026-06-30.\nCertificate of insurance attached.")
    lst = _w(tmp_path, "list.txt", "B Power Systems Inc\n")
    rfq = _w(tmp_path, "rfq.md", "Bidders shall provide a certificate of insurance.\nA bid bond is required.")
    env = prequalify_vendor([a, b], vendors=["A Co", "B Power Systems"], award_date="2026-03-01", rfq_path=rfq, screening_list=lst)
    v = env.result["vendors"]
    assert v["A Co"]["status"] == "hold" and "before the award date" in v["A Co"]["hold_because"][0]
    assert v["B Power Systems"]["status"] == "hold" and v["B Power Systems"]["checks"]["screening"]["status"] == "possible match"
    assert v["B Power Systems"]["checks"]["rfq: insurance"]["status"] == "addressed"
    assert v["B Power Systems"]["checks"]["rfq: bonding"]["status"] == "not addressed"
    assert v["A Co"]["checks"]["contact"]["status"] == "stated"
    assert env.needs_human and any(f.code == "screening_possible_match" for f in env.findings)
    for c in v["A Co"]["checks"].values():  # every stated check is cited
        assert c["status"].startswith(("not", "none", "silent", "cannot")) or c.get("evidence") or c.get("matches") is not None or "expires" in c


def test_no_list_means_not_run_never_passed(tmp_path):
    a = _w(tmp_path, "a.md", "Price $5,000.")
    env = prequalify_vendor([a], vendors=["A"])
    assert env.result["vendors"]["A"]["checks"]["screening"]["status"].startswith("not run")
    assert any(f.code == "screening_not_run" for f in env.findings)


def test_award_package_runs_on_the_sample():
    from fineprint.award import award_package
    bids = sorted(str(p) for p in (SAMPLE / "bids").iterdir() if p.suffix in (".md", ".txt", ".pdf"))
    env = award_package(bids, award_by="2026-12-15", need_by="2027-09-01")
    memo = env.result["memo_markdown"]
    assert "# Award memo" in memo and "A person approves the award" in memo
    assert env.needs_human and env.result["prequalification"]["vendors"]
    if env.result["put_forward"]:
        assert env.result["prequalification"]["vendors"].get(env.result["put_forward"], {}).get("status") != "hold"


class _Fake(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers["Content-Length"]))
        content = json.dumps({"terms": [
            {"type": "quote_validity", "value": {"days": 45}, "quote": "valid for 45 days"},
            {"type": "warranty", "value": {"months": 60}, "quote": "five year warranty on everything"}]})  # not in the document
        body = json.dumps({"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 20}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_local_model_reader_keeps_only_verbatim_quotes(tmp_path, monkeypatch):
    from fineprint.extract import llm
    srv = HTTPServer(("127.0.0.1", 0), _Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("FINEPRINT_LLM_PROVIDER", "local")
    monkeypatch.setenv("FINEPRINT_LOCAL_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    monkeypatch.setenv("FINEPRINT_LOCAL_MODEL", "stand-in")
    monkeypatch.setenv("FINEPRINT_CACHE", str(tmp_path / "cache"))
    doc = load(_w(tmp_path, "q.md", "Quotation 77\nThis offer is valid for 45 days from the date above."))
    terms, info = llm.extract(doc)
    srv.shutdown()
    assert info["provider"] == "local" and info["cost_usd"] == 0.0 and info["error"] is None
    assert [t.type.value for t in terms] == ["quote_validity"]  # the invented warranty quote is dropped
    assert info["dropped_unverified"] == 1


def test_scorecard_pass_flag_fail(tmp_path):
    a = _w(tmp_path, "a.md", "Quotation date: 2026-01-05\nThis quote is valid until 2026-02-01.")
    b = _w(tmp_path, "b.md", "Quotation date: 2026-01-05\nThis quote is valid until 2026-06-30.\nThe bidder agrees to the terms and conditions of the contract.")
    env = prequalify_vendor([a, b], vendors=["A", "B"], award_date="2026-03-01")
    v = env.result["vendors"]
    assert v["A"]["scorecard"]["overall"] == "fail" and v["A"]["scorecard"]["checks"]["quote_open"] == "fail"
    assert v["B"]["scorecard"]["overall"] == "pass" and v["B"]["scorecard"]["checks"]["terms"] == "pass"
    assert v["B"]["scorecard"]["checks"]["screening"] == "not run"


def test_ofac_sdn_csv_format_is_read_with_aliases(tmp_path):
    from fineprint.prequal import load_screening_list, screen
    f = tmp_path / "sdn.csv"
    f.write_text('36,"AEROCARIBBEAN AIRLINES",-0- ,"CUBA",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
                 '306,"BANCO NACIONAL DE CUBA",-0- ,"CUBA",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,"a.k.a. \'BNC\'."\n'
                 '400,"SEA STAR",vessel ,"IRAN",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
                 '401,"DOE, John",individual ,"SDGT",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
                 '402,"KESTREL TRADING FZE",-0- ,"IRAN",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
                 '403,"OMEGA LOGISTICS LLC",-0- ,"SDGT",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n', encoding="utf-8")
    names = load_screening_list(str(f))
    assert "BANCO NACIONAL DE CUBA" in names and "BNC" in names
    assert "SEA STAR" not in names and not any(n.strip().isdigit() for n in names)
    assert screen("Aerocaribbean Airlines Ltd", names)
    assert not screen("Kestrel Power Systems", names)  # one shared word is not a match
