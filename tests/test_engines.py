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
