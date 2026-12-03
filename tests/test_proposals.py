"""Real proposals: specific pages first, attached standard terms after. Sentences written for these tests."""
import json
from pathlib import Path

from fineprint import specialists as sp

PROPOSAL = """--- page 1 ---
Acme Switchgear proposal Q-100 for 15 kV switchgear.
Unit Price:   $412,500.00 USD, DAP Jobsite
Validity:  Forty-five (45) days after bid date.
Delivery time from drawing approval:  Ten (10) months
Payment Conditions: 30% Down Payment
70% Net 30 days after delivery.
Warranty:  Sixty (60) months after installation, not to exceed sixty-six (66) months after
delivery.
--- page 2 ---
Terms of Delivery: FOB Jobsite (DDP), pre-paid and allowed.
Freight is not included in the price and will be invoiced at cost plus 20%.
Current lead time is xxx to xxx weeks after receipt of order.
--- page 3 ---
General Terms and Conditions of Sale
Unless otherwise specified in the offer, Seller's offer will expire 30 days from its date.
Seller shall invoice progress payments if the Contract Price is $250,000 or more.
"""


def _read(tmp_path, text=PROPOSAL):
    p = tmp_path / "acme.md"
    p.write_text(text, encoding="utf-8")
    return sp.read_terms(str(p), use_llm=False)


def _vals(env, typ):
    return [t["value"] for t in env.result["terms"] if t["type"] == typ]


def test_proposal_values_beat_standard_terms_defaults(tmp_path):
    env = _read(tmp_path)
    assert env.result["standard_terms_from_page"] == 3
    assert _vals(env, "quote_validity")[0] == {"days": 45}
    assert any(f.code == "proposal_overrides_standard_terms" and "45" in f.message and "30" in f.message for f in env.findings)


def test_price_never_comes_from_a_boilerplate_threshold(tmp_path):
    assert [v["amount"] for v in _vals(_read(tmp_path), "bid_price")] == [412500.0]


def test_contradictions_are_flagged_not_resolved(tmp_path):
    env = _read(tmp_path)
    msgs = [f.message for f in env.findings if f.code == "conflicting_terms"]
    assert any("freight included vs excluded" in m for m in msgs)      # 'pre-paid and allowed' versus 'not included ... cost plus 20%'
    assert not any("freight term two ways" in m for m in msgs)         # DAP and 'FOB Jobsite (DDP)' both mean delivered: no conflict
    assert env.needs_human


def test_unfilled_placeholder_is_flagged(tmp_path):
    env = _read(tmp_path)
    assert any(f.code == "unfilled_placeholder" and "xxx" in f.message for f in env.findings)


def test_lead_time_warranty_cap_and_milestones(tmp_path):
    env = _read(tmp_path)
    lt = _vals(env, "lead_time")[0]
    assert 43 < lt["max_weeks"] < 44 and lt["min_weeks"] == lt["max_weeks"] and lt["from"] == "drawing approval"
    w = _vals(env, "warranty")[0]
    assert w["from_install_months"] == 60 and w["from_shipment_months"] == 66 and w["whichever"] == "first"
    assert sorted(v["milestone_pct"] for v in _vals(env, "payment_terms") if "milestone_pct" in v) == [30, 70]


def test_lead_time_past_need_by_is_critical(tmp_path):
    q = tmp_path / "acme.md"
    q.write_text(PROPOSAL, encoding="utf-8")
    proj, pkg = sp.quick_project([str(q)], need_by="2027-06-01", award_by="2027-01-15", as_of="2026-12-03", workdir=str(tmp_path))
    env = sp.check_deadlines(proj, pkg, use_llm=False)
    late = [f for f in env.findings if f.code == "lead_time_misses_need_by"]
    assert late and late[0].severity == "critical" and "drawing approval" in late[0].message


def test_a_terms_only_document_is_not_split(tmp_path):
    text = "--- page 1 ---\nStandard Terms and Conditions of Sale\nQuotations are valid for 30 days.\n--- page 2 ---\nStandard Terms and Conditions of Sale\nPayment is net 30 days from invoice.\n"
    env = _read(tmp_path, text)
    assert env.result["standard_terms_from_page"] is None and _vals(env, "quote_validity") == [{"days": 30}]
