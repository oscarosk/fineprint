from datetime import date

import pytest

from fineprint.engines import deadlines, escalation, losses
from fineprint.indices import catalog
from fineprint.indices.data import load


def test_usda_loss_factors_reproduce_published_values():
    # USDA RUS Bulletin 1724E-301 worked example inputs
    x = losses.LossInputs(1130, 0.022, 0.146, 0.8, (53 / 50) ** 2, 0.331, 0.025)
    f = losses.factors_from_inputs(x)
    assert round(f["no_load"]) == 2450
    assert round(f["load"]) == 1304 or round(f["load"], 1) == 1303.5
    assert round(f["auxiliary"]) == 756


def test_usda_evaluated_totals_match_bulletin():
    f = {"no_load": 2450, "load": 1304, "auxiliary": 756}
    a = losses.evaluated_cost(424500, {"no_load": 59, "load": 224, "auxiliary": 2.0}, f)
    b = losses.evaluated_cost(436000, {"no_load": 53, "load": 218, "auxiliary": 2.5}, f)
    assert round(a["total"]) == 862658
    assert round(b["total"]) == 852012
    assert b["total"] < a["total"]  # cheaper bid loses once losses are priced


def test_index_change_on_official_snapshot():
    s = load("WPU1175")
    ch = escalation.index_change_pct(s, "2025-11", "2026-10")
    assert ch.value == pytest.approx((434.664 / 385.731 - 1) * 100)


def test_allowed_adjustment_share_cap_deadband():
    s = load("WPU1175")
    c = escalation.IndexClause("WPU1175", "2025-11", "2026-10", adjustable_share=0.7)
    assert escalation.allowed_adjustment_pct(c, s).value == pytest.approx(0.7 * (434.664 / 385.731 - 1) * 100)
    capped = escalation.IndexClause("WPU1175", "2025-11", "2026-10", adjustable_share=0.7, cap_pct=5.0)
    assert escalation.allowed_adjustment_pct(capped, s).value == 5.0
    small = escalation.IndexClause("WPU1175", "2025-10", "2025-11", deadband_pct=2.5)
    assert escalation.allowed_adjustment_pct(small, s).value == 0.0


def test_nearest_published_month_fallback():
    s = load("WPU1175")
    ch = escalation.index_change_pct(s, "2025-11", "2026-12")  # Dec 2026 not published yet
    assert "latest published" in ch.steps[1]


def test_scenario_range_is_ordered_and_reproducible():
    s = load("WPU1175")
    r1 = escalation.scenario_range_pct(s, 12)
    r2 = escalation.scenario_range_pct(s, 12)
    assert r1 == r2 and r1["p10"] <= r1["p50"] <= r1["p90"]


def test_warranty_whichever_first():
    w = deadlines.warranty_end({"from_install_months": 12, "from_shipment_months": 18, "whichever": "first"},
                               ship_date=date(2027, 1, 15), install_date=date(2027, 11, 1))
    assert w["end"] == date(2028, 7, 15) and w["basis"] == "shipment"


def test_quote_expiry_and_hold_exposure():
    q = deadlines.quote_expiry(date(2026, 12, 1), 30, date(2027, 1, 6))
    assert q["expired_before_award"] and q["days_after_expiry"] == 6
    h = deadlines.hold_exposure(date(2027, 3, 1), date(2027, 10, 15), 1_000_000, hold_limit_months=6,
                                delay_pct_per_month=1.0, delay_cap_months=18)
    assert h["exceeds_hold_limit"] and h["delay_escalation_usd"] == 8 * 10_000


def test_catalog_exact_and_fuzzy_and_unmatched():
    assert catalog.match("adjusted per BLS series WPU1175").series_id == "WPU1175"
    m = catalog.match("Producer Price Index for switchgear and switchboard apparatus")
    assert m.series_id == "WPU117522"
    none = catalog.match("index for structural steel beams")
    assert none.series_id is None


def test_scenario_window_ignores_old_history():
    from fineprint.indices.data import Series
    old = {f"{1990 + i // 12}-{i % 12 + 1:02d}": 100.0 for i in range(240)}          # flat for 20 years
    recent = {f"{2020 + i // 12}-{i % 12 + 1:02d}": 100.0 * 1.01 ** (i + 1) for i in range(36)}  # +1%/month lately
    s = Series("X", "x", "", "", {**old, **recent})
    full = escalation.scenario_range_pct(s, 12)
    windowed = escalation.scenario_range_pct(s, 12, window=36)
    assert windowed["p50"] > full["p50"] and abs(windowed["p50"] - 12.68) < 0.5


