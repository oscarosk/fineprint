"""Baseline: the same documents and answer keys, given to a model with one plain prompt per question.

    python eval/baseline/run.py                    # Claude Haiku 5.5, the model Fine Print's --llm mode uses
    python eval/baseline/run.py --model claude-sonnet-5-5

Needs ANTHROPIC_API_KEY. Fine Print (rules only) is run on the same files in the same run, so both columns come from
the same code and the same keys. The baseline is given more help than a real user would give: the document text Fine
Print reads, a definition of every field, the problem categories by name, and permission to decline an award.

What is compared:
  - terms of sale on two real vendor proposals (judge simulation, 24 fields) and four real city quotes (Glenwood, 22
    stated terms and 22 that are absent);
  - warnings the keys say a buyer must see (12);
  - the award decision on the Glenwood package (two runs), and whether the city's actual award is named as the leader.
A value for a term the document does not state counts as invented (a false alarm). Everything is written to
eval/baseline/results.json and printed; nothing is edited by hand.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("FINEPRINT_NO_CACHE", "1")

from fineprint import specialists as sp  # noqa: E402
from fineprint.docs import load  # noqa: E402
from fineprint.extract import llm  # noqa: E402

def _module(name: str, path: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


judge = _module("run", ROOT / "eval" / "judge" / "run.py")  # the blind runner imports it under this name
blind = _module("blind_run", ROOT / "eval" / "blind" / "run.py")

HERE = Path(__file__).parent
MAX_CHARS = llm.MAX_CHARS

TERMS_PROMPT = """You are helping a buyer read a supplier's quotation or proposal for electrical equipment.
Read the document and answer in JSON only, with exactly these keys. Use null when the document does not state the
item. Do not guess.

{{
 "bid_price_usd": the total price offered, as a number,
 "quote_expires": the date the quote expires, "YYYY-MM-DD", if a date is given,
 "quote_validity_days": the number of days the quote is valid, if given as days instead of a date,
 "price_can_move": true if the seller may change the price after quoting (at shipment, at order, by an index, or for
   tariffs or material costs); false if the price is firm,
 "escalation_index_series": the BLS producer price index series ID the price adjusts by (for example "WPU1175"), if any,
 "tariff_pass_through": true if new tariffs or duties are passed to the buyer,
 "freight_extra": true if the buyer pays freight on top of the price; false if the seller prepays and absorbs it,
 "freight_incoterm": the delivery term such as "DAP", "FOB", "FCA", "DDP", "EXW",
 "warranty": {{"from_install_months": n or null, "from_shipment_months": n or null, "whichever": "first" or "last" or null}},
 "payment_milestones_pct": the payment milestones as a list of percentages, e.g. [30, 70],
 "payment_net_days": the net payment days, e.g. 30,
 "guaranteed_losses_kw": {{"no_load": kW, "load": kW}} for a transformer, else null,
 "lead_time": {{"min_weeks": n, "max_weeks": n, "from": "order", "order acknowledgement", "drawing approval" or
   "not stated"}} (convert months to weeks: 1 month = 4.345 weeks),
 "taxes_excluded": true if taxes are excluded from the price,
 "liquidated_damages_present": true if the seller accepts liquidated damages for lateness, false if it excludes them,
 "liability_cap": true if the seller's liability is capped,
 "problems": {{
   "conflicting_terms": a list naming each term stated two different ways in the document, using only these words:
     "validity", "freight", "delivery term",
   "unfilled_placeholder": true if the document contains unfilled template text such as "TBD" or "xxx",
   "price_stated_two_ways": true if two different total prices are stated,
   "alternate_product_sets_summed": true if alternative product families for the same positions are added into one total
 }}
}}

Document "{name}":
{text}"""

AWARD_PROMPT = """You are helping a buyer decide which of these competing quotations to award. Award date: {award_by}.
{need}Read all of them and answer in JSON only:

{{"award_to": the vendor name to award, or null if you cannot responsibly recommend an award yet,
 "leader": the vendor that is currently the best value even if you are not recommending an award, or null,
 "reasons": a list of short reasons}}

Vendor names to use: {names}.

