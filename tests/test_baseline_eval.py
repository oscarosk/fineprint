"""The baseline comparison reads a plain model's answer into the same shape the evals score."""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def base():
    if not (ROOT / "eval" / "blind" / "key.json").exists():
        pytest.skip("eval keys not present")
    spec = importlib.util.spec_from_file_location("baseline_run", ROOT / "eval" / "baseline" / "run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    yield mod
    for name in ("run", "blind_run"):
        sys.modules.pop(name, None)


def test_answers_become_scorable_observations(base):
    o = base._as_observed({"bid_price_usd": 100, "taxes_excluded": False, "liquidated_damages_present": False,
                           "lead_time": {"min_weeks": 14, "max_weeks": None, "from": "drawing approval"},
                           "warranty": {"from_install_months": None, "from_shipment_months": None}})
    assert o == {"bid_price_usd": 100, "liquidated_damages_present": False, "lead_time": (14.0, 14.0, "drawing approval")}


def test_problem_answers_map_to_the_keys_warnings(base):
    flags = base._baseline_flags({"problems": {"conflicting_terms": ["Validity", "delivery term"], "unfilled_placeholder": True,
                                               "price_stated_two_ways": False, "alternate_product_sets_summed": True}})
    assert flags == {"validity conflict", "delivery term conflict", "freight conflict", "unfilled placeholder", "alternates summed"}
