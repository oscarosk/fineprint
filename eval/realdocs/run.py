"""Score the extractor on manufacturers' real terms of sale.

    python eval/realdocs/fetch.py        # download the documents from the publishers (once)
    python eval/realdocs/run.py          # rules only, offline, $0
    python eval/realdocs/run.py --llm    # rules + model reading (needs ANTHROPIC_API_KEY)

Scoring, per field in answer_key.json:
  correct      the extracted value matches the key
  wrong        a value was extracted but it does not match the key
  missed       the key has a value and nothing was extracted
  false alarm  the key says ABSENT and something was extracted
  abstained    the key says ABSENT and nothing was extracted (correct)
  null in the key means the document is ambiguous on that point; it is not scored.

Development documents informed the rule design; held-out documents never did. The two are reported
separately, and the held-out number is the one to quote.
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
from fineprint.docs import load  # noqa: E402
from fineprint.extract.reader import read  # noqa: E402
from fineprint.schema import TermType as T  # noqa: E402

HERE = Path(__file__).parent
ABSENT = "ABSENT"


def observed(terms) -> dict:
    """Reduce extracted terms to the answer-key fields."""
    def first(t):
        return next((x for x in terms if x.type == t), None)
    obs, where = {}, {}

    def put(field, term, value):
        if term is not None and field not in obs:
            obs[field], where[field] = value, {"page": term.source.page, "line": term.source.line}

    t = first(T.QUOTE_VALIDITY); put("quote_validity_days", t, t and t.value.get("days"))
    t = first(T.PRICE_BASIS); put("price_basis", t, t and t.value.get("basis"))
    t = first(T.FREIGHT_TERM); put("freight_incoterm", t, t and t.value.get("incoterm"))
    t = first(T.WARRANTY); put("warranty", t, t and t.value)
    t = next((x for x in terms if x.type == T.PAYMENT_TERMS and "net_days" in x.value), None)
    put("payment_net_days", t, t and t.value["net_days"])
    t = first(T.LIABILITY_CAP); put("liability_cap", t, True)
    t = first(T.STORAGE_RISK); put("storage_risk", t, True)
    t = first(T.HOLD_LIMIT); put("hold_limit_months", t, t and t.value.get("months"))
    t = first(T.TAXES_EXCLUDED); put("taxes_excluded", t, True)
    t = first(T.LIQUIDATED_DAMAGES); put("liquidated_damages_present", t, t and t.value.get("present"))
    t = first(T.TARIFF_PASS_THROUGH); put("tariff_pass_through", t, True)
    t = first(T.DELAY_ESCALATION); put("delay_escalation_pct_per_month", t, t and t.value.get("pct_per_month"))
    return {"values": obs, "where": where}


def _warranty_match(exp: dict, got: dict) -> bool:
    for k in ("from_install_months", "from_shipment_months"):
        e = exp.get(k)
        if e is None:
            continue
        g = got.get(k)
        if e == ABSENT:
            if g is not None:
                return False
        elif g is None or float(g) != float(e):
            return False
    w = exp.get("whichever")
    return w is None or got.get("whichever") == w


def score(expected, got) -> str | None:
    if expected is None:
        return None
    if isinstance(expected, dict) and all(v in (ABSENT, None) for v in expected.values()):
        expected = ABSENT  # the document has no such term at all (e.g. no warranty period stated)
    if expected == ABSENT:
        return "abstained" if got is None else "false alarm"
    if got is None:
        return "missed"
    if isinstance(expected, list):
        return "correct" if got in expected else "wrong"
    if isinstance(expected, dict):
        return "correct" if _warranty_match(expected, got) else "wrong"
    if isinstance(expected, bool) or isinstance(got, bool):
        return "correct" if bool(got) == bool(expected) and type(got) is type(expected) else "wrong"
    if isinstance(expected, (int, float)):
        return "correct" if float(got) == float(expected) else "wrong"
    return "correct" if str(got).upper() == str(expected).upper() else "wrong"


def summarize(rows) -> dict:
    c = {k: sum(r["outcome"] == k for r in rows) for k in ("correct", "wrong", "missed", "false alarm", "abstained")}
    claimed = c["correct"] + c["wrong"] + c["false alarm"]
    present = c["correct"] + c["wrong"] + c["missed"]
    absent = c["abstained"] + c["false alarm"]
    return {**c,
            "precision": round(c["correct"] / claimed, 3) if claimed else None,   # of what it reported, how much was right
            "recall": round(c["correct"] / present, 3) if present else None,      # of what was there, how much it found
            "abstention": round(c["abstained"] / absent, 3) if absent else None}  # of what was not there, how often it stayed quiet


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="also let the model read (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--set", choices=["dev", "heldout", "all"], default="all")
    args = ap.parse_args()
    key = json.loads((HERE / "answer_key.json").read_text(encoding="utf-8"))
    rows, per_doc, missing_docs, cost, t0 = [], [], [], 0.0, time.time()
    for d in key["documents"]:
        if args.set != "all" and d["set"] != args.set:
            continue
        path = next((p for p in (HERE / "docs" / f"{d['id']}.pdf", HERE / "docs" / f"{d['id']}.txt") if p.exists()), None)
        if not path:
            missing_docs.append(d["id"])
            continue
        doc = load(path)
        r = read(doc, use_llm=args.llm)
        cost += r.get("run", {}).get("cost_usd", 0.0) if isinstance(r.get("run"), dict) else 0.0
        if args.llm and r.get("run", {}).get("llm_error"):
            print(f"  MODEL DID NOT RUN on {d['id']}: {r['run']['llm_error']}")
        ob = observed(r["terms"])
        doc_rows = []
        for field, exp in d["expected"].items():
            got = ob["values"].get(field)
            outcome = score(exp, got)
            if outcome is None:
                continue
            row = {"doc": d["id"], "set": d["set"], "field": field, "expected": exp, "got": got,
                   "outcome": outcome, "cited": ob["where"].get(field)}
            rows.append(row)
            doc_rows.append(row)
        per_doc.append({"doc": d["id"], "set": d["set"], "pages": len(doc.pages), **summarize(doc_rows)})

    print(f"Real terms of sale: {len(per_doc)} documents, mode={'rules+llm' if args.llm else 'rules only (offline, $0)'}\n")
    for d in per_doc:
        print(f"  [{d['set']:7s}] {d['doc']:22s} correct {d['correct']:2d}  wrong {d['wrong']}  missed {d['missed']}  "
              f"false alarm {d['false alarm']}  abstained {d['abstained']}")
    print("\n  Misses and errors:")
    for r in rows:
        if r["outcome"] in ("wrong", "missed", "false alarm"):
            print(f"    {r['set']:7s} {r['doc']:22s} {r['field']:32s} {r['outcome']:11s} expected={r['expected']!r} got={r['got']!r}")
    out = {"mode": "rules+llm" if args.llm else "rules", "cost_usd": round(cost, 4), "seconds": round(time.time() - t0, 2),
           "missing_documents": missing_docs, "documents": per_doc, "fields": rows}
    for s in ("dev", "heldout"):
        sel = [r for r in rows if r["set"] == s]
        if sel:
            out[s] = summarize(sel)
            m = out[s]
            print(f"\n  {s.upper():8s} precision {m['precision']:.0%}  recall {m['recall']:.0%}  "
                  f"abstention {m['abstention']:.0%}   ({m['correct']} correct, {m['wrong']} wrong, {m['missed']} missed, "
                  f"{m['false alarm']} false alarms, {m['abstained']} correct abstentions)")
    if missing_docs:
        print(f"\n  Not scored (document not downloaded): {', '.join(missing_docs)}. Run eval/realdocs/fetch.py first.")
    print(f"\n  time {out['seconds']}s, model cost ${out['cost_usd']:.4f}")
    (HERE / f"results_{out['mode'].replace('+', '_')}.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
