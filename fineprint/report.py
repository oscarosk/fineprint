"""One-page deal risk sheet (Markdown) for a buyer, built from the specialists' structured output."""
from __future__ import annotations

from fineprint import specialists as sp


def _m(x) -> str:
    return "n/a" if x is None else f"${x:,.0f}"


def deal_sheet(project_path: str, package_id: str, use_llm: bool | None = None) -> str:
    lv = sp.level_true_cost(project_path, package_id, use_llm=use_llm)
    rows = lv.result["ranking"]
    head = (f"As of {lv.result['as_of']}. Recommended (needs approval): **{lv.result['recommended']}**" if lv.result.get("recommended")
            else f"As of {lv.result['as_of']}. **Not ranked yet**: costs that could change the order are missing; see below." if lv.result.get("ranking_withheld")
            else f"As of {lv.result['as_of']}. **One quote reviewed**: nothing to compare it with, so no recommendation." if lv.result.get("single_quote")
            else f"As of {lv.result['as_of']}. **Too close to call on cost alone**: see why, and what settles it, below.")
    out = [f"# Deal risk sheet: {package_id}", "", head, ""]
    if lv.result.get("assumptions"):
        out += ["## Assumptions (check these)", ""] + [f"- {a}" for a in lv.result["assumptions"]] + [""]
    crit = [f for f in lv.findings if f.severity == "critical" or f.code in ("too_close_to_call", "terms_tie_breaker", "breaking_point")]
    withheld = lv.result.get("ranking_withheld")
    if crit:
        out += ["## Act now", ""] + [f"- {f.message}" for f in crit] + [""]
    if withheld:
        out += ["## Cost so far (lower bounds, not a ranking)", "", "| Vendor | Bid price | Priced so far | Not priced yet | Price basis |", "|---|---|---|---|---|"]
        for r in rows:
            out.append(f"| {r['vendor']} | {_m(r['bid_price'])} | at least {_m(r['true_cost']['p50'])} | {', '.join(r.get('unpriced', [])) or 'none'} | {r['escalation']['basis'].replace('_',' ')} |")
    else:
        out += ["## True cost by bid", "", "| Rank | Vendor | Bid price | True cost P10 | P50 | P90 | Price basis |", "|---|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            tc = r["true_cost"]
            out.append(f"| {i} | {r['vendor']} | {_m(r['bid_price'])} | {_m(tc['p10'])} | {_m(tc['p50'])} | {_m(tc['p90'])} | {r['escalation']['basis'].replace('_',' ')} |")
    out += ["", "## What makes up each true cost", ""]
    for r in rows:
        esc = r["escalation"]
        out.append(f"**{r['vendor']}**")
        out += [f"- {line}" for line in r["lines"]]
        if esc.get("p50") is not None and esc.get("pct"):
            out.append(f"- escalation exposure P10/P50/P90: {_m(esc['p10'])} / {_m(esc['p50'])} / {_m(esc['p90'])} ({esc['note']})")
        out.append("")
    warn = [f for f in lv.findings if f.severity != "critical" and f.code not in ("too_close_to_call", "terms_tie_breaker", "breaking_point")]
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
    return "\n".join(out) + "\n"
