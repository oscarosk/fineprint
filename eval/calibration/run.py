"""Confidence calibration: are high-confidence values right more often than low-confidence ones?

Runs the four scored real-document tests (judge, blind, blind2, blind3) with the rules-only reader, exactly as their own
run.py does, and records the confidence Fine Print gave each value it reported. Only fields where Fine Print reported a
value are counted (correct, wrong or false alarm); misses and abstentions carry no confidence.

    python eval/calibration/run.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fineprint import specialists as sp  # noqa: E402

FIELD_TYPE = {
    "bid_price_usd": ["bid_price"], "quote_expires": ["quote_validity"], "quote_validity_days": ["quote_validity"],
    "price_can_move": ["escalation_index", "price_basis"], "escalation_index_series": ["escalation_index"],
    "freight_extra": ["freight_term", "exclusion"], "freight_incoterm": ["freight_term"], "warranty": ["warranty"],
    "payment_net_days": ["payment_terms"], "payment_milestones_pct": ["payment_terms"],
    "guaranteed_losses_kw": ["guaranteed_losses"], "lead_time": ["lead_time"], "taxes_excluded": ["taxes_excluded"],
    "tariff_pass_through": ["tariff_pass_through"], "liability_cap": ["liability_cap"],
    "liquidated_damages_present": ["liquidated_damages"],
}
BANDS = [(0.85, 1.01, "0.85 and above"), (0.75, 0.85, "0.75 to 0.84"), (0.0, 0.75, "below 0.75")]

state = {"env": None, "set": None}
records = []
_orig_read = sp.read_terms


def _read(path, use_llm=None):
    env = _orig_read(path, use_llm=False)
    state["env"] = env
    return env


def conf_for(env, field):
    terms = (env.result or {}).get("terms", [])
    for typ in FIELD_TYPE.get(field, []):
        cs = [t.get("confidence") for t in terms if t["type"] == typ and t.get("confidence") is not None]
        if cs:
            return cs[0]
    return None


def run_set(name):
    path = ROOT / "eval" / name / "run.py"
    spec = importlib.util.spec_from_file_location(f"cal_{name}", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "eval" / "judge"))
    spec.loader.exec_module(mod)
    orig = mod.score

    def score(field, exp, got):
        out = orig(field, exp, got)
        if out in ("correct", "wrong", "false alarm"):
            records.append({"set": name, "field": field, "outcome": out, "confidence": conf_for(state["env"], field),
                            "doc_needs_person": bool(state["env"].needs_human)})
        return out

    mod.score = score
    mod.sp.read_terms = _read
    old = sys.argv
    sys.argv = [str(path)]
    try:
        with redirect_stdout(io.StringIO()):
            mod.main()
    finally:
        sys.argv = old
        mod.sp.read_terms = _orig_read


def main() -> int:
    for name in ("judge", "blind", "blind2", "blind3"):
        run_set(name)
    out = {"bands": [], "records": records}
    lines = ["| Confidence | Values reported | Right | Wrong or false alarm | Share right |", "|---|---|---|---|---|"]
    for lo, hi, label in BANDS:
        rs = [r for r in records if r["confidence"] is not None and lo <= r["confidence"] < hi]
        ok = sum(r["outcome"] == "correct" for r in rs)
        bad = len(rs) - ok
        share = f"{ok / len(rs):.0%}" if rs else "n/a"
        out["bands"].append({"band": label, "n": len(rs), "right": ok, "bad": bad})
        lines.append(f"| {label} | {len(rs)} | {ok} | {bad} | {share} |")
    unknown = [r for r in records if r["confidence"] is None]
    print("\n".join(lines))
    if unknown:
        print(f"\n{len(unknown)} values had no confidence mapped: {sorted({r['field'] for r in unknown})}")
    for r in records:
        if r["outcome"] != "correct":
            print(f"  {r['set']:7} {r['field']:28} {r['outcome']:12} confidence {r['confidence']}, document sent to a person: {r['doc_needs_person']}")
    sent = [r for r in records if r["doc_needs_person"]]
    print(f"\nDocuments sent to a person: {len(sent)} of {len(records)} values; errors among values from documents not sent: "
          f"{sum(r['outcome'] != 'correct' and not r['doc_needs_person'] for r in records)}")
    (Path(__file__).parent / "results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
