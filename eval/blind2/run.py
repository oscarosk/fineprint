"""Second blind test: three real standby-generator quotes (Town of Bluffton, SC, 2023), key written by an agent that
never saw Fine Print's code. Scoring rules are fixed here before the first run (see PROTOCOL.md).

    python eval/blind2/split.py the.pdf && python eval/blind2/run.py

Terms (automatic): correct / wrong / missed / false alarm / abstained, as in eval/blind.
  quote_expires   the stated date, or the quote date plus the stated validity days; validity days with no quote date
                  read counts as missed (the expiry cannot be checked).
  warranty        the key gives text; correct if any month figure Fine Print read equals the key's (5 years = 60).
  lead_time       Fine Print's [min, max] weeks within half a week of the key's.
  taxes_excluded  the key's false ("tax included") is scored like any value: reading nothing is a miss.
Warnings (by hand, printed in full): the key's issues are free text, so each one is matched by reading the findings
on that quote and the package. Every judgment is printed with the finding it rests on, so anyone can check it.
Package: the town approved $154,802.20, which equals Emergency Power Systems' total (the minutes name no vendor).
  PASS if Fine Print does not recommend a different vendor outright (leading with EPS, or withholding with reasons).
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval" / "judge"))
os.environ.setdefault("FINEPRINT_NO_CACHE", "1")
from fineprint import cli  # noqa: E402
from fineprint import specialists as sp  # noqa: E402
from run import observe  # noqa: E402

HERE = Path(__file__).parent
FILES = {"EPS": "EPS.pdf", "PowerSecure": "PowerSecure.pdf", "Blanchard": "Blanchard.pdf"}


def months_in(text: str) -> set[float]:
    out = set()
    for n, unit in re.findall(r"(\d+)[- ]?(year|month)", text.lower()):
        out.add(float(n) * (12 if unit == "year" else 1))
    return out


def score(field, exp, got) -> str:
    if exp == "ABSENT":
        return "abstained" if got is None else "false alarm"
    if got is None:
        return "missed"
    if field == "lead_time":
        return "correct" if abs(got[0] - exp[0]) < 0.5 and abs(got[1] - exp[1]) < 0.5 else "wrong"
    if field == "warranty":
        mine = {float(v) for k, v in got.items() if k.endswith("months") and v is not None}
        return "correct" if mine & months_in(exp) else "wrong"
    if isinstance(exp, list):
        return "correct" if any(abs(float(got) - float(e)) < 0.01 for e in exp) else "wrong"
    if isinstance(exp, bool) or isinstance(got, bool):
        return "correct" if got == exp else "wrong"
    if isinstance(exp, (int, float)):
        return "correct" if abs(float(got) - float(exp)) < 0.01 else "wrong"
    return "correct" if got == exp else "wrong"


def main() -> int:
    use_llm = "--llm" in sys.argv  # rules + model reading (needs ANTHROPIC_API_KEY); reported separately
    key = json.loads((HERE / "key.json").read_text(encoding="utf-8"))
    tally = {k: 0 for k in ("correct", "wrong", "missed", "false alarm", "abstained")}
    rows = []
    for d in key["documents"]:
        path = HERE / "docs" / FILES[d["id"]]
        if not path.exists():
            print(f"missing {path}: run split.py first")
            return 1
        env = sp.read_terms(str(path), use_llm=use_llm)
        got = observe(env)
        qd = next((t["value"]["date"] for t in env.result["terms"] if t["type"] == "quote_date"), None)
        if "quote_expires" not in got and got.get("quote_validity_days") and qd:
            got["quote_expires"] = (date.fromisoformat(qd) + timedelta(days=int(got["quote_validity_days"]))).isoformat()
        print(f"\n{d['id']}  (confidence {env.confidence}, needs a person: {env.needs_human})")
        for field, exp in d["expected"].items():
            s = score(field, exp, got.get(field))
            tally[s] += 1
            mark = {"correct": "ok   ", "abstained": "ok - ", "wrong": "WRONG", "missed": "miss ", "false alarm": "FALSE"}[s]
            print(f"  {mark} {field:26s} expected {exp!r:30.30} got {got.get(field)!r:.70}")
            rows.append({"doc": d["id"], "field": field, "expected": exp, "got": got.get(field), "outcome": s})
        print("  findings on this quote (for the hand-scored warnings):")
        for f in env.findings:
            print(f"    - [{f.code}] {f.message[:230]}")
        rows.append({"doc": d["id"], "findings": [f.model_dump(mode="json") for f in env.findings]})
        for fl in d.get("should_flag", []):
            print(f"  key warning: {fl['issue']}: {fl['detail'][:150]}")
    files = [str(HERE / "docs" / FILES[d["id"]]) for d in key["documents"]]
    argv = ["compare", *files, "--vendors", ",".join(FILES), "--as-of", "2023-05-17", "--award-by", "2023-06-13", "--json"] + (["--llm"] if use_llm else [])
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli.main(argv)
    out = json.loads(buf.getvalue())
    rec = out["result"].get("recommended")
    lead = (out["result"].get("provisional") or {}).get("leader")
    ok = rec in (None, "EPS")
    print(f"\nPACKAGE  {'PASS' if ok else 'FAIL'}: recommended {rec!r}, provisional leader {lead!r}, withheld {out['result'].get('ranking_withheld')}")
    for f in out["findings"]:
        print(f"    - [{f['code']}] {f['message'][:260]}")
    claimed = tally["correct"] + tally["wrong"] + tally["false alarm"]
    stated = tally["correct"] + tally["wrong"] + tally["missed"]
    print(f"\nTERMS  {tally['correct']} correct, {tally['wrong']} wrong, {tally['missed']} missed, {tally['false alarm']} false alarms, "
          f"{tally['abstained']} correct abstentions; precision {tally['correct'] / max(claimed, 1):.0%}, recall {tally['correct'] / max(stated, 1):.0%}")
    rows.append({"package": {"recommended": rec, "leader": lead, "pass": ok, "findings": out["findings"]}})
    name = ("results_rules_llm.json" if use_llm else
            "results_afterfix_rules.json" if (HERE / "results_firstrun_rules.json").exists() else "results_firstrun_rules.json")
    (HERE / name).write_text(json.dumps({"tally": tally, "rows": rows}, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
