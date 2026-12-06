"""Negotiation brief: what to ask each vendor for before signing, what each ask is worth, and which concession would
change the award.

Built on the leveled result, so every dollar comes from the same priced, cited engine. Nothing here is sent: the letters
are drafts for a person. Concession values are the median scenario from the official index (P90 shown), not forecasts.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from fineprint.schema import Envelope, Finding, Source, Term, TermType


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""

MARKET = json.loads((Path(__file__).parent / "data" / "market_terms.json").read_text(encoding="utf-8"))


def market() -> dict:
    """How the seven manufacturers' standard terms set each term: counts a buyer can quote."""
    docs = MARKET["documents"]
    val = [d["terms"]["quote_validity_days"] for d in docs if isinstance(d["terms"]["quote_validity_days"], (int, float))]
    war = [d["terms"]["warranty"] for d in docs if isinstance(d["terms"]["warranty"], dict)]
    std_w = sum(1 for w in war if w.get("from_install_months") == 12 and w.get("from_shipment_months") == 18)
    net = [d["terms"]["payment_net_days"] for d in docs if isinstance(d["terms"]["payment_net_days"], (int, float))]
    ld_no = sum(1 for d in docs if d["terms"]["liquidated_damages_present"] is False)
    tariff = sum(1 for d in docs if d["terms"]["tariff_pass_through"] is True)
    revis = sum(1 for d in docs if isinstance(d["terms"]["price_basis"], list) and d["terms"]["price_basis"])
    return {"n": len(docs), "validity_days": val, "warranty_12_install_18_ship": std_w, "net_days": net,
            "no_ld": ld_no, "tariff_pass_through": tariff, "price_revisable": revis,
            "names": [d["name"] for d in docs]}


def _validity_norm(mk: dict) -> str | None:
    """'30 days in 6 of 7 manufacturers' terms': the most common stated validity and how many share it."""
    from collections import Counter
    if not mk["validity_days"]:
        return None
    days, n = Counter(mk["validity_days"]).most_common(1)[0]
    return f"{n} of {mk['n']} manufacturers' standard terms hold a quote {days:g} days"


def _src(url_name: str) -> Source:
    return Source(kind="method", ref="market_terms.json", detail=url_name)


def _ask(vendor, ask, why, value=None, high=None, kind="money", sources=None, norm=None, strength="normal", to_vendor=None) -> dict:
    """One ask. `why` is for the buyer (it may hold our estimates and other bids); `to_vendor` is the letter's wording,
    which never reveals the buyer's estimates or another bidder's terms."""
    return {"vendor": vendor, "ask": ask, "why": why, "to_vendor": to_vendor or f"Please confirm {ask}.",
            "value_usd": value, "value_high_usd": high, "kind": kind,
            "norm": norm, "strength": strength, "sources": [s.model_dump(mode="json") if hasattr(s, "model_dump") else s for s in (sources or [])]}


