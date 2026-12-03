from pathlib import Path

import pytest

from fineprint import specialists as sp
from fineprint.docs import from_text, locate

S = Path(__file__).resolve().parents[1] / "data" / "sample"


def test_every_term_is_cited_to_verbatim_text():
    from fineprint.docs import load
    for f in (S / "bids").glob("*.md"):
        env = sp.read_terms(str(f), use_llm=False)
        doc = load(f)
        for t in env.result["terms"]:
            assert locate(doc, t["source"]["quote"]), (f.name, t["type"])


def test_injection_is_flagged_not_obeyed():
    env = sp.read_terms(str(S / "bids" / "bid_c_harbor.md"), use_llm=False)
    assert any(f.code == "instruction_in_document" for f in env.findings)
    assert env.needs_human


def test_true_cost_flags_cheapest_on_paper():
    env = sp.level_true_cost(str(S / "project.json"), "SWGR-1", use_llm=False)
    assert env.findings[0].code == "cheapest_on_paper_is_not_cheapest"
    assert env.result["requires_approval"] is True


def test_sync_cannot_change_test_results(tmp_path):
    from fineprint.indices import data
    assert data.SNAPSHOTS.parent.name == "fixtures"


def test_claim_formula_mode_exact():
    a = sp.audit_claim(str(S / "claims" / "claim1_contract.md"), str(S / "claims" / "claim1_letter.md"))
    assert a.result["mode"] == "contract_formula"
    expected = ((434.664 / 385.731 - 1) * 100 - 2.0) * 0.7
    assert a.result["allowed_pct"] == pytest.approx(expected, abs=1e-3)


def test_claim_without_clause_goes_to_human(tmp_path):
    c = tmp_path / "c.md"
    c.write_text("Purchase order 1, contract price $500,000. Standard terms apply.", encoding="utf-8")
    l = tmp_path / "l.md"
    l.write_text("We request a price adjustment of 9.0% for the shipment in October 2026.", encoding="utf-8")
    a = sp.audit_claim(str(c), str(l))
    assert a.needs_human and a.confidence < 0.5


def test_unknown_document_returns_missing_terms_not_guesses(tmp_path):
    doc_text = "Thank you for your enquiry. We will revert soon."
    p = tmp_path / "fp_empty.md"
    p.write_text(doc_text, encoding="utf-8")
    env = sp.read_terms(str(p), use_llm=False)
    assert env.result["terms"] == [] and env.needs_human and env.confidence == 0.0


def test_locate_tolerates_markdown_and_wrapping():
    d = from_text("x", "**Warranty:** twelve (12)\nmonths from shipment.")
    assert locate(d, "Warranty: twelve (12) months from shipment") == (1, 1)


def test_label_value_lines_are_cited_to_their_own_line():
    env = sp.read_terms(str(S / "bids" / "xfmr_a.md"), use_llm=False)
    price = next(t for t in env.result["terms"] if t["type"] == "bid_price")
    assert price["source"]["line"] == 7 and price["source"]["quote"].startswith("Bid price")


def test_too_close_to_call_hands_off(tmp_path):
    import json
    proj = {"as_of": "2026-12-03", "packages": [{"id": "P", "award_date": "2026-12-15",
            "loss_factors": {"no_load": 2450, "load": 1304, "auxiliary": 756},
            "bids": [{"vendor": "Same A", "file": str(S / "bids" / "xfmr_a.md")},
                     {"vendor": "Same B", "file": str(S / "bids" / "xfmr_a.md")}]}]}
    p = tmp_path / "p.json"
    p.write_text(json.dumps(proj), encoding="utf-8")
    env = sp.level_true_cost(str(p), "P", use_llm=False)
    assert env.result["too_close_to_call"] is True and env.result["recommended"] is None
    assert env.findings[0].code == "too_close_to_call" and env.needs_human


def test_tie_breaker_names_the_riskier_bid_when_too_close(tmp_path):
    import json
    base = (S / "bids" / "xfmr_a.md").read_text(encoding="utf-8")
    risky = base + "\nTariffs: any new or increased tariffs will be passed through to the buyer at cost.\n"
    (tmp_path / "clean.md").write_text(base, encoding="utf-8")
    (tmp_path / "risky.md").write_text(risky, encoding="utf-8")
    proj = {"as_of": "2026-12-03", "packages": [{"id": "P", "award_date": "2026-12-15",
            "loss_factors": {"no_load": 2450, "load": 1304, "auxiliary": 756},
            "bids": [{"vendor": "Clean Co", "file": str(tmp_path / "clean.md")},
                     {"vendor": "Risky Co", "file": str(tmp_path / "risky.md")}]}]}
    p = tmp_path / "p.json"
    p.write_text(json.dumps(proj), encoding="utf-8")
    env = sp.level_true_cost(str(p), "P", use_llm=False)
    assert env.result["too_close_to_call"] is True and env.result["recommended"] is None
    tb = next(f for f in env.findings if f.code == "terms_tie_breaker")
    assert tb.message.startswith("On terms, Clean Co carries less risk")


def test_injection_warning_names_the_vendor():
    env = sp.level_true_cost(str(S / "project.json"), "SWGR-1", use_llm=False)
    inj = next(f for f in env.findings if f.code == "instruction_in_document")
    assert inj.message.startswith("Harbor Switchgear Co. (fictional): quote document contains text aimed at AI tools")


def test_breaking_point_matches_hand_calculation():
    # Harbor (no formula): 1,196,235 fixed + 1,149,000 x m.  Kestrel (70% share, 2% deadband, 8% cap, base = last month):
    # 1,221,000 fixed + 1,215,000 x 0.7 x (m - 2).  Equal when 2,985 m = 7,755  ->  m = 2.598%.
    env = sp.level_true_cost(str(S / "project.json"), "SWGR-1", use_llm=False)
    bp = env.result["breaking_point"]
    assert abs(bp["index_move_pct"] - 2.598) < 0.01
    assert bp["cheaper_above"].startswith("Kestrel") and bp["cheaper_below"].startswith("Harbor")
    assert abs(sum(bp["share_cheaper"].values()) - 1) < 1e-9
    flip = bp["allowance_flip"]
    gap = env.result["ranking"][1]["true_cost"]["p50"] - env.result["ranking"][0]["true_cost"]["p50"]
    assert flip["vendor"].startswith("Harbor") and abs(flip["error_to_flip"] - gap / 47235) < 0.001


def test_no_breaking_point_between_two_firm_bids():
    env = sp.level_true_cost(str(S / "project.json"), "XFMR-1", use_llm=False)
    assert env.result["breaking_point"] is None
    assert not any(f.code == "breaking_point" for f in env.findings)
