"""Deterministic patterns for the commercial terms that appear in equipment quotes and terms of sale.

Patterns were written against the published terms of sale of major electrical manufacturers
(ABB, Eaton, Schneider Electric) and common bid language. They never invent a value: each match
returns the exact line it came from.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from fineprint.docs import Document
from fineprint.schema import Source, Term, TermType

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "twenty-four": 24,
         "thirty": 30, "thirty-six": 36, "forty-five": 45, "sixty": 60, "ninety": 90}
NUM = r"(\d{1,3}(?:\.\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"
PAREN = r"(?:\s*\(\d{1,3}\))?"


def _fz(word: str) -> str:
    """Regex for a word that PDF text extraction may have broken with stray spaces ('ship ment', 'invoic e')."""
    return r"\s?".join(re.escape(c) for c in word)


EVENTS = {"installation": "installation", "install": "installation", "commissioning": "commissioning", "startup": "start-up",
          "start-up": "start-up", "energization": "energization", "energisation": "energization",
          "initial operation": "initial operation", "first use": "first use", "shipment": "shipment", "delivery": "delivery"}
EVENT_RE = "(" + "|".join(_fz(e) for e in sorted(EVENTS, key=len, reverse=True)) + ")"


def _n(s: str) -> float:
    s = s.lower()
    return float(WORDS[s]) if s in WORDS else float(s)


def _src(doc: Document, page: int, line: int, text: str) -> Source:
    return Source(kind="document", ref=doc.name, page=page, line=line, quote=text.strip())


def _sentences(doc: Document):
    """Yield (page, line, sentence) with sentences that may wrap across lines within a page."""
    for p in doc.pages:
        buf, start = "", None
        for i, line in enumerate(p.lines, start=1):
            if not line.strip():
                if buf:
                    yield p.number, start, buf.strip()
                buf, start = "", None
                continue
            if _LABEL.match(line) and buf.strip():  # a "Label: value" line starts a new sentence
                yield p.number, start, buf.strip()
                buf, start = "", None
            if start is None:
                start = i
            buf += " " + line.strip()
            if _LABEL.match(line) and not re.search(r"[,(]\s*$", line):  # and ends one
                yield p.number, start, buf.strip()
                buf, start = "", None
                continue
            while _END.search(buf):
                cut = _END.search(buf).end()
                yield p.number, start, buf[:cut].strip()
                buf, start = buf[cut:], i
        if buf.strip():
            yield p.number, start, buf.strip()


_LABEL = re.compile(r"^\s*[-*]?\s*\**[A-Za-z][A-Za-z0-9 /()&'-]{1,40}\**\s*:\s*\S")
_END = re.compile(r"(?<!\bU\.S)(?<!\b[A-Z])(?<!\bNo)(?<!\be\.g)(?<!\bi\.e)(?<!\bInc)(?<!\bCo)(?<!\bvs)"
                  r"(?<!\bMfg)(?<!\bCorp)(?<!\bLtd)(?<!\bLLC)(?<!\bBros)(?<!\bDept)(?<!\bSt)(?<!\bArt)(?<!\bSec)[.;](\s|$)")


def _parse_date(s: str) -> date | None:
    s = s.strip().rstrip(".,")
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


DATE_RE = r"(\d{4}-\d{2}-\d{2}|[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}|\d{1,2} [A-Z][a-z]{2,8} \d{4}|\d{1,2}/\d{1,2}/\d{4})"
MONEY_RE = r"(?:US\$|USD\s?|\$|INR\s?|Rs\.?\s?|₹)\s?([\d,]+(?:\.\d+)?)"


# Words that PDF text extraction often splits with a stray space ("cos t", "PURCH ASE", "ship ment"). Matching runs on
# a repaired copy of each sentence; the citation always quotes the original text, so verification is unaffected.
HEAL_VOCAB = {
    "agreement", "applicable", "buyer", "cancellation", "charges", "commissioning", "contract", "cost", "costs", "damages",
    "date", "delivery", "duties", "energization", "expense", "first", "installation", "invoice", "liability", "liable",
    "liquidated", "maintenance", "month", "months", "operation", "payment", "penalty", "price", "prices", "product",
    "products", "purchase", "purchaser", "quotation", "risk", "seller", "shipment", "storage", "store", "tariff",
    "tariffs", "taxes", "warranty", "warrants", "year", "years",
}


def _heal(text: str) -> str:
    out, toks, i = [], text.split(" "), 0
    while i < len(toks):
        a = toks[i]
        if i + 1 < len(toks):
            b = toks[i + 1]
            core = re.sub(r"^[^A-Za-z]+|[^A-Za-z]+$", "", a + b).lower()
            if (re.fullmatch(r"[^\sA-Za-z]?[A-Za-z]+", a) and re.fullmatch(r"[A-Za-z]+[^\sA-Za-z]{0,3}", b)
                    and core in HEAL_VOCAB and a.strip("([\"'").lower() not in HEAL_VOCAB | {"a", "i", "of", "or", "to", "in", "at", "on", "an", "as", "is"}):
                out.append(a + b)
                i += 2
                continue
        out.append(a)
        i += 1
    return " ".join(out)


def extract(doc: Document) -> list[Term]:
    terms: list[Term] = []
    current = {"healed": None, "original": None}

    def add(t, value, summary, page, line, sent, conf):
        quote = current["original"] if sent == current["healed"] else sent
        terms.append(Term(type=t, value=value, summary=summary, source=_src(doc, page, line, quote), confidence=conf))

    sents = list(_sentences(doc))
    for i, (page, line, s) in enumerate(sents):
        original = s
        s = _heal(s)
        current["healed"], current["original"] = s, original
        low = s.lower()
        nxt = sents[i + 1][2] if i + 1 < len(sents) and sents[i + 1][0] == page else ""

        m = re.search(r"(?:quot(?:e|ation)|proposal)(?: date)?\s*(?:date|dated|issued)?\s*[:\-]?\s*" + DATE_RE, s, re.I)
        if m and ("date" in low[: m.end()] or "dated" in low):
            d = _parse_date(m.group(1))
            if d:
                add(TermType.QUOTE_DATE, {"date": d.isoformat()}, f"Quote dated {d}", page, line, s, 0.9)

        m = re.search(r"(?:valid|expire[sd]?|open for acceptance)\D{0,40}?" + NUM + PAREN + r"\s*(?:calendar\s+)?days", s, re.I)
        if m and re.search(r"quot|proposal|offer|price", low):
            days = int(_n(m.group(1)))
            add(TermType.QUOTE_VALIDITY, {"days": days}, f"Quote valid {days} days", page, line, s, 0.9)

        if re.search(r"price[s]?\s+(?:in effect|prevailing)\s+at\s+(?:the\s+)?(?:time|date)\s+of\s+shipment|pricing in effect as of the shipment date", low):
            add(TermType.PRICE_BASIS, {"basis": "price_at_shipment"}, "Price set at time of shipment, not at order", page, line, s, 0.9)
        elif re.search(r"(?:may|can) be revised .{0,60}prior to (?:delivery|shipment)|subject to change without notice|reasonable estimate of .{0,30}cost increase", low):
            add(TermType.PRICE_BASIS, {"basis": "seller_revisable"}, "Seller may revise the price before delivery", page, line, s, 0.85)
        elif re.search(r"\bfirm\b.{0,40}\b(?:price|pricing)|(?:price|prices|pricing) (?:is|are) firm", low) and "provided" not in low[:20]:
            fm = re.search(r"firm .{0,30}?" + NUM + PAREN + r"\s*(days|months)", s, re.I)
            val = {"basis": "firm"}
            if fm:
                val["firm_for"] = {"amount": _n(fm.group(1)), "unit": fm.group(2).lower()}
            add(TermType.PRICE_BASIS, val, "Firm price" + (f" for {int(val['firm_for']['amount'])} {val['firm_for']['unit']}" if fm else ""), page, line, s, 0.75)

        if re.search(r"(?:adjust|escalat)\w*.{0,120}(?:producer price index|\bppi\b|\bWPU[0-9A-Z]+|\bPCU[0-9A-Z]+|price index)", s, re.I):
            ctx = (s + " " + nxt).strip() if re.search(r"adjust|exceed|cap|maximum", nxt, re.I) else s
            val = {"index_text": ctx}
            sid = re.search(r"\b(WPU[0-9A-Z]{2,10}|PCU[0-9A-Z]{6,14})\b", s)
            if sid:
                val["series_id"] = sid.group(1)
            sh = re.search(r"(\d{1,3})\s*%\s*(?:of the (?:contract |purchase )?price|of the price)?\s*(?:is|shall be)?\s*(?:subject to|adjustable|eligible)", s, re.I)
            if sh:
                val["adjustable_share"] = int(sh.group(1)) / 100
            cap = re.search(r"(?:cap(?:ped)?|maximum|not (?:to )?exceed)\D{0,20}(\d{1,2}(?:\.\d+)?)\s*%", ctx, re.I)
            if cap:
                val["cap_pct"] = float(cap.group(1))
            db = re.search(r"(?:deadband|threshold|exceeds?)\D{0,20}(?:±|\+/-)?\s*(\d{1,2}(?:\.\d+)?)\s*%", ctx, re.I)
            if db:
                val["deadband_pct"] = float(db.group(1))
            base = re.search(r"base (?:index|month)[^.]{0,40}?((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}|\d{4}-\d{2})", s, re.I)
            if base:
                val["base_month_text"] = base.group(1)
            add(TermType.ESCALATION_INDEX, val, "Index-linked price adjustment", page, line, ctx, 0.8)
            add(TermType.PRICE_BASIS, {"basis": "index_linked"}, "Price adjusts with an official index", page, line, s, 0.8)

        m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%\s*per month(?: or fraction thereof)?.{0,80}?(?:maximum|up to)(?: a maximum)? of\s*" + NUM + PAREN + r"\s*months", s, re.I)
        if m:
            add(TermType.DELAY_ESCALATION, {"pct_per_month": float(m.group(1)), "max_months": _n(m.group(2)),
                                            "fraction_rounds_up": "fraction" in low},
                f"Price rises {m.group(1)}% per month of buyer-caused delay (max {int(_n(m.group(2)))} months)", page, line, s, 0.9)

        if re.search(r"tariff|dut(?:y|ies)", low) and re.search(r"increase|adjust|pass|reimburse|added|buyer|purchaser", low):
            add(TermType.TARIFF_PASS_THROUGH, {"present": True}, "Tariff or duty changes can be passed to the buyer", page, line, s, 0.75)

        if re.search(r"(?:price|prices|quotation)[^.]{0,30}(?:do|does) not include[^.]{0,250}\btax|(?:price|prices)[^.]{0,20}\bexclude[s]?\b[^.]{0,150}\btax|exclusive of[^.]{0,20}tax|taxes (?:are )?(?:extra|excluded)", low):
            add(TermType.TAXES_EXCLUDED, {"excluded": True}, "Taxes are not included in the price", page, line, s, 0.85)

        m = re.search(r"\b(F\.?O\.?B\.?|FCA|EXW|Ex[- ]?Works|DAP|DDP|CIF|CPT)\b[^.;]{0,60}", s)
        if m and not re.search(r"freight prepaid and allowed|delivered to (?:the )?(?:job ?)?site", low):
            add(TermType.FREIGHT_TERM, {"incoterm": m.group(1).upper().replace(".", "").replace(" ", ""), "text": m.group(0).strip()},
                f"Delivery term {m.group(1).upper()}: freight and risk may sit with the buyer", page, line, s, 0.8)

        wm = list(re.finditer(NUM + PAREN + r"\s*(months?|years?)\s+(?:from|after)\s+(?:the\s+)?(?:" + _fz("date") + r"\s+of\s+)?(?:the\s+)?"
                              + EVENT_RE, s, re.I))
        prv = sents[i - 1][2].lower() if i > 0 and sents[i - 1][0] == page else ""
        if wm and ("warrant" in low or "warrant" in prv):
            rule = {"whichever": "later" if re.search(r"\blater\b", low) else "first"}
            for w in wm:
                ev = EVENTS.get(re.sub(r"\s+", " ", w.group(3).lower()).replace("ship ment", "shipment"), None) or \
                     EVENTS.get(re.sub(r"\s", "", w.group(3).lower()), w.group(3).lower())
                key = "from_shipment_months" if ev in ("shipment", "delivery") else "from_install_months"
                rule[key] = _n(w.group(1)) * (12 if w.group(2).lower().startswith("year") else 1)
                if key == "from_install_months":
                    rule["install_event"] = ev
            add(TermType.WARRANTY, rule, "Warranty: " + ", ".join(f"{int(v)} months {k.replace('from_','from ').replace('_months','')}" for k, v in rule.items() if k.endswith("_months")) + f", whichever {rule['whichever']}", page, line, s, 0.9)

        m = re.search(r"held|hold", low) and re.search(r"beyond\s+" + NUM + PAREN + r"\s*months?.{0,80}(?:termination|cancel)", s, re.I)
        if m:
            add(TermType.HOLD_LIMIT, {"months": _n(m.group(1))}, f"Orders held beyond {int(_n(m.group(1)))} months are treated as buyer cancellation", page, line, s, 0.9)

        party = r"(?:buyer|purchaser|customer)"
        if (re.search(r"stor(?:e|es|ed|age)\b[^.]{0,160}(?:cost|risk|account|expense)[^.]{0,40}\b" + party, low)
                or re.search(r"stor(?:e|es|ed|age)\b[^.]{0,160}\b" + party + r"['’]?s? (?:sole )?(?:cost|risk|account|expense)", low)
                or re.search(party + r"['’]?s? (?:sole )?(?:cost|risk|account|expense)[^.]{0,60}stor", low)
                or re.search(r"held for (?:the )?" + party + r"[^.]{0,80}(?:risk|cost|expense)[^.]{0,40}" + party, low)) \
                and re.search(r"risk", low) and re.search(r"cost|expense|account|charge|rent|fee", low):
            add(TermType.STORAGE_RISK, {"buyer_pays_and_bears_risk": True}, "If shipment is held, storage is at the buyer's cost and risk", page, line, s, 0.85)

        # Liquidated damages / delay penalties. A refusal ("not acceptable or binding", "in no event ... penalty clauses",
        # "not liable for ... liquidated") means the buyer has NO delay remedy. Only an explicit undertaking to pay counts as
        # present. A mention with no clear polarity is left out rather than guessed.
        ld_trigger = ("liquidated damage" in low or "penalty clause" in low
                      or re.search(r"\bliquidated\b[^.]{0,160}\bdamages\b", low)
                      or re.search(r"penalt(?:y|ies)[^.]{0,80}(?:deliver|ship|schedule|late|delay|completion)", low))
        if ld_trigger:
            refuses = re.search(r"\bno liquidated|not (?:be )?(?:liable|subject|acceptable|binding|responsible|agree)|"
                                r"in no event|neither party|(?:shall|will|does) not (?:pay|be|agree)|\bdisclaim|\bexcluded\b", low)
            rate = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of [^.]{0,30})?per (week|day|month)", s, re.I)
            agrees = rate or re.search(r"(?:shall|will) pay (?:as )?liquidated damages|liquidated damages (?:of|at|equal to|in the amount)", low)
            if refuses and not rate:
                add(TermType.LIQUIDATED_DAMAGES, {"present": False}, "No liquidated damages or delay penalties: the seller refuses them", page, line, s, 0.85)
            elif agrees:
                v = {"present": True}
                if rate:
                    v.update({"rate_pct": float(rate.group(1)), "per": rate.group(2).lower()})
                capm = re.search(r"(?:maximum|cap(?:ped)?|not to exceed|limited to)\D{0,20}(\d{1,3}(?:\.\d+)?)\s*%", s, re.I)
                if capm:
                    v["cap_pct"] = float(capm.group(1))
                add(TermType.LIQUIDATED_DAMAGES, v, "Liquidated damages for late delivery" + (f": {v.get('rate_pct')}% per {v.get('per')}" if rate else "") + (f", capped at {v['cap_pct']}%" if capm else ""), page, line, s, 0.8)

        if re.search(r"liabilit", low) and (re.search(r"(?:shall not|not to|in no (?:case|event)) .{0,30}exceed|limited to", low)
                                            or re.search(r"liabilit[^.]{0,250}\b(?:is|shall be|will be) (?:the )?(?:actual )?(?:purchase|contract|order) price", low)):
            v = {"cap": "contract_price" if re.search(r"(?:purchase order|contract|order)?\s*price", low) else "other"}
            pc = re.search(r"(\d{1,3})\s*%\s*of", s)
            if pc:
                v["cap_pct_of_price"] = int(pc.group(1))
            add(TermType.LIABILITY_CAP, v, "Seller's total liability is capped" + (" at the order price" if v["cap"] == "contract_price" else ""), page, line, s, 0.8)

        m = (re.search(r"\bnet\s*(?:cash[^.]{0,80}?)?" + NUM + PAREN + r"\s*(?:days)?\b", s, re.I)
             or re.search(NUM + PAREN + r"\s*days?\s+(?:from|after|of)\s+(?:the\s+)?(?:" + _fz("date") + r"\s+of\s+(?:the\s+)?)?" + _fz("invoice"), s, re.I))
        if m and re.search(r"payment|invoic|terms", low) and not re.search(r"late|past due|overdue|interest", low[:max(0, m.start())]):
            d = int(_n(m.group(1)))
            if 0 < d <= 180:
                add(TermType.PAYMENT_TERMS, {"net_days": d}, f"Payment net {d} days", page, line, s, 0.85)
        for pm in re.finditer(r"(\d{1,3})\s*%\s*(?:with|at|upon|on)\s+(order|purchase order|approval|drawing approval|shipment|delivery|commissioning|release)", s, re.I):
            add(TermType.PAYMENT_TERMS, {"milestone_pct": int(pm.group(1)), "milestone": pm.group(2).lower()},
                f"{pm.group(1)}% due at {pm.group(2).lower()}", page, line, s, 0.8)

        for key, pat in (("no_load", r"no[- ]load loss(?:es)?"), ("load", r"(?<!no-)(?<!no )\bload loss(?:es)?"), ("auxiliary", r"auxiliary loss(?:es)?")):
            lm = re.search(pat + r".{0,60}?\b([\d,]+(?:\.\d+)?)\s*kW\b", s, re.I)
            if lm:
                add(TermType.GUARANTEED_LOSSES, {"kind": key, "kw": float(lm.group(1).replace(",", ""))},
                    f"Guaranteed {key.replace('_', '-')} losses {lm.group(1)} kW", page, line, s, 0.85)

        m = re.search(r"(?:total|lump[- ]sum|bid|quoted|contract)\s+price[^0-9$₹]{0,25}" + MONEY_RE, s, re.I)
        if m:
            cur = "INR" if re.search(r"INR|Rs|₹", m.group(0)) else "USD"
            add(TermType.BID_PRICE, {"amount": float(m.group(1).replace(",", "")), "currency": cur},
                f"Bid price {cur} {m.group(1)}", page, line, s, 0.9)

        if re.search(r"\b(?:excluded|not included|excludes|by others|not part of this (?:quote|proposal))\b", low) and not re.search(r"tax", low):
            parts = [x for x in re.split(r"[,;]", low) if not (re.search(r"\bincluded\b", x) and "not included" not in x)]
            items = re.findall(r"(freight|shipping|rigging|off-?loading|unloading|start-?up|commissioning|installation|field (?:service|testing)|spare parts|training|storage)", " ".join(parts))
            if items:
                add(TermType.EXCLUSION, {"items": sorted(set(items))}, "Not included: " + ", ".join(sorted(set(items))), page, line, s, 0.8)
    return terms
