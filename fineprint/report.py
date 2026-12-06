"""One-page deal risk sheet (Markdown) for a buyer, built from the specialists' structured output."""
from __future__ import annotations

from fineprint import specialists as sp


def _m(x) -> str:
    return "n/a" if x is None else f"${x:,.0f}"


SHORT = {"excluded": "left out", "priced_separately": "extra cost", "buyer_task": "your job", "not_needed": "not offered",
         "included": "included", "not_mentioned": "not said"}


def scope_table(project_path: str, package_id: str) -> list[str]:
    """'What each bid leaves out' as a Markdown table, one row per item, one column per bid."""
    import json
    from pathlib import Path
    proj = json.loads(Path(project_path).read_text())
    pkg = next(p for p in proj["packages"] if p["id"] == package_id)
    base = Path(project_path).parent
    env = sp.check_scope([str(base / b["file"]) for b in pkg["bids"]], checklist=pkg.get("scope_checklist"),
                         vendors=[b["vendor"] for b in pkg["bids"]])
    rows = env.result["matrix"]
    if not rows:
        return ["## What each bid leaves out", "", "No bid states any exclusion on its proposal pages.", ""]
    vendors = [b["vendor"] for b in pkg["bids"]]
    out = ["## What each bid leaves out", "",
           "| Item | " + " | ".join(vendors) + " |", "|---|" + "---|" * len(vendors)]
    for r in rows:
        cells = []
        for v in vendors:
            c = r["bids"][v]
            word = SHORT[c["status"]]
            cells.append(f"{word} (p.{c['page']})" if c["page"] else word)
        out.append(f"| {r['item']} | " + " | ".join(cells) + " |")
    out += ["", "*left out*: the bid excludes it. *extra cost*: excluded from the base price, priced as an option. "
            "*your job*: the bid makes it the buyer's responsibility. *not said*: the bid is silent; ask the vendor.", ""]
    notes = [f for f in env.findings if f.code in ("requirement_not_offered", "item_not_offered")]
    if notes:
        out += [f"- {f.message}" for f in notes] + [""]
    return out


def negotiation_section(project_path: str, package_id: str, use_llm: bool | None = None) -> list[str]:
    """'Negotiate before you sign': the concession that changes the award, and the asks worth the most."""
    nb = sp.negotiation_brief(project_path, package_id, use_llm=use_llm)
    out = ["## Negotiate before you sign", ""]
    for f in nb.findings:
        if f.code in ("concession_changes_award", "leader_holds_either_way"):
            out.append(f"- {f.message}")
    money = [a for a in nb.result["asks"] if a["value_usd"]][:6]
    other = [a for a in nb.result["asks"] if not a["value_usd"]][:6]
    if money:
        out += ["", "| Ask | Of | Worth (median) | Up to | Market norm |", "|---|---|---|---|---|"]
        for a in money:
            out.append(f"| {a['ask']} | {a['vendor']} | {_m(a['value_usd'])} | {_m(a['value_high_usd']) if a['value_high_usd'] else ''} | {a['norm'] or ''} |")
    if other:
        out += ["", "Also ask (not priced): " + "; ".join(f"{a['vendor']}: {a['ask']}" + (f" ({a['norm']})" if a['norm'] else "") for a in other) + "."]
    out += ["", f"Draft letters to each vendor: `--letters DIR`. Dates to act on: `--calendar FILE.ics`. Market norms: standard terms of "
            f"{len(nb.result['market_baseline']['documents'])} manufacturers (a seller's opening position, not a market average).", ""]
    return out


