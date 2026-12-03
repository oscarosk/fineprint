"""The four Fine Print specialists. Each returns an Envelope (see schema.py).

read_terms      -> what each quote commits to, every value cited to page and line
check_deadlines -> which terms will cost time: expiring quotes, held-order limits, warranty clocks
level_true_cost -> which bid is really cheapest once the fine print is priced (as a range)
audit_claim     -> is a vendor's price increase what the contract (or the official index) supports
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

from fineprint.docs import load
from fineprint.engines import deadlines as dl
from fineprint.engines import escalation as esc
from fineprint.engines import losses as ls
from fineprint.extract.reader import read
from fineprint.indices import catalog
from fineprint.indices.data import load as load_series
from fineprint.schema import Envelope, Finding, Source, Term, TermType

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
FCA_LIKE = {"FCA", "FOB", "EXW", "EXWORKS"}


def _d(s) -> date:
    return s if isinstance(s, date) else date.fromisoformat(str(s))


def _month(text: str) -> str | None:
    m = re.search(rf"({MONTHS}) (\d{{4}})", text)
    if m:
        return f"{m.group(2)}-{['January','February','March','April','May','June','July','August','September','October','November','December'].index(m.group(1))+1:02d}"
    m = re.search(r"(\d{4})-(\d{2})", text)
    return f"{m.group(1)}-{m.group(2)}" if m else None


def _first(terms: list[Term], t: TermType) -> Term | None:
    return next((x for x in terms if x.type == t), None)


def _all(terms: list[Term], t: TermType) -> list[Term]:
    return [x for x in terms if x.type == t]


# ---------------------------------------------------------------- 1. read_terms
def read_terms(path: str, use_llm: bool | None = None) -> Envelope:
    doc = load(path)
    r = read(doc, use_llm=use_llm)
    terms: list[Term] = r["terms"]
    reasons, findings = [], []
    if r["missing"]:
        reasons.append("Not found in document (check manually): " + ", ".join(r["missing"]))
    for f in r["injection_flags"]:
        findings.append(Finding(code="instruction_in_document", severity="warning",
                                message=f"Document contains text aimed at AI tools; ignored: \"{f['text'][:90]}\"",
                                sources=[Source(kind="document", ref=doc.name, page=f["page"], line=f["line"], quote=f["text"])]))
        reasons.append("Document contains instructions aimed at AI tools")
    low = [t for t in terms if t.confidence < 0.75]
    if low:
        reasons.append(f"{len(low)} low-confidence term(s)")
    conf = round(sum(t.confidence for t in terms) / len(terms), 2) if terms else 0.0
    return Envelope(specialist="read_terms",
                    result={"document": doc.name, "terms": [t.model_dump(mode="json") for t in terms], "missing": r["missing"]},
                    findings=findings, sources=[t.source for t in terms], confidence=conf,
                    needs_human=bool(reasons), review_reasons=reasons, run=r["run"])


# ---------------------------------------------------------------- 2. check_deadlines
def _ship_date(pkg: dict, bid: dict) -> date:
    need = _d(pkg["need_on_site"]) - timedelta(days=pkg.get("transit_days", 14))
    return max(_d(bid["vendor_ready"]), need) if bid.get("vendor_ready") else need


def deadlines_for_bid(pkg: dict, bid: dict, terms: list[Term]) -> dict:
    findings: list[Finding] = []
    result: dict = {"vendor": bid["vendor"]}
    price_t = _first(terms, TermType.BID_PRICE)
    price = price_t.value["amount"] if price_t else None
    qd, qv = _first(terms, TermType.QUOTE_DATE), _first(terms, TermType.QUOTE_VALIDITY)
    if qd and qv and pkg.get("award_date"):
        q = dl.quote_expiry(_d(qd.value["date"]), qv.value["days"], _d(pkg["award_date"]))
        result["quote_expires"] = q["expires"].isoformat()
        if q["expired_before_award"]:
            as_of = _d(pkg.get("_as_of")) if pkg.get("_as_of") else None
            when = q["expires"].isoformat()
            if as_of:
                left = (q["expires"] - as_of).days
                when = (f"today ({q['expires']})" if left == 0 else f"in {left} days ({q['expires']})" if left > 0
                        else f"{-left} days ago ({q['expires']}); it has already lapsed")
            findings.append(Finding(code="quote_expires_before_award", severity="critical", due=q["expires"], days=q["days_after_expiry"],
                                    message=f"{bid['vendor']}: quote expires {when}, {q['days_after_expiry']} days before the planned award on {pkg['award_date']}. Price and slot can be withdrawn; accept or get a written extension before it lapses.",
                                    sources=[qd.source, qv.source, Source(kind="user_input", ref="award_date", detail=str(pkg["award_date"]))]))
    elif pkg.get("award_date"):
        findings.append(Finding(code="validity_unknown", severity="warning", message=f"{bid['vendor']}: quote date or validity not found; confirm in writing."))

    if bid.get("vendor_ready") and pkg.get("need_on_site"):
        ship = _ship_date(pkg, bid)
        result["planned_ship"] = ship.isoformat()
        hl, de, st = _first(terms, TermType.HOLD_LIMIT), _first(terms, TermType.DELAY_ESCALATION), _first(terms, TermType.STORAGE_RISK)
        h = dl.hold_exposure(_d(bid["vendor_ready"]), ship, price or 0.0,
                             hold_limit_months=hl.value["months"] if hl else None,
                             delay_pct_per_month=de.value["pct_per_month"] if de and price else None,
                             delay_cap_months=de.value.get("max_months") if de else None)
        result["hold_months"] = h["hold_months"]
        if h.get("exceeds_hold_limit"):
            findings.append(Finding(code="hold_limit_exceeded", severity="critical", days=round(h["hold_months"] * 30.4),
                                    due=dl.add_months(_d(bid["vendor_ready"]), hl.value["months"]),
                                    message=f"{bid['vendor']}: equipment is ready {bid['vendor_ready']} but not needed until {ship}; a {h['hold_months']}-month hold exceeds the {int(hl.value['months'])}-month limit, after which the order is treated as your cancellation. Re-sequence the release date or negotiate the hold clause.",
                                    sources=[hl.source, Source(kind="user_input", ref="need_on_site", detail=str(pkg["need_on_site"]))]))
        if h.get("delay_escalation_usd"):
            result["delay_escalation_usd"] = h["delay_escalation_usd"]
            findings.append(Finding(code="delay_escalation", severity="warning", money_usd=h["delay_escalation_usd"],
                                    message=f"{bid['vendor']}: holding shipment costs ${h['delay_escalation_usd']:,.0f} under the delay clause ({'; '.join(h['steps'][-1:])}).",
                                    sources=[de.source]))
        if st and h["hold_months"] > 0:
            findings.append(Finding(code="storage_at_buyer_risk", severity="warning", days=round(h["hold_months"] * 30.4),
                                    message=f"{bid['vendor']}: during a {h['hold_months']}-month hold, storage is at your cost and risk; check insurance cover.",
                                    sources=[st.source]))
        w = _first(terms, TermType.WARRANTY)
        if w and pkg.get("energization_date"):
            ev = w.value.get("install_event", "installation")
            install_side = _d(pkg["energization_date"]) if ev.startswith("energi") or ev == "commissioning" else _d(pkg.get("install_date") or pkg["energization_date"])
            we = dl.warranty_end(w.value, ship, install_side)
            if we["end"]:
                result["warranty_end"] = we["end"].isoformat()
                cover = dl.months_between(_d(pkg["energization_date"]), we["end"])
                result["warranty_months_after_energization"] = round(cover, 1)
                sev = "critical" if cover <= 0 else "warning" if cover < 12 else None
                if sev:
                    findings.append(Finding(code="warranty_short_after_energization", severity=sev, due=we["end"],
                                            message=f"{bid['vendor']}: warranty ends {we['end']} ({we['basis']}-based), only {cover:.1f} months after energization on {pkg['energization_date']}. Negotiate a start at energization or an extension.",
                                            sources=[w.source, Source(kind="user_input", ref="energization_date", detail=str(pkg["energization_date"]))]))
    ld = _first(terms, TermType.LIQUIDATED_DAMAGES)
    if ld and not ld.value.get("present"):
        findings.append(Finding(code="no_late_delivery_remedy", severity="info",
                                message=f"{bid['vendor']}: no liquidated damages; a late delivery costs the vendor nothing.", sources=[ld.source]))
    return {"result": result, "findings": findings}


def check_deadlines(project_path: str, package_id: str, use_llm: bool | None = None) -> Envelope:
    base = Path(project_path).parent
    proj = json.loads(Path(project_path).read_text())
    pkg = dict(next(p for p in proj["packages"] if p["id"] == package_id))
    pkg["_as_of"] = proj.get("as_of", date.today().isoformat())
    out, findings, sources = [], [], []
    for bid in pkg["bids"]:
        env = read_terms(str(base / bid["file"]), use_llm=use_llm)
        terms = [Term(**t) for t in env.result["terms"]]
        r = deadlines_for_bid(pkg, bid, terms)
        out.append(r["result"])
        findings += r["findings"]
        sources += [s for f in r["findings"] for s in f.sources]
    findings.sort(key=lambda f: (["critical", "warning", "info"].index(f.severity), f.due or date.max))
    return Envelope(specialist="check_deadlines", result={"package": package_id, "bids": out},
                    findings=findings, sources=sources, confidence=0.85,
                    needs_human=any(f.severity == "critical" for f in findings),
                    review_reasons=["Critical deadline risks need a buyer decision"] if any(f.severity == "critical" for f in findings) else [])


# ---------------------------------------------------------------- 3. level_true_cost
def _exclusion_allowances(terms: list[Term], price: float, allow: dict) -> tuple[float, list[str], list[Source], list[str]]:
    total, lines, srcs, unpriced = 0.0, [], [], []
    items = set()
    for t in _all(terms, TermType.EXCLUSION):
        for it in t.value["items"]:
            key = {"start-up": "startup_commissioning", "startup": "startup_commissioning", "commissioning": "startup_commissioning",
                   "off-loading": "offloading", "offloading": "offloading", "unloading": "offloading"}.get(it, it)
            if key not in items:
                items.add(key)
                srcs.append(t.source)
    fr = _first(terms, TermType.FREIGHT_TERM)
    if fr and fr.value["incoterm"] in FCA_LIKE:
        items.add("freight")
        srcs.append(fr.source)
    for key in sorted(items):
        if key == "freight" and "freight_pct" in allow:
            v = price * allow["freight_pct"] / 100
            lines.append(f"freight allowance {allow['freight_pct']}% x ${price:,.0f} = ${v:,.0f}")
        elif f"{key}_usd" in allow:
            v = float(allow[f"{key}_usd"])
            lines.append(f"{key} allowance ${v:,.0f}")
        else:
            unpriced.append(key)
            continue
        total += v
    return total, lines, srcs, unpriced


DEFAULT_LOOKBACK = 36  # months of official index history used for scenario ranges (stated in every output)


def _escalation_range(terms: list[Term], price: float, series_id: str | None, as_of: date, ship: date | None,
                      lookback: int = DEFAULT_LOOKBACK) -> dict:
    basis_t = _first(terms, TermType.PRICE_BASIS)
    basis = basis_t.value.get("basis") if basis_t else "unknown"
    if basis == "firm" or ship is None:
        return {"basis": basis, "p10": 0.0, "p50": 0.0, "p90": 0.0, "note": "firm price" if basis == "firm" else "no ship date"}
    ix_t = _first(terms, TermType.ESCALATION_INDEX)
    sid = (ix_t.value.get("series_id") if ix_t else None) or series_id
    if ix_t and not ix_t.value.get("series_id"):
        mm = catalog.match(ix_t.value["index_text"])
        sid = mm.series_id if mm.confidence >= 0.6 else None
    if not sid:
        return {"basis": basis, "p10": None, "p50": None, "p90": None, "note": "no official index matched; needs a person"}
    s = load_series(sid)
    last = s.months[-1]
    ahead = max(0, round(dl.months_between(date.fromisoformat(last + "-01"), ship)))
    rng = esc.scenario_range_pct(s, ahead, window=min(lookback, len(s.months) - 1))
    if basis == "index_linked" and ix_t:
        v = ix_t.value
        base = _month(v.get("base_month_text", "")) or last
        done = esc.index_change_pct(s, base, last).value  # movement already published since the base month
        def apply(future):
            total = ((1 + done / 100) * (1 + future / 100) - 1) * 100
            move = total
            if abs(move) <= v.get("deadband_pct", 0):
                return 0.0
            move = (abs(move) - v.get("deadband_pct", 0)) * (1 if move > 0 else -1)
            pct = move * v.get("adjustable_share", 1.0)
            return min(pct, v["cap_pct"]) if v.get("cap_pct") is not None else pct
        pcts = {k: apply(rng[k]) for k in ("p10", "p50", "p90")}
        note = (f"index-linked to {sid}, base {base}; clause share/deadband/cap applied; "
                f"scenarios from {rng['history_months']} months of index history ({rng['history_from']} to {rng['history_to']})")
    else:
        pcts = {k: rng[k] for k in ("p10", "p50", "p90")}
        note = (f"{basis.replace('_', ' ')}: no formula in the terms, so exposure is benchmarked on the official {sid} "
                f"index ({ahead} months from {last} to shipment; scenarios from {rng['history_months']} months of history, "
                f"{rng['history_from']} to {rng['history_to']}). Benchmark, not a contract entitlement.")
    return {"basis": basis, "series": sid, "months_ahead": ahead, **{k: round(price * p / 100, 0) for k, p in pcts.items()},
            "pct": {k: round(p, 2) for k, p in pcts.items()}, "note": note,
            "sources": [Source(kind="index", ref=sid, url=s.source_url, detail=f"history {rng.get('history_from')}..{rng.get('history_to')}, retrieved {s.retrieved}")]}


def level_true_cost(project_path: str, package_id: str, use_llm: bool | None = None) -> Envelope:
    base = Path(project_path).parent
    proj = json.loads(Path(project_path).read_text())
    pkg = dict(next(p for p in proj["packages"] if p["id"] == package_id))
    as_of = _d(proj.get("as_of", date.today().isoformat()))
    pkg["_as_of"] = as_of.isoformat()
    rows, findings, reasons, sources = [], [], [], []
    for bid in pkg["bids"]:
        env = read_terms(str(base / bid["file"]), use_llm=use_llm)
        terms = [Term(**t) for t in env.result["terms"]]
        for f in env.findings:
            if f.code == "instruction_in_document":
                f.message = f"{bid['vendor']}: quote d" + f.message[1:]
        findings += env.findings
        price_t = _first(terms, TermType.BID_PRICE)
        if not price_t:
            reasons.append(f"{bid['vendor']}: no bid price found")
            continue
        price = price_t.value["amount"]
        row = {"vendor": bid["vendor"], "bid_price": price, "lines": [f"bid price ${price:,.0f}"]}
        sources.append(price_t.source)
        ex, ex_lines, ex_src, unpriced = _exclusion_allowances(terms, price, pkg.get("allowances", {}))
        row["exclusions_usd"], sources = ex, sources + ex_src
        row["lines"] += ex_lines
        if unpriced:
            reasons.append(f"{bid['vendor']}: excluded items with no buyer allowance: {', '.join(unpriced)}")
        loss_total = 0.0
        if pkg.get("loss_factors"):
            lk = {t.value["kind"]: t.value["kw"] for t in _all(terms, TermType.GUARANTEED_LOSSES)}
            ev = ls.evaluated_cost(0.0, lk, pkg["loss_factors"])
            loss_total = ev["total"]
            row["energy_losses_usd"] = loss_total
            row["lines"] += ev["steps"]
            sources += [t.source for t in _all(terms, TermType.GUARANTEED_LOSSES)]
            sources.append(Source(kind="method", ref="USDA RUS Bulletin 1724E-301", url="https://www.rd.usda.gov/files/UEP_Bulletin_1724E-301.pdf",
                                  detail=pkg.get("loss_factors_source")))
            if ev["missing_losses"]:
                reasons.append(f"{bid['vendor']}: guaranteed losses missing: {', '.join(ev['missing_losses'])}")
        delay = 0.0
        ship = None
        if bid.get("vendor_ready") and pkg.get("need_on_site"):
            d = deadlines_for_bid(pkg, bid, terms)
            delay = d["result"].get("delay_escalation_usd", 0.0)
            ship = _d(d["result"]["planned_ship"])
            findings += d["findings"]
            if delay:
                row["lines"].append(f"delay escalation while held ${delay:,.0f}")
        row["delay_escalation_usd"] = delay
        er = _escalation_range(terms, price, pkg.get("index_series"), as_of, ship,
                               lookback=int(pkg.get("escalation_lookback_months", DEFAULT_LOOKBACK)))
        row["escalation"] = {k: v for k, v in er.items() if k != "sources"}
        sources += er.get("sources", [])
        if er.get("p50") is None:
            reasons.append(f"{bid['vendor']}: escalation not priced ({er['note']})")
        if _first(terms, TermType.TARIFF_PASS_THROUGH):
            t = _first(terms, TermType.TARIFF_PASS_THROUGH)
            findings.append(Finding(code="tariff_pass_through", severity="warning",
                                    message=f"{bid['vendor']}: tariff or duty increases pass to you; not priced (tariff rates change too often to forecast honestly).",
                                    sources=[t.source]))
        fixed = price + ex + loss_total + delay
        row["true_cost"] = {k: round(fixed + (er.get(k) or 0.0), 0) for k in ("p10", "p50", "p90")}
        rows.append(row)
    rows.sort(key=lambda r: r["true_cost"]["p50"])
    cheapest_paper = min(rows, key=lambda r: r["bid_price"])["vendor"] if rows else None
    if rows and rows[0]["vendor"] != cheapest_paper:
        gap = next(r for r in rows if r["vendor"] == cheapest_paper)["true_cost"]["p50"] - rows[0]["true_cost"]["p50"]
        findings.insert(0, Finding(code="cheapest_on_paper_is_not_cheapest", severity="critical", money_usd=round(gap, 0),
                                   message=f"{cheapest_paper} is cheapest on paper, but {rows[0]['vendor']} is cheaper by ${gap:,.0f} once the fine print is priced (median scenario)."))
    too_close = False
    if len(rows) >= 2:
        a, b = rows[0], rows[1]
        gap = b["true_cost"]["p50"] - a["true_cost"]["p50"]
        spread = min(a["true_cost"]["p90"] - a["true_cost"]["p10"], b["true_cost"]["p90"] - b["true_cost"]["p10"])
        if gap < max(0.02 * a["bid_price"], 0.25 * spread):
            too_close = True
            for f in findings:
                if f.code == "cheapest_on_paper_is_not_cheapest":
                    paper = next(r for r in rows if r["vendor"] == cheapest_paper)
                    f.severity = "warning"
                    f.message = (f"{cheapest_paper}'s paper advantage of ${max(r['bid_price'] for r in rows[:2]) - paper['bid_price']:,.0f} "
                                 f"disappears once its terms are priced.")
            def risk(v):
                fs = [f for f in findings if f.message.startswith(v)]
                fs = [f for f in fs if f.code != "cheapest_on_paper_is_not_cheapest"]  # a cost finding, not a term risk
                return (sum(f.severity == "critical" for f in fs), sum(f.severity == "warning" for f in fs), [f.code for f in fs])
            ra, rb = risk(a["vendor"]), risk(b["vendor"])
            better, worse, rbt, rwt = (a, b, ra, rb) if ra[:2] <= rb[:2] else (b, a, rb, ra)
            if rbt[:2] != rwt[:2]:
                findings.insert(0, Finding(code="terms_tie_breaker", severity="info",
                    message=f"On terms, {better['vendor']} carries less risk ({rbt[0]} critical, {rbt[1]} warnings) than "
                            f"{worse['vendor']} ({rwt[0]} critical, {rwt[1]} warnings: {', '.join(c.replace('_', ' ') for c in rwt[2])})."))
            reasons.append(f"Too close to call on cost: {a['vendor']} and {b['vendor']} differ by ${gap:,.0f} at the median, "
                           f"inside the escalation uncertainty; decide on terms (deadlines, warranty, remedies)")
            findings.insert(0, Finding(code="too_close_to_call", severity="warning", money_usd=round(gap, 0),
                                       message=f"{a['vendor']} and {b['vendor']} are within ${gap:,.0f} of each other once the fine print is priced. "
                                               f"Cost alone does not separate them; compare their deadline and warranty risks."))
    conf = (0.8 if not reasons else 0.6) if not too_close else 0.5
    return Envelope(specialist="level_true_cost",
                    result={"package": package_id, "as_of": as_of.isoformat(), "ranking": rows,
                            "recommended": (rows[0]["vendor"] if rows else None) if not too_close else None,
                            "too_close_to_call": too_close,
                            "requires_approval": True},
                    findings=findings, sources=sources, confidence=conf, needs_human=bool(reasons) or True,
                    review_reasons=reasons + ["An award is always approved by a person"])


# ---------------------------------------------------------------- 4. audit_claim
def _parse_claim(path: str) -> tuple[dict, list[Source]]:
    doc = load(path)
    out, srcs = {}, []
    for p in doc.pages:
        for i, line in enumerate(p.lines, start=1):
            m = re.search(r"(?:adjustment|increase)\s+of\s+(\d{1,2}(?:\.\d+)?)\s*%", line, re.I)
            if m and "pct" not in out:
                out["pct"] = float(m.group(1))
                srcs.append(Source(kind="document", ref=doc.name, page=p.number, line=i, quote=line.strip()))
            sm = re.search(rf"(?:shipped|shipment)\s+in\s+(({MONTHS}) \d{{4}})", line)
            if sm and "ship_month" not in out:
                out["ship_month"] = _month(sm.group(1))
                srcs.append(Source(kind="document", ref=doc.name, page=p.number, line=i, quote=line.strip()))
            om = re.search(rf"order (?:placed )?in\s+(({MONTHS}) \d{{4}})|since the order in (({MONTHS}) \d{{4}})", line)
            if om and "order_month" not in out:
                out["order_month"] = _month(om.group(0))
    return out, srcs


def audit_claim(contract_path: str, letter_path: str, contract_price: float | None = None) -> Envelope:
    cdoc = load(contract_path)
    terms = read(cdoc, use_llm=False)["terms"]
    claim, csrc = _parse_claim(letter_path)
    findings, reasons = [], []
    if contract_price is None:
        m = re.search(r"contract price \$([\d,]+)", cdoc.text)
        contract_price = float(m.group(1).replace(",", "")) if m else None
    if "pct" not in claim or "ship_month" not in claim or not contract_price:
        return Envelope(specialist="audit_claim", result={"claim": claim}, confidence=0.3, needs_human=True,
                        review_reasons=["Could not read the claimed percentage, shipment month or contract price"])
    ix = _first(terms, TermType.ESCALATION_INDEX)
    basis = _first(terms, TermType.PRICE_BASIS)
    if ix:
        v = ix.value
        sid = v.get("series_id") or catalog.match(v["index_text"]).series_id
        base = _month(v.get("base_month_text", ""))
        if not sid or not base:
            return Envelope(specialist="audit_claim", result={"claim": claim, "clause": v}, confidence=0.4, needs_human=True,
                            review_reasons=["Index series or base month could not be determined from the clause"])
        clause = esc.IndexClause(sid, base, claim["ship_month"], v.get("adjustable_share", 1.0), v.get("deadband_pct", 0.0), v.get("cap_pct"))
        calc = esc.allowed_adjustment_pct(clause, load_series(sid))
        allowed_usd = contract_price * calc.value / 100
        claimed_usd = contract_price * claim["pct"] / 100
        over = claimed_usd - allowed_usd
        mode = "contract_formula"
        if over > 0.5:
            findings.append(Finding(code="overclaim", severity="critical", money_usd=round(over, 0),
                                    message=f"Claim {claim['pct']}% (${claimed_usd:,.0f}) vs {calc.value:.2f}% (${allowed_usd:,.0f}) allowed by the contract formula: overclaim ${over:,.0f}.",
                                    sources=[ix.source] + csrc))
        result = {"mode": mode, "series": sid, "claimed_pct": claim["pct"], "allowed_pct": round(calc.value, 4),
                  "claimed_usd": round(claimed_usd, 2), "allowed_usd": round(allowed_usd, 2), "overclaim_usd": round(max(0, over), 2), "steps": calc.steps}
        conf = min(ix.confidence, 0.95)
    else:
        if not basis or basis.value.get("basis") not in ("seller_revisable", "price_at_shipment"):
            return Envelope(specialist="audit_claim", result={"claim": claim}, confidence=0.4, needs_human=True,
                            review_reasons=["No price-adjustment clause found in the contract; any increase needs legal review"])
        sid = "WPU1175"
        m = catalog.match(cdoc.text)
        if m.series_id and m.confidence >= 0.6:
            sid = m.series_id
        else:
            reasons.append(f"Benchmark index chosen by package type ({sid}); confirm it fits the equipment")
        start = claim.get("order_month") or _month(cdoc.text)
        ch = esc.index_change_pct(load_series(sid), start, claim["ship_month"])
        gap = claim["pct"] - ch.value
        mode = "reasonableness_benchmark"
        result = {"mode": mode, "series": sid, "claimed_pct": claim["pct"], "official_index_change_pct": round(ch.value, 2),
                  "gap_points": round(gap, 2), "gap_usd": round(contract_price * gap / 100, 0), "steps": ch.steps,
                  "note": "The terms let the seller set the increase, so this is negotiation evidence, not proof of a breach."}
        if gap > 1.0:
            findings.append(Finding(code="claim_above_official_index", severity="warning", money_usd=round(contract_price * gap / 100, 0),
                                    message=f"Claimed {claim['pct']}% vs {ch.value:.2f}% rise in the official {sid} index over the same period: ask the seller to justify the {gap:.1f}-point gap (${contract_price*gap/100:,.0f}).",
                                    sources=[basis.source] + csrc))
        conf = 0.75
    s = load_series(result["series"])
    return Envelope(specialist="audit_claim", result=result, findings=findings,
                    sources=csrc + [Source(kind="index", ref=s.id, url=s.source_url, detail=f"retrieved {s.retrieved}")],
                    confidence=conf, needs_human=bool(findings) or bool(reasons), review_reasons=reasons + (["Any claim response is sent by a person"] if findings else []))
