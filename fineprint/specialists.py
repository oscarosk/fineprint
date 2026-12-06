"""The Fine Print specialists. Each returns an Envelope (see schema.py), so one specialist's output feeds the next.

read_terms      -> what each quote commits to (price basis, escalation clause, validity, payment, warranty, LDs, tariffs,
                   origin, lead time ...), every value cited to page and line
check_scope     -> what each bid leaves out, side by side: excluded, priced separately, buyer's job, included, not said
check_deadlines -> which terms will cost time: expiring quotes, lead time vs need-by, hold limits, warranty clocks
level_true_cost -> which bid is really cheapest once the fine print is priced (a range, with the breaking point);
                   uses read_terms + check_scope + check_deadlines + the official price index
audit_claim     -> after award: is a vendor's price increase what the contract (or the official index) supports
compare_quotes  -> (MCP) the whole chain in one call from raw quote files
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
    if doc.ocr_pages:
        for t in terms:
            if t.source.page in doc.ocr_pages:
                t.confidence = round(t.confidence * 0.8, 2)  # OCR can misread digits
        findings.append(Finding(code="read_by_ocr", severity="warning",
                                message=f"{doc.name}: page(s) {', '.join(map(str, doc.ocr_pages))} were scanned images, read by OCR. OCR can "
                                        f"misread digits: check every amount and date taken from those pages against the page itself."))
        reasons.append("Scanned pages read by OCR: check amounts and dates against the page")
    if doc.scanned_unread:
        findings.append(Finding(code="scanned_pages_not_read", severity="critical",
                                message=f"{doc.name}: page(s) {', '.join(map(str, doc.scanned_unread))} look scanned and could not be read: "
                                        f"install Tesseract and Poppler (or run the Docker image, which has them) and try again."))
        reasons.append("Scanned pages not read")
    if len(doc.text.strip()) < 40:
        findings.append(Finding(code="no_readable_text", severity="critical",
                                message=f"{doc.name} has no readable text (a scanned image?). Nothing could be read: run OCR or "
                                        f"save it as a text PDF, then try again."))
        reasons.append("No readable text in the document")
    if r["missing"]:
        reasons.append("Not found in document (check manually): " + ", ".join(r["missing"]))
    for c in r.get("conflicts", []):
        k, o = c["kept"], c["other"]
        where = lambda t: f"p.{t.source.page}" + (" (standard terms)" if t.standard_terms else "")  # noqa: E731
        if c["kind"] == "override":
            findings.append(Finding(code="proposal_overrides_standard_terms", severity="info",
                message=f"{c['type'].replace('_', ' ')}: the proposal says '{k.summary}' ({where(k)}); the attached standard terms say "
                        f"'{o.summary}' ({where(o)}) but apply only unless the offer says otherwise. Using the proposal; confirm it in the order.",
                sources=[k.source, o.source]))
        elif c["type"] == "bid_price":
            a, b = k.value["amount"], o.value["amount"]
            findings.append(Finding(code="conflicting_terms", severity="critical", money_usd=round(abs(a - b), 2),
                message=f"The price is stated two ways: '{k.summary}' ({where(k)}) and '{o.summary}' ({where(o)}). The amounts "
                        f"differ by ${abs(a - b):,.2f}, so the bid form amount does not match the quote's own total. Neither is used "
                        f"to rank: ask the vendor which price is binding and what it covers.",
                sources=[k.source, o.source]))
        else:
            findings.append(Finding(code="conflicting_terms", severity="warning",
                message=f"The document states {c['type'].replace('_', ' ')} two ways: '{k.summary}' ({where(k)}) and '{o.summary}' ({where(o)}). "
                        f"Neither is assumed: get the vendor to confirm in writing.",
                sources=[k.source, o.source]))
            reasons.append(f"Contradiction in the document: {c['type'].replace('_', ' ')}")
    alt = r.get("alternate_sets")
    if alt:
        fams = ", ".join(f"{f} ({'/'.join(str(n) for n in v)})" for f, v in alt.items())
        findings.append(Finding(code="alternate_product_sets", severity="warning",
                                message=f"The quote lists several product families in the same sizes: {fams}. These look like alternative "
                                        f"products for the same positions. If its total adds them up, it is not like-for-like with a bid "
                                        f"that offers one set: confirm which set is offered and its price before comparing."))
        reasons.append("Alternative product sets may be summed in one total")
    for h in r.get("placeholders", []):
        findings.append(Finding(code="unfilled_placeholder", severity="warning",
                                message=f"Unfilled template text on p.{h['page']}: \"{h['text'][:100]}\". Ask the vendor to complete it.",
                                sources=[Source(kind="document", ref=doc.name, page=h["page"], line=h["line"], quote=h["text"])]))
        reasons.append(f"Unfilled placeholder on p.{h['page']}")
    for f in _document_checks(doc, terms):
        findings.append(f)
        reasons.append(f.message.split(":")[0] if f.code == "excluded_but_priced" else f.code.replace("_", " "))
    if r.get("run", {}).get("llm_error"):
        reasons.append(f"AI reading was requested but did not run ({r['run']['llm_error']}); this is the rules-only result")
    for f in r["injection_flags"]:
        findings.append(Finding(code="instruction_in_document", severity="warning",
                                message=f"Document contains text aimed at AI tools; ignored: \"{f['text'][:90]}\"",
                                sources=[Source(kind="document", ref=doc.name, page=f["page"], line=f["line"], quote=f["text"])]))
        reasons.append("Document contains instructions aimed at AI tools")
    model_only = [t for t in terms if t.extracted_by == "llm"]
    if model_only:
        reasons.append("Read by the model only, not confirmed by the rules (check): " + ", ".join(sorted({t.type.value for t in model_only})))
        for t in model_only:
            findings.append(Finding(code="model_read_unconfirmed", severity="info",
                message=f"{doc.name}: the model also read {t.type.value.replace('_', ' ')} = {t.value} (p.{t.source.page}). "
                        f"Not used in prices, rankings or dates until a person confirms it.", sources=[t.source]))
    low = [t for t in terms if t.confidence < 0.75 and t.extracted_by != "llm"]
    if low:
        reasons.append(f"{len(low)} low-confidence term(s)")
    conf = round(sum(t.confidence for t in terms) / len(terms), 2) if terms else 0.0
    return Envelope(specialist="read_terms",
                    result={"document": doc.name, "terms": [t.model_dump(mode="json") for t in terms], "missing": r["missing"],
                            "standard_terms_from_page": r.get("standard_terms_from_page")},
                    findings=findings, sources=[t.source for t in terms], confidence=conf,
                    needs_human=bool(reasons), review_reasons=reasons, run=r["run"])


_MONEY = r"\$\s*\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\$\s*\d{3,}(?:\.\d{2})?"


def _document_checks(doc, terms: list[Term]) -> list[Finding]:
    """Problems a careful buyer sees inside one quote: an item excluded and priced at once, a malformed amount, priced
    adders listed after the total with nothing saying whether the total includes them, delivery only to the vendor's
    own location for the buyer to collect."""
    out: list[Finding] = []
    lines = list(doc.iter_lines())
    src = lambda pg, ln, x: Source(kind="document", ref=doc.name, page=pg, line=ln, quote=x.strip()[:300])  # noqa: E731
    for t in _all(terms, TermType.EXCLUSION):
        for item in t.value.get("items", []):
            word = {"installation": r"\binstall(?:ation|ed)?\b", "start-up": r"\bstart[- ]?up\b", "freight": r"\bfreight\b",
                    "offloading": r"\boff-?loading\b", "rigging": r"\brigging\b", "training": r"\btraining\b"}.get(item)
            if not word:
                continue
            for pg, ln, x in lines:
                if (pg, ln) == (t.source.page, t.source.line) or not re.search(word, x, re.I) or not re.search(_MONEY, x):
                    continue
                if re.search(r"not included|exclud|by others|optional|option\b|adder|if required|estimat|per unit|separately|additional|\bextra\b|budget", x, re.I):
                    continue
                out.append(Finding(code="excluded_but_priced", severity="warning",
                    message=f"{doc.name}: {item} is excluded on p.{t.source.page} but priced on p.{pg} (\"{x.strip()[:80]}\"). "
                            f"The quote contradicts itself: confirm whether {item} is in the price.",
                    sources=[t.source, src(pg, ln, x)]))
                break
    for pg, ln, x in lines:
        if re.search(r"\$\s?\d[\d,]*\.\d{2}\.\d{2}\b", x):
            out.append(Finding(code="malformed_amount", severity="warning",
                message=f"{doc.name}: an amount is written malformed on p.{pg} (\"{x.strip()[:80]}\"). Confirm the figure in writing.",
                sources=[src(pg, ln, x)]))
    price_t = _first(terms, TermType.BID_PRICE)
    if price_t:
        after = [(pg, ln, x) for pg, ln, x in lines if (pg, ln) != (price_t.source.page, price_t.source.line)
                 and re.search(_MONEY, x) and re.search(r"\badders?\b|\badd(?: for|:)|additional (?:cost|charge)", x, re.I)
                 and not re.search(r"included in (?:the |our |this )?(?:total|price|base|quote)|\bdeduct|\boption(?:al)?\b", x, re.I)]
        if after:
            pg, ln, x = after[0]
            out.append(Finding(code="adders_outside_total", severity="warning",
                message=f"{doc.name}: priced adders are listed apart from the total (p.{pg}: \"{x.strip()[:80]}\"{' and others' if len(after) > 1 else ''}), and "
                        f"the quote does not say whether its total includes them. Ask before comparing totals.",
                sources=[price_t.source] + [src(*a) for a in after[:3]]))
    for pg, ln, x in lines:
        if re.search(r"customer pick ?-?up|for pick ?-?up|will[- ]call|buyer to collect|customer to collect", x, re.I):
            out.append(Finding(code="buyer_collects", severity="warning",
                message=f"{doc.name}: delivery is to the vendor's location for you to collect (p.{pg}: \"{x.strip()[:80]}\"). "
                        f"Transport to site, and its risk, are yours: price it before comparing with delivered bids.",
                sources=[src(pg, ln, x)]))
            break
    return out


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
    q = None
    if qv and "expires" in qv.value and pkg.get("award_date"):
        q = dl.quote_expiry_on(_d(qv.value["expires"]), _d(pkg["award_date"]))
    elif qd and qv and qv.value.get("days") and pkg.get("award_date"):
        q = dl.quote_expiry(_d(qd.value["date"]), qv.value["days"], _d(pkg["award_date"]))
    if q:
        result["quote_expires"] = q["expires"].isoformat()
        if q["expired_before_award"]:
            as_of = _d(pkg.get("_as_of")) if pkg.get("_as_of") else None
            when = q["expires"].isoformat()
            if as_of:
                left = (q["expires"] - as_of).days
                when = (f"today ({q['expires']})" if left == 0 else f"in {left} days ({q['expires']})" if left > 0
                        else None)
            msg = (f"{bid['vendor']}: quote lapsed on {q['expires']}, {-left} days ago. Ask for a fresh quote or a written extension "
                   f"before relying on this price." if when is None else
                   f"{bid['vendor']}: quote expires {when}, {q['days_after_expiry']} days before the planned award on {pkg['award_date']}. "
                   f"Price and slot can be withdrawn; accept or get a written extension before it lapses.")
            findings.append(Finding(code="quote_expires_before_award", severity="critical", due=q["expires"], days=q["days_after_expiry"],
                                    message=msg,
                                    sources=[x.source for x in (qd, qv) if x] + [Source(kind="user_input", ref="award_date", detail=str(pkg["award_date"]))]))
    elif pkg.get("award_date"):
        msg = (f"{bid['vendor']}: the quote is valid {qv.value['days']} days, but the date it counts from was not found, so the expiry "
               f"date cannot be worked out; confirm it in writing." if qv and qv.value.get("days")
               else f"{bid['vendor']}: no quote validity found; confirm in writing how long the price and slot are held.")
        findings.append(Finding(code="validity_unknown", severity="warning", message=msg, sources=[qv.source] if qv else []))

    lt = _first(terms, TermType.LEAD_TIME)
    if lt and pkg.get("need_on_site") and pkg.get("award_date"):
        c = dl.lead_time_check(_d(pkg["award_date"]), lt.value["max_weeks"], _d(pkg["need_on_site"]), lt.value.get("from", "order"))
        result["latest_arrival"] = c["latest_arrival"].isoformat()
        if c["late"]:
            findings.append(Finding(code="lead_time_misses_need_by", severity="critical", days=c["days_late"], due=c["latest_arrival"],
                message=f"{bid['vendor']}: quoted lead time ({lt.summary}) means arrival as late as {c['latest_arrival']}, "
                        f"{c['days_late']} days after the need-by date {pkg['need_on_site']}" +
                        (" (and later still once drawing approval time is added)" if lt.value.get("from") == "drawing approval" else "") + ".",
                sources=[lt.source, Source(kind="user_input", ref="need_on_site", detail=str(pkg["need_on_site"]))]))
    sdt = _first(terms, TermType.SHIP_DATE)
    if not lt and not sdt and not bid.get("vendor_ready") and pkg.get("need_on_site"):
        findings.append(Finding(code="arrival_unknown", severity="warning",
            message=f"{bid['vendor']}: no lead time or delivery date found, so its arrival cannot be checked against the need-by date "
                    f"{pkg['need_on_site']}. Ask for a firm delivery date before comparing on schedule."))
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
        terms = [t for t in terms if t.extracted_by != "llm"]  # model-only readings are shown for review, never priced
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
ITEM_NAME = {"startup_commissioning": "start-up", "field_service": "field service", "spare_parts": "spare parts",
             "anchor_bolts": "anchor bolts", "oil_gas": "oil fill"}
CORE_KEYS = ("freight", "offloading", "rigging", "startup_commissioning")  # needed to land and start any equipment
LEVEL_KEYS = {"freight", "offloading", "rigging", "startup_commissioning", "field_service", "installation", "testing", "training",
              "cable", "anchor_bolts", "oil_gas", "storage", "permits"}  # scope a buyer must pay for to land working equipment
_TERM_KEY = {"start-up": "startup_commissioning", "startup": "startup_commissioning", "commissioning": "startup_commissioning",
             "off-loading": "offloading", "offloading": "offloading", "unloading": "offloading", "shipping": "freight",
             "installation": "installation", "field service": "field_service", "field testing": "testing", "spare parts": "spare_parts"}


def excluded_scope(terms: list[Term], scope: list[dict] | None = None) -> dict[str, dict]:
    """Every cost item a bid leaves out: {key: {"sources": [...], "price_usd": bid's own price or None, "label": str}}."""
    out: dict[str, dict] = {}
    for t in _all(terms, TermType.EXCLUSION):
        for it in t.value["items"]:
            key = _TERM_KEY.get(it, it)
            out.setdefault(key, {"sources": [t.source], "price_usd": None, "estimate": False, "label": key.replace("_", " ")})
    fr = _first(terms, TermType.FREIGHT_TERM)
    if fr and (fr.value.get("freight_payer") == "buyer" if "freight_payer" in fr.value else fr.value["incoterm"] in FCA_LIKE):
        e = out.setdefault("freight", {"sources": [], "price_usd": None, "estimate": False, "label": "freight"})
        e["sources"].append(fr.source)
    for x in scope or []:
        if x["status"] not in ("excluded", "priced_separately", "buyer_task") or x["key"] not in LEVEL_KEYS:
            continue
        e = out.setdefault(x["key"], {"sources": [], "price_usd": None, "estimate": False, "label": x["label"]})
        e["sources"].append(x["source"])
        if x.get("price_usd") and not e["price_usd"]:
            e["price_usd"] = x["price_usd"]
            e["estimate"] = "estimate" in (x.get("note") or "")
            e["price_source"] = x["source"]
    return out


def _exclusion_allowances(items: dict[str, dict], price: float, allow: dict, skip: set[str] = frozenset(),
                          others: dict[str, list] | None = None) -> tuple[float, float, list[str], list[Source], list[str]]:
    """Price excluded scope: the buyer's allowance first, else the bid's own price for that item, else what the other
    bidders priced it at (their median, an estimate, each cited), else unpriced.

    Returns (total, of which buyer estimates, lines, sources, unpriced keys). Items in `skip` (left out by every bid)
    are not priced: they cannot change the order.
    """
    total, est, lines, srcs, unpriced = 0.0, 0.0, [], [], []
    for key in sorted(items):
        if key in skip:
            continue
        it = items[key]
        srcs += it["sources"]
        if f"{key}_pct" in allow:
            v = price * allow[f"{key}_pct"] / 100
            lines.append(f"{key} allowance {allow[f'{key}_pct']}% x ${price:,.0f} = ${v:,.0f}")
            est += v
        elif f"{key}_usd" in allow:
            v = float(allow[f"{key}_usd"])
            lines.append(f"{key} allowance ${v:,.0f}")
            est += v
        elif it.get("price_usd"):
            v = float(it["price_usd"])
            src = it["price_source"]
            lines.append(f"{key} ${v:,.0f}, priced in the bid itself (p.{src.page}){' as an estimate' if it['estimate'] else ''}")
            srcs.append(src)
            if it["estimate"]:
                est += v
        elif others and others.get(key):
            import statistics
            got = others[key]
            v = float(statistics.median(x[1] for x in got))
            lines.append(f"{key} ${v:,.0f}, estimated from other bids: " + ", ".join(f"{n} ${x:,.0f} (p.{src.page})" for n, x, src in got))
            srcs += [src for _, _, src in got]
            est += v
        else:
            unpriced.append(key)
            continue
        total += v
    return total, est, lines, srcs, unpriced


def _provisional(rows: list[dict], no_price: list[str] | None = None, award_date=None, why: dict | None = None) -> dict:
    """Who leads on every cost that can be priced, and which unknowns could still change that.

    An unknown is decision-critical only if it could close the gap. An unpriced extra on a bid that already trails can only
    make it costlier, so it can never overtake. What can flip the order: the leader's own unpriced items, a price that
    could still fall (escalation not priced), or a bid whose price itself is in doubt (stated two ways, or covering
    alternative product sets). This is the value-of-information question: which one answer would settle the award.
    """
    UNCERTAIN = ("which price is binding", "which product set the price covers")
    placeable = [r for r in rows if not any(u in r.get("unpriced", []) for u in UNCERTAIN)]
    unplaced = [r for r in rows if r not in placeable]
    if not placeable:
        return {"settled": False, "leader": None, "message": "No bid can be placed yet: every price is in doubt. "
                + " ".join(f"Ask {r['vendor']} which price is binding and what it covers." for r in unplaced), "ask": None}
    nice = {"startup commissioning": "start-up"}
    name = lambda x: nice.get(x.replace("excluded ", "").replace("_", " "), x.replace("excluded ", "").replace("_", " "))  # noqa: E731
    lb = sorted(placeable, key=lambda r: r["true_cost"]["p50"])
    lead = lb[0]
    flips, asks = [], []
    lead_late = any(x.startswith("lateness") for x in lead.get("unpriced", []))
    lead_items = [name(x) for x in lead.get("unpriced", []) if x != "price escalation" and not x.startswith("lateness")]
    cap = (lead.get("escalation") or {}).get("cap_amount")
    gap1 = lb[1]["true_cost"]["p50"] - lead["true_cost"]["p50"] if len(lb) > 1 else None
    lead_moves = "price escalation" in lead.get("unpriced", []) and not (cap is not None and gap1 is not None and cap < gap1)
    what_lead = _and(lead_items + (["price movement before shipment"] if lead_moves else []) + (["late delivery"] if lead_late else []))
    for r in lb[1:]:
        gap = r["true_cost"]["p50"] - lead["true_cost"]["p50"]
        if "price escalation" in r.get("unpriced", []) and r["bid_price"]:
            flips.append((gap, f"{r['vendor']} overtakes only if its price falls more than {gap / r['bid_price']:.1%} before shipment"))
        if (lead_items or lead_moves or lead_late) and r is lb[1]:  # only the closest rival matters: passing it changes the award
            flips.append((gap, f"{lead['vendor']}'s {what_lead} could add more than ${gap:,.0f}, which puts {r['vendor']} first"))
    for r in unplaced:
        asks.append(f"{r['vendor']} cannot be placed until it confirms which price is binding and what it covers")
    for v in no_price or []:
        asks.append(f"{v} cannot be compared: {(why or {}).get(v, 'no price was found in its bid')}")
    if award_date and lead.get("quote_expires") and lead["quote_expires"] < str(award_date):
        asks.insert(0, f"{lead['vendor']}'s quote expires on {lead['quote_expires']}, before the award date: get a written extension first")
    if lead_items or lead_moves or lead_late:
        parts = (([f"firm prices for its {_and(lead_items)}"] if lead_items else []) + (["a firm price, or a cap on increases"] if lead_moves else [])
                 + (["a firm delivery date"] if lead_late else []))
        asks.insert(0, f"The one question that settles it: ask {lead['vendor']} for {_and(parts)}. "
                       + ("Those are the only open costs that can change the award" if len(lead_items) + lead_moves + lead_late > 1
                          else "That is the only open cost that can change the award"))
    margin = lb[1]["true_cost"]["p50"] - lead["true_cost"]["p50"] if len(lb) > 1 else None
    lapsed = bool(award_date and lead.get("quote_expires") and lead["quote_expires"] < str(award_date))
    settled = (not lead_items and not lead_moves and not lead_late and not unplaced and not no_price and not lapsed
               and not any("falls more than" in f[1] for f in flips))
    head = (f"Provisional award: {lead['vendor']}. It leads on every cost that can be priced"
            + (f", by ${margin:,.0f} over {lb[1]['vendor']}" if margin is not None else "") + ".")
    if settled:
        msg = head.replace("Provisional award: ", "") + " The open costs belong to the other bids and can only widen the gap."
    else:
        crit = sorted(flips)[:2]
        msg = head + (" It stays first unless: " + "; ".join(f for _, f in crit) + "." if crit else "") + \
              (" " + ". ".join(asks) + "." if asks else "")
    return {"settled": settled, "leader": lead["vendor"], "margin_usd": margin, "message": msg,
            "could_change_it": [f for _, f in sorted(flips)], "ask": asks[0] if asks else None,
            "not_placed": [r["vendor"] for r in unplaced]}


DEFAULT_LOOKBACK = 36       # months of official index history used for scenario ranges (stated in every output)
INDEX_CONFIDENCE = 0.80     # below this share of paired index scenarios, index movement decides the award
ALLOWANCE_TOLERANCE = 0.50  # buyer allowances for excluded scope are treated as accurate to +/-50%


def _escalation_range(terms: list[Term], price: float, series_id: str | None, as_of: date, ship: date | None,
                      lookback: int = DEFAULT_LOOKBACK) -> dict:
    basis_t = _first(terms, TermType.PRICE_BASIS)
    basis = basis_t.value.get("basis") if basis_t else "unknown"
    if basis == "firm":
        return {"basis": basis, "p10": 0.0, "p50": 0.0, "p90": 0.0, "note": "firm price", "_curve": lambda future: 0.0}
    if ship is None:
        return {"basis": basis, "p10": None, "p50": None, "p90": None, "_curve": None,
                "note": "price can move but no shipment date is known; give a need-by date to price the exposure"}
    ix_t = _first(terms, TermType.ESCALATION_INDEX)
    sid = (ix_t.value.get("series_id") if ix_t else None) or series_id
    if ix_t and not ix_t.value.get("series_id"):
        mm = catalog.match(ix_t.value["index_text"])
        sid = mm.series_id if mm.confidence >= 0.6 else None
    if not sid:
        out = {"basis": basis, "p10": None, "p50": None, "p90": None, "note": "no official index matched; needs a person"}
        if basis == "index_linked" and ix_t and ix_t.value.get("cap_pct") is not None:
            cap = float(ix_t.value["cap_pct"])
            out.update(cap_pct=cap, cap_amount=round(price * cap / 100, 0),
                       note=(f"{ix_t.value.get('scheme', 'price variation clause')}: Fine Print has no data for this index, so the "
                             f"movement is not priced; the clause caps increases at {cap:g}% (at most ${price * cap / 100:,.0f})"))
        elif ix_t and ix_t.value.get("scheme"):
            out["note"] = f"{ix_t.value['scheme']} with no ceiling stated: Fine Print has no data for this index; needs a person"
        return out
    try:
        s = load_series(sid)
    except FileNotFoundError:
        return {"basis": basis, "p10": None, "p50": None, "p90": None, "_curve": None,
                "note": f"no local data for index {sid}; run: fineprint indices sync {sid}"}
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
        curve = apply
        note = (f"index-linked to {sid}, base {base}; clause share/deadband/cap applied; "
                f"scenarios from {rng['history_months']} months of index history ({rng['history_from']} to {rng['history_to']})")
    else:
        pcts = {k: rng[k] for k in ("p10", "p50", "p90")}
        curve = lambda future: future  # noqa: E731  (no formula: exposure tracks the index one-for-one)
        note = (f"{basis.replace('_', ' ')}: no formula in the terms, so exposure is benchmarked on the official {sid} "
                f"index ({ahead} months from {last} to shipment; scenarios from {rng['history_months']} months of history, "
                f"{rng['history_from']} to {rng['history_to']}). Benchmark, not a contract entitlement.")
    return {"basis": basis, "series": sid, "months_ahead": ahead, **{k: round(price * p / 100, 0) for k, p in pcts.items()},
            "pct": {k: round(p, 2) for k, p in pcts.items()}, "note": note, "_curve": curve, "_lookback": min(lookback, len(s.months) - 1),
            "sources": [Source(kind="index", ref=sid, url=s.source_url, detail=f"history {rng.get('history_from')}..{rng.get('history_to')}, retrieved {s.retrieved}")]}


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _breaking_point(top: list[dict], curves: dict) -> dict | None:
    """The future index move at which the top two bids swap places, and how often history lands on each side.

    Each bid's true cost is a function of one unknown: how far the official index moves between the
    last published month and shipment. Firm bids are flat; formula bids follow their clause (share,
    deadband, cap); bids with no formula follow the index one-for-one. Solving cost_a(x) = cost_b(x)
    gives the breaking point; bootstrapped history says how likely each side is.
    """
    a, b = top
    ca, cb = curves.get(a["vendor"]), curves.get(b["vendor"])
    if not ca or not cb or ca[2] is None or cb[2] is None:
        return None
    sid = ca[3] or cb[3]
    if not sid:
        return None  # both firm: nothing moves
    cost = lambda c, x: c[0] + c[1] * c[2](x) / 100  # noqa: E731
    diff = lambda x: cost(cb, x) - cost(ca, x)  # >0 means a is cheaper  # noqa: E731
    grid = [i / 20 for i in range(-30 * 20, 80 * 20 + 1)]  # -30% .. +80%, 0.05-point steps
    cross = None
    for x0, x1 in zip(grid, grid[1:]):
        d0, d1 = diff(x0), diff(x1)
        if d0 == 0 or (d0 > 0) != (d1 > 0):
            lo, hi = x0, x1
            for _ in range(40):
                mid = (lo + hi) / 2
                if (diff(lo) > 0) == (diff(mid) > 0):
                    lo = mid
                else:
                    hi = mid
            cross = round((lo + hi) / 2, 2)
            break
    s = load_series(sid)
    ahead = max(ca[4] or 0, cb[4] or 0)
    sims = esc.scenario_range_pct(s, ahead, window=ca[5] or cb[5], return_samples=True)["samples"] if ahead else [0.0]
    share_a = sum(diff(x) > 0 for x in sims) / len(sims)
    out = {"series": sid, "from_month": s.months[-1], "months_ahead": ahead, "index_move_pct": cross,
           "scenarios": len(sims), "share_cheaper": {a["vendor"]: round(share_a, 3), b["vendor"]: round(1 - share_a, 3)}}
    pa, pb = round(100 * share_a), round(100 * (1 - share_a))
    if cross is None:
        win = a["vendor"] if diff(0) > 0 else b["vendor"]
        out["message"] = (f"Breaking point: none. {win} stays cheaper whatever {PLAIN_INDEX.get(sid, 'the ' + sid + ' index')} do "
                          f"before shipment (tested from a 30% fall to an 80% rise).")
        return out
    above = a["vendor"] if diff(cross + 1) > 0 else b["vendor"]
    below = b["vendor"] if above == a["vendor"] else a["vendor"]
    out["cheaper_above"], out["cheaper_below"] = above, below
    hist = esc.history_share_above(s, ahead, cross)
    out["history"] = hist
    what = PLAIN_INDEX.get(sid, f"prices on the {sid} index")
    moves = f"rise more than {cross:.1f}%" if cross >= 0 else f"fall less than {abs(cross):.1f}%"
    leader, other = a["vendor"], b["vendor"]
    if above == leader:  # the leader needs prices to rise: it loses if they stay flat
        head = f"{leader} is cheapest only if {what} {moves} before shipment; otherwise {other} is."
    else:
        head = f"{leader} stops being cheapest if {what} {moves} before shipment."
    when = f"over the {ahead} months from {_mon(s.months[-1])} (latest published) to shipment"
    real = ""
    if hist["periods"]:
        share = hist["above"] / hist["periods"]
        real = (f" In the official record, {what} rose that much in {hist['above']} of {hist['periods']} real {ahead}-month periods "
                f"since {_mon(hist['from'])} ({share:.0%}).")
        out["history_share_above"] = round(share, 3)
    out["message"] = (f"Breaking point: {head} That is {when}.{real} Simulated from the last {ca[5] or cb[5]} months of the index, "
                      f"{leader} is cheaper in {pa}% of {len(sims):,} scenarios. (Index: {sid}, US Bureau of Labor Statistics.)")
    return out


def _what_if(rows: list[dict], curves: dict) -> dict | None:
    """Each bid's true cost across possible index moves, from the same curves as the breaking point, plus the real
    moves the official index has made over periods of the same length. Lets a person move the market and see the order
    change, without the page computing anything of its own."""
    sids = [c[3] for c in curves.values() if c and c[3]]
    if not sids or not rows:
        return None
    sid = sids[0]
    xs = [round(-10 + i * 0.25, 2) for i in range(0, 141)]  # -10% .. +25%
    costs = {}
    for r in rows:
        c = curves.get(r["vendor"])
        costs[r["vendor"]] = None if not c or c[2] is None else [round(c[0] + c[1] * c[2](x) / 100, 0) for x in xs]
    s = load_series(sid)
    lead = [curves[r["vendor"]] for r in rows[:2] if curves.get(r["vendor"])]
    ahead = max((c[4] or 0) for c in lead) if lead else 0
    window = next((c[5] for c in lead if c[5]), None)
    months = s.months[-(10 * 12 + 1):]
    changes = [round((s.values[months[i + ahead]] / s.values[months[i]] - 1) * 100, 2) for i in range(len(months) - ahead)] if ahead else []
    rng = esc.scenario_range_pct(s, ahead, window=window) if ahead else {"p10": 0.0, "p50": 0.0, "p90": 0.0}
    return {"series": sid, "what": PLAIN_INDEX.get(sid, f"prices on the {sid} index"), "from_month": s.months[-1],
            "months_ahead": ahead, "x": xs, "costs": costs,
            "estimated_exclusions_usd": {r["vendor"]: r.get("estimated_exclusions_usd") or 0.0 for r in rows},
            "history": {"changes": changes, "from": months[0] if months else None, "to": months[-1] if months else None},
            "scenario_pct": {k: rng[k] for k in ("p10", "p50", "p90")}, "source_url": s.source_url}


PLAIN_INDEX = {"WPU1175": "switchgear prices", "PCU335311335311": "transformer prices", "WPU1174": "transformer prices"}


def _mon(ym: str) -> str:
    y, m = ym.split("-")
    return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][int(m) - 1] + " " + y


EQUIPMENT_INDEX = [  # (words in the quotes, official index, what it measures)
    (r"switchgear|switchboard|circuit breaker|motor control cent|\bmcc\b|panelboard", "WPU1175",
     "BLS PPI WPU1175 (switchgear, switchboard, industrial controls)"),
    (r"transformer", "PCU335311335311", "BLS PPI PCU335311335311 (power and specialty transformers)"),
]


def quick_project(files: list[str], need_by: str | None = None, award_by: str | None = None, energize: str | None = None,
                  index: str | None = None, allowances: dict | None = None, as_of: str | None = None,
                  vendors: list[str] | None = None, workdir: str | None = None, scope: list[str] | None = None,
                  delay_cost_per_week: float | None = None) -> tuple[str, str]:
    """Build a one-package project from quote files so a buyer can level bids with one command.

    Anything not given is NOT invented: it is either left out (that check is skipped and reported) or set to a
    stated default listed under "assumptions" in the output.
    """
    import tempfile
    as_of = as_of or date.today().isoformat()
    paths = [str(Path(f).resolve()) for f in files]
    names = vendors or [re.sub(r"[_\-]+", " ", Path(f).stem).strip().title() for f in files]
    assumptions = [f"Vendor names are taken from the file names ({', '.join(names)})." if not vendors else "Vendor names given by the user."]
    pkg: dict = {"id": "PACKAGE", "bids": [{"vendor": n, "file": p} for n, p in zip(names, paths)]}
    if award_by:
        pkg["award_date"] = award_by
    else:
        pkg["award_date"] = as_of
        assumptions.append(f"No award date given: quote expiry is checked against today ({as_of}). Use --award-by to change.")
    if need_by:
        pkg["need_on_site"] = need_by
        assumptions.append(f"Equipment needed on site {need_by}; shipment assumed 14 days earlier.")
    else:
        assumptions.append("No need-by date given: prices that can move are priced up to each vendor's own quoted shipment (award plus "
                           "its lead time) where a lead time is stated; lateness, hold limits, storage and warranty-versus-energization "
                           "checks are skipped. Use --need-by YYYY-MM-DD.")
    if energize:
        pkg["energization_date"] = energize
    if index:
        pkg["index_series"] = index
        assumptions.append(f"Escalation benchmarked on {index}, as given by the user.")
    else:
        text = " ".join(load(p).text.lower()[:20000] for p in paths)
        hit = next(((sid, label) for pat, sid, label in EQUIPMENT_INDEX if re.search(pat, text)), None)
        if hit:
            pkg["index_series"] = hit[0]
            assumptions.append(f"Escalation benchmarked on {hit[1]}, chosen because the quotes mention that equipment. Use --index to change.")
        else:
            assumptions.append("No official price index matched the equipment: escalation is not priced. Use --index SERIES_ID.")
    today = _d(as_of) if as_of else date.today()
    if need_by and _d(need_by) < today:
        assumptions.append(f"CHECK: the need-by date {need_by} is before {today}: every quoted lead time will look late.")
    if award_by and _d(award_by) < today:
        assumptions.append(f"CHECK: the award date {award_by} is before {today}: quote-expiry checks use that past date.")
    if delay_cost_per_week:
        pkg["delay_cost_per_week"] = float(delay_cost_per_week)
        assumptions.append(f"Each week of late arrival after the need-by date costs you ${float(delay_cost_per_week):,.0f} (your figure).")
    if scope:
        pkg["scope_checklist"] = scope
        assumptions.append(f"Scope checked against your list: {', '.join(scope)}.")
    else:
        assumptions.append("No scope list given: the table shows every item any bid mentions. Use --scope \"freight,start-up,training\" "
                           "to check your own list; items a bid is silent on are marked 'not said', never assumed.")
    if allowances:
        pkg["allowances"] = allowances
        assumptions.append("Excluded-scope allowances given by the user: " + ", ".join(f"{k}={v}" for k, v in allowances.items()) + ".")
    else:
        assumptions.append("No allowances given: excluded scope is listed but not priced. Use --allowance item=amount or item=1.5%.")
    proj = {"name": "Quick comparison", "as_of": as_of, "packages": [{**pkg, "assumptions": assumptions}]}
    folder = Path(workdir or tempfile.mkdtemp(prefix="fineprint_"))
    out = folder / "project.json"
    out.write_text(json.dumps(proj, indent=2), encoding="utf-8")
    return str(out), "PACKAGE"


SPREAD_RATIO = 2.0  # the highest bid at twice the lowest or more is rarely the same scope


def _price_outliers(rows: list[dict], findings: list, reasons: list) -> None:
    """Bids far apart in price. The highest at twice the lowest or more usually means alternates or options added into one
    total, a different quantity, or scope missing from the cheapest. Which one it is needs the documents, so this is a
    warning that blocks nothing: it says where to look."""
    priced = sorted((r for r in rows if r.get("bid_price")), key=lambda r: r["bid_price"])
    if len(priced) < 2:
        return
    lo, hi = priced[0], priced[-1]
    ratio = hi["bid_price"] / lo["bid_price"]
    if ratio < SPREAD_RATIO:
        return
    high = [r["vendor"] for r in priced if r["bid_price"] >= SPREAD_RATIO * lo["bid_price"]]
    findings.append(Finding(code="prices_far_apart", severity="warning",
        message=f"The bids are far apart: {_and(high)} {'are' if len(high) > 1 else 'is'} at least {SPREAD_RATIO:g} times the lowest bid "
                f"({lo['vendor']}, ${lo['bid_price']:,.0f}; highest ${hi['bid_price']:,.0f}, {ratio:.1f} times). Bids this far apart are "
                f"rarely the same scope. Check the high bids for alternative products or options added into one total, or a "
                f"different quantity, and check that the low bid covers the full scope, before comparing."))
    reasons.append("Bid prices far apart: confirm every bid quotes the same scope and quantity")


def level_true_cost(project_path: str, package_id: str, use_llm: bool | None = None) -> Envelope:
    """Level a package. Bids are compared in their own currency: a package quoted wholly in rupees is ranked in rupees.
    Bids in a different currency from the rest are read and cited but never converted, priced or ranked."""
    from fineprint.money import localize
    env = _level_true_cost(project_path, package_id, use_llm)
    cur = env.result.get("currency", "USD")
    if cur != "USD":
        env.result = localize(env.result, cur)
        for f in env.findings:
            f.message = localize(f.message, cur)
        env.review_reasons = localize(env.review_reasons, cur)
    return env


def _level_true_cost(project_path: str, package_id: str, use_llm: bool | None = None) -> Envelope:
    base = Path(project_path).parent
    proj = json.loads(Path(project_path).read_text())
    pkg = dict(next(p for p in proj["packages"] if p["id"] == package_id))
    as_of = _d(proj.get("as_of", date.today().isoformat()))
    pkg["_as_of"] = as_of.isoformat()
    rows, findings, reasons, sources = [], [], [], []
    no_price: list[str] = []
    not_priced_why: dict[str, str] = {}  # vendor -> why it is not compared, when it is not "no price found"
    curves: dict = {}
    tax_ex: dict[str, bool] = {}
    stated: dict[str, dict] = {}
    read_cache = {}
    for bid in pkg["bids"]:  # read every bid first: items that every bid leaves out cannot change the order
        env = read_terms(str(base / bid["file"]), use_llm=use_llm)
        terms = [t for t in (Term(**t) for t in env.result["terms"]) if t.extracted_by != "llm"]
        sc = bid_scope(str(base / bid["file"]))
        read_cache[bid["file"]] = (env, excluded_scope(terms, sc), {x["key"] for x in sc if x["status"] == "included" and x["key"]})
    allow = pkg.get("allowances", {})
    curs = []
    for v in read_cache.values():
        pt = next((Term(**t) for t in v[0].result["terms"] if t["type"] == TermType.BID_PRICE.value and t.get("extracted_by") != "llm"), None)
        if pt:
            curs.append(pt.value.get("currency") or "USD")
    pkg_cur = curs[0] if curs and all(c == curs[0] for c in curs) else "USD"  # mixed currencies: rank the dollar bids only
    if pkg_cur != "USD":
        pkg["index_series"] = None  # US price indices do not apply to rupee prices
        pkg["assumptions"] = [x for x in pkg.get("assumptions", []) if "benchmarked on" not in x and "No official price index" not in x] + [
            f"Every bid is priced in {pkg_cur}, so the bids are compared in {pkg_cur}, unconverted. US price indices are not used: "
            f"a price variation clause (such as IEEMA's) is read and its ceiling is applied, but its index movement is not priced."]
    reads = [v[0].run or {} for v in read_cache.values()]
    run_info = {"model": next((r["model"] for r in reads if r.get("model")), None),
                "cost_usd": round(sum(r.get("cost_usd") or 0.0 for r in reads), 5)}
    if any(r.get("llm") for r in reads):
        run_info.update(model_seconds=round(sum(r.get("llm_seconds") or 0.0 for r in reads), 1),
                        model_reads_reused=sum(bool(r.get("llm_cached")) for r in reads))
    common = set.intersection(*(set(v[1]) for v in read_cache.values())) if len(read_cache) >= 2 else set()
    common = {k for k in common if f"{k}_usd" not in allow and f"{k}_pct" not in allow}
    # Price only what the buyer needs: the basics to land and start the equipment, the buyer's own scope list, items
    # the buyer gave an allowance for, and anything another bid includes. Other exclusions are listed, not priced.
    from fineprint.extract.scope import category
    wanted = set(CORE_KEYS) | {category(x)[0] for x in pkg.get("scope_checklist") or [] if category(x)}
    wanted |= {k.rsplit("_", 1)[0] for k in allow if not k.startswith("_")}
    wanted |= set().union(*(v[2] for v in read_cache.values())) if read_cache else set()
    optional = {}
    for bid in pkg["bids"]:
        for k in set(read_cache[bid["file"]][1]) - wanted - common:
            optional.setdefault(k, []).append(bid["vendor"])
    for k, who in sorted(optional.items()):
        findings.append(Finding(code="exclusion_not_priced", severity="info",
                                message=f"{_and(who)} {'leave' if len(who) > 1 else 'leaves'} out {k.replace('_', ' ')}. No other bid includes "
                                        f"it and it is not on your scope list, so it is not priced. Add it to the scope list if you need it."))
    if common:
        findings.append(Finding(code="excluded_by_every_bid", severity="info",
                                message=f"Every bid leaves out {_and(sorted(k.replace('_', ' ') for k in common))}. Assuming it costs about the same "
                                        f"whoever wins, it does not change the order, so it is not priced here. Budget it separately, "
                                        f"or give an allowance to price it."))
    priced_by: dict[str, list] = {}  # item -> [(vendor, price the bid itself gives, source)]: plug prices for the others
    for bid in pkg["bids"]:
        for k, it in read_cache[bid["file"]][1].items():
            if it.get("price_usd") and not it.get("estimate"):
                priced_by.setdefault(k, []).append((bid["vendor"], float(it["price_usd"]), it["price_source"]))
    for bid in pkg["bids"]:
        env, scope_out, _ = read_cache[bid["file"]]
        terms = [Term(**t) for t in env.result["terms"]]
        terms = [t for t in terms if t.extracted_by != "llm"]  # model-only readings are shown for review, never priced
        for f in env.findings:
            if f.code == "instruction_in_document":
                f.message = f"{bid['vendor']}: quote d" + f.message[1:]
            elif not f.message.startswith(bid["vendor"]):
                f.message = f"{bid['vendor']}: " + f.message[0].lower() + f.message[1:]  # eight bids: every line names its vendor
        findings += env.findings
        price_t = _first(terms, TermType.BID_PRICE)
        if not price_t:
            reasons.append(f"{bid['vendor']}: no bid price found")
            no_price.append(bid["vendor"])
            findings.append(Finding(code="no_bid_price", severity="critical",
                                    message=f"{bid['vendor']}: no price found in the bid, so it cannot be compared. Check the file, "
                                            f"or ask the vendor for its total price."))
            continue
        cur = price_t.value.get("currency") or "USD"
        if cur != pkg_cur:  # never converted: a rate the buyer did not choose would decide the ranking
            reasons.append(f"{bid['vendor']}: priced in {cur}; read, not priced or ranked")
            no_price.append(bid["vendor"])
            not_priced_why[bid["vendor"]] = f"priced in {cur} {price_t.value['amount']:,.0f}: read, not priced or ranked"
            sources.append(price_t.source)
            findings.append(Finding(code="non_usd_price", severity="critical", sources=[price_t.source],
                                    message=f"{bid['vendor']}: the price is in {cur} ({cur} {price_t.value['amount']:,.0f}) while the other "
                                            f"bids are in {pkg_cur}. Fine Print does not convert currencies (the exchange rate would decide "
                                            f"the ranking), so this quote's terms are read and cited but its price is not ranked. Ask for "
                                            f"a price in {pkg_cur}, or compare it in its own currency."))
            continue
        tax_ex[bid["vendor"]] = bool(_first(terms, TermType.TAXES_EXCLUDED))
        stated[bid["vendor"]] = {"lead time": bool(_first(terms, TermType.LEAD_TIME) or _first(terms, TermType.SHIP_DATE) or bid.get("vendor_ready")),
                                 "quote validity": bool(_first(terms, TermType.QUOTE_VALIDITY)),
                                 "warranty": bool(_first(terms, TermType.WARRANTY))}
        two_prices = [f for f in env.findings if f.code == "conflicting_terms" and "price is stated two ways" in f.message]
        alt_sets = any(f.code == "alternate_product_sets" for f in env.findings)
        if alt_sets:
            reasons.append(f"{bid['vendor']}: quotes alternative product sets; not ranked until it is clear which set its price covers")
        if two_prices:
            reasons.append(f"{bid['vendor']}: price stated two ways; not ranked until the vendor confirms which is binding")
        price = price_t.value["amount"]
        row = {"vendor": bid["vendor"], "bid_price": price, "lines": [f"bid price ${price:,.0f}"]}
        sources.append(price_t.source)
        others = {k: [x for x in v if x[0] != bid["vendor"]] for k, v in priced_by.items()}
        ex, ex_est, ex_lines, ex_src, unpriced = _exclusion_allowances(scope_out, price, allow, common | (set(scope_out) - wanted), others)
        row["exclusions_usd"], row["estimated_exclusions_usd"], sources = ex, ex_est, sources + ex_src
        row["lines"] += ex_lines
        if unpriced:
            reasons.append(f"{bid['vendor']}: excluded items with no price yet: {', '.join(ITEM_NAME.get(x, x.replace('_', ' ')) for x in unpriced)}")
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
        d = deadlines_for_bid(pkg, bid, terms)
        findings += d["findings"]
        row["quote_expires"] = d["result"].get("quote_expires")
        if d["result"].get("planned_ship"):
            ship = _d(d["result"]["planned_ship"])
            delay = d["result"].get("delay_escalation_usd", 0.0)
            if delay:
                row["lines"].append(f"delay escalation while held ${delay:,.0f}")
        elif pkg.get("need_on_site"):
            ship = _ship_date(pkg, bid)
        lt = _first(terms, TermType.LEAD_TIME)
        award = _d(pkg["award_date"]) if pkg.get("award_date") else as_of
        if lt:
            arrive = award + timedelta(days=round(lt.value["max_weeks"] * 7))
            arr = {"latest": arrive.isoformat(), "lead_time": lt.summary, "from": lt.value.get("from")}
            if pkg.get("need_on_site"):
                arr["days_late"] = max(0, (arrive - _d(pkg["need_on_site"])).days)
            row["arrival"] = arr
            sources.append(lt.source)
            if ship is None:  # no need-by date: price escalation up to the vendor's own quoted shipment
                ship = arrive - timedelta(days=int(pkg.get("transit_days", 14)))
                row["ship_assumed"] = f"shipment assumed at the quoted lead time: {lt.summary}, from award {award} (about {ship})"
            late = arr.get("days_late", 0)
            if late and pkg.get("delay_cost_per_week"):
                cost = round(late / 7 * float(pkg["delay_cost_per_week"]), 0)
                row["late_cost_usd"] = cost
                row["lines"].append(f"late by {late} days at your ${float(pkg['delay_cost_per_week']):,.0f} per week = ${cost:,.0f}")
                delay += cost
        else:
            sdt = _first(terms, TermType.SHIP_DATE)
            if sdt:
                d0 = _d(sdt.value["date"])
                arrive = d0 if sdt.value.get("kind") == "delivery" else d0 + timedelta(days=int(pkg.get("transit_days", 14)))
                arr = {"latest": arrive.isoformat(), "lead_time": sdt.summary, "from": "stated date"}
                if pkg.get("need_on_site"):
                    arr["days_late"] = max(0, (arrive - _d(pkg["need_on_site"])).days)
                row["arrival"] = arr
                sources.append(sdt.source)
                if ship is None:
                    ship = arrive - timedelta(days=int(pkg.get("transit_days", 14)))
                    row["ship_assumed"] = f"shipment taken from the bid's own date: {sdt.summary}"
            else:
                row["arrival"] = None
                if pkg.get("need_on_site") and pkg.get("delay_cost_per_week") and not bid.get("vendor_ready"):
                    row.setdefault("open_costs", []).append("lateness (no delivery date stated)")
        row["delay_escalation_usd"] = delay
        er = _escalation_range(terms, price, pkg.get("index_series"), as_of, ship,
                               lookback=int(pkg.get("escalation_lookback_months", DEFAULT_LOOKBACK)))
        row["escalation"] = {k: v for k, v in er.items() if k != "sources" and not k.startswith("_")}
        curves[bid["vendor"]] = (price + ex + loss_total + delay, price, er.get("_curve"), er.get("series"),
                                 er.get("months_ahead", 0), er.get("_lookback"))
        sources += er.get("sources", [])
        row["unpriced"] = [f"excluded {ITEM_NAME.get(x, x.replace('_', ' '))}" for x in unpriced] + row.pop("open_costs", [])
        if two_prices:
            row["unpriced"].insert(0, "which price is binding")
        if alt_sets:
            row["unpriced"].insert(0, "which product set the price covers")
        if er.get("p50") is None:
            reasons.append(f"{bid['vendor']}: escalation not priced ({er['note']})")
            row["unpriced"].append("price escalation")
        if _first(terms, TermType.TARIFF_PASS_THROUGH):
            t = _first(terms, TermType.TARIFF_PASS_THROUGH)
            o = _first(terms, TermType.ORIGIN)
            per10 = round(price * 0.10, 0)
            country = (o.value.get("country") if o else None)
            if country and country != "US":
                where = (f"It ships from {o.value['place']} ({country}), so the whole order is imported: each 10 points of new duty "
                         f"would add about ${per10:,.0f}.")
            elif country == "US":
                where = (f"It ships from {o.value['place']} (US), so only imported components are exposed: each 10 points of new duty "
                         f"on them adds up to ${per10:,.0f} if every part were imported, and less in practice.")
            else:
                where = f"The bid does not say where the goods come from: each 10 points of new duty would add up to ${per10:,.0f}."
            findings.append(Finding(code="tariff_pass_through", severity="warning", money_usd=per10,
                                    message=f"{bid['vendor']}: new tariffs or duties pass to you. {where} Not added to the true cost: "
                                            f"tariff rates are set by governments and cannot be forecast honestly. Ask for a firm price "
                                            f"that includes duties, or a cap.",
                                    sources=[t.source] + ([o.source] if o else [])))
            row["tariff_per_10pct_usd"] = per10
        fixed = price + ex + loss_total + delay
        row["true_cost"] = {k: round(fixed + (er.get(k) or 0.0), 0) for k in ("p10", "p50", "p90")}
        rows.append(row)
    _price_outliers(rows, findings, reasons)
    for what in ("lead time", "quote validity", "warranty"):
        has = [v for v in stated if stated[v][what]]
        lacks = [v for v in stated if not stated[v][what]]
        if len(has) >= 2 and lacks:
            findings.append(Finding(code="silent_where_others_state", severity="warning",
                message=f"{_and(lacks)} {'do' if len(lacks) > 1 else 'does'} not state a {what}; {_and(has)} {'do' if len(has) > 1 else 'does'}. "
                        f"Not assumed: ask {_and(lacks)} for it in writing before comparing."))
            reasons.append(f"{_and(lacks)}: no {what} stated, unlike the other bids")
    ranked = [r["vendor"] for r in rows]
    without = [v for v in ranked if tax_ex.get(v)]
    silent = [v for v in ranked if not tax_ex.get(v)]
    if without and silent:
        findings.append(Finding(code="tax_basis_differs", severity="warning",
            message=f"{_and(without)} {'say' if len(without) > 1 else 'says'} tax is not included in the price; {_and(silent)} "
                    f"{'do' if len(silent) > 1 else 'does'} not say so, and may include it. Compare on the same tax basis: confirm "
                    f"whether each total includes tax before awarding."))
        reasons.append("Bids may be on different tax bases")
    rows.sort(key=lambda r: r["true_cost"]["p50"])
    if not rows:  # nothing could be priced (no price found, or prices not in US dollars): say so, rank nothing
        why = "; ".join(f"{v}: {not_priced_why.get(v, 'no price found')}" for v in no_price)
        findings.insert(0, Finding(code="nothing_to_rank", severity="critical",
                                   message=f"No bid could be priced, so nothing is ranked ({why}). The terms read from each bid are "
                                           f"listed with their sources; a person compares the prices."))
        return Envelope(specialist="level_true_cost",
                        result={"package": package_id, "currency": pkg_cur, "as_of": as_of.isoformat(), "ranking": [], "breaking_point": None,
                                "recommended": None, "provisional": {}, "too_close_to_call": False, "ranking_withheld": True,
                                "what_if": None, "not_compared": no_price, "not_compared_why": not_priced_why,
                                "assumptions": pkg.get("assumptions", []), "requires_approval": True},
                        findings=findings, sources=sources, confidence=0.3, needs_human=True, run=run_info,
                        review_reasons=reasons + ["An award is always approved by a person"])
    what_if = _what_if(rows, curves)
    incomplete = [r for r in rows if r.get("unpriced")]
    if (incomplete and len(rows) >= 2) or (no_price and rows):
        prov = _provisional(rows, no_price, pkg.get("award_date"), not_priced_why)
        what = "; ".join(f"{r['vendor']}: {', '.join(r['unpriced'])}" for r in incomplete)
        if prov["settled"]:
            # Every unknown can only add cost to bids that already trail: the order cannot change. Say so, and go on to rank.
            findings.insert(0, Finding(code="unknowns_cannot_change_award", severity="info",
                message=f"Some costs are not priced yet ({what}), but none of them can change the award: {prov['message']}"))
        else:
            findings.insert(0, Finding(code="provisional_award", severity="warning",
                message=prov["message"], money_usd=prov.get("margin_usd")))
            findings.insert(1, Finding(code="cannot_rank_yet", severity="critical",
                message=f"Not a final ranking: some costs that could change the order are not priced yet ({what}). The figures "
                        f"below are lower bounds. Supply them (need-by date, allowances or index) and run again, or have a person decide."))
            reasons.append("Ranking withheld: unpriced costs could change the order")
            return Envelope(specialist="level_true_cost",
                            result={"package": package_id, "currency": pkg_cur, "as_of": as_of.isoformat(), "ranking": rows, "breaking_point": None,
                                    "recommended": None, "provisional": prov, "too_close_to_call": False, "ranking_withheld": True,
                                    "what_if": what_if,
                                    "not_compared": no_price, "not_compared_why": not_priced_why,
                                    "assumptions": pkg.get("assumptions", []), "requires_approval": True},
                            findings=findings, sources=sources, confidence=0.4, needs_human=True, run=run_info,
                            review_reasons=reasons + ["An award is always approved by a person"])
    cheapest_paper = min(rows, key=lambda r: r["bid_price"])["vendor"] if rows else None
    if rows and rows[0]["vendor"] != cheapest_paper:
        gap = next(r for r in rows if r["vendor"] == cheapest_paper)["true_cost"]["p50"] - rows[0]["true_cost"]["p50"]
        findings.insert(0, Finding(code="cheapest_on_paper_is_not_cheapest", severity="critical", money_usd=round(gap, 0),
                                   message=f"{cheapest_paper} is cheapest on paper, but {rows[0]['vendor']} is cheaper by ${gap:,.0f} once the fine print is priced (median scenario)."))
    too_close, close_why, bp = False, [], None
    if len(rows) >= 2:
        a, b = rows[0], rows[1]
        gap = b["true_cost"]["p50"] - a["true_cost"]["p50"]
        bp = _breaking_point(rows[:2], curves)
        # 1. Index risk: both bids move with the same index, so compare them scenario by scenario.
        if bp:
            share_a = bp["share_cheaper"][a["vendor"]]
            if share_a < INDEX_CONFIDENCE:
                close_why.append(f"index movement decides it: {a['vendor']} is cheaper in only {share_a:.0%} of index scenarios")
        else:
            spread = min(a["true_cost"]["p90"] - a["true_cost"]["p10"], b["true_cost"]["p90"] - b["true_cost"]["p10"])
            if gap <= 0.25 * spread:
                close_why.append("the gap is inside the escalation range")
        # 2. Estimates: excluded scope is priced from buyer allowances, which are estimates, not quotes.
        flips = [(gap / x["estimated_exclusions_usd"], x) for x in (a, b) if x.get("estimated_exclusions_usd")]
        if flips:
            need, who = min(flips, key=lambda t: t[0])
            bp_est = {"vendor": who["vendor"], "allowances_usd": round(who["estimated_exclusions_usd"], 0), "error_to_flip": round(need, 3)}
            if bp:
                bp["allowance_flip"] = bp_est
            if need < ALLOWANCE_TOLERANCE:
                direction = "too high" if who is b else "too low"
                items = [ln.split(" allowance")[0].split(" $")[0].replace("startup_commissioning", "start-up").replace("_", " ")
                         for ln in who["lines"] if " allowance" in ln or "as an estimate" in ln]
                bp_est["items"] = items
                close_why.append(f"that lead disappears if our ${who['estimated_exclusions_usd']:,.0f} estimate for {who['vendor']}'s excluded "
                                 f"{_and(items) or 'scope'} is {need:.0%} {direction}")
        # 3. Rounding: practically identical.
        if gap < 0.005 * a["bid_price"]:
            close_why.append("the bids are within 0.5% of each other")
        if close_why:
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
            est_only = all("estimate for" in w for w in close_why)
            action = (f"Get firm prices for {bp_est['vendor']}'s {_and(bp_est.get('items') or ['excluded scope'])} before awarding; that settles it."
                      if est_only else "Cost alone does not separate them; decide on terms.")
            reasons.append(f"Too close to call on cost: {'; '.join(close_why)}")
            findings.insert(0, Finding(code="too_close_to_call", severity="warning", money_usd=round(gap, 0),
                                       message=f"{a['vendor']} leads {b['vendor']} by ${gap:,.0f} at the median, but {'; and '.join(close_why)}. {action}"))
    if bp and bp.get("message"):
        at = 1 if findings and findings[0].code in ("too_close_to_call", "cheapest_on_paper_is_not_cheapest") else 0
        findings.insert(at, Finding(code="breaking_point", severity="info", message=bp["message"],
                                    sources=[s for s in sources if s.kind == "index"][:1]))
    conf = (0.8 if not reasons else 0.6) if not too_close else 0.5
    return Envelope(specialist="level_true_cost",
                    result={"package": package_id, "currency": pkg_cur, "as_of": as_of.isoformat(), "ranking": rows,
                            "breaking_point": {k: v for k, v in (bp or {}).items() if k != "message"} or None,
                            "recommended": rows[0]["vendor"] if len(rows) >= 2 and not too_close else None,
                            "single_quote": len(rows) == 1,
                            "not_compared": no_price, "not_compared_why": not_priced_why,
                            "too_close_to_call": too_close,
                            "what_if": what_if,
                            "assumptions": pkg.get("assumptions", []),
                            "requires_approval": True},
                    findings=findings, sources=sources, confidence=conf, needs_human=bool(reasons) or True, run=run_info,
                    review_reasons=reasons + ["An award is always approved by a person"])


# ---------------------------------------------------------------- 6. negotiation_brief
def negotiation_brief(project_path: str, package_id: str, use_llm: bool | None = None) -> Envelope:
    """What to ask each vendor for before signing, what each ask is worth, which concession changes the award, draft
    letters and an action calendar. Built on level_true_cost."""
    from fineprint import negotiate as ng
    base = Path(project_path).parent
    proj = json.loads(Path(project_path).read_text())
    pkg = next(p for p in proj["packages"] if p["id"] == package_id)
    lv = level_true_cost(project_path, package_id, use_llm=use_llm)
    terms = {b["vendor"]: [t for t in (Term(**x) for x in read_terms(str(base / b["file"]), use_llm=use_llm).result["terms"])
                           if t.extracted_by != "llm"] for b in pkg["bids"]}
    award = _d(pkg["award_date"]) if pkg.get("award_date") else None
    need = _d(pkg["need_on_site"]) if pkg.get("need_on_site") else None
    env = ng.brief(lv, terms, award, need)
    env.result["calendar_ics"] = ng.calendar(lv, award, need, proj.get("project") or proj.get("name") or "Bid award")
    env.result["level"] = {"recommended": lv.result.get("recommended"), "provisional": lv.result.get("provisional"),
                           "ranking_withheld": lv.result.get("ranking_withheld")}
    return env


# ---------------------------------------------------------------- 5. check_scope
STATUS_WORDS = {"excluded": "excluded", "priced_separately": "excluded, priced separately", "buyer_task": "buyer's responsibility",
                "not_needed": "not offered (vendor says not needed)", "included": "included", "not_mentioned": "not mentioned"}


def bid_scope(path: str) -> list[dict]:
    """Scope statements of one bid, each with a verified quote. A statement whose quote is not found is dropped."""
    from fineprint.docs import locate
    from fineprint.extract.scope import scope_items
    doc = load(path)
    out = []
    for x in scope_items(doc):
        if locate(doc, x["quote"]) is None:
            continue
        out.append({**x, "source": Source(kind="document", ref=doc.name, page=x["page"], line=x["line"], quote=x["quote"])})
    return out


def check_scope(paths: list[str], checklist: list[str] | None = None, vendors: list[str] | None = None) -> Envelope:
    """What each bid leaves out, side by side, with the words that say so.

    With a scope checklist, every checklist line gets a status for every bid. Without one, the rows are every item any
    bid mentions. 'Not mentioned' is never filled in: the bid is silent, so the vendor is asked.
    """
    from fineprint.extract.scope import category, match_checklist
    names = vendors or [re.sub(r"[_\-]+", " ", Path(p).stem).strip().title() for p in paths]
    bids = []
    for name, p in zip(names, paths):
        items = bid_scope(p)
        if not any(x["key"] == "freight" for x in items):
            # The delivery term settles freight when the bid's own words do not: FCA/EXW factory means the buyer pays it.
            fr = _first([Term(**t) for t in read_terms(p, use_llm=False).result["terms"]], TermType.FREIGHT_TERM)
            if fr:
                buyer = fr.value.get("freight_payer") == "buyer" if "freight_payer" in fr.value else fr.value.get("incoterm") in FCA_LIKE
                items.append({"status": "buyer_task" if buyer else "included", "item": "freight", "key": "freight", "label": "freight",
                              "cost": True, "page": fr.source.page, "line": fr.source.line, "quote": fr.source.quote, "source": fr.source,
                              "note": f"from the delivery term ({fr.value.get('incoterm') or fr.value.get('text', '')})", "also": []})
        bids.append({"vendor": name, "file": Path(p).name, "doc": load(p), "items": items})
    if checklist:
        rows_wanted = list(dict.fromkeys(checklist))
    else:  # every item any bid states, excluded first
        seen = {}
        for b in bids:
            for x in b["items"]:
                if x["status"] != "included":
                    seen.setdefault(x["label"], None)
        rows_wanted = list(seen)
    matrix, findings, sources, reasons = [], [], [], []
    for want in rows_wanted:
        row = {"item": want, "bids": {}}
        for b in bids:
            cell = match_checklist([x for x in b["items"]], b["doc"], [want])[0]
            if not checklist:  # rows came from the bids' own wording: match on the item's category, not loose words
                key = category(want)[0] if category(want) else None
                hit = next((x for x in b["items"] if (x["key"] == key if key else x["label"] == want)), None)
                if hit:
                    cell = {"item": want, "status": hit["status"], "page": hit["page"], "line": hit["line"], "quote": hit["quote"], "note": hit.get("note")}
            row["bids"][b["vendor"]] = {k: cell[k] for k in ("status", "page", "line", "quote", "note")}
            if cell["quote"]:
                sources.append(Source(kind="document", ref=b["file"], page=cell["page"], line=cell["line"], quote=cell["quote"]))
        statuses = {v["status"] for v in row["bids"].values()}
        out = {"excluded", "priced_separately", "buyer_task", "not_needed"}
        if len(bids) >= 2 and statuses & out and len({s in out for s in statuses}) > 1:
            inside = [v for v, c in row["bids"].items() if c["status"] == "included"]
            outside = [v for v, c in row["bids"].items() if c["status"] in out]
            silent = [v for v, c in row["bids"].items() if c["status"] == "not_mentioned"]
            msg = f"{want}: {_and(outside)} {'leave' if len(outside) > 1 else 'leaves'} it out"
            if inside:
                msg += f"; {_and(inside)} {'include' if len(inside) > 1 else 'includes'} it"
            if silent:
                msg += f"; {_and(silent)} {'do' if len(silent) > 1 else 'does'} not say"
            findings.append(Finding(code="scope_gap", severity="warning", message=msg + ". Price the gap before comparing totals.",
                                    sources=[Source(kind="document", ref=next(b["file"] for b in bids if b["vendor"] == v),
                                                    page=row["bids"][v]["page"], line=row["bids"][v]["line"], quote=row["bids"][v]["quote"])
                                             for v in outside + inside]))
        row["differs"] = len(bids) >= 2 and len(statuses) > 1
        matrix.append(row)
    for b in bids:
        for x in b["items"]:
            if x["status"] == "not_needed":
                findings.append(Finding(code="item_not_offered", severity="warning",
                                        message=f"{b['vendor']}: does not offer \"{x['item']}\" and says it is not needed. An engineer should confirm.",
                                        sources=[x["source"]]))
                reasons.append(f"{b['vendor']}: vendor says an item is not needed ({x['item']}); engineer to confirm")
            if x["key"] in ("bonds", "samples", "alternate") and x["status"] != "included":
                findings.append(Finding(code="requirement_not_offered", severity="warning",
                                        message=f"{b['vendor']}: {x['item']} not provided. Check it against the RFP's requirements.",
                                        sources=[x["source"]]))
    silent = [(r["item"], v) for r in matrix for v, c in r["bids"].items() if c["status"] == "not_mentioned"]
    if silent:
        reasons.append("Not mentioned in the bid (ask the vendor): " + "; ".join(f"{v}: {i}" for i, v in silent[:12])
                       + (" ..." if len(silent) > 12 else ""))
    common = [r["item"] for r in matrix if len(bids) >= 2 and all(c["status"] in ("excluded", "priced_separately", "buyer_task")
                                                                   for c in r["bids"].values())]
    if common:
        findings.append(Finding(code="excluded_by_every_bid", severity="info",
                                message=f"Every bid leaves out {_and(common)}: it does not change the order, but budget it separately."))
    conf = 0.85 if not silent else 0.65
    return Envelope(specialist="check_scope",
                    result={"bids": [{"vendor": b["vendor"], "file": b["file"],
                                      "items": [{k: v for k, v in x.items() if k not in ("source", "cost")} for x in b["items"]]} for b in bids],
                            "matrix": matrix, "checklist_given": bool(checklist), "excluded_by_every_bid": common,
                            "statuses": STATUS_WORDS},
                    findings=findings, sources=sources, confidence=conf, needs_human=bool(reasons or silent),
                    review_reasons=reasons, run={"model": None, "cost_usd": 0.0})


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
