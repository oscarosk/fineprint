"""Third blind test: Hamburg Township, MI (generator maintenance, 3 quotes) and Tupelo Water & Light, MS (161 kV power
transformer, 4 bids). Key written by an agent that never saw Fine Print's code. Scoring rules are the second blind
test's, fixed here before the first run (see PROTOCOL.md):

    python eval/blind3/split.py HAMBURG.pdf TUPELO.pdf && python eval/blind3/run.py

Terms (automatic): correct / wrong / missed / false alarm / abstained, as in eval/blind.
  quote_expires   the stated date, or the quote date plus the stated validity days; validity days with no quote date
                  read counts as missed (the expiry cannot be checked).
  warranty        the key gives text; correct if any month figure Fine Print read equals the key's (5 years = 60).
  lead_time       Fine Print's [min, max] weeks within half a week of the key's.
  taxes_excluded  the key's false ("tax included") is scored like any value: reading nothing is a miss.
Warnings (by hand, printed in full): the key's issues are free text, so each one is matched by reading the findings
on that quote and the package. Every judgment is printed with the finding it rests on, so anyone can check it.
Packages: Hamburg's board awarded Total Energy Systems ($17,388, vote 6-0); Tupelo's engineer recommended Howard
($1,098,300 with a 5-year warranty) over GE-Prolec's lower $972,551 (council approval not found).
  PASS if Fine Print does not recommend a different vendor outright (leading with the awarded one, or withholding with
  reasons). The leader is reported either way.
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
FILES = {d: f"{d}.pdf" for d in ("H1", "H2", "H3", "T1", "T2", "T3", "T4")}
SETS = {"hamburg_twp_mi_generator_pm_2025": (["H1", "H2", "H3"], "H1", "2025-08-26", None),
        "tupelo_ms_power_transformer_2023": (["T1", "T2", "T3", "T4"], "T1", "2023-03-31", None)}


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
    rows, packages = [], []
    for s in key["sets"]:
        ids, awarded, as_of, award_by = SETS[s["id"]]
        for d in s["documents"]:
            path = HERE / "docs" / FILES[d["id"]]
            if not path.exists():
                print(f"missing {path}: run split.py first")
                return 1
            env = sp.read_terms(str(path), use_llm=use_llm)
            got = observe(env)
            qd = next((t["value"]["date"] for t in env.result["terms"] if t["type"] == "quote_date"), None)
            if "quote_expires" not in got and got.get("quote_validity_days") and qd:
                got["quote_expires"] = (date.fromisoformat(qd) + timedelta(days=int(got["quote_validity_days"]))).isoformat()
            print(f"\n{d['id']} {d['vendor']}  (confidence {env.confidence}, needs a person: {env.needs_human})")
            for field, exp in d["expected"].items():
                sc = score(field, exp, got.get(field))
                tally[sc] += 1
                mark = {"correct": "ok   ", "abstained": "ok - ", "wrong": "WRONG", "missed": "miss ", "false alarm": "FALSE"}[sc]
                print(f"  {mark} {field:26s} expected {exp!r:30.30} got {got.get(field)!r:.70}")
                rows.append({"doc": d["id"], "field": field, "expected": exp, "got": got.get(field), "outcome": sc})
            for f in env.findings:
                print(f"    - [{f.code}] {f.message[:200]}")
            for fl in d.get("should_flag", []):
                print(f"  key warning: {fl.get('issue')}: {str(fl.get('detail'))[:150]}")
        files = [str(HERE / "docs" / FILES[i]) for i in ids]
        argv = ["compare", *files, "--vendors", ",".join(ids), "--as-of", as_of, "--json"] + (["--llm"] if use_llm else []) + (["--award-by", award_by] if award_by else [])
        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.main(argv)
        out = json.loads(buf.getvalue())
        rec = out["result"].get("recommended")
        lead = (out["result"].get("provisional") or {}).get("leader") or ((out["result"].get("ranking") or [{}])[0].get("vendor"))
        ok = rec in (None, awarded)
        print(f"\nPACKAGE {s['id']}  {'PASS' if ok else 'FAIL'}: recommended {rec!r}, leader {lead!r} (awarded {awarded}), "
              f"withheld {out['result'].get('ranking_withheld')}")
        for f in out["findings"]:
            print(f"    - [{f['code']}] {f['message'][:240]}")
        packages.append({"set": s["id"], "recommended": rec, "leader": lead, "awarded": awarded, "pass": ok, "findings": out["findings"]})
    claimed = tally["correct"] + tally["wrong"] + tally["false alarm"]
    stated = tally["correct"] + tally["wrong"] + tally["missed"]
    print(f"\nTERMS  {tally['correct']} correct, {tally['wrong']} wrong, {tally['missed']} missed, {tally['false alarm']} false alarms, "
          f"{tally['abstained']} correct abstentions; precision {tally['correct'] / max(claimed, 1):.0%}, recall {tally['correct'] / max(stated, 1):.0%}")
    name = ("results_rules_llm.json" if use_llm else
            "results_afterfix_rules.json" if (HERE / "results_firstrun_rules.json").exists() else "results_firstrun_rules.json")
    (HERE / name).write_text(json.dumps({"tally": tally, "rows": rows, "packages": packages}, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