def brief(level_env: Envelope, terms_by_vendor: dict[str, list[Term]], award_date: date | None = None,
          need_by: date | None = None) -> Envelope:
    """Asks per vendor ranked by money at stake, the concession that would change the award, and draft letters."""
    rows = level_env.result.get("ranking", [])
    mk = market()
    asks: list[dict] = []
    for r in rows:
        v = r["vendor"]
        terms = terms_by_vendor.get(v, [])
        first = lambda t: next((x for x in terms if x.type == t), None)  # noqa: E731
        esc = r.get("escalation") or {}
        basis = esc.get("basis")
        pb = first(TermType.PRICE_BASIS)
        ix = first(TermType.ESCALATION_INDEX)
        if basis and basis != "firm":
            capped = ix and ix.value.get("cap_pct") is not None
            if esc.get("p50") is not None:
                val, hi = esc.get("p50"), esc.get("p90")
                why = (f"its price can move before shipment ({basis.replace('_', ' ')}): most likely ${val:,.0f}, up to ${hi:,.0f} "
                       f"on the official index")
            else:
                val, hi, why = None, None, f"its price can move before shipment ({basis.replace('_', ' ')}), and the bid gives no date to price it to"
            peers = [x["vendor"] for x in rows if x["vendor"] != v and (x.get("escalation") or {}).get("basis") == "firm"]
            capped_peers = [x for x in rows if x["vendor"] != v and (x.get("escalation") or {}).get("basis") == "index_linked"]
            peer = (f" {', '.join(peers[:2])} {'quote' if len(peers) > 1 else 'quotes'} a firm price." if peers else
                    f" {capped_peers[0]['vendor']} accepts an index formula with a cap." if capped_peers else "")
            asks.append(_ask(v, "a firm price" + ("" if capped else ", or an index formula with a cap (for example 8%)"),
                             why + "." + peer, val, hi, sources=[x.source for x in (pb, ix) if x],
                             to_vendor="Please confirm a firm price through delivery" + ("." if capped else
                                       ", or an adjustment tied to a published price index with a cap on the total increase."),
                             norm=f"{mk['price_revisable']} of {mk['n']} manufacturers' standard terms let the seller revise prices: "
                                  "expect to negotiate, not to have it granted", strength="hard" if not peers and not capped_peers else "normal"))
        tp = first(TermType.TARIFF_PASS_THROUGH)
        if tp and r.get("tariff_per_10pct_usd"):
            asks.append(_ask(v, "duties included in the price, or a cap on tariff pass-through",
                             f"new tariffs pass to you: each 10 points of duty would cost up to ${r['tariff_per_10pct_usd']:,.0f}.",
                             None, r["tariff_per_10pct_usd"], kind="per 10 points of duty", sources=[tp.source],
                             to_vendor="Please confirm whether duties can be included in a firm price, or the most the price can rise for new tariffs.",
                             norm=f"{mk['tariff_pass_through']} of {mk['n']} manufacturers pass tariffs to the buyer as standard", strength="hard"))
        for line in r.get("lines", []):
            if " allowance" in line or "priced in the bid itself" in line or "estimated from other bids" in line:
                item = line.split(" allowance")[0].split(" $")[0].replace("startup_commissioning", "start-up").replace("_", " ")
                try:
                    amt = float(line.split("= $")[-1].split()[0].replace(",", "")) if "= $" in line else float(line.split("$")[1].split()[0].replace(",", ""))
                except (IndexError, ValueError):
                    amt = None
                how = line.split(", ", 1)[1] if ", " in line else "your allowance"
                how = how if "allowance" not in line else "your allowance"
                asks.append(_ask(v, f"{item} included in the price", f"the bid leaves out {item}; priced here at ${amt:,.0f} ({how})." if amt else f"the bid leaves out {item}.",
                                 amt, None, to_vendor=f"Please confirm whether {item} can be included in your price, and if not, its firm price."))
        for u in r.get("unpriced", []):
            if u.startswith("excluded "):
                item = u.replace("excluded ", "")
                asks.append(_ask(v, f"{item} included, or a firm price for it", f"the bid leaves out {item} and gives no price for it.",
                                 None, None, kind="unpriced", to_vendor=f"Please confirm whether {item} can be included in your price, and if not, its firm price."))
        if r.get("delay_escalation_usd") and not r.get("late_cost_usd"):
            asks.append(_ask(v, "no price increase while the order is held to your need-by date",
                             f"its delay clause adds ${r['delay_escalation_usd']:,.0f} while the equipment waits.", r["delay_escalation_usd"],
                             to_vendor="Please confirm that holding shipment until our need-by date will not increase the price."))
        arr = r.get("arrival") or {}
        if arr.get("days_late"):
            asks.append(_ask(v, f"a delivery commitment {arr['days_late']} days earlier (by your need-by date)",
                             f"its quoted lead time ({arr.get('lead_time')}) arrives {arr['days_late']} days late." +
                             (f" At your cost of delay that is ${r['late_cost_usd']:,.0f}." if r.get("late_cost_usd") else ""),
                             r.get("late_cost_usd"), None, kind="money" if r.get("late_cost_usd") else "days",
                             to_vendor=(f"Please confirm whether you can deliver by {need_by}." if need_by else "Please confirm your earliest firm delivery date.")))
        if r.get("quote_expires") and award_date and r["quote_expires"] < award_date.isoformat():
            ext = (award_date + timedelta(days=30)).isoformat()
            asks.append(_ask(v, f"quote validity extended to {ext}", f"the quote expires {r['quote_expires']}, before the award on {award_date}.",
                             None, None, kind="keeps the price", strength="easy", to_vendor=f"Please extend your quotation's validity to {ext}.",
                             norm=_validity_norm(mk)))
        w = first(TermType.WARRANTY)
        if w:
            wi, ws_ = w.value.get("from_install_months"), w.value.get("from_shipment_months")
            weaker = (wi is None and ws_ is not None and ws_ <= 18) or (wi is not None and wi < 12)
            if weaker:
                asks.append(_ask(v, "a warranty of 12 months from installation or 18 months from shipment, whichever comes first",
                                 f"its warranty ({w.summary}) is shorter than the usual standard.", None, None, kind="cover",
                                 sources=[w.source], norm=f"{mk['warranty_12_install_18_ship']} of {mk['n']} manufacturers' standard terms give 12 months "
                                                          "from installation or 18 from shipment", strength="strong",
                                 to_vendor="Please confirm a warranty of 12 months from installation or 18 months from shipment, whichever comes first."))
        ld = first(TermType.LIQUIDATED_DAMAGES)
        if (not ld or not ld.value.get("present")) and arr.get("days_late"):
            asks.append(_ask(v, "liquidated damages for late delivery", "it is quoted late and a late delivery would cost it nothing.",
                             None, None, kind="protection", sources=[ld.source] if ld else [],
                             norm=f"{mk['no_ld']} of {mk['n']} manufacturers exclude liquidated damages in their standard terms: a hard ask",
                             strength="hard", to_vendor="Please confirm whether you will accept liquidated damages for late delivery."))
    # Which single concession would change the award?
    flips, leader = [], None
    ordered = sorted(rows, key=lambda x: x["true_cost"]["p50"])
    leader = ordered[0] if ordered else None
    prov = level_env.result.get("provisional") or {}
    leader_open = bool(leader and leader.get("unpriced"))
    if len(rows) >= 2 and not leader_open:
        for r in ordered[1:]:
            if r.get("unpriced"):
                continue  # its own open costs would only add to it: a concession on a lower bound could promise a win it cannot have
            gap = r["true_cost"]["p50"] - leader["true_cost"]["p50"]
            options = []
            if (r.get("escalation") or {}).get("p50"):
                options.append(("give a firm price", r["escalation"]["p50"]))  # median scenario
            if r.get("exclusions_usd"):
                left = [ln.split(" allowance")[0].split(" $")[0].replace("startup_commissioning", "start-up").replace("_", " ")
                        for ln in r.get("lines", []) if " allowance" in ln or "priced in the bid itself" in ln or "estimated from other bids" in ln]
                options.append((f"include its {_and(left) if left else 'excluded scope'} at no extra charge", r["exclusions_usd"]))
            if r.get("delay_escalation_usd"):
                options.append(("hold its price while the order waits", r["delay_escalation_usd"]))
            single = sorted([o for o in options if o[1] > gap], key=lambda o: o[1])
            if single:
                what, saves = single[0]
                flips.append({"vendor": r["vendor"], "concession": what, "saves_usd": round(saves, 0), "gap_usd": round(gap, 0),
                              "message": f"If {r['vendor']} agrees to {what}, it becomes cheapest: worth about ${saves:,.0f} "
                                         f"against a ${gap:,.0f} gap to {leader['vendor']}. The smallest single concession that changes the award."})
            elif len(options) >= 2 and sum(o[1] for o in options) > gap:
                flips.append({"vendor": r["vendor"], "concession": _and([o[0] for o in options]), "saves_usd": round(sum(o[1] for o in options), 0),
                              "gap_usd": round(gap, 0),
                              "message": f"{r['vendor']} becomes cheapest only if it agrees to {_and([o[0] for o in options])} "
                                         f"(about ${sum(o[1] for o in options):,.0f} against a ${gap:,.0f} gap)."})
    asks.sort(key=lambda a: (a["value_usd"] is None, -(a["value_usd"] or 0)))  # expected money first; sensitivities and terms after
    findings = []
    withheld = level_env.result.get("ranking_withheld")
    if leader_open:
        findings.append(Finding(code="concessions_wait_for_leader", severity="info",
                                message=f"Which concession would change the award can be judged only once {leader['vendor']}'s own open costs "
                                        f"({', '.join(leader['unpriced'])}) are known. {prov.get('ask') or 'Ask ' + leader['vendor'] + ' for them first'}."))
    elif flips:
        for f in flips[:3]:
            findings.append(Finding(code="concession_changes_award", severity="info", money_usd=f["saves_usd"], message=f["message"]))
    elif leader:
        findings.append(Finding(code="leader_holds_either_way", severity="info",
                                message=f"No single concession from another bidder overtakes {leader['vendor']}. Use that to ask "
                                        f"{leader['vendor']} for its own terms below before signing."))
    top = [a for a in asks if a["value_usd"]][:3]
    if top:
        findings.insert(0, Finding(code="top_asks", severity="info", money_usd=round(sum(a["value_usd"] for a in top), 0),
                                   message="Worth the most to negotiate: " + "; ".join(f"{a['vendor']}: {a['ask']} (about ${a['value_usd']:,.0f})" for a in top) + "."))
    letters = {v: letter(v, [a for a in asks if a["vendor"] == v], award_date,
                         date.fromisoformat(level_env.result["as_of"]) if level_env.result.get("as_of") else None) for v in sorted({a["vendor"] for a in asks})}
    cur = level_env.result.get("currency", "USD")
    if cur != "USD":
        from fineprint.money import localize
        asks, flips, letters = localize(asks, cur), localize(flips, cur), localize(letters, cur)
        for f in findings:
            f.message = localize(f.message, cur)
    return Envelope(specialist="negotiation_brief",
                    result={"leader": leader["vendor"] if leader else None, "leader_is_provisional": bool(withheld),
                            "asks": asks, "concessions_that_change_the_award": flips, "letters": letters,
                            "market_baseline": {"documents": mk["names"], "about": MARKET["about"]}},
                    findings=findings, sources=[_src("; ".join(mk["names"]))], confidence=0.7 if not withheld else 0.55,
                    needs_human=True, review_reasons=["Letters are drafts: a person sends them", "Values are scenarios from the official index, not forecasts"],
                    run={"model": None, "cost_usd": 0.0})


