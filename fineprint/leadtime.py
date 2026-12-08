"""forecast_lead_time: how long will this equipment really take to arrive, and how sure can we be?

For each bid it puts the vendor's own quoted lead time (read with page, line and quote, and when it starts: order,
approved drawings, receipt of a clear PO) next to the public market range for that kind of equipment (Wood Mackenzie
surveys, contractor slot data and supplier lead-time tables, each with its source and date, in
fineprint/data/lead_times.json), and gives a planning range:

- P10: the vendor's earliest quoted week;
- P50: the vendor's latest quoted week;
- P90: the top of the public market range when the quote is shorter than the market and the bid does not back its
  date with liquidated damages; otherwise the vendor's latest week.

These are planning points, not fitted probabilities: there is no delivery history behind them, and the answer says
so. With an award date (and, when the clock starts at approved drawings, the weeks you allow for approval), each point
becomes an arrival date, checked against the need-by date. A quote shorter than every public reference is flagged:
ask the vendor to confirm the slot in writing. Equipment it cannot place in a category gets no market range: it says
so rather than borrowing one.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

from fineprint.docs import load
from fineprint.schema import Envelope, Finding, Source

REF = json.loads((Path(__file__).parent / "data" / "lead_times.json").read_text(encoding="utf-8"))
KW = re.compile(r"\b(\d{1,2},?\d{3}|\d{2,4})\s*(?:kwe?|ekw)\b", re.I)


def _kw(text: str) -> float | None:
    vals = [float(m.group(1).replace(",", "")) for m in KW.finditer(text)]
    vals = [v for v in vals if 10 <= v <= 5000]
    return max(vals) if vals else None


def categorise(text: str) -> tuple[str | None, Source | None, float | None]:
    """The equipment category a bid is for. The equipment the bid names most often decides the family (a switchgear
    quote that mentions a pad-mount transformer is still switchgear); size words (kV, MVA, kW) then pick the class."""
    head = text[:30000]
    count = {"transformer": len(re.findall(r"transformer", head, re.I)),
             "switchgear": len(re.findall(r"switchgear|switchboard|load[- ]?break switch|metal[- ](?:clad|enclosed)|\bswitch(?:es)?\b", head, re.I)),
             "generator": len(re.findall(r"generator|genset|gen[- ]set", head, re.I)),
             "breaker": len(re.findall(r"circuit breaker", head, re.I))}
    fam = max(count, key=count.get)
    if count[fam] == 0:
        return None, None, None
    C = REF["categories"]
    if fam == "generator":
        kw = _kw(head)
        if kw is None:
            return "generator_unknown_size", None, None
        return ("generator_large" if kw > 1000 else "generator_small"), None, kw
    if fam == "transformer":
        return ("power_transformer" if re.search(C["power_transformer"]["match"], head, re.I) else "distribution_transformer"), None, None
    if fam == "breaker" and re.search(C["hv_breaker"]["match"], head, re.I):
        return "hv_breaker", None, None
    if re.search(C["mv_switchgear"]["match"], head, re.I) or re.search(r"\b(?:5|15|25|27|35|38)\s*kV\b", head):
        return "mv_switchgear", None, None
    return "lv_switchgear", None, None


def _kv(text: str) -> float | None:
    vals = [float(x) for x in re.findall(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*kV\b", text, re.I)]
    vals = [v for v in vals if 2.4 <= v <= 38]
    return max(vals) if vals else None


def _range(cat: str, kw: float | None, kv: float | None = None) -> dict | None:
    c = REF["categories"].get(cat)
    if not c:
        return None
    refs = c["refs"]
    if kv is not None and any("kv" in r for r in refs):
        refs = [r for r in refs if "kv" in r and r["kv"][0] <= kv <= r["kv"][1]] or refs
    if kw is not None:
        sized = [r for r in refs if "kw" in r and r["kw"][0] <= kw <= r["kw"][1] + 99]
        refs = sized or refs
    lows = [r["low"] for r in refs if "low" in r] + [r["avg"] for r in refs if "avg" in r]
    highs = [r["high"] for r in refs if "high" in r] + [r["avg"] for r in refs if "avg" in r]
    return {"category": cat, "label": c["label"], "low": min(lows), "high": max(highs), "refs": refs}


def _wk(a: float, b: float) -> str:
    return f"{a:g}" if a == b else f"{a:g}-{b:g}"


def _first(terms, kind):
    return next((t for t in terms if t["type"] == kind), None)


def forecast_lead_time(document_paths: list[str], vendors: list[str] | None = None, award_date: str | None = None,
                       need_by: str | None = None, approval_weeks: float | None = None,
                       transit_weeks: float | None = None, category: str | None = None) -> Envelope:
    from fineprint.specialists import read_terms
    names = vendors or [Path(p).stem.replace("_", " ").title() for p in document_paths]
    award = date.fromisoformat(award_date) if award_date else None
    need = date.fromisoformat(need_by) if need_by else None
    findings: list[Finding] = []
    sources: list[Source] = []
    rows: dict[str, dict] = {}
    decided = 0
    if not category:  # one package, one kind of equipment: read the category from every bid together
        package_text = "\n".join(load(p).text[:30000] for p in document_paths)
        pcat, _, pkw = categorise(package_text)
        pkv = _kv(package_text)
    else:
        pcat, pkw, pkv = category, None, None
    for name, path in zip(names, document_paths):
        doc = load(path)
        env = read_terms(path, use_llm=False)
        terms = env.result.get("terms", [])
        lt = _first(terms, "lead_time")
        cat, kw = pcat, (_kw(doc.text[:30000]) or pkw) if pcat and pcat.startswith("generator") else None
        if cat == "generator_unknown_size" and kw is not None:
            cat = "generator_large" if kw > 1000 else "generator_small"
        mkt = _range(cat, kw, pkv) if cat else None
        ld = _first(terms, "liquidated_damages")
        ld_backed = bool(ld and ld["value"].get("present") is not False and not ld["value"].get("refused")
                         and (ld["value"].get("present") or ld["value"].get("rate_pct") or ld["value"].get("amount_per_day")))
        row: dict = {"category": mkt["label"] if mkt else (cat or "not recognised"), "market": None, "quoted": None,
                     "weeks": None, "arrival": None, "late_at": None}
        if mkt:
            row["market"] = {"low_weeks": mkt["low"], "high_weeks": mkt["high"],
                             "sources": [{"what": r["what"], "source": r["source"], "url": r["url"]} for r in mkt["refs"]]}
            sources += [Source(kind="method", ref="public lead-time reference", detail=r["what"], url=r["url"]) for r in mkt["refs"]]
        ship = _first(terms, "ship_date")
        if not lt and ship and ship["value"].get("date") and award:
            wks = round((date.fromisoformat(ship["value"]["date"]) - award).days / 7, 1)
            if wks > 0:
                lt = {"value": {"min_weeks": wks, "max_weeks": wks, "from": f"award (stated ship date {ship['value']['date']})"},
                      "source": ship["source"]}
        if not lt:
            row["status"] = "no lead time in the bid"
            findings.append(Finding(code="lead_time_not_quoted", severity="warning",
                                    message=f"{name}: the bid states no lead time. Ask for one in writing"
                                            + (f"; the public market range for {mkt['label']} is {mkt['low']}-{mkt['high']} weeks." if mkt else ".")))
            rows[name] = row
            continue
        src = Source(**lt["source"])
        sources.append(src)
        qmin, qmax = float(lt["value"].get("min_weeks") or lt["value"].get("max_weeks")), float(lt["value"].get("max_weeks") or lt["value"].get("min_weeks"))
        basis = lt["value"].get("from") or "not stated"
        row["quoted"] = {"min_weeks": qmin, "max_weeks": qmax, "starts": basis, "source": src.model_dump(mode="json")}
        qd = _first(terms, "quote_date")
        if mkt and qd and qd["value"].get("date") and date.fromisoformat(qd["value"]["date"]) < date(2025, 1, 1):
            row["market_note"] = (f"The bid is dated {qd['value']['date']}; the market references are from 2025-2026, "
                                  "when lead times were different. Compare with care.")
            findings.append(Finding(code="references_newer_than_bid", severity="info", sources=[Source(**qd["source"])],
                                    message=f"{name}: {row['market_note']}"))
        p10, p50, p90, why90 = qmin, qmax, qmax, "the vendor's latest quoted week"
        if mkt and qmax < mkt["low"]:
            row["status"] = "shorter than every public reference"
            findings.append(Finding(code="lead_time_below_market", severity="warning", sources=[src],
                                    message=f"{name}: quotes {_wk(qmin, qmax)} weeks, shorter than every public reference for "
                                            f"{mkt['label']} ({mkt['low']}-{mkt['high']} weeks). It may be a held slot or stock, or "
                                            f"optimistic: ask {name} to confirm the slot and ship date in writing"
                                            + ("" if ld_backed else ", ideally backed by liquidated damages") + "."))
            if not ld_backed:
                p90, why90 = float(mkt["high"]), "the top of the public market range (the quote is shorter than the market and not backed by liquidated damages)"
        elif mkt and qmin > mkt["high"]:
            row["status"] = "longer than every public reference"
            findings.append(Finding(code="lead_time_above_market", severity="info", sources=[src],
                                    message=f"{name}: quotes {_wk(qmin, qmax)} weeks, longer than the public references for "
                                            f"{mkt['label']} ({mkt['low']}-{mkt['high']} weeks). Ask whether an earlier slot is available."))
        else:
            row["status"] = "within the public market range" if mkt else "no public market range for this equipment"
        row["weeks"] = {"p10": p10, "p50": p50, "p90": p90, "p90_is": why90,
                        "note": "planning points, not fitted probabilities: no delivery history is behind them"}
        decided += 1
        if award:
            start = award
            lag = 0.0
            if re.search(r"drawing|approv|submittal|release", basis, re.I):
                lag = approval_weeks if approval_weeks is not None else 0.0
                if approval_weeks is None:
                    findings.append(Finding(code="approval_time_not_given", severity="info", sources=[src],
                                            message=f"{name}: the lead time starts at {basis}, so arrival depends on how long drawing approval "
                                                    f"takes. No approval time was given, so the dates below start the clock at award (the earliest case)."))
            t = float(transit_weeks or 0)
            row["arrival"] = {k: (start + timedelta(weeks=v + lag + t)).isoformat() for k, v in (("p10", p10), ("p50", p50), ("p90", p90))}
            row["arrival"]["assumes"] = (f"award {award.isoformat()}" + (f", {lag:g} weeks for drawing approval" if lag else "")
                                         + (f", {t:g} weeks transit" if t else ", transit not added"))
            if need:
                late = [k for k in ("p10", "p50", "p90") if date.fromisoformat(row["arrival"][k]) > need]
                row["late_at"] = late[0] if late else None
                if late:
                    weeks_late = (date.fromisoformat(row["arrival"][late[0]]) - need).days / 7
                    sev = "critical" if late[0] in ("p10", "p50") else "warning"
                    findings.append(Finding(code="arrival_after_need_by", severity=sev, sources=[src],
                                            message=f"{name}: at its {('earliest', 'latest quoted', 'market-adjusted')[('p10', 'p50', 'p90').index(late[0])]} "
                                                    f"lead time the equipment arrives {row['arrival'][late[0]]}, {weeks_late:.0f} weeks after the "
                                                    f"need-by date {need.isoformat()}."
                                                    + (" Even the vendor's own earliest date is late." if late[0] == "p10" else "")))
        rows[name] = row
    order = {"critical": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order[f.severity])
    reasons = [f.message for f in findings if f.severity == "critical"]
    if any(r["category"] == "not recognised" for r in rows.values()):
        reasons.append("Equipment category not recognised for some bids: no market range used for them")
    return Envelope(specialist="forecast_lead_time",
                    result={"bids": rows, "award_date": award_date, "need_by": need_by,
                            "method": "P10 = vendor's earliest quoted week; P50 = vendor's latest quoted week; P90 = top of the public market range "
                                      "when the quote is shorter than the market and not backed by liquidated damages, else the vendor's latest week. "
                                      "Planning points, not fitted probabilities.",
                            "references_compiled": "2026-12-08 (fineprint/data/lead_times.json)"},
                    findings=findings, sources=sources[:120], confidence=round(0.7 * decided / max(1, len(rows)), 2),
                    needs_human=bool(reasons), review_reasons=reasons)
