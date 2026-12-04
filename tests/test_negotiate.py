"""Negotiation brief: priced asks, the smallest concession that changes the award, vendor-safe letters, a calendar."""
from pathlib import Path

from fineprint import cli
from fineprint import mcp_server as m
from fineprint import specialists as sp
from fineprint.negotiate import market

S = Path(__file__).resolve().parent.parent / "data" / "sample"


def test_market_baseline_counts_the_seven_manufacturers():
    mk = market()
    assert mk["n"] == 7 and mk["net_days"].count(30) == 7 and mk["no_ld"] >= 4


def test_brief_finds_the_concession_that_changes_the_award_and_ranks_asks_by_money():
    e = sp.negotiation_brief(str(S / "project.json"), "SWGR-1")
    flip = next(f for f in e.findings if f.code == "concession_changes_award")
    assert flip.message.startswith("If Harbor") and "freight, rigging and start-up" in flip.message
    money = [a["value_usd"] for a in e.result["asks"] if a["value_usd"]]
    assert money == sorted(money, reverse=True) and money[0] > 100000
    tariff = next(a for a in e.result["asks"] if a["kind"] == "per 10 points of duty")
    assert tariff["value_usd"] is None and tariff["value_high_usd"] == 114900  # a sensitivity, never ranked as a cost


def test_letters_quote_the_vendor_but_never_our_estimates_or_competitors():
    e = sp.negotiation_brief(str(S / "project.json"), "SWGR-1")
    for vendor, text in e.result["letters"].items():
        others = [v for v in e.result["letters"] if v != vendor]
        assert "allowance" not in text and "$" not in text.split("Please reply")[0].split("states:")[0]
        assert not any(o.split(" (")[0] in text for o in others)
    assert 'Your quotation states: "Warranty: 12 months from the date of shipment."' in e.result["letters"]["Harbor Switchgear Co. (fictional)"]


def test_letters_and_calendar_from_the_command_line(tmp_path, capsys):
    b = S / "bids"
    rc = cli.main(["compare", str(b / "bid_a_northvolt.md"), str(b / "bid_b_kestrel.md"), str(b / "bid_c_harbor.md"),
                   "--as-of", "2026-12-03", "--award-by", "2027-01-08", "--need-by", "2027-09-15",
                   "--letters", str(tmp_path / "letters"), "--calendar", str(tmp_path / "dates.ics")])
    assert rc == 0 and "## Negotiate before you sign" in capsys.readouterr().out
    assert len(list((tmp_path / "letters").glob("*_letter.txt"))) == 3
    ics = (tmp_path / "dates.ics").read_text()
    assert ics.startswith("BEGIN:VCALENDAR") and "quote expires" in ics and "planned award" in ics


def test_mcp_negotiation_brief(tmp_path):
    m.LOG = tmp_path / "log.jsonl"
    out = m.negotiation_brief([str(S / "bids" / f) for f in ("bid_a_northvolt.md", "bid_b_kestrel.md", "bid_c_harbor.md")],
                              need_by="2027-09-15", award_by="2027-01-08", vendors=["Northvolt", "Kestrel", "Harbor"])
    assert out["specialist"] == "negotiation_brief" and out["result"]["letters"] and out["result"]["calendar_ics"]