def _clip(text: str, limit: int = 200) -> str:
    """The vendor's own words, cut at a word and marked when cut: never mid-word."""
    t = " ".join(text.split()).strip("- ")
    if len(t) <= limit:
        return t
    return t[:limit].rsplit(" ", 1)[0].rstrip(",;:") + " …"


def letter(vendor: str, asks: list[dict], award_date: date | None, as_of: date | None = None) -> str:
    """A draft clarification and negotiation letter to one vendor. Never sent by Fine Print."""
    if not asks:
        return ""
    due = award_date - timedelta(days=5) if award_date else None
    reply_by = due.isoformat() if due and (as_of is None or due > as_of) else "[date]"  # never a date already past
    lines = [f"To: {vendor}", "Subject: Your quotation: points to confirm before award", "",
             "Thank you for your quotation. Before we can make an award we need your answer on the points below.", ""]
    for i, a in enumerate(asks, 1):  # the vendor's own words only: never our estimates or another bidder's terms
        cite = next((s for s in a.get("sources") or [] if s.get("quote")), None)
        quote = f' Your quotation states: "{_clip(cite["quote"])}" (page {cite.get("page")}).' if cite else ""
        lines.append(f"{i}. {a['to_vendor']}{quote}")
    lines += ["", f"Please reply by {reply_by}. [Name, company]",
              "", "(Draft prepared by Fine Print for review. Not sent.)"]
    return "\n".join(lines)


