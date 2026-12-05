"""The MCP tools as an agent calls them: bad input comes back as a structured hand-off, never an exception."""
from pathlib import Path

from fineprint import mcp_server as m

B = Path(__file__).resolve().parent.parent / "data" / "sample" / "bids"


def test_bad_inputs_are_structured_hand_offs(tmp_path, monkeypatch):
    monkeypatch.setenv("FINEPRINT_LOG", str(tmp_path / "log.jsonl"))
    m.LOG = tmp_path / "log.jsonl"
    out = m.read_terms(str(tmp_path / "missing.pdf"))
    assert out["needs_human"] and out["confidence"] == 0 and out["findings"][0]["code"] == "input_not_usable"
    out = m.compare_quotes(["relative/quote.pdf", str(B / "bid_a_northvolt.md")])
    assert out["needs_human"] and "full path" in out["findings"][0]["message"]
    out = m.check_deadlines(str(tmp_path / "nope.json"), "P")
    assert out["needs_human"] and out["findings"][0]["code"] == "input_not_usable"
    assert m.LOG.exists()


def test_compare_quotes_runs_the_chain(tmp_path):
    m.LOG = tmp_path / "log.jsonl"
    out = m.compare_quotes([str(B / f) for f in ("bid_a_northvolt.md", "bid_b_kestrel.md", "bid_c_harbor.md")],
                           need_by="2027-09-15", vendors=["Northvolt", "Kestrel", "Harbor"])
    assert out["specialist"] == "level_true_cost" and out["result"]["scope"]["matrix"] and out["needs_human"]


def test_agent_answers_leave_out_the_page_curves(tmp_path, monkeypatch):
    """The what-if curves feed the buyer's page; an agent gets the ranges and the breaking point, not 600 numbers."""
    import os
    from pathlib import Path

    from fineprint import mcp_server as m
    monkeypatch.setenv("FINEPRINT_LOG", str(tmp_path / "log.jsonl"))
    bids = Path(__file__).resolve().parent.parent / "data" / "sample" / "bids"
    out = m.compare_quotes([os.fspath(bids / n) for n in ("bid_a_northvolt.md", "bid_b_kestrel.md", "bid_c_harbor.md")])
    assert "what_if" not in out["result"] and out["result"]["ranking"]