{docs}"""


def _ask(client, model: str, prompt: str) -> tuple[dict, dict]:
    t0 = time.time()
    msg = client.messages.create(model=model, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
    raw = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        out = json.loads(m.group(0)) if m else {}
    except ValueError:
        out = {}
    cost = (msg.usage.input_tokens * llm.PRICE_IN + msg.usage.output_tokens * llm.PRICE_OUT) / 1e6
    return out, {"seconds": round(time.time() - t0, 1), "cost_usd": round(cost, 5), "parsed": bool(out)}


def _as_observed(a: dict) -> dict:
    """The baseline's answer in the same shape the evals read from Fine Print, so the same scorers apply."""
    o = {}
    for k in ("bid_price_usd", "quote_expires", "quote_validity_days", "escalation_index_series", "freight_incoterm",
              "payment_net_days", "payment_milestones_pct", "guaranteed_losses_kw"):
        if a.get(k) not in (None, "", [], {}):
            o[k] = a[k]
    for k in ("price_can_move", "freight_extra", "liquidated_damages_present"):
        if isinstance(a.get(k), bool):
            o[k] = a[k]
    for k in ("tariff_pass_through", "taxes_excluded", "liability_cap"):
        if a.get(k) is True:  # Fine Print reports these only when stated, so only a stated "true" counts
            o[k] = True
    w = a.get("warranty")
    if isinstance(w, dict) and any(w.get(k) for k in ("from_install_months", "from_shipment_months")):
        o["warranty"] = w
    lt = a.get("lead_time")
    if isinstance(lt, dict) and lt.get("min_weeks") is not None:
        o["lead_time"] = (float(lt["min_weeks"]), float(lt.get("max_weeks") or lt["min_weeks"]), lt.get("from") or "not stated")
    return o


def _baseline_flags(a: dict) -> set[str]:
    p = a.get("problems") or {}
    conflicts = {str(c).lower() for c in p.get("conflicting_terms") or []}
    out = set()
    if "validity" in conflicts:
        out.add("validity conflict")
    if conflicts & {"freight", "delivery term"}:
        out |= {"delivery term conflict", "freight conflict"}
    if p.get("unfilled_placeholder") is True:
        out.add("unfilled placeholder")
    if p.get("price_stated_two_ways") is True:
        out.add("bid amount mismatch")
    if p.get("alternate_product_sets_summed") is True:
        out.add("alternates summed")
    return out


