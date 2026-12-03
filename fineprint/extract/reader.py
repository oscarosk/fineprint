"""Combine rule and LLM extraction, verify every quote, de-duplicate, and report what is missing."""
from __future__ import annotations

import time

from fineprint.docs import Document, locate, placeholder_lines, standard_terms_start, suspicious_lines
from fineprint.extract import llm, rules
from fineprint.schema import Term, TermType

CORE = [TermType.QUOTE_VALIDITY, TermType.PRICE_BASIS, TermType.WARRANTY, TermType.FREIGHT_TERM,
        TermType.PAYMENT_TERMS, TermType.LIABILITY_CAP, TermType.LIQUIDATED_DAMAGES]
SINGLE = {TermType.QUOTE_VALIDITY, TermType.PRICE_BASIS, TermType.WARRANTY, TermType.HOLD_LIMIT,
          TermType.DELAY_ESCALATION, TermType.BID_PRICE, TermType.QUOTE_DATE, TermType.LIABILITY_CAP,
          TermType.FREIGHT_TERM, TermType.ESCALATION_INDEX, TermType.HOLD_LIMIT}
BASIS_RANK = {"index_linked": 3, "seller_revisable": 2, "price_at_shipment": 2, "firm": 1}


def read(doc: Document, use_llm: bool | None = None) -> dict:
    t0 = time.time()
    found = rules.extract(doc)
    run = {"rules": True, "llm": False, "model": None, "cost_usd": 0.0}
    if use_llm is None:
        use_llm = llm.available()
    if use_llm:
        extra, info = llm.extract(doc)
        run.update(llm=not info.get("error"), model=info["model"], cost_usd=info["cost_usd"], llm_dropped_unverified=info["dropped_unverified"],
                   llm_seconds=info.get("seconds"), llm_tokens=[info.get("input_tokens"), info.get("output_tokens")], llm_error=info.get("error"))
        have = {t.type for t in found}
        found += [t for t in extra if t.type not in have or t.type not in SINGLE]
    verified = [t for t in found if t.source.quote and locate(doc, t.source.quote)]
    # Proposal pages beat attached standard terms, and a clause that applies only "unless otherwise stated in the offer"
    # is a fallback. Prices never come from standard terms (they hold thresholds and examples, not the quoted price).
    st = standard_terms_start(doc)
    for t in verified:
        t.standard_terms = bool(st and t.source.page >= st)
    verified = [t for t in verified if not (t.type == TermType.BID_PRICE and t.standard_terms)]
    verified.sort(key=lambda t: (t.standard_terms or t.default_clause, t.source.page, t.source.line))
    conflicts = _conflicts(verified)
    terms: list[Term] = []
    for t in verified:
        if t.type in SINGLE and any(x.type == t.type for x in terms):
            prev = next(x for x in terms if x.type == t.type)
            if t.type == TermType.PRICE_BASIS and BASIS_RANK.get(t.value.get("basis"), 0) > BASIS_RANK.get(prev.value.get("basis"), 0):
                terms[terms.index(prev)] = t  # keep the most consequential price basis
            continue
        if any(x.type == t.type and x.value == t.value for x in terms):
            continue
        terms.append(t)
    missing = [c.value for c in CORE if not any(t.type == c for t in terms)]
    flags = [{"page": p, "line": ln, "text": tx} for p, ln, tx in suspicious_lines(doc)]
    run["seconds"] = round(time.time() - t0, 3)
    holes = [{"page": p, "line": ln, "text": tx} for p, ln, tx in placeholder_lines(doc, st)]
    return {"document": doc.name, "terms": terms, "missing": missing, "injection_flags": flags, "run": run,
            "conflicts": conflicts, "placeholders": holes, "standard_terms_from_page": st}


def _norm(t: Term):
    v = t.value
    if t.type == TermType.QUOTE_VALIDITY:
        return ("expires", v["expires"]) if "expires" in v else ("days", v.get("days"))
    if t.type == TermType.FREIGHT_TERM:
        return v.get("freight_payer") or v.get("incoterm")
    if t.type == TermType.BID_PRICE:
        return round(float(v.get("amount", 0)), 2)
    if t.type == TermType.PAYMENT_TERMS:
        return v.get("net_days")
    if t.type == TermType.WARRANTY:
        return (v.get("from_install_months"), v.get("from_shipment_months"))
    if t.type == TermType.LEAD_TIME:
        return (v.get("min_weeks"), v.get("max_weeks"), v.get("from"))
    if t.type in (TermType.HOLD_LIMIT,):
        return v.get("months")
    if t.type == TermType.LIQUIDATED_DAMAGES:
        return v.get("present")
    return None


CONFLICT_TYPES = [TermType.QUOTE_VALIDITY, TermType.FREIGHT_TERM, TermType.BID_PRICE, TermType.PAYMENT_TERMS,
                  TermType.WARRANTY, TermType.LEAD_TIME, TermType.HOLD_LIMIT, TermType.LIQUIDATED_DAMAGES]


def _conflicts(ordered: list[Term]) -> list[dict]:
    """Where a document states one term two ways.

    'override': the proposal says one thing and the attached standard terms (or a clause that applies only 'unless otherwise
    stated') say another. The proposal value is used, and the difference is shown.
    'conflict': two statements with equal standing disagree. Nothing is picked: a person must confirm.
    """
    out: list[dict] = []
    for typ in CONFLICT_TYPES:
        cands = [t for t in ordered if t.type == typ and _norm(t) is not None]
        if typ == TermType.PAYMENT_TERMS:
            cands = [t for t in cands if "net_days" in t.value]
        if len(cands) < 2:
            continue
        kept = cands[0]
        seen = {_norm(kept)}
        for other in cands[1:]:
            n = _norm(other)
            if n in seen:
                continue
            seen.add(n)
            fallback = other.standard_terms or other.default_clause
            kind = "override" if fallback and not (kept.standard_terms or kept.default_clause) else "conflict"
            out.append({"kind": kind, "type": typ.value, "kept": kept, "other": other})
    # freight stated as included in one place and excluded in another
    inc = next((t for t in ordered if t.type == TermType.FREIGHT_TERM and t.value.get("freight_included") and not t.standard_terms), None)
    exc = next((t for t in ordered if t.type == TermType.EXCLUSION and not t.standard_terms
                and set(t.value.get("items", [])) & {"freight", "shipping"}), None)
    if inc and exc:
        out.append({"kind": "conflict", "type": "freight_included_vs_excluded", "kept": inc, "other": exc})
    return out