# ---- liquidated damages: refusals must never read as a buyer remedy (sentences written for these tests) ----
from fineprint.docs import from_text as _ft  # noqa: E402
from fineprint.extract import rules as _rules  # noqa: E402
from fineprint.schema import TermType as _T  # noqa: E402


def _ld(text):
    return [t.value for t in _rules.extract(_ft("t.txt", text)) if t.type == _T.LIQUIDATED_DAMAGES]


def test_ld_refusal_not_binding():
    assert _ld("Contracts with liquidated damage clauses for late shipment are not acceptable or binding on Seller.") == [{"present": False}]


def test_ld_refusal_after_company_abbreviation():
    # "Mfg." must not end the sentence and cut off "In no event"
    assert _ld("In no event does Acme Switch Mfg. agree to pay any amount identified as a penalty or as liquidated damages for late shipment.") == [{"present": False}]


def test_ld_refusal_penalty_clauses_without_the_words_liquidated_damages():
    assert _ld("In no event shall Seller be liable for penalties or penalty clauses of any description.") == [{"present": False}]


def test_ld_refusal_inside_a_list_of_disclaimed_damages():
    assert _ld("SELLER IS NOT LIABLE FOR ANY INDIRECT, SPECIAL, LIQUIDATED, PUNITIVE OR CONSEQUENTIAL DAMAGES.") == [{"present": False}]


def test_ld_present_with_rate_and_cap():
    v = _ld("Seller shall pay liquidated damages of 0.5% of the order value per week of late delivery, capped at 5% of the order value.")
    assert v and v[0]["present"] is True and v[0]["rate_pct"] == 0.5 and v[0]["per"] == "week" and v[0]["cap_pct"] == 5.0


def test_ld_unclear_mention_is_not_guessed():
    assert _ld("Liquidated damages are discussed in Appendix C.") == []


# ---- real-PDF text: stray spaces inside words must not hide terms; citations keep the original text ----
def test_pdf_split_words_are_repaired_for_matching_but_cited_verbatim():
    text = "If Buyer delays shipment, Seller may store Products at the sole cos t and risk of loss of the Buyer.\n"
    terms = [t for t in _rules.extract(_ft("t.txt", text)) if t.type == _T.STORAGE_RISK]
    assert terms and "cos t" in terms[0].source.quote


def test_pdf_split_words_in_warranty_and_payment():
    t1 = "Seller warrants the Products for one (1) year from the da te of installation or eighteen (18) months from ship ment, whichever occurs first."
    w = [t.value for t in _rules.extract(_ft("w.txt", t1)) if t.type == _T.WARRANTY][0]
    assert w["from_install_months"] == 12 and w["from_shipment_months"] == 18 and w["whichever"] == "first"
    t2 = "Payment is due within thirty (30) days from the invoic e date."
    assert [t.value for t in _rules.extract(_ft("p.txt", t2)) if t.type == _T.PAYMENT_TERMS] == [{"net_days": 30}]


def test_late_payment_interest_is_not_read_as_payment_terms():
    t = "Past due invoices bear interest of 1.5% per month for each 30 days late."
    assert not [x for x in _rules.extract(_ft("i.txt", t)) if x.type == _T.PAYMENT_TERMS]


def test_history_share_counts_real_periods():
    from fineprint.engines.escalation import history_share_above
    from fineprint.indices.data import Series
    months = [f"{2020 + i // 12}-{i % 12 + 1:02d}" for i in range(25)]
    s = Series("X", "x", "", "", {m: 100 + i for i, m in enumerate(months)})  # +1 point a month
    h = history_share_above(s, 12, 10.0, years=2)
    assert h["periods"] == 13 and h["above"] == 13  # every 12-month rise is 12% or more of a base at most 112
    assert history_share_above(s, 12, 50.0, years=2)["above"] == 0


def test_scenarios_with_no_months_ahead_still_report_history():
    from fineprint.engines.escalation import scenario_range_pct
    from fineprint.indices.data import Series
    months = [f"2025-{m:02d}" for m in range(1, 13)]
    s = Series("X", "x", "", "", {m: 100 + i for i, m in enumerate(months)})
    r = scenario_range_pct(s, 0, return_samples=True)
    assert r["p50"] == 0.0 and r["history_from"] == "2025-01" and r["samples"] == [0.0]