def calendar(level_env: Envelope, award_date: date | None, need_by: date | None, project: str = "Bid award") -> str:
    """Every date the buyer must act on, as an .ics calendar Amber or Outlook can import."""
    events = []
    for r in level_env.result.get("ranking", []):
        if r.get("quote_expires"):
            events.append((r["quote_expires"], f"{r['vendor']}: quote expires", "Accept, or get a written extension before this date."))
        arr = (r.get("arrival") or {}).get("latest")
        if arr:
            events.append((arr, f"{r['vendor']}: latest quoted arrival", f"From its lead time ({(r.get('arrival') or {}).get('lead_time')}), if ordered at award."))
    if award_date:
        events.append((award_date.isoformat(), f"{project}: planned award", "Approve the award (a person decides)."))
    if need_by:
        events.append((need_by.isoformat(), f"{project}: equipment needed on site", "Need-by date given to Fine Print."))
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Fine Print//Bid decision//EN"]
    for i, (d, summary, desc) in enumerate(sorted(events)):
        ds = d.replace("-", "")
        out += ["BEGIN:VEVENT", f"UID:fineprint-{i}-{ds}@fineprint", f"DTSTAMP:{date.today().strftime('%Y%m%d')}T000000Z",
                f"DTSTART;VALUE=DATE:{ds}", f"SUMMARY:{summary}", f"DESCRIPTION:{desc}", "END:VEVENT"]
    out.append("END:VCALENDAR")
    return "\r\n".join(out) + "\r\n"
