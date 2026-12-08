"""award_package: from bid files to an award memo, in one call.

It runs the specialists in the order a buyer would and joins their answers:

1. compare_quotes: every bid's terms and scope, cited, and the true-cost ranking (or why it is withheld);
2. prequalify_vendor: whose terms govern, whether each quote is open at the award date, exceptions, what the RFQ asks
   for, and an optional screen against a list the buyer supplies;
3. check_compliance (when a specification is given): does each bid meet the ratings and standards;
4. an award memo in Markdown that says who leads on cost, whether that bidder can be awarded on what its bid shows,
   and the questions to settle first.

The winner comes from the cost ranking, never from a model. A bidder on hold (a possible screening match, or a quote
that closes before the award date) is never put forward; the memo names the next bidder and says why. A person
approves every award.
"""
from __future__ import annotations

import time
from pathlib import Path

from fineprint.schema import Envelope, Finding, Source


def _compare(paths, **kw) -> dict:
    from fineprint import mcp_server
    fn = getattr(mcp_server.compare_quotes, "fn", mcp_server.compare_quotes)
    return fn([str(Path(p).resolve()) for p in paths], **kw)


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _money(x) -> str:
    return f"${x:,.0f}" if isinstance(x, (int, float)) else "n/a"


def award_package(document_paths: list[str], vendors: list[str] | None = None, need_by: str | None = None,
                  award_by: str | None = None, rfq_path: str | None = None, spec_path: str | None = None,
                  screening_list: str | None = None, allowances: dict | None = None,
                  delay_cost_per_week: float | None = None, use_llm: bool = False) -> Envelope:
    from fineprint.compliance import check_compliance
    from fineprint.leadtime import _wk, forecast_lead_time
    from fineprint.prequal import prequalify_vendor
    from fineprint.money import localize
    t0 = time.time()
    lev = _compare(document_paths, need_by=need_by, award_by=award_by, vendors=vendors, allowances=allowances,
                   delay_cost_per_week=delay_cost_per_week, use_llm=use_llm)
    if "error" in lev.get("result", {}):
        return Envelope(specialist="award_package", result=lev["result"], confidence=0.0, needs_human=True,
                        review_reasons=lev["result"].get("problems", ["The bids could not be read"]))
    r = lev["result"]
    names = [row["vendor"] for row in r.get("ranking", [])] + list(r.get("not_compared", []))
    order_files = vendors or names
    pq = prequalify_vendor(document_paths, vendors=vendors or [Path(p).stem.replace("_", " ").title() for p in document_paths],
                           award_date=award_by, rfq_path=rfq_path, screening_list=screening_list)
    comp = check_compliance(spec_path, document_paths, vendors=vendors) if spec_path else None
    lt = forecast_lead_time(document_paths, vendors=vendors or [Path(p).stem.replace("_", " ").title() for p in document_paths],
                            award_date=award_by, need_by=need_by)
    pqv = pq.result["vendors"]

    if r.get("recommended"):
        leader, basis = r["recommended"] if isinstance(r["recommended"], str) else r["recommended"].get("vendor"), "recommended on true cost"
    elif r.get("provisional") and r["provisional"].get("leader"):
        leader, basis = r["provisional"]["leader"], "provisional: leads on every cost that can be priced"
    else:
        leader, basis = None, "no cost leader: the ranking is withheld"
    if r.get("too_close_to_call"):
        leader = leader or (r.get("ranking") or [{}])[0].get("vendor")
        basis = "leads on true cost, but by too little to award on cost alone: a person decides"

    ranked = [row["vendor"] for row in r.get("ranking", [])]
    deviations = {}
    if comp:
        for v, row in comp.result["matrix"].items():
            deviations[v] = sum(1 for c in row.values() if c["status"] == "deviates")
    not_placed = set((r.get("provisional") or {}).get("not_placed", []))
    put_forward, skipped, blocked = None, [], []
    for v in ([leader] if leader else []) + [x for x in ranked if x != leader]:
        st = pqv.get(v, {}).get("status")
        if st == "hold":
            skipped.append((v, "; ".join(pqv[v]["hold_because"])))
            continue
        if v != leader and (v in not_placed or any(row["vendor"] == v and row.get("unpriced") for row in r.get("ranking", []))):
            blocked.append(v)  # its cost is not settled, so it cannot be put forward on cost
            continue
        put_forward = v
        break

    lines = ["# Award memo", "", (f"Package: {r.get('package')} · " if r.get("package") not in (None, "PACKAGE") else "") + f"Currency {r.get('currency')} · as of {r.get('as_of')}"
             + (f" · award by {award_by}" if award_by else "") + (f" · need by {need_by}" if need_by else ""), "",
             "## Decision", ""]
    if leader:
        lines.append(f"- **Cost leader: {leader}** ({basis}).")
    else:
        lines.append(f"- **No cost leader yet** ({basis}).")
    if r.get("provisional", {}).get("message"):
        lines.append(f"- {r['provisional']['message']}")
    for v, why in skipped:
        lines.append(f"- **{v} is on hold** and is not put forward: {why}.")
    for v in ranked:
        if v != put_forward and v not in [x for x, _ in skipped] and pqv.get(v, {}).get("status") == "hold":
            lines.append(f"- {v} is on hold: {'; '.join(pqv[v]['hold_because'])}.")
    if put_forward and put_forward != leader:
        lines.append(f"- **Put forward instead: {put_forward}**, the next bidder by true cost that is not on hold and whose cost is settled.")
    if not put_forward and skipped:
        lines.append("- **No bidder can be put forward yet.** "
                     + (f"{_and(blocked)} cannot be placed on cost until the questions below are answered. " if blocked else "")
                     + "Clear the hold, or settle those questions, and run again.")
    if put_forward:
        lb = lt.result["bids"].get(put_forward, {})
        if lb.get("late_at") in ("p10", "p50") and need_by:
            on_time = [v for v, b in lt.result["bids"].items() if v != put_forward and b.get("arrival") and b.get("late_at") not in ("p10", "p50")
                       and pqv.get(v, {}).get("status") != "hold"]
            lines.append(f"- **{put_forward} arrives late at its own quoted lead time** ({lb['arrival'][lb['late_at']]}, need-by {need_by}). "
                         "Price the delay (a cost of delay per week) or confirm an earlier slot before relying on this lead"
                         + (f"; {_and(on_time)} arrive{'s' if len(on_time) == 1 else ''} on time at {'its' if len(on_time) == 1 else 'their'} quoted lead time." if on_time else "."))
        st = pqv.get(put_forward, {})
        if st.get("ask_for"):
            lines.append(f"- Before a purchase order to {put_forward}, settle: {', '.join(st['ask_for'])}.")
        if comp and deviations.get(put_forward):
            lines.append(f"- {put_forward} states {deviations[put_forward]} deviation(s) from the specification: see below.")
    lines += ["- **A person approves the award.** Nothing here is sent or signed.", "", "## Ranking on true cost", "",
              "| Bidder | Bid price | True cost (median) | Pre-qualification | Spec deviations |", "|---|---|---|---|---|"]
    for row in r.get("ranking", []):
        v = row["vendor"]
        tc = (row.get("true_cost") or {}).get("p50") if not row.get("unpriced") else None
        lines.append(f"| {v} | {_money(row.get('bid_price'))} | {_money(tc) if tc else 'withheld'} | {pqv.get(v, {}).get('status', 'n/a')} | "
                     f"{deviations.get(v, '—') if comp else 'no spec given'} |")
    for v in r.get("not_compared", []):
        lines.append(f"| {v} | not compared | {r.get('not_compared_why', {}).get(v, '')} | {pqv.get(v, {}).get('status', 'n/a')} | |")
    lines += ["", "## Pre-qualification, from what each bid states", ""]
    for v, info in pqv.items():
        c = info["checks"]
        lines.append(f"- **{v}: {info['status']}.** Terms: {c['terms']['status']}; quote: {c['quote_open']['status']}"
                     + (f" (to {c['quote_open']['expires']})" if c['quote_open'].get('expires') else "")
                     + f"; exceptions: {c['exceptions']['status']}; insurance {c['insurance']['status']}, bonding {c['bonding']['status']}, "
                       f"licence {c['licence']['status']}; screening: {c['screening']['status']}.")
    lines += ["", "## Lead time, against the public market", "",
              "| Bidder | Quoted | Market range | Planning range P10 / P50 / P90 (weeks) | Arrival at P90 |", "|---|---|---|---|---|"]
    for v, b in lt.result["bids"].items():
        q, m, w = b.get("quoted"), b.get("market"), b.get("weeks")
        start = "start not stated" if q and q["starts"] in ("not stated", "", None) else (f"from {q['starts']}" if q else "")
        lines.append(f"| {v} | {(_wk(q['min_weeks'], q['max_weeks']) + ' wk, ' + start) if q else 'not quoted'} | "
                     f"{(str(m['low_weeks']) + '-' + str(m['high_weeks']) + ' wk') if m else 'no public range'} | "
                     f"{(format(w['p10'], 'g') + ' / ' + format(w['p50'], 'g') + ' / ' + format(w['p90'], 'g')) if w else '—'} | "
                     f"{(b['arrival']['p90'] + (' (late)' if b.get('late_at') else '')) if b.get('arrival') else '—'} |")
    lines.append("_P10 is the vendor's earliest week, P50 its latest; P90 moves to the top of the market range when a quote is "
                 "shorter than the market and not backed by liquidated damages. Planning points, not fitted probabilities._")
    if comp:
        lines += ["", "## Specification", "", f"{comp.result['counts']} across {len(comp.result['requirements'])} requirement(s) read from {comp.result['specification']}."]
    q = [f for f in lev.get("findings", []) if f.get("severity") == "critical"][:6]
    lines += ["", "## Settle before award", ""]
    lines += [f"- {f['message']}" for f in q] or ["- Nothing critical from the cost and terms reading."]
    said = " ".join(f["message"] for f in q)
    lines += [f"- {f.message}" for f in pq.findings if f.severity == "critical"
              and not (f.code == "quote_closed_at_award" and f.message.split(":")[0] in said and "lapsed" in said)]
    lines += ["", f"_Every statement above is cited in the JSON result (pages, lines, quotes). Made in {time.time() - t0:.1f} s._"]

    findings = [Finding(**f) for f in lev.get("findings", [])] + pq.findings + lt.findings + (comp.findings if comp else [])
    reasons = list(dict.fromkeys(lev.get("review_reasons", []) + pq.review_reasons + (comp.review_reasons if comp else [])))
    return Envelope(specialist="award_package",
                    result={"cost_leader": leader, "basis": basis, "put_forward": put_forward,
                            "on_hold": [{"vendor": v, "why": w} for v, w in skipped], "memo_markdown": localize("\n".join(lines), r.get("currency") or "USD"),
                            "leveling": r, "prequalification": pq.result, "lead_time": lt.result,
                            "compliance": comp.result if comp else None},
                    findings=findings, sources=[Source(**s) for s in lev.get("sources", [])][:200] + pq.sources[:100],
                    confidence=round(min(lev.get("confidence", 0.0), pq.confidence or 1.0), 2), needs_human=True,
                    review_reasons=reasons or ["A person approves every award"],
                    run={"seconds": round(time.time() - t0, 2), "model": lev.get("run", {}).get("model"),
                         "cost_usd": lev.get("run", {}).get("cost_usd", 0.0)})
