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
    for c in r.get("conflicts", []):
        k, o = c["kept"], c["other"]
        where = lambda t: f"p.{t.source.page}" + (" (standard terms)" if t.standard_terms else "")  # noqa: E731
        if c["kind"] == "override":
            findings.append(Finding(code="proposal_overrides_standard_terms", severity="info",
                message=f"{c['type'].replace('_', ' ')}: the proposal says '{k.summary}' ({where(k)}); the attached standard terms say "
                        f"'{o.summary}' ({where(o)}) but apply only unless the offer says otherwise. Using the proposal; confirm it in the order.",
                sources=[k.source, o.source]))
        else:
            findings.append(Finding(code="conflicting_terms", severity="warning",
                message=f"The document states {c['type'].replace('_', ' ')} two ways: '{k.summary}' ({where(k)}) and '{o.summary}' ({where(o)}). "
                        f"Neither is assumed: get the vendor to confirm in writing.",
                sources=[k.source, o.source]))
            reasons.append(f"Contradiction in the document: {c['type'].replace('_', ' ')}")
    for h in r.get("placeholders", []):
        findings.append(Finding(code="unfilled_placeholder", severity="warning",
                                message=f"Unfilled template text on p.{h['page']}: \"{h['text'][:100]}\". Ask the vendor to complete it.",
                                sources=[Source(kind="document", ref=doc.name, page=h["page"], line=h["line"], quote=h["text"])]))
        reasons.append(f"Unfilled placeholder on p.{h['page']}")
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
                        else f"{-left} days ago ({q['expires']}); it has already lapsed")
            findings.append(Finding(code="quote_expires_before_award", severity="critical", due=q["expires"], days=q["days_after_expiry"],
                                    message=f"{bid['vendor']}: quote expires {when}, {q['days_after_expiry']} days before the planned award on {pkg['award_date']}. Price and slot can be withdrawn; accept or get a written extension before it lapses.",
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
    if fr and (fr.value.get("freight_payer") == "buyer" if "freight_payer" in fr.value else fr.value["incoterm"] in FCA_LIKE):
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
        return {"basis": basis, "p10": None, "p50": None, "p90": None, "note": "no official index matched; needs a person"}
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
        out["message"] = (f"Breaking point: none. {win} stays cheaper whatever the {sid} index does between -30% and +80% "
                          f"before shipment.")
        return out
    above = a["vendor"] if diff(cross + 1) > 0 else b["vendor"]
    below = b["vendor"] if above == a["vendor"] else a["vendor"]
    out["cheaper_above"], out["cheaper_below"] = above, below
    out["message"] = (f"Breaking point: if the official {sid} index rises more than {cross:.1f}% between {s.months[-1]} and shipment, "
                      f"{above} is cheaper; below that, {below} is. Across {len(sims):,} scenarios from the index's own history, "
                      f"{a['vendor']} is cheaper in {pa}% and {b['vendor']} in {pb}%.")
    return out


EQUIPMENT_INDEX = [  # (words in the quotes, official index, what it measures)
    (r"switchgear|switchboard|circuit breaker|motor control cent|\bmcc\b|panelboard", "WPU1175",
     "BLS PPI WPU1175 (switchgear, switchboard, industrial controls)"),
    (r"transformer", "PCU335311335311", "BLS PPI PCU335311335311 (power and specialty transformers)"),
]


def quick_project(files: list[str], need_by: str | None = None, award_by: str | None = None, energize: str | None = None,
                  index: str | None = None, allowances: dict | None = None, as_of: str | None = None,
                  vendors: list[str] | None = None, workdir: str | None = None) -> tuple[str, str]:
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
        assumptions.append("No need-by date given: escalation on prices that can move is NOT priced, and hold limits, storage and "
                           "warranty-versus-energization checks are skipped. Use --need-by YYYY-MM-DD.")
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


def level_true_cost(project_path: str, package_id: str, use_llm: bool | None = None) -> Envelope:
    base = Path(project_path).parent
    proj = json.loads(Path(project_path).read_text())
    pkg = dict(next(p for p in proj["packages"] if p["id"] == package_id))
    as_of = _d(proj.get("as_of", date.today().isoformat()))
    pkg["_as_of"] = as_of.isoformat()
    rows, findings, reasons, sources = [], [], [], []
    curves: dict = {}
    for bid in pkg["bids"]:
        env = read_terms(str(base / bid["file"]), use_llm=use_llm)
        terms = [Term(**t) for t in env.result["terms"]]
        terms = [t for t in terms if t.extracted_by != "llm"]  # model-only readings are shown for review, never priced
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
        d = deadlines_for_bid(pkg, bid, terms)
        findings += d["findings"]
        if d["result"].get("planned_ship"):
            ship = _d(d["result"]["planned_ship"])
            delay = d["result"].get("delay_escalation_usd", 0.0)
            if delay:
                row["lines"].append(f"delay escalation while held ${delay:,.0f}")
        elif pkg.get("need_on_site"):
            ship = _ship_date(pkg, bid)
        row["delay_escalation_usd"] = delay
        er = _escalation_range(terms, price, pkg.get("index_series"), as_of, ship,
                               lookback=int(pkg.get("escalation_lookback_months", DEFAULT_LOOKBACK)))
        row["escalation"] = {k: v for k, v in er.items() if k != "sources" and not k.startswith("_")}
        curves[bid["vendor"]] = (price + ex + loss_total + delay, price, er.get("_curve"), er.get("series"),
                                 er.get("months_ahead", 0), er.get("_lookback"))
        sources += er.get("sources", [])
        row["unpriced"] = [f"excluded {x.replace('_', ' ')}" for x in unpriced]
        if er.get("p50") is None:
            reasons.append(f"{bid['vendor']}: escalation not priced ({er['note']})")
            row["unpriced"].append("price escalation")
        if _first(terms, TermType.TARIFF_PASS_THROUGH):
            t = _first(terms, TermType.TARIFF_PASS_THROUGH)
            findings.append(Finding(code="tariff_pass_through", severity="warning",
                                    message=f"{bid['vendor']}: tariff or duty increases pass to you; not priced (tariff rates change too often to forecast honestly).",
                                    sources=[t.source]))
        fixed = price + ex + loss_total + delay
        row["true_cost"] = {k: round(fixed + (er.get(k) or 0.0), 0) for k in ("p10", "p50", "p90")}
        rows.append(row)
    rows.sort(key=lambda r: r["true_cost"]["p50"])
    incomplete = [r for r in rows if r.get("unpriced")]
    if incomplete and len(rows) >= 2:
        what = "; ".join(f"{r['vendor']}: {', '.join(r['unpriced'])}" for r in incomplete)
        findings.insert(0, Finding(code="cannot_rank_yet", severity="critical",
            message=f"Not ranked: some costs that could change the order are not priced yet ({what}). The figures below are "
                    f"lower bounds. Supply them (need-by date, allowances or index) and run again, or have a person decide."))
        reasons.append("Ranking withheld: unpriced costs could change the order")
        conf = 0.3
        return Envelope(specialist="level_true_cost",
                        result={"package": package_id, "as_of": as_of.isoformat(), "ranking": rows, "breaking_point": None,
                                "recommended": None, "too_close_to_call": False, "ranking_withheld": True,
                                "assumptions": pkg.get("assumptions", []), "requires_approval": True},
                        findings=findings, sources=sources, confidence=conf, needs_human=True,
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
        flips = [(gap / x["exclusions_usd"], x) for x in (a, b) if x.get("exclusions_usd")]
        if flips:
            need, who = min(flips, key=lambda t: t[0])
            bp_est = {"vendor": who["vendor"], "allowances_usd": round(who["exclusions_usd"], 0), "error_to_flip": round(need, 3)}
            if bp:
                bp["allowance_flip"] = bp_est
            if need < ALLOWANCE_TOLERANCE:
                direction = "too high" if who is b else "too low"
                items = [ln.split(" allowance")[0].replace("startup_commissioning", "start-up").replace("_", " ")
                         for ln in who["lines"] if " allowance" in ln]
                bp_est["items"] = items
                close_why.append(f"that lead disappears if our ${who['exclusions_usd']:,.0f} estimate for {who['vendor']}'s excluded "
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
                    result={"package": package_id, "as_of": as_of.isoformat(), "ranking": rows,
                            "breaking_point": {k: v for k, v in (bp or {}).items() if k != "message"} or None,
                            "recommended": rows[0]["vendor"] if len(rows) >= 2 and not too_close else None,
                            "single_quote": len(rows) == 1,
                            "too_close_to_call": too_close,
                            "assumptions": pkg.get("assumptions", []),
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
