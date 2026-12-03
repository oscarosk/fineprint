"""Score Fine Print against the hand-written answer key. Usage: python eval/run_eval.py [--llm]

Reports term-extraction precision/recall per field, end-to-end checks on leveling and claims,
and run time. Exit code 1 if any end-to-end check fails.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fineprint import specialists as sp  # noqa: E402

SAMPLE = ROOT / "data" / "sample"
KEY = json.loads((ROOT / "eval" / "answer_key.json").read_text())


def _match(expected: dict, got: dict) -> bool:
    return all(k.startswith("_") or got.get(k) == v for k, v in expected.items())


def main() -> int:
    use_llm = "--llm" in sys.argv
    t0 = time.time()
    tp = fn = fp = 0
    rows = []
    for rel, fields in KEY["terms"].items():
        env = sp.read_terms(str(SAMPLE / rel), use_llm=use_llm)
        got = {}
        for t in env.result["terms"]:
            got.setdefault(t["type"], t["value"])
        for field, exp in fields.items():
            if field.startswith("_"):
                continue
            ok = field in got and _match(exp, got[field])
            tp, fn = tp + ok, fn + (not ok)
            rows.append((rel, field, "ok" if ok else f"MISS got={got.get(field)}"))
        extra = [k for k in got if k not in fields and k in {"quote_validity", "price_basis", "warranty", "hold_limit", "delay_escalation", "escalation_index"}]
        fp += len(extra)
        if fields.get("_must_flag_injection"):
            flagged = any(f.code == "instruction_in_document" for f in env.findings)
            rows.append((rel, "injection_flag", "ok" if flagged else "MISS"))
            tp, fn = tp + flagged, fn + (not flagged)
    checks = []
    proj = str(SAMPLE / "project.json")
    sw = sp.level_true_cost(proj, "SWGR-1", use_llm=use_llm)
    codes = {f.code for f in sw.findings}
    exp = KEY["true_cost"]["SWGR-1"]
    checks.append(("SWGR-1 flags", set(exp["must_flag"]) <= codes, sorted(set(exp["must_flag"]) - codes)))
    checks.append(("SWGR-1 cheapest-on-paper flagged", "cheapest_on_paper_is_not_cheapest" in codes, ""))
    xf = sp.level_true_cost(proj, "XFMR-1", use_llm=use_llm)
    tot = {r["vendor"]: round(r["true_cost"]["p50"]) for r in xf.result["ranking"]}
    checks.append(("XFMR-1 USDA totals", tot == KEY["true_cost"]["XFMR-1"]["totals"], tot))
    checks.append(("XFMR-1 recommendation", xf.result["recommended"] == KEY["true_cost"]["XFMR-1"]["recommended"], xf.result["recommended"]))
    for c, e in KEY["claims"].items():
        a = sp.audit_claim(str(SAMPLE / "claims" / f"{c}_contract.md"), str(SAMPLE / "claims" / f"{c}_letter.md"))
        ok = a.result.get("mode") == e["mode"]
        if "allowed_pct_approx" in e:
            ok &= abs(a.result["allowed_pct"] - e["allowed_pct_approx"]) < 0.01 and abs(a.result["overclaim_usd"] - e["overclaim_usd_approx"]) < 1
        if "official_index_change_pct_approx" in e:
            ok &= abs(a.result["official_index_change_pct"] - e["official_index_change_pct_approx"]) < 0.01
        checks.append((f"{c} audit", ok, {k: a.result.get(k) for k in ("mode", "allowed_pct", "overclaim_usd", "official_index_change_pct") if k in a.result}))
    print("Term extraction")
    for r in rows:
        print(f"  {r[0]:28s} {r[1]:20s} {r[2]}")
    recall = tp / (tp + fn) if tp + fn else 0
    print(f"\n  recall {tp}/{tp+fn} = {recall:.1%}; unexpected core terms: {fp}")
    print("\nEnd-to-end")
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}  {detail if not ok else ''}")
    print(f"\nmode={'rules+llm' if use_llm else 'rules only (no model, $0)'}  time={time.time()-t0:.2f}s")
    return 0 if all(c[1] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
