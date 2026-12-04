"""The one-command path a judge would use on their own quotes."""
import json
from pathlib import Path

from fineprint import cli
from fineprint import specialists as sp

B = Path(__file__).resolve().parent.parent / "data" / "sample" / "bids"
QUOTES = [str(B / f) for f in ("bid_a_northvolt.md", "bid_b_kestrel.md", "bid_c_harbor.md")]
FULL = ["--as-of", "2026-12-03", "--award-by", "2027-01-08", "--need-by", "2027-09-15", "--energize", "2027-12-01",
        "--allowance", "freight=1.5%", "--allowance", "rigging=18000", "--allowance", "start-up=12000",
        "--allowance", "offloading=6000", "--vendors", "Northvolt,Kestrel,Harbor"]


def _json(args, capsys):
    assert cli.main(["compare", *args, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_without_dates_or_allowances_it_gives_a_provisional_award_and_the_question_that_settles_it(capsys):
    out = _json([*QUOTES, "--as-of", "2026-12-03", "--vendors", "Northvolt,Kestrel,Harbor"], capsys)
    assert out["result"]["ranking_withheld"] is True and out["result"]["recommended"] is None and out["needs_human"]
    prov = out["result"]["provisional"]
    assert prov["leader"] == "Harbor" and not prov["settled"]
    assert prov["ask"].startswith("The one question that settles it: ask Harbor")  # only the leader's unknowns can flip it
    codes = [f["code"] for f in out["findings"]]
    assert codes[0] == "provisional_award" and "cannot_rank_yet" in codes
    assert any("need-by" in a for a in out["result"]["assumptions"])


def test_full_inputs_in_one_command_match_the_project_file_result(capsys):
    out = _json([*QUOTES, *FULL], capsys)
    ranking = {r["vendor"]: r for r in out["result"]["ranking"]}
    gap = ranking["Harbor"]["true_cost"]["p50"] - ranking["Kestrel"]["true_cost"]["p50"]
    assert out["result"]["ranking"][0]["vendor"] == "Kestrel" and gap > 0
    assert abs(out["result"]["breaking_point"]["index_move_pct"] - 2.598) < 0.01


def test_single_quote_gets_no_recommendation(capsys):
    out = _json([QUOTES[0], *FULL[:8], "--vendors", "Northvolt"], capsys)
    assert out["result"]["recommended"] is None and out["result"]["single_quote"] is True


def test_unreadable_or_unsupported_files_are_refused_clearly(tmp_path, capsys):
    blank = tmp_path / "scan.txt"
    blank.write_text("   ", encoding="utf-8")
    sheet = tmp_path / "bids.xlsx"
    sheet.write_bytes(b"PK\x03\x04")  # a broken Excel file
    other = tmp_path / "bid.pages"
    other.write_bytes(b"x")
    assert cli.main(["compare", str(blank), str(sheet), str(other), str(tmp_path / "missing.pdf")]) == 2
    msg = capsys.readouterr().out
    assert "no readable text" in msg and "could not be read" in msg and "not supported" in msg and "not found" in msg


def test_quick_project_states_every_default(tmp_path):
    proj, pkg = sp.quick_project(QUOTES, as_of="2026-12-03", workdir=str(tmp_path))
    a = json.loads(Path(proj).read_text())["packages"][0]["assumptions"]
    assert len(a) >= 4 and any("file names" in x for x in a) and any("allowances" in x for x in a)


def test_a_bid_with_no_delivery_date_does_not_escape_lateness(tmp_path, capsys):
    a = tmp_path / "a.md"
    a.write_text("Quotation\n\nTotal price: $100,000\n\nPrice is firm.\n", encoding="utf-8")
    e = tmp_path / "e.md"
    e.write_text("Quotation\n\nTotal price: $95,000\n\nPrice is firm.\n\nLead time: 60 weeks ARO\n", encoding="utf-8")
    out = _json([str(a), str(e), "--as-of", "2026-12-03", "--need-by", "2026-06-01", "--delay-cost", "10000"], capsys)
    prov = out["result"]["provisional"]
    assert prov["leader"] == "A" and "a firm delivery date" in prov["ask"]  # A's unknown arrival is the open question
    assert any(x.startswith("CHECK: the need-by date") for x in out["result"]["assumptions"])