def deal_sheet(project_path: str, package_id: str, use_llm: bool | None = None) -> str:
    lv = sp.level_true_cost(project_path, package_id, use_llm=use_llm)
    rows = lv.result["ranking"]
    head = (f"As of {lv.result['as_of']}. Recommended (needs approval): **{lv.result['recommended']}**" if lv.result.get("recommended")
            else (f"As of {lv.result['as_of']}. **{lv.result['provisional']['message'].split('. ')[0]}.** Not final: see the one question that settles it, below."
                  if (lv.result.get("provisional") or {}).get("leader") else
                  f"As of {lv.result['as_of']}. **Nothing ranked**: no bid could be priced; see below." if not rows else
                  f"As of {lv.result['as_of']}. **Not ranked yet**: costs that could change the order are missing; see below.") if lv.result.get("ranking_withheld")
            else f"As of {lv.result['as_of']}. **One quote reviewed**: nothing to compare it with, so no recommendation." if lv.result.get("single_quote")
            else f"As of {lv.result['as_of']}. **Too close to call on cost alone**: see why, and what settles it, below.")
    out = [f"# Deal risk sheet: {package_id}", "", head, ""]
    if lv.result.get("assumptions"):
        out += ["## Assumptions (check these)", ""] + [f"- {a}" for a in lv.result["assumptions"]] + [""]
    crit = [f for f in lv.findings if f.severity == "critical" or f.code in ("too_close_to_call", "terms_tie_breaker", "breaking_point",
                                                                            "provisional_award", "unknowns_cannot_change_award")]
    withheld = lv.result.get("ranking_withheld")
    if crit:
        out += ["## Act now", ""] + [f"- {f.message}" for f in crit] + [""]
    if withheld:
        out += ["## Cost so far (lower bounds, not a ranking)", "", "| Vendor | Bid price | Priced so far | Not priced yet | Price basis |", "|---|---|---|---|---|"]
        for r in rows:
            out.append(f"| {r['vendor']} | {_m(r['bid_price'])} | at least {_m(r['true_cost']['p50'])} | {', '.join(r.get('unpriced', [])) or 'none'} | {r['escalation']['basis'].replace('_',' ')} |")
        why = lv.result.get("not_compared_why") or {}
        for v in lv.result.get("not_compared", []):
            out.append(f"| {v} | {why[v] if v in why else 'not found'} | not compared | "
                       f"{'see Act now' if v in why else 'its price: check the file or ask the vendor'} | n/a |")
    else:
        out += ["## True cost by bid", "", "| Rank | Vendor | Bid price | True cost P10 | P50 | P90 | Price basis |", "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            tc = r["true_cost"]
            out.append(f"| {i} | {r['vendor']} | {_m(r['bid_price'])} | {_m(tc['p10'])} | {_m(tc['p50'])} | {_m(tc['p90'])} | {r['escalation']['basis'].replace('_',' ')} |")
        why = lv.result.get("not_compared_why") or {}
        for v in lv.result.get("not_compared", []):
            out.append(f"| – | {v} | {'see Act now' if v in why else 'not found'} | | | | not compared: {why.get(v, 'no price in the bid')} |")
    out += ["", "## What makes up each true cost", ""]
    for r in rows:
        esc = r["escalation"]
        out.append(f"**{r['vendor']}**")
        out += [f"- {line}" for line in r["lines"]]
        if esc.get("p50") is not None and esc.get("pct"):
            out.append(f"- price movement before shipment: most likely {_m(esc['p50'])}, between {_m(esc['p10'])} and {_m(esc['p90'])} "
                       f"in 8 of 10 scenarios ({esc['note']})")
        out.append("")
    if len(rows) >= 2 or lv.result.get("ranking_withheld"):
        out += scope_table(project_path, package_id)
        out += negotiation_section(project_path, package_id, use_llm)
    warn = [f for f in lv.findings if f.severity != "critical" and f.code not in ("too_close_to_call", "terms_tie_breaker", "breaking_point",
                                                                                 "provisional_award", "unknowns_cannot_change_award")]
    if warn:
        out += ["## Also watch", ""] + [f"- {f.message}" for f in warn] + [""]
    out += ["## Sources", ""]
    seen = set()
    for s in lv.sources:
        key = (s.ref, s.page, s.line)
        if key in seen:
            continue
        seen.add(key)
        loc = f" p.{s.page} l.{s.line}" if s.page else ""
        out.append(f"- {s.ref}{loc}" + (f": \"{s.quote[:110]}\"" if s.quote else "") + (f" ({s.url})" if s.url else ""))
    if lv.review_reasons:
        out += ["", "## Needs a person", ""] + [f"- {r}" for r in lv.review_reasons]
    run = lv.run or {}
    if run.get("model_seconds") is not None:
        reused = run.get("model_reads_reused") or 0
        out += ["", f"_Read by the rules and the model {run['model']}: US${run['cost_usd']:.4f}, {run['model_seconds']:.0f} s of model time"
                    + (f"; {reused} reading(s) reused from an earlier read of the same file" if reused else "")
                    + ". Model-only readings are listed for checking and never change prices, rankings or dates._"]
    from fineprint.money import localize
    return localize("\n".join(out) + "\n", lv.result.get("currency", "USD"))


def compliance_section(env) -> list[str]:
    """The spec check as a table: requirement x bid, with the bid's own words for every pass or fail."""
    r = env.result
    if not r.get("requirements"):
        return ["## Meets the specification?", "", "No rating or standard could be read from the specification: a person checks it.", ""]
    vendors = list(r["matrix"])
    mark = {"complies": "meets", "deviates": "**does not meet**", "unclear": "unclear", "not stated": "not said"}
    out = ["## Meets the specification?", "",
           f"Requirements read from {r['specification']}. *not said*: the bid does not state it; never assumed to comply.", "",
           "| Requirement | " + " | ".join(vendors) + " |", "|---|" + "---|" * len(vendors)]
    for q in r["requirements"]:
        cells = []
        for v in vendors:
            c = r["matrix"][v][q["id"]]
            ev = c["evidence"][0]["source"] if c["evidence"] else None
            cells.append(mark[c["status"]] + (f" (p.{ev['page']})" if ev else ""))
        out.append(f"| {q['says']} (p.{q['source']['page']}) | " + " | ".join(cells) + " |")
    if r.get("checked_by_person"):
        out += ["", "Checked by a person (not a rating the rules can compare): " + "; ".join(f'"{x[:80]}"' for x in r["checked_by_person"][:8]) + "."]
    dev = [f for f in env.findings if f.code == "spec_deviation"]
    if dev:
        out += ["", "**Stated deviations:**"] + [f"- {f.message}" for f in dev]
    return out + [""]
