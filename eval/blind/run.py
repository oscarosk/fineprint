"""Fresh blind test: four real competing switchgear quotes (Glenwood Springs 2026-05Q). Scored against key.json.

    python eval/blind/run.py           # rules only
    python eval/blind/run.py --llm     # rules + model reading (needs ANTHROPIC_API_KEY)

Field outcomes: correct, wrong, missed (a stated term not found), false alarm (a value for a term the key says is
ABSENT), abstained (correctly reported nothing). Flags and package decisions are scored as pass/fail.
"""
from __future__ import annotations

import argparse
import os
import io
import json
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval" / "judge"))

os.environ.setdefault("FINEPRINT_NO_CACHE", "1")  # real model reads each run, so times and costs are measured
from fineprint import cli  # noqa: E402
from fineprint import specialists as sp  # noqa: E402
from run import observe  # noqa: E402  (the judge simulation's reading of read_terms output)

HERE = Path(__file__).parent
VENDOR = {"border_states": "Border States", "rexel": "Rexel", "wesco": "Wesco", "western_united": "Western United"}


def score(field, exp, got) -> str:
    if exp == "ABSENT":
        return "abstained" if got is None else "false alarm"
    if got is None:
        return "missed"
    if field == "lead_time":
        opts = exp if isinstance(exp[0], list) else [exp]
        return "correct" if any(abs(got[0] - a) < 0.5 and abs(got[1] - b) < 0.5 for a, b in opts) else "wrong"
    if isinstance(exp, list):
        return "correct" if any((abs(float(got) - float(e)) < 0.01) if isinstance(e, (int, float)) else got == e for e in exp) else "wrong"
    return "correct" if got == exp else "wrong"


def raised(env, what: str):
    fs = env.findings
    if what == "validity conflict":
        hit = [f for f in fs if f.code in ("conflicting_terms", "proposal_overrides_standard_terms") and "validity" in f.message.lower()]
    elif what == "unfilled placeholder":
        hit = [f for f in fs if f.code == "unfilled_placeholder"]
    elif what == "bid amount mismatch":
        hit = [f for f in fs if "amount" in f.message.lower() and any(w in f.message.lower() for w in ("match", "differ"))]
    elif what == "alternates summed":
        hit = [f for f in fs if f.code == "alternate_product_sets"]  # only the dedicated check counts (a stray word did once)
    else:
        hit = []
    return hit[0] if hit else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    args = ap.parse_args()
    key = json.loads((HERE / "key.json").read_text(encoding="utf-8"))
    tally = {k: 0 for k in ("correct", "wrong", "missed", "false alarm", "abstained")}
    flags = [0, 0]
    rows, t_all, cost = [], time.time(), 0.0
    for d in key["documents"]:
        path = HERE / "docs" / d["file"]
        if not path.exists():
            print(f"  skip {d['id']}: {path} missing (run split.py)")
            return 1
        t0 = time.time()
        env = sp.read_terms(str(path), use_llm=args.llm)
        cost += (env.run or {}).get("cost_usd", 0) or 0
        got = observe(env)
        print(f"\n{d['id']}  ({time.time() - t0:.1f}s, confidence {env.confidence}, needs a person: {env.needs_human})")
        for field, exp in d["expected"].items():
            s = score(field, exp, got.get(field))
            tally[s] += 1
            mark = {"correct": "ok   ", "abstained": "ok - ", "wrong": "WRONG", "missed": "miss ", "false alarm": "FALSE"}[s]
            print(f"  {mark} {field:26s} expected {exp!r:34.34} got {got.get(field)!r:.60}")
            rows.append({"doc": d["id"], "field": field, "expected": exp, "got": got.get(field), "outcome": s})
        for fl in d.get("should_flag", []):
            hit = raised(env, fl["what"])
            flags[1] += 1
            flags[0] += bool(hit)
            print(f"  {'flag ' if hit else 'NOFLG'} {fl['what']:26s} {hit.message[:100] if hit else '(not raised) ' + fl['detail'][:80]}")
            rows.append({"doc": d["id"], "flag": fl["what"], "raised": bool(hit), "message": hit.message if hit else None})
    files = [str(HERE / "docs" / d["file"]) for d in key["documents"]]
    names = [VENDOR[d["id"]] for d in key["documents"]]
    scope = sp.check_scope(files, vendors=names)
    scope_ok = []
    for d in key["documents"]:
        for item in d.get("scope_expected", {}).get("left_out", []):
            row = next((r for r in scope.result["matrix"] if item.split()[0][:5] in r["item"].lower()), None)
            ok = bool(row and row["bids"][VENDOR[d["id"]]]["status"] in ("excluded", "priced_separately"))
            scope_ok.append(ok)
            print(f"\n  {'scope' if ok else 'NOSCP'} {VENDOR[d['id']]} leaves out {item}: {row['item'] if row else '(no row)'}")
    pkg = key["package"]
    decisions = []
    for run in pkg["runs"]:
        argv = ["compare", *files, "--vendors", ",".join(names), "--as-of", pkg["as_of"], "--award-by", pkg["award_by"],
                *run["args"], "--json"] + (["--llm"] if args.llm else [])
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(argv)
        out = json.loads(buf.getvalue())
        cost += (out.get("run") or {}).get("cost_usd", 0) or 0  # 0 when the earlier reading of the same file is reused
        rec = out["result"].get("recommended")
        ok = rec in run["pass_if"]["recommended"]
        decisions.append(ok)
        lead = out["findings"][0]["message"] if out["findings"] else ""
        print(f"\n  {'PASS ' if ok else 'FAIL '} package {run['id']}: recommended {rec!r}; withheld {out['result'].get('ranking_withheld')}; "
              f"too close {out['result'].get('too_close_to_call')}\n        ranking {[(r['vendor'], r['bid_price']) for r in out['result']['ranking']]}"
              f"\n        first finding: {lead[:200]}")
        rows.append({"package_run": run["id"], "recommended": rec, "pass": ok, "first_finding": lead,
                     "ranking": [(r["vendor"], r["bid_price"], r["true_cost"]) for r in out["result"]["ranking"]]})
    claimed = tally["correct"] + tally["wrong"] + tally["false alarm"]
    stated = tally["correct"] + tally["wrong"] + tally["missed"]
    print(f"\nTERMS  {tally['correct']} correct, {tally['wrong']} wrong, {tally['missed']} missed, {tally['false alarm']} false alarms, "
          f"{tally['abstained']} correct abstentions; precision {tally['correct'] / claimed:.0%}, recall {tally['correct'] / stated:.0%}")
    print(f"FLAGS  {flags[0]}/{flags[1]}   SCOPE {sum(scope_ok)}/{len(scope_ok)}   PACKAGE DECISIONS {sum(decisions)}/{len(decisions)}   "
          f"mode={'rules+llm' if args.llm else 'rules'}  time {time.time() - t_all:.1f}s  model cost ${cost:.4f}")
    (HERE / f"results_{'rules_llm' if args.llm else 'rules'}.json").write_text(
        json.dumps({"tally": tally, "flags": flags, "scope": scope_ok, "decisions": decisions, "rows": rows}, indent=1, default=str),
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
