"""Score Fine Print on real vendor proposals the way a judge would: one command per file, compared with key.json.

    python eval/judge/run.py           # rules only
    python eval/judge/run.py --llm     # rules + model reading (needs ANTHROPIC_API_KEY)

The documents are public meeting records; download them into eval/judge/docs/ (see 'url' in key.json).
"""
from __future__ import annotations

import argparse
import os
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("FINEPRINT_NO_CACHE", "1")  # real model reads each run, so times and costs are measured
from fineprint import specialists as sp  # noqa: E402

HERE = Path(__file__).parent
LEAD = {"50-55 weeks from order acknowledgement": (50, 55, "order acknowledgement"),
        "14 months from drawing approval": (60.8, 60.8, "drawing approval")}
FLAG_CODES = {"delivery term conflict": ("freight_term",), "validity conflict": ("quote_validity",),
              "freight conflict": ("freight_term", "freight_included_vs_excluded"), "unfilled placeholder": ("placeholder",)}


def _terms(env, typ):
    return [t for t in env.result["terms"] if t["type"] == typ]


def observe(env) -> dict:
    first = lambda typ: (_terms(env, typ) or [None])[0]  # noqa: E731
    o = {}
    if (t := first("bid_price")):
        o["bid_price_usd"] = t["value"]["amount"]
    if (t := first("quote_validity")):
        if "expires" in t["value"]:
            o["quote_expires"] = t["value"]["expires"]
        else:
            o["quote_validity_days"] = t["value"].get("days")
    if (t := first("price_basis")) or first("escalation_index"):
        o["price_can_move"] = bool(first("escalation_index")) or (t and t["value"].get("basis") != "firm")
    if (t := first("escalation_index")):
        o["escalation_index_series"] = t["value"].get("series_id")
    fr = first("freight_term")
    excl = any(set(x["value"].get("items", [])) & {"freight", "shipping"} for x in _terms(env, "exclusion"))
    if fr or excl:
        o["freight_extra"] = excl or bool(fr and fr["value"].get("freight_payer", "buyer" if fr["value"].get("incoterm") in sp.FCA_LIKE else "seller") == "buyer")
    if fr:
        o["freight_incoterm"] = fr["value"].get("incoterm")
    if (t := first("warranty")):
        o["warranty"] = t["value"]
    pays = _terms(env, "payment_terms")
    if ms := sorted(p["value"]["milestone_pct"] for p in pays if "milestone_pct" in p["value"]):
        o["payment_milestones_pct"] = ms
    if (t := next((p for p in pays if "net_days" in p["value"]), None)):
        o["payment_net_days"] = t["value"]["net_days"]
    losses = {t["value"]["kind"]: t["value"]["kw"] for t in _terms(env, "guaranteed_losses")}
    if losses:
        o["guaranteed_losses_kw"] = losses
    if (t := first("lead_time")):
        o["lead_time"] = (t["value"]["min_weeks"], t["value"]["max_weeks"], t["value"]["from"])
    for typ, key in (("taxes_excluded", "taxes_excluded"), ("tariff_pass_through", "tariff_pass_through"), ("liability_cap", "liability_cap")):
        if first(typ):
            o[key] = True
    if (t := first("liquidated_damages")):
        o["liquidated_damages_present"] = t["value"].get("present")
    return o


def score(field, exp, got) -> str:
    if got is None:
        return "missed"
    if field == "freight_incoterm":
        return "correct" if got in exp else "wrong"
    if field == "warranty":
        ok = all(float(got.get(k) or -1) == float(v) for k, v in exp.items() if k.endswith("_months"))
        return "correct" if ok and got.get("whichever") == exp.get("whichever", got.get("whichever")) else "wrong"
    if field == "payment_milestones_pct":
        return "correct" if sorted(got) == sorted(exp) else "wrong"
    if field == "guaranteed_losses_kw":
        return "correct" if all(abs(got.get(k, -1) - v) < 0.01 for k, v in exp.items()) else "wrong"
    if field == "lead_time":
        e = LEAD[exp]
        return "correct" if abs(got[0] - e[0]) < 0.5 and abs(got[1] - e[1]) < 0.5 and got[2] == e[2] else "wrong"
    if isinstance(exp, float) or isinstance(exp, int) and not isinstance(exp, bool):
        return "correct" if abs(float(got) - float(exp)) < 0.01 else "wrong"
    return "correct" if got == exp else "wrong"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    args = ap.parse_args()
    key = json.loads((HERE / "key.json").read_text(encoding="utf-8"))
    tally = {"correct": 0, "wrong": 0, "missed": 0, "flags": 0, "flags_expected": 0}
    report = []
    for d in key["documents"]:
        path = HERE / "docs" / d["file"]
        if not path.exists():
            print(f"  skip {d['id']}: {path} not downloaded")
            continue
        t0 = time.time()
        env = sp.read_terms(str(path), use_llm=args.llm)
        secs = round(time.time() - t0, 1)
        got = observe(env)
        run = env.run or {}
        extra = (f", model {run.get('model')} ${run.get('cost_usd', 0):.4f}, agreed {run.get('llm_agreed_with_rules')}, "
                 f"model-only {run.get('llm_only_terms')}, disagreed {run.get('llm_disagreed_ignored')}" if run.get("llm") else
                 f", MODEL DID NOT RUN: {run.get('llm_error')}" if args.llm else "")
        print(f"\n{d['id']}  ({secs}s, confidence {env.confidence}, needs a person: {env.needs_human}{extra})")
        for field, exp in d["expected"].items():
            s = score(field, exp, got.get(field))
            tally[s] += 1
            mark = {"correct": "ok   ", "wrong": "WRONG", "missed": "miss "}[s]
            print(f"  {mark} {field:26s} expected {exp!r:48.48} got {got.get(field)!r:.70}")
            report.append({"doc": d["id"], "field": field, "expected": exp, "got": got.get(field), "outcome": s})
        codes = {f.code for f in env.findings}
        kinds = {f.message.split(" ")[0] for f in env.findings}
        for flag in d.get("should_flag", []):
            tally["flags_expected"] += 1
            want = FLAG_CODES[flag["what"]]
            raised = [f for f in env.findings if f.code in ("conflicting_terms", "proposal_overrides_standard_terms", "unfilled_placeholder")
                      and any(w.replace("_", " ") in f.message.lower() or (w == "placeholder" and f.code == "unfilled_placeholder") for w in want)]
            tally["flags"] += bool(raised)
            print(f"  {'flag ' if raised else 'NOFLG'} {flag['what']:26s} {raised[0].message[:110] if raised else '(not raised)'}")
        _ = codes, kinds
    n = tally["correct"] + tally["wrong"] + tally["missed"]
    print(f"\nTOTAL  {tally['correct']}/{n} correct, {tally['wrong']} wrong, {tally['missed']} missed; "
          f"contradictions flagged {tally['flags']}/{tally['flags_expected']}  mode={'rules+llm' if args.llm else 'rules'}")
    (HERE / f"results_{'rules_llm' if args.llm else 'rules'}.json").write_text(json.dumps({"tally": tally, "fields": report}, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