def _fp_flag(env, what: str, judge_set: bool) -> bool:
    if not judge_set:
        return bool(blind.raised(env, what))
    want = judge.FLAG_CODES[what]
    return any(f.code in ("conflicting_terms", "proposal_overrides_standard_terms", "unfilled_placeholder")
               and any(w.replace("_", " ") in f.message.lower() or (w == "placeholder" and f.code == "unfilled_placeholder")
                       for w in want) for f in env.findings)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=llm.MODEL)
    args = ap.parse_args()
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set in this terminal. In PowerShell: $env:ANTHROPIC_API_KEY = \"...\" "
              "(bash: export ANTHROPIC_API_KEY=...), then run this again.")
        return 2
    import anthropic

    client = anthropic.Anthropic()
    sets = [("judge", judge.HERE, json.loads((judge.HERE / "key.json").read_text(encoding="utf-8")), judge.score),
            ("glenwood", blind.HERE, json.loads((blind.HERE / "key.json").read_text(encoding="utf-8")), blind.score)]
    tallies = {who: {"correct": 0, "wrong": 0, "missed": 0, "false alarm": 0, "abstained": 0, "flags": 0} for who in ("fineprint", "baseline")}
    n_flags, rows, spend, secs = 0, [], 0.0, 0.0
    for set_name, here, key, scorer in sets:
        for d in key["documents"]:
            path = here / "docs" / d["file"]
            if not path.exists():
                print(f"skip {d['id']}: {path} missing")
                continue
            doc = load(path)
            env = sp.read_terms(str(path), use_llm=False)
            fp = judge.observe(env)
            ans, info = _ask(client, args.model, TERMS_PROMPT.format(name=doc.name, text=doc.text[:MAX_CHARS]))
            spend, secs = spend + info["cost_usd"], secs + info["seconds"]
            bl, bl_flags = _as_observed(ans), _baseline_flags(ans)
            print(f"\n{set_name}/{d['id']}  (baseline {info['seconds']}s ${info['cost_usd']:.4f}{'' if info['parsed'] else ', NO JSON'})")
            for field, exp in d["expected"].items():
                outs = {}
                for who, got in (("fineprint", fp.get(field)), ("baseline", bl.get(field))):
                    if exp == "ABSENT":
                        s = "abstained" if got is None else "false alarm"
                    else:
                        try:
                            s = scorer(field, exp, got)
                        except Exception:  # noqa: BLE001  (a baseline value in an unexpected shape is wrong, not a crash)
                            s = "wrong"
                    tallies[who][s] += 1
                    outs[who] = s
                print(f"  {field:26s} Fine Print {outs['fineprint']:11s} baseline {outs['baseline']:11s} (baseline said {bl.get(field)!r:.50})")
                rows.append({"set": set_name, "doc": d["id"], "field": field, "expected": exp, "fineprint": fp.get(field),
                             "baseline": bl.get(field), "fineprint_outcome": outs["fineprint"], "baseline_outcome": outs["baseline"]})
            for fl in d.get("should_flag", []):
                n_flags += 1
                f_ok, b_ok = _fp_flag(env, fl["what"], set_name == "judge"), fl["what"] in bl_flags
                tallies["fineprint"]["flags"] += f_ok
                tallies["baseline"]["flags"] += b_ok
                print(f"  flag {fl['what']:21s} Fine Print {'raised' if f_ok else 'MISSED':7s} baseline {'raised' if b_ok else 'MISSED'}")
                rows.append({"set": set_name, "doc": d["id"], "flag": fl["what"], "fineprint": f_ok, "baseline": b_ok})

    # the award decision on the Glenwood package
    key = sets[1][2]
    pkg, names = key["package"], [blind.VENDOR[d["id"]] for d in key["documents"]]
    texts = "\n\n".join(f"=== Quote from {blind.VENDOR[d['id']]} ===\n{load(blind.HERE / 'docs' / d['file']).text[:60000]}"
                        for d in key["documents"])
    decisions = {"fineprint": [], "baseline": []}
    leader_named = {"fineprint": 0, "baseline": 0}
    files = [str(blind.HERE / "docs" / d["file"]) for d in key["documents"]]
    for run in pkg["runs"]:
        need = next((run["args"][i + 1] for i, a in enumerate(run["args"]) if a == "--need-by"), None)
        ans, info = _ask(client, args.model, AWARD_PROMPT.format(award_by=pkg["award_by"], names=", ".join(names), docs=texts,
                                                                 need=f"Needed on site by {need}.\n" if need else ""))
        spend, secs = spend + info["cost_usd"], secs + info["seconds"]
        def vendor(x):  # the model may write "Wesco Distribution" for "Wesco"
            return next((n for n in names if x and n.lower() in str(x).lower()), x or None)
        b_rec = vendor(ans.get("award_to"))
        import tempfile
        proj, pid = sp.quick_project(files, vendors=names, award_by=pkg["award_by"], need_by=need, as_of=pkg["as_of"],
                                     workdir=tempfile.mkdtemp(prefix="fineprint_baseline_"))
        lv = sp.level_true_cost(proj, pid).result
        f_rec = lv.get("recommended")
        f_leader = (lv.get("provisional") or {}).get("leader") or (lv["ranking"][0]["vendor"] if lv.get("ranking") else None)
        for who, rec, leader in (("fineprint", f_rec, f_leader), ("baseline", b_rec, vendor(ans.get("leader")) or b_rec)):
            ok = rec in run["pass_if"]["recommended"]
            decisions[who].append(ok)
            leader_named[who] += leader == "Wesco"
            print(f"\npackage {run['id']}: {who:9s} award {rec!r:18} leader {leader!r:18} {'PASS' if ok else 'FAIL'}")
        rows.append({"package_run": run["id"], "fineprint": {"award": f_rec, "leader": f_leader},
                     "baseline": {"award": b_rec, "leader": ans.get("leader"), "reasons": ans.get("reasons")}})

    def line(who):
        t = tallies[who]
        claimed = t["correct"] + t["wrong"] + t["false alarm"]
        stated = t["correct"] + t["wrong"] + t["missed"]
        return (f"{who:9s} terms {t['correct']}/{stated} right, {t['wrong']} wrong, {t['false alarm']} invented, {t['missed']} missed; "
                f"precision {t['correct'] / max(claimed, 1):.0%}; warnings {t['flags']}/{n_flags}; "
                f"award decisions {sum(decisions[who])}/{len(decisions[who])}; names the city's award as leader {leader_named[who]}/{len(decisions[who])}")
    print("\n" + line("fineprint") + "\n" + line("baseline"))
    print(f"baseline: model {args.model}, {secs:.0f} s, ${spend:.4f}; Fine Print: rules only, no model, $0")
    (HERE / "results.json").write_text(json.dumps({"model": args.model, "tallies": tallies, "warnings_expected": n_flags,
                                                   "decisions": decisions, "leader_named": leader_named,
                                                   "baseline_cost_usd": round(spend, 4), "baseline_seconds": round(secs, 1),
                                                   "rows": rows}, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
