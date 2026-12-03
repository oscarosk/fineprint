"""Combine rule and LLM extraction, verify every quote, de-duplicate, and report what is missing."""
from __future__ import annotations

import time

from fineprint.docs import Document, locate, suspicious_lines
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
    return {"document": doc.name, "terms": terms, "missing": missing, "injection_flags": flags, "run": run}
