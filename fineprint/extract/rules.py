"""Deterministic patterns for the commercial terms that appear in equipment quotes and terms of sale.

Patterns were written against the published terms of sale of major electrical manufacturers
(ABB, Eaton, Schneider Electric) and common bid language. They never invent a value: each match
returns the exact line it came from.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from fineprint.docs import DEFAULT_CLAUSE, Document
from fineprint.schema import Source, Term, TermType

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "twenty-four": 24,
         "thirty": 30, "thirty-six": 36, "forty-five": 45, "sixty": 60, "ninety": 90}
_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_TEENS = {"eleven": 11, "thirteen": 13, "fourteen": 14, "sixteen": 16, "seventeen": 17, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
WORDS.update(_TEENS)
WORDS.update(_TENS)
for _t, _tv in _TENS.items():
    for _u, _uv in _UNITS.items():
        WORDS[f"{_t}-{_u}"] = _tv + _uv
NUM = r"(\d{1,3}(?:\.\d+)?|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"
PAREN = r"(?:\s*\(\d{1,3}\))?"


def _fz(word: str) -> str:
    """Regex for a word that PDF text extraction may have broken with stray spaces ('ship ment', 'invoic e')."""
    return r"\s?".join(re.escape(c) for c in word)


EVENTS = {"installation": "installation", "install": "installation", "commissioning": "commissioning", "startup": "start-up",
          "start-up": "start-up", "energization": "energization", "energisation": "energization",
          "initial operation": "initial operation", "first use": "first use", "shipment": "shipment", "delivery": "delivery",
          "supply": "shipment", "dispatch": "shipment"}
EVENT_RE = "(" + "|".join(_fz(e) for e in sorted(EVENTS, key=len, reverse=True)) + ")"


def milestone_label(text: str) -> str | None:
    """One vocabulary for payment milestones, used for rule and model readings alike."""
    t = (text or "").strip().lower()
    if re.search(r"^(?:advance|down ?payment|deposit|downpayment)|^(?:with|on|at|upon) (?:the )?(?:receipt of )?(?:the )?(?:initial )?(?:purchase )?order|"
                 r"^on order|^(?:order|purchase order|po)\b|advance with (?:the )?(?:purchase )?order", t):
        return "order"
    if re.search(r"^(?:upon|on|at|with) (?:the )?(?:approval )?drawing|^(?:on|upon) (?:receipt of )?(?:approval )?drawings|^(?:approval )?drawings?\b", t):
        return "drawings"
    if re.search(r"^(?:on|upon) (?:receipt|reciept) of (?:core|steel|material)|^materials?\b", t):
        return "materials"
    if re.search(r"^(?:on|upon|at) (?:completion of )?(?:fat|factory|test)|^(?:fat|factory acceptance|testing)\b", t):
        return "testing"
    if re.search(r"^(?:invoiced )?(?:at|upon|on|with)? ?(?:the time of )?(?:shipment|ship\b)|^(?:at|upon|on) (?:readiness|ready) (?:for|to) ship|^shipment\b", t):
        return "shipment"
    if re.search(r"^(?:net \d+ days )?(?:at|upon|on|after)? ?delivery|^delivery\b", t):
        return "delivery"
    if re.search(r"^(?:at|upon|on) (?:commission|start)|^commissioning\b", t):
        return "commissioning"
    return None


def lead_basis(text: str) -> str:
    t = (text or "").lower()
    return "drawing approval" if "drawing" in t or "approv" in t else "order acknowledgement" if "acknowledg" in t else "order"


def _n(s: str) -> float:
    s = s.lower()
    return float(WORDS[s]) if s in WORDS else float(s)


def _src(doc: Document, page: int, line: int, text: str) -> Source:
    return Source(kind="document", ref=doc.name, page=page, line=line, quote=text.strip())


def _sentences(doc: Document):
    """Yield (page, line, sentence) with sentences that may wrap across lines within a page. Spreadsheet rows stand alone."""
    if getattr(doc, "kind", "text") == "table":
        for p in doc.pages:
            for i, line in enumerate(p.lines, start=1):
                if line.strip():
                    yield p.number, i, line.strip()
        return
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
            if _LABEL.match(line) and not re.search(r"(?:[,(\-–]|\b(?:after|before|from|to|of|and|or|the|than|exceed|with|by|in|for|per|at|on|a|an|"
                                                    r"not|plus|including|excluding|within|until|upon))\s*$", line, re.I):  # and ends one, unless it wraps
                yield p.number, start, buf.strip()
                buf, start = "", None
                continue
            while _END.search(buf):
                cut = _END.search(buf).end()
                yield p.number, start, buf[:cut].strip()
                buf = buf[cut:]
                start = i if buf.strip() else None  # nothing left on this line: the next sentence starts on its own line
        if buf.strip():
            yield p.number, start, buf.strip()


_LABEL = re.compile(r"^\s*[-*]?\s*\**[A-Za-z][A-Za-z0-9 /()&'-]{1,40}\**\s*:\s*\S")
_END = re.compile(r"(?<!\bU\.S)(?<!\b[A-Z])(?<!\bNo)(?<!\be\.g)(?<!\bi\.e)(?<!\bInc)(?<!\bCo)(?<!\bvs)"
                  r"(?<!\bMfg)(?<!\bCorp)(?<!\bLtd)(?<!\bLLC)(?<!\bBros)(?<!\bDept)(?<!\bSt)(?<!\bArt)(?<!\bSec)(?<!\bRs)(?<!\bNos)(?<!\bapprox)[.;](\s|$)")


US_STATES = r"\b(?:A[LKZR]|C[AOT]|DE|FL|GA|HI|I[DLNA]|K[SY]|LA|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[TA]|W[AVIY])\b"


def _country(place: str) -> str | None:
    p = place.strip()
    if re.search(r"\b(?:USA|U\.S\.A?|United States)\b|" + US_STATES + r"|Pennsylvania|Ohio|Texas|California|Idaho|Michigan|"
                 r"Carolina|Georgia|Tennessee|Wisconsin|Illinois|Indiana|Missouri|Kentucky|Alabama|Virginia|New York", p):
        return "US"
    for pat, c in ((r"Mexico|Monterrey|Juarez|Querétaro|Queretaro|Saltillo", "MX"), (r"Canada|Ontario|Quebec|Québec", "CA"),
                   (r"China|Shanghai|Jiangsu|Shenzhen", "CN"), (r"India", "IN"), (r"Korea", "KR"), (r"Germany", "DE"),
                   (r"Brazil", "BR"), (r"Turkey|Türkiye", "TR"), (r"Vietnam|Viet Nam", "VN"), (r"Italy", "IT"), (r"Spain", "ES")):
        if re.search(pat, p, re.I):
            return c
    return None


def _placelike(v: str) -> bool:
    """'Charleroi, Pennsylvania, USA' or 'POCATELLO, ID USA' yes; 'or repair, or to an agreed freight forwarder' no."""
    words = re.findall(r"[A-Za-z][A-Za-z.']*", v)
    return bool(words) and len(words) <= 6 and (bool(_country(v)) or all(w[0].isupper() or w.lower() in ("of", "de", "la") for w in words))


def origin_from_table(doc: Document) -> list[tuple[int, int, str, str]]:
    """Origin given as a table row whose value sits on the next line(s): 'Point of / Origin / POCATELLO, ID USA'."""
    out = []
    for p in doc.pages:
        ls = [ln.strip() for ln in p.lines]
        for i in range(len(ls)):
            label = ls[i] if re.search(r"(?:point of origin|country of origin|manufacturing location|place of manufacture)\s*:?$", ls[i], re.I) else None
            j = i + 1
            if not label and i + 1 < len(ls) and re.search(r"point of$", ls[i], re.I) and re.match(r"origin\s*:?$", ls[i + 1], re.I):
                label, j = ls[i] + " " + ls[i + 1], i + 2
            if label:
                while j < len(ls) and not ls[j]:
                    j += 1
                if j < len(ls) and _placelike(ls[j]) and len(ls[j]) <= 40:
                    out.append((p.number, i + 1, ls[j], " ".join(x for x in ls[i:j + 1] if x)))
    return out


_DAYFIRST = {"on": False}  # set per document: Indian quotes write 02-12-2026 for 2 December


def dayfirst_doc(text: str) -> bool:
    """Indian documents (rupees, GST, lakh/crore) write dates day first."""
    return bool(re.search(r"\bINR\b|\bRs\.?\s?\d|₹|\bGST\b|\blakhs?\b|\bcrores?\b|\bIEEMA\b", text, re.I))


def _parse_date(s: str) -> date | None:
    s = s.strip().rstrip(".,")
    us = ("%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y")
    india = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y")
    for fmt in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%d-%b-%y", "%d-%b-%Y") + ((india + us) if _DAYFIRST["on"] else (us + india)):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


DATE_RE = r"(\d{1,2}-[A-Z][a-z]{2}-\d{2,4}\b|\d{4}-\d{2}-\d{2}|\d{1,2}[-.]\d{1,2}[-.]\d{4}|[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}|\d{1,2} [A-Z][a-z]{2,8} \d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}/\d{1,2}/\d{2}\b)"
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


def _component_lead_times(sents) -> tuple | None:
    """Lead times quoted per component ("generator: ~10-12 weeks ATS: ~20 weeks Breaker: ~50 weeks", or one component per
    line under "Estimated Shipment"). Returns the span across components, since the slowest one sets delivery."""
    rng = r"~?\s*(\d{1,3})(?:\s*(?:-|–|to)\s*(\d{1,3}))?\s*weeks?\b"
    for i, (page, line, s) in enumerate(sents):
        if not re.search(r"lead ?times?|estimated (?:shipment|delivery)|delivery schedule", s, re.I):
            continue
        block = [(page, line, s)] + [x for x in sents[i + 1:i + 6] if x[0] == page]
        found, used = [], []
        for pg, ln, x in block:
            if x is not s and not re.match(r"\s*[A-Za-z][\w ()./-]{0,40}:\s*~?\s*\d", x):
                if found:
                    break
                continue
            for m in re.finditer(r"([A-Za-z][\w ()./-]{0,40}?)\s*:\s*" + rng, x, re.I):
                found.append((float(m.group(2)), float(m.group(3) or m.group(2))))
            if found:
                used.append((pg, ln, x))
        if len(found) >= 2:
            head = s.lower()
            basis = ("drawing approval" if re.search(r"submittal|drawing", head) else "order" if re.search(r"order|aro", head) else "not stated")
            return (page, line, " ".join(x for _, _, x in used)[:400], min(a for a, _ in found), max(b for _, b in found), basis, len(found))
    return None


def extract(doc: Document) -> list[Term]:
    terms: list[Term] = []
    current = {"healed": None, "original": None}

    def add(t, value, summary, page, line, sent, conf):
        quote = current["original"] if sent == current["healed"] else sent
        terms.append(Term(type=t, value=value, summary=summary, source=_src(doc, page, line, quote), confidence=conf,
                          default_clause=bool(DEFAULT_CLAUSE.search(quote))))

    _DAYFIRST["on"] = dayfirst_doc(doc.text)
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
        elif not any(t.type == TermType.QUOTE_DATE for t in terms) and (
                (m := re.search(r"\b(?:issue|issued) date\s*[:\-]?\s*" + DATE_RE, s, re.I))
                or (m := re.match(r"\s*quot(?:e|ation)\s+(?:no\.?\s*|#\s*)?[A-Z0-9][A-Z0-9/-]{2,}\s+" + DATE_RE, s, re.I))):
            d = _parse_date(m.group(1))
            if d:
                add(TermType.QUOTE_DATE, {"date": d.isoformat()}, f"Quote dated {d}", page, line, s, 0.8)
        elif page == 1 and line <= 12 and not any(t.type == TermType.QUOTE_DATE for t in terms):
            m = (re.match(r"\s*(?:(?:date|dated)\s*[:\-]?\s*)?" + DATE_RE + r"\s*$", s, re.I)  # "Date: 02-12-2026", or a letter's date line
                 or re.search(r"(?<![\w-])(?<!ship )(?<!delivery )(?<!due )(?<!expiry )(?<!expiration )(?<!required )(?<!need )"
                              r"\bdate\s*:\s*" + DATE_RE + r"\s*$", s, re.I))  # "Quotation HG-4471   Date: November 30, 2026"
            d = _parse_date(m.group(1)) if m else None
            if d:
                add(TermType.QUOTE_DATE, {"date": d.isoformat()}, f"Quote dated {d}", page, line, s, 0.8)

        mv = re.search(r"valid from\s*:?\s*" + DATE_RE + r"\s*to\s*:?\s*" + DATE_RE, s, re.I)
        md = (mv or re.search(r"(?:validity(?: of (?:the )?(?:quote|quotation|proposal|offer))?|(?:quote|quotation|proposal|offer) (?:is )?valid (?:until|through|thru)|"
                           r"valid (?:until|through|thru)|expires? on|expiration date|expiry date|quote expires)\s*[:\-]?\s*" + DATE_RE, s, re.I))
        if md:
            dd = _parse_date(md.group(2) if mv else md.group(1))  # "Valid From: 02/25/2026 To: 03/04/2026": the second date
            if dd:
                add(TermType.QUOTE_VALIDITY, {"expires": dd.isoformat()}, f"Quote valid until {dd}", page, line, s, 0.9)
        mh = re.search(r"(?:valid for|must be (?:received|placed)[^.]{0,60}?within)\s+" + NUM + PAREN + r"\s*hours", s, re.I)
        if mh and re.search(r"quot|order", low):
            hrs = int(_n(mh.group(1)))
            add(TermType.QUOTE_VALIDITY, {"days": max(1, round(hrs / 24)), "hours": hrs}, f"Quote valid {hrs} hours", page, line, s, 0.85)
        sec = re.search(r"within\s+" + NUM + PAREN + r"\s*days\s+to\s+secure\s+(?:the\s+)?(?:rates|prices|pricing)", s, re.I)
        if sec:
            add(TermType.QUOTE_VALIDITY, {"days": int(_n(sec.group(1)))}, f"Quote valid {int(_n(sec.group(1)))} days", page, line, s, 0.8)
        m = re.search(r"(?:valid|validity|expire[sd]?|open for acceptance|good for|guaranteed for|firm for|accepted within|acceptance within)\D{0,40}?" + NUM + PAREN + r"\s*(?:calendar\s+)?days", s, re.I)
        if m and not md and (re.search(r"quot|proposal|offer|price|pricing|\bbid\b", low) or re.match(r"\s*validity\s*:", low) or re.search(r"\bvalidity\s*:\s*\d", low)):
            days = int(_n(m.group(1)))
            add(TermType.QUOTE_VALIDITY, {"days": days}, f"Quote valid {days} days", page, line, s, 0.9)

        if re.search(r"price[s]?\s+(?:in effect|prevailing)\s+at\s+(?:the\s+)?(?:time|date)\s+of\s+shipment|pricing in effect as of the shipment date|"
                     r"(?:change|update|revise|adjust)\w*\s+(?:its\s+|our\s+|the\s+)?pric\w*\s+at\s+(?:the\s+)?time\s+of\s+ship|"
                     r"subject to (?:price )?(?:change|increases?)[^.]{0,30}(?:at|through|until)\s+(?:the\s+)?time\s+of\s+shipment", low) and "pric" in low:
            add(TermType.PRICE_BASIS, {"basis": "price_at_shipment"}, "Price set at time of shipment, not at order", page, line, s, 0.9)
        elif re.search(r"(?:may|can) be revised .{0,60}prior to (?:delivery|shipment)|subject to change without notice|reasonable estimate of .{0,30}cost increase|"
                       r"prices? (?:are|is) subject to change at any time|right to (?:update|revise|change) (?:our |its |the )?pric\w*|"
                       r"(?:may|can) update this quote or pricing|pric\w*[^.]{0,60}subject to (?:the |our )?(?:attached )?(?:escalation|price adjustment) polic|"
                       r"right to adjust pric\w*|prices? invoiced[^.]{0,60}may vary", low):
            add(TermType.PRICE_BASIS, {"basis": "seller_revisable"}, "Seller may revise the price before delivery", page, line, s, 0.85)
        elif re.search(r"\bfirm\b.{0,40}\b(?:price|pricing)|(?:price|prices|pricing) (?:quoted )?(?:is|are) (?:firm|guaranteed)|"
                       r"(?:proposal|quotation|quote|offer|bid) (?:is|are) firm\b|\bno escalation\b|\bnot subject to escalation\b", low) and "provided" not in low[:20]:
            fm = re.search(r"firm .{0,30}?" + NUM + PAREN + r"\s*(days|months)", s, re.I)
            val = {"basis": "firm"}
            if fm:
                val["firm_for"] = {"amount": _n(fm.group(1)), "unit": fm.group(2).lower()}
            add(TermType.PRICE_BASIS, val, "Firm price" + (f" for {int(val['firm_for']['amount'])} {val['firm_for']['unit']}" if fm else ""), page, line, s, 0.75)

        ieema = re.search(r"\bIEEMA\b", s) and re.search(r"price variation|\bPVC\b|price adjustment", s, re.I)
        if (ieema or re.search(r"(?:adjust|escalat)\w*.{0,120}(?:producer price index|\bppi\b|\bWPU[0-9A-Z]+|\bPCU[0-9A-Z]+|price index)", s, re.I)
                or re.search(r"(?:producer price index|\bppi\b|\bWPU[0-9A-Z]+|\bPCU[0-9A-Z]+|price index|transformer index)[^.]{0,80}?\bto (?:adjust|escalat)", s, re.I)):
            ctx = (s + " " + nxt).strip() if re.search(r"adjust|exceed|cap|maximum", nxt, re.I) else s
            val = {"index_text": ctx}
            if ieema:
                val["scheme"] = "IEEMA price variation"
            sid = re.search(r"\b(WPU[0-9A-Z]{2,10}|PCU[0-9A-Z]{6,14})\b", s)
            if sid:
                val["series_id"] = sid.group(1)
            sh = re.search(r"(\d{1,3})\s*%\s*(?:of the (?:contract |purchase )?price|of the price)?\s*(?:is|shall be)?\s*(?:subject to|adjustable|eligible)", s, re.I)
            if sh:
                val["adjustable_share"] = int(sh.group(1)) / 100
            cap = re.search(r"(?:cap(?:ped)?|ceiling|maximum|not (?:to )?exceed)\D{0,20}(\d{1,2}(?:\.\d+)?)\s*%", ctx, re.I)
            if cap:
                val["cap_pct"] = float(cap.group(1))
            db = re.search(r"(?:deadband|threshold|exceeds?)\D{0,20}(?:±|\+/-)?\s*(\d{1,2}(?:\.\d+)?)\s*%", ctx, re.I)
            if db:
                val["deadband_pct"] = float(db.group(1))
            base = re.search(r"base (?:index|month)[^.]{0,40}?((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}|\d{4}-\d{2})", s, re.I)
            if base:
                val["base_month_text"] = base.group(1)
            add(TermType.ESCALATION_INDEX, val, ("IEEMA price variation clause" if ieema else "Index-linked price adjustment")
                + (f", capped at {val['cap_pct']:g}%" if val.get("cap_pct") is not None else ""), page, line, ctx, 0.8)
            add(TermType.PRICE_BASIS, {"basis": "index_linked"}, "Price adjusts with an official index", page, line, s, 0.8)

        m = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%\s*per month(?: or fraction thereof)?.{0,80}?(?:maximum|up to)(?: a maximum)? of\s*" + NUM + PAREN + r"\s*months", s, re.I)
        if m:
            add(TermType.DELAY_ESCALATION, {"pct_per_month": float(m.group(1)), "max_months": _n(m.group(2)),
                                            "fraction_rounds_up": "fraction" in low},
                f"Price rises {m.group(1)}% per month of buyer-caused delay (max {int(_n(m.group(2)))} months)", page, line, s, 0.9)

        # Lead time: "50-55 weeks from order acknowledgement", "14 months from drawing approval", "16-18 weeks ARO".
        if not re.search(r"drawings? (?:will be|are|is) (?:typically )?(?:submitted|supplied|provided)|approval drawings?\s+\d|"
                         r"instruction books|field service|notice|cancel|restock|storage|shop drawings|provide [\w\" ]{0,30}drawings", low):
            lt = (re.search(NUM + PAREN + r"\s*(?:-|–|to)\s*" + NUM + PAREN + r"\s*(weeks?|wks?\.?|months?)\s*(?:ARO|after receipt of (?:the )?(?:purchase )?order|from (?:the )?(?:receipt of )?(?:purchase )?order|from (?:the )?receipt of (?:[\w-]+ ){1,3}(?:purchase )?order|from (?:the )?(?:date of )?(?:the )?PO\b|from (?:the )?date of receipt of (?:[\w-]+ ){0,3}(?:purchase )?(?:order|PO)\b|after (?:the )?approval of (?:the )?drawings|from order acknowledg\w*|after order acknowledg\w*|from (?:the )?drawing approval|after (?:the )?(?:receipt of )?approved drawings|from (?:the )?(?:release|approval))", s, re.I)
                  or re.search(r"(?:delivery|lead) time[^.:]{0,40}?(?:from|after) (?:the )?(drawing approval|order|receipt of order|order acknowledg\w*)\s*[:\-]?\s*" + NUM + PAREN + r"\s*(weeks?|months?)", s, re.I))
            if lt:
                g = lt.groups()
                if lt.re.pattern.startswith("(?:delivery"):
                    basis_txt, lo, unit = g[0], g[1], g[2]
                    hi = lo
                else:
                    lo, hi, unit = g[0], g[1], g[2]
                    tail = s[max(0, lt.end() - 40): lt.end() + 30].lower()
                    basis_txt = ("drawing approval" if "drawing" in tail or "approv" in tail else "order acknowledgement" if "acknowledg" in tail else "order")
                f = 4.345 if unit.lower().startswith("month") else 1.0
                lo_w, hi_w = round(_n(lo) * f, 1), round(_n(hi) * f, 1)
                basis = "drawing approval" if "drawing" in basis_txt.lower() else "order acknowledgement" if "acknowledg" in basis_txt.lower() else "order"
                add(TermType.LEAD_TIME, {"min_weeks": lo_w, "max_weeks": hi_w, "from": basis},
                    f"Lead time {lo_w:g}" + (f"-{hi_w:g}" if hi_w != lo_w else "") + f" weeks from {basis}", page, line, s, 0.85)
        sd = re.search(r"(?:ready[- ]to[- ]ship|ready for shipment|ship(?:ment)? date|planned (?:ship(?:ment)?|delivery) date|"
                       r"estimated (?:ship(?:ment)?|delivery) date|deliver(?:y|ed) (?:on|by))\s*(?:date)?\s*[:\-]?\s*" + DATE_RE, s, re.I)
        if sd and not re.search(r"cancel|notice|invoice", low):
            dd = _parse_date(sd.group(1))
            if dd:
                add(TermType.SHIP_DATE, {"date": dd.isoformat(), "kind": "delivery" if "deliver" in sd.group(0).lower() else "ship"},
                    f"Ready to ship {dd}" if "deliver" not in sd.group(0).lower() else f"Delivery {dd}", page, line, s, 0.85)
        if not any(t.type == TermType.LEAD_TIME for t in terms):
            m4 = re.search(NUM + PAREN + r"\s*(weeks?|months?)\s+(?:after|from)\s+(?:the\s+)?(?:receipt of\s+)?(approved drawings|drawing approval|"
                           r"order acknowledg\w*|(?:receipt of\s+)?(?:(?:the|an?)\s+)?(?:[\w-]+\s+){0,2}?(?:purchase\s+)?order|ARO|PO)\b", s, re.I)
            if m4 and re.search(r"ship|deliver|lead|ready|readiness", low) and not re.search(r"notice|cancel|restock|storage|warrant", low):
                f = 4.345 if m4.group(2).lower().startswith("month") else 1.0
                w = round(_n(m4.group(1)) * f, 1)
                basis = lead_basis(m4.group(3))
                add(TermType.LEAD_TIME, {"min_weeks": w, "max_weeks": w, "from": basis}, f"Lead time {w:g} weeks from {basis}", page, line, s, 0.8)
        if not any(t.type == TermType.LEAD_TIME for t in terms):
            m3 = (re.search(r"(?:delivery|lead ?times?)\s*[:\-]\s*" + NUM + PAREN + r"(?:\s*(?:-|–|to)\s*" + NUM + PAREN + r")?\s*(?:weeks?|wks?)\b(?!\s+(?:from|after))", s, re.I)
                  or re.search(r"\b(\d{1,3})\s*(?:-|–)\s*(\d{1,3})\s*(?:weeks|wks?)\b\.?(?!\s+(?:after|from|notice|prior|before))", s, re.I))
            if m3 and not re.search(r"notice|cancel|restock|storage|drawing|warrant", low):
                lo_w = _n(m3.group(1))
                hi_w = _n(m3.group(2)) if m3.lastindex and m3.lastindex >= 2 and m3.group(2) else lo_w
                basis = "order" if re.search(r"\bARO\b|receipt of order", s) else "not stated"
                add(TermType.LEAD_TIME, {"min_weeks": lo_w, "max_weeks": hi_w, "from": basis},
                    f"Lead time {lo_w:g}" + (f"-{hi_w:g}" if hi_w != lo_w else "") + " weeks" + (" (start not stated)" if basis == "not stated" else " from order"),
                    page, line, s, 0.75)
        m2 = re.search(r"(?:shipment|delivery|ship)\s+(?:by|in|within)?\s*" + NUM + PAREN + r"\s*(?:-|–|to)\s*" + NUM + PAREN + r"\s*(weeks?)\s+from\s+order acknowledg", s, re.I)
        if m2 and not any(t.type == TermType.LEAD_TIME and t.source.page == page and t.source.line == line for t in terms):
            lo_w, hi_w = _n(m2.group(1)), _n(m2.group(2))
            add(TermType.LEAD_TIME, {"min_weeks": lo_w, "max_weeks": hi_w, "from": "order acknowledgement"},
                f"Lead time {lo_w:g}-{hi_w:g} weeks from order acknowledgement", page, line, s, 0.85)

        customs = re.search(r"tariff|customs|import dut|section 23[2]|section 301|\bduties\b|\bduty\b(?! (?:or|and) obligation| to\b)", low)
        legal_duty = re.search(r"duty or obligation|duty to (?:render|perform|mitigate|defend|warn)|duties,? obligations|duties and obligations|"
                               r"statement of [\w’' ]{0,20}duties", low) and not re.search(r"tariff|customs|tax", low)
        if customs and not legal_duty and re.search(r"increase|adjust|pass|reimburse|added|buyer|purchaser|exclude|not include|"
                                                    r"(?:subject to change|update|revise|change)[^.]{0,80}(?:tariff|dut)", low):
            add(TermType.TARIFF_PASS_THROUGH, {"present": True}, "Tariff or duty changes can be passed to the buyer", page, line, s, 0.75)

        om = (re.search(r"(?:point of origin|country of origin|manufacturing location|place of manufacture|shipping point|ships? from|"
                        r"manufactured (?:in|at))\s*[:\-]?\s*([A-Za-z][A-Za-z.,' ]{2,50}?)\s*(?:[.;(]|$)", s, re.I)
              or re.search(r"\b(?:FCA|EXW|FOB|Ex[- ]?Works)\s+[\w' ]{0,30}?\b(?:plant|factory|works|facility|mill)\b,?\s*([A-Z][A-Za-z ]{2,30}?)\s*(?:[.;,(]|$)", s))
        if om and _placelike(om.group(1)) and not re.search(r"unknown|no representation|shall select|identified in|is that of", low):
            add(TermType.ORIGIN, {"place": om.group(1).strip(" ,."), "country": _country(om.group(1))},
                f"Ships from {om.group(1).strip(' ,.')}", page, line, s, 0.8)

        if re.search(r"(?:price|prices|quotation)[^.]{0,30}(?:do|does) not include[^.]{0,250}\btax|(?:price|prices)[^.]{0,20}\bexclude[s]?\b[^.]{0,150}\btax|exclusive of[^.]{0,20}(?:tax|gst)|tax(?:es)?(?: and duties)? (?:are )?(?:extra|excluded)|tax(?:es)? (?:are |is )?not included|^\s*(?:sales )?tax(?:es)?\s*[:|]?\s+(?:excluded|extra|not included)\s*\.?$|excludes all applicable[^.]{0,60}tax|(?:excluding|excl\.?|plus|\+)\s*(?:the\s+)?gst|\bgst\b[^.]{0,20}(?:extra|as applicable|payable extra)", low):
            add(TermType.TAXES_EXCLUDED, {"excluded": True}, "Taxes are not included in the price", page, line, s, 0.85)

        # Delivery term. What matters to the buyer is who pays the main freight: delivered terms (DAP, DDP, CPT, CIF, FOB jobsite or
        # destination, 'prepaid and allowed') put it on the seller; FCA, EXW, FOB origin and 'prepaid and add' put it on the buyer.
        # Cancellation schedules ('based on EXW factory') are not delivery terms.
        m = re.search(r"\b(F\.?O\.?B\.?|FCA|EXW|(?i:Ex[- ]?Works)|DAP|DDP|CIF|CPT|F\.?O\.?R\.?(?=\s+(?:(?:project |our |your |the )?site|destination|delivered)))\b[^.;]{0,60}", s)
        if m and not re.search(r"cancel|restock|\breturn(?:ed|s)? (?:goods|material|product|shipment)|\brma\b|warrant|repair or replace|defective", low) and (not re.search(r"delivered to (?:the )?(?:job ?)?site", low) or re.search(r"pre-?paid", low)):
            code = m.group(1).upper().replace(".", "").replace(" ", "").replace("-", "")
            code = "EXW" if code == "EXWORKS" else code
            near = low[m.start(): m.start() + 120]
            included = re.search(r"pre-?paid\s*(?:and|&)\s*allowed|freight (?:is )?included|freight allowed", low)
            buyer_pays = re.search(r"pre-?paid\s*(?:and|&)\s*add|freight (?:is )?not included|freight (?:will be )?invoiced|collect\b", low)
            buyer_pays = buyer_pays or re.search(r"freight[^.]{0,40}\bextra\b|extra at actuals", low)
            delivered = code in ("DAP", "DDP", "CPT", "CIF", "FOR") or (code == "FOB" and re.search(r"job ?site|destination|delivered", near))
            payer = "buyer" if buyer_pays else "seller" if (included or delivered) else "buyer"
            v = {"incoterm": code, "text": m.group(0).strip(), "freight_payer": payer}
            if included:
                v["freight_included"] = True
            add(TermType.FREIGHT_TERM, v, f"Delivery {code}: " + ("seller pays freight to site" if payer == "seller" else "buyer pays freight"),
                page, line, s, 0.8)

        if not m and re.search(r"include[sd]? the cost of\W{0,10}(?:\d\.\s*)?delivery to the (?:job ?)?site", s, re.I) and not re.search(r"not include", low):
            add(TermType.FREIGHT_TERM, {"incoterm": None, "text": "delivery to the job site included", "freight_payer": "seller", "freight_included": True},
                "Delivery to the job site included in the price", page, line, s, 0.75)
        fl = not m and re.search(r"\bfreight to (?:the )?(?:job ?site|site|destination|project)\s*\$\s*[\d,]+", s, re.I)
        if fl and not re.search(r"\bextra\b|not included|by (?:the )?(?:buyer|owner|customer)|optional|option\b", low):
            add(TermType.FREIGHT_TERM, {"incoterm": None, "text": fl.group(0), "freight_payer": "seller", "freight_included": True},
                "Freight to site priced in the quote: included", page, line, s, 0.7)
        elif not m:
            fc = re.search(r"includes? all freight|all freight (?:is )?included|pre-?paid\s*(?:&|and)\s*allow(?:ed)?|\bPPD\s+NO\s+CHG\b|freight\s+(?:is\s+)?(?:prepaid|included)|"
                           r"pre-?paid\s*(?:&|and)\s*add|\bPP\s?&\s?A\b|prepay and add", s, re.I)
            if fc and not re.search(r"cancel|restock|return", low):
                buyer = re.search(r"add\b|PP\s?&\s?A", fc.group(0), re.I)
                v = {"incoterm": None, "text": fc.group(0), "freight_payer": "buyer" if buyer else "seller"}
                if not buyer:
                    v["freight_included"] = True
                add(TermType.FREIGHT_TERM, v, "Freight " + ("prepaid and added to the invoice: buyer pays" if buyer else "prepaid by the seller: included"),
                    page, line, s, 0.75)

        wm = list(re.finditer(NUM + PAREN + r"\s*(months?|years?)(?:\s+(?!from\b|after\b)[\w&]+){0,3}?\s+(?:from|after)\s+(?:the\s+)?(?:" + _fz("date") + r"\s+of\s+)?(?:the\s+)?(?:first\s+(?=energi|operation|commission))?"
                              + EVENT_RE, s, re.I))
        prv = sents[i - 1][2].lower() if i > 0 and sents[i - 1][0] == page else ""
        cap_w = re.search(r"not (?:to )?exceed\s+" + NUM + PAREN + r"\s*(months?|years?)\s+(?:from|after)\s+(?:the\s+)?(?:" + _fz("date") + r"\s+of\s+)?"
                          r"(?:the\s+)?(" + _fz("shipment") + "|" + _fz("delivery") + ")", s, re.I)
        if wm and ("warrant" in low or "warrant" in prv or re.match(r"\s*(?:\d+\.\s*)?guarantee(?: period)?\s*:", low)):
            rule = {"whichever": "later" if re.search(r"\blater\b", low) else "first"}
            if cap_w:
                rule["from_shipment_months"] = _n(cap_w.group(1)) * (12 if cap_w.group(2).lower().startswith("year") else 1)
            for w in wm:
                ev = EVENTS.get(re.sub(r"\s+", " ", w.group(3).lower()).replace("ship ment", "shipment"), None) or \
                     EVENTS.get(re.sub(r"\s", "", w.group(3).lower()), w.group(3).lower())
                key = "from_shipment_months" if ev in ("shipment", "delivery") else "from_install_months"
                rule[key] = _n(w.group(1)) * (12 if w.group(2).lower().startswith("year") else 1)
                if key == "from_install_months":
                    rule["install_event"] = ev
            add(TermType.WARRANTY, rule, "Warranty: " + ", ".join(f"{int(v)} months {k.replace('from_','from ').replace('_months','')}" for k, v in rule.items() if k.endswith("_months")) + f", whichever {rule['whichever']}", page, line, s, 0.9)

        if not wm and not any(t.type == TermType.WARRANTY for t in terms):
            pw = re.search(NUM + PAREN + r"[- ]?(years?|yrs?|months?)\b(?:\s+[\w-]+){0,7}?\s+warr", s, re.I)
            if pw and not re.search(r"disclaim|no warrant|without warrant|extension|\badder\b|additional cost|available for|requests? an", low):
                mo = _n(pw.group(1)) * (1 if pw.group(2).lower().startswith("m") else 12)
                add(TermType.WARRANTY, {"months": mo, "from": "not stated"}, f"Warranty {int(mo)} months (start not stated)", page, line, s, 0.7)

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
        ld_trigger = ("liquidated damage" in low or "penalty clause" in low or re.search(r"damage amount shall be \$", low)
                      or re.search(r"\bliquidated\b[^.]{0,160}\bdamages\b", low)
                      or re.search(r"penalt(?:y|ies)[^.]{0,80}(?:deliver|ship|schedule|late|delay|completion)", low))
        if ld_trigger:
            refuses = re.search(r"\bno liquidated|not (?:be )?(?:liable|subject|acceptable|binding|responsible|agree)|"
                                r"in no event|neither party|(?:shall|will|does) not (?:pay|be (?:liable|subject|bound|responsible)|agree|accept)|"
                                r"\bdisclaim|\bexcluded\b|are not accepted", low)
            refuses = refuses and not re.search(r"not as a penalty|shall not be required", low[refuses.start():refuses.end() + 20])
            rate = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of [^.]{0,30})?per (week|day|month)", s, re.I)
            per_day = re.search(r"damage amount shall be \$\s?([\d,]+)\s*per (?:calendar )?(day|week)|\$\s?([\d,]+)\s*per (?:calendar )?(day|week)[^.]{0,40}liquidated", low)
            agrees = rate or per_day or re.search(r"(?:shall|will) pay (?:as )?liquidated damages|liquidated damages (?:of|at|equal to|in the amount)|"
                                                  r"liquidated damages shall be (?:capped|limited)|right to deduct[^.]{0,200}liquidated damages", low)
            if refuses and not rate:
                add(TermType.LIQUIDATED_DAMAGES, {"present": False}, "No liquidated damages or delay penalties: the seller refuses them", page, line, s, 0.85)
            elif agrees:
                v = {"present": True}
                if per_day and not rate:
                    v.update({"usd_per": float((per_day.group(1) or per_day.group(3)).replace(",", "")), "per": per_day.group(2) or per_day.group(4)})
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
            if 0 <= d <= 180 and (d > 0 or re.search(r"\bnet\s*0\b", s, re.I)):
                add(TermType.PAYMENT_TERMS, {"net_days": d}, f"Payment net {d} days", page, line, s, 0.85)
        prev_pay = i > 0 and sents[i - 1][0] == page and re.search(r"payment|invoic|advance|milestone", sents[i - 1][2], re.I)
        if ((re.search(r"payment|invoic|advance|down payment|milestone|progress", low) or (prev_pay and re.match(r"\s*\d{1,3}\s*%", s)))
                and not re.search(r"late (?:charge|payment)|interest|per month|service charge", low)):
            seen_ms = set()
            for pm in re.finditer(r"\b(\d\s?\d{0,2})\s*%(?=\s*([^%]{0,70}))", s):
                pct = int(pm.group(1).replace(" ", ""))
                tail = pm.group(2).lower()
                ms = milestone_label(tail)
                if ms and 0 < pct <= 100 and (pct, ms) not in seen_ms:
                    seen_ms.add((pct, ms))
                    add(TermType.PAYMENT_TERMS, {"milestone_pct": pct, "milestone": ms}, f"{pct}% due at {ms}", page, line, s, 0.8)

        for key, pat in (("no_load", r"no[- ]load loss(?:es)?"), ("load", r"(?<!no-)(?<!no )\bload loss(?:es)?"), ("auxiliary", r"auxiliary loss(?:es)?")):
            lm = re.search(pat + r".{0,60}?\b([\d,]+(?:\.\d+)?)\s*kW\b", s, re.I)
            if lm:
                add(TermType.GUARANTEED_LOSSES, {"kind": key, "kw": float(lm.group(1).replace(",", ""))},
                    f"Guaranteed {key.replace('_', '-')} losses {lm.group(1)} kW", page, line, s, 0.85)

        m = (re.search(r"(?:total|lump[- ]sum|bid|quoted|contract|unit|base|net|selling|extended)(?:\s+[\w-]+){0,2}?\s+price[^0-9$₹]{0,25}" + MONEY_RE, s, re.I)
             or re.search(r"(?:base|extended|total)\s+price\b.{0,240}?\b1\s+" + MONEY_RE + r"\s+(?:US\$|USD\s?|\$)\s?\1\b", s, re.I))
        threshold = re.search(r"\bif\b[^.]{0,60}(?:price|value|amount)[^.]{0,20}(?:is|exceeds?)|or more\b|or less\b|\bexceed|minimum|"
                              r"less than|greater than|\bprice\b[^.]{0,30}\bmeans\b|\bper (?:po|order|invoice)\b|\bfee of\b|\bcharge of\b|\bup to\b", low)
        if m and not threshold:
            cur = "INR" if re.search(r"INR|Rs|₹", m.group(0)) else "USD"
            add(TermType.BID_PRICE, {"amount": float(m.group(1).replace(",", "")), "currency": cur},
                f"Bid price {cur} {m.group(1)}", page, line, s, 0.9)
        # Invoice-style quotes and bid forms: "Bid Amount: $80,988.00", "Grand Total $336,822.73", "Net Amount $ 110,121.42",
        # "AMOUNT DUE: 254,626.58". A plain "Total" or "Subtotal" is skipped: it is often before tax.
        # an amount counts if it looks like money: cents, a $ sign or thousands separators ("1,188,000"), never a bare "12"
        labelled = [(m.group(1), m.group(3)) for m in re.finditer(
            r"\b(bid amount|grand total|net amount|amount due|total amount|quote total|(?:total )?(?:offer|quotation|order|contract) value)"
            r"\s*[:\-]?\s*(US\$|USD\s?|\$|INR\s?|Rs\.?\s?|₹\s?)?\s?"
            r"(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{2})?|\d+\.\d{2})\b", s, re.I)
            if m.group(2) or "," in m.group(3) or "." in m.group(3)]
        if not labelled:  # table cells extracted out of order: "254,626.58AMOUNT DUE:"
            labelled = [(m.group(2), m.group(1)) for m in re.finditer(r"(\d[\d,]*\.\d{2})\s{0,2}(amount due|grand total|net amount)\s*:", s, re.I)]
        for label_txt, amount in labelled:
            # a labelled amount is a price unless the sentence makes it a threshold ("if the net amount exceeds ...")
            if not re.search(r"\bif\b[^.]{0,60}" + re.escape(label_txt) + r"|" + re.escape(label_txt) + r"\s+(?:of|exceeds?|over|above|below)\b", s, re.I):
                label = label_txt.lower()
                near = re.search(re.escape(label_txt) + r".{0,12}", s, re.I)
                cur = "INR" if near and re.search(r"INR|Rs\b|Rs\.|₹", near.group(0)) else "USD"
                add(TermType.BID_PRICE, {"amount": float(amount.replace(",", "")), "currency": cur, "label": label},
                    f"{'Bid form amount' if label == 'bid amount' else label.capitalize()} {cur} {amount}", page, line, s, 0.85)

        if re.search(r"\b(?:excluded|not included|excludes|by others|not part of this (?:quote|proposal)|not in (?:our|the seller'?s|the vendor'?s|the supplier'?s) scope|"
                     r"(?:owner|buyer|purchaser|customer) to (?:furnish|provide|supply))\b", low) and not re.search(r"tax", low):
            # bulleted lists run together into one sentence: read only the bullet that says what is excluded
            clauses = [c for c in re.split(r"[\uf0b7\uf0d7\uf0a7•▪●■]", low)
                       if re.search(r"\b(?:excluded|not included|excludes|by others|not part of this (?:quote|proposal)|not in (?:our|the seller'?s|the vendor'?s|the supplier'?s) scope|"
                                    r"(?:owner|buyer|purchaser|customer) to (?:furnish|provide|supply))\b", c)] or [low]
            parts = [x for x in re.split(r"[,;]", " ".join(clauses)) if not (re.search(r"\bincluded\b", x) and "not included" not in x)]
            items = re.findall(r"(freight|shipping|rigging|off-?loading|unloading|start-?up|commissioning|installation|field (?:service|testing)|spare parts|training|storage|"
                               r"\bfuel\b|batter(?:y|ies)|oil filling)", " ".join(parts))
            items = ["batteries" if x.startswith("batter") else x for x in items]
            if items:
                add(TermType.EXCLUSION, {"items": sorted(set(items))}, "Not included: " + ", ".join(sorted(set(items))), page, line, s, 0.8)
    if not any(t.type == TermType.BID_PRICE for t in terms):
        # Contractor and dealer quotes end with a bare "Total $154,802.20" line. Read it only when nothing better was found,
        # only when the line is the total alone, and take the last one: earlier totals are often before tax or adders.
        bare = [(pg, ln, x, mm) for pg, ln, x in doc.iter_lines()
                if (mm := re.match(r"\s*total(?: quote| price| proposal| amount| cost)?\s*[:\-]?\s*(US\$|USD\s?|\$|INR\s?|Rs\.?\s?|₹)\s?"
                                   r"(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{2})?)\s*$", x, re.I))]
        found = [(pg, ln, x, mm.group(1), mm.group(2)) for pg, ln, x, mm in bare]
        if not found:  # "Base bid, 7-section lineup as specified ........ $1,158,200": read from the raw line (dot leaders split sentences)
            found = [(pg, ln, x, mm.group(2), mm.group(3)) for pg, ln, x in doc.iter_lines()
                     if (mm := re.search(r"\b(base bid|lump[- ]sum(?: price)?)\b(?:(?!US\$|USD|\$|INR|Rs\.?|₹).){0,90}?"
                                         r"(US\$|USD\s?|\$|INR\s?|Rs\.?\s?|₹\s?)\s?(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{2})?)\b",
                                         x, re.I))
                     and not re.search(r"\b(?:alternate|option(?:al)?|adder|deduct)\b", x, re.I)][:1]
        if not found and getattr(doc, "kind", "") == "table":  # a spreadsheet row whose label cell is "Total": "3  Total  1,243,750"
            found = [(pg, ln, x, mm.group(1) or "", mm.group(2)) for pg, ln, x in doc.iter_lines()
                     if (mm := re.match(r"(?:\s*\d+\s{2,})?\s*(?:grand )?total(?: price| bid| amount)?\s*(?:\((US\$|USD|INR)\))?\s{2,}"
                                        r"(\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d{2})?)\s*$", x, re.I))]
        if not found:  # one priced line and no label: "Equipment as specified ........ $412,600.00", "| Transformer, delivered on pad | $2,310,000 |"
            cand = [(pg, ln, x, mm.group(1), mm.group(2)) for pg, ln, x in doc.iter_lines()
                    if (mm := re.search(r"(US\$|USD\s?|\$)\s?(\d{1,3}(?:,\d{3})+(?:\.\d{2})?)\s*\|?\s*$", x))
                    and (re.search(r"\.{5,}|\|", x)) and float(mm.group(2).replace(",", "")) >= 10000
                    and not re.search(r"insur|liabilit|bond|damage|limit|per (?:day|week|month)|cap\b|deposit|minimum|tax", x, re.I)]
            if len({c[4] for c in cand}) == 1:
                found = cand[:1]
        if found:
            pg, ln, x, sym, amount = found[-1]
            cur = "INR" if re.search(r"INR|Rs|₹", sym) or re.search(r"\b(?:INR|Rs\.?)\b|₹|lakh|crore", doc.text[:4000]) else "USD"
            current["healed"] = None
            add(TermType.BID_PRICE, {"amount": float(amount.replace(",", "")), "currency": cur, "label": "total"},
                f"Total {cur} {amount}", pg, ln, x, 0.75)
    if any(t.type == TermType.WARRANTY and "months" not in t.value for t in terms):
        terms = [t for t in terms if not (t.type == TermType.WARRANTY and "months" in t.value)]  # a stated start beats a bare period
    comp = _component_lead_times(sents)
    if comp:
        terms = [t for t in terms if t.type != TermType.LEAD_TIME]
        pg, ln, x, lo_w, hi_w, basis, n = comp
        current["healed"] = None
        add(TermType.LEAD_TIME, {"min_weeks": lo_w, "max_weeks": hi_w, "from": basis, "components": n},
            f"Lead time {lo_w:g}-{hi_w:g} weeks across {n} components (the longest sets delivery)", pg, ln, x, 0.75)
    if not any(t.type == TermType.QUOTE_DATE for t in terms):
        # A quote's date often stands on its own line at the top, or on the proposal form's "DATE:" line.
        for pg, ln, x in doc.iter_lines():
            mm = (re.match(r"\s*(?:(?:date|dated)\s*[:\-]?\s*)?" + DATE_RE + r"\s*$", x, re.I) if (pg == 1 and ln <= 15) else
                  re.match(r"\s*date\s*:\s*" + DATE_RE + r"\s*$", x, re.I))
            d = _parse_date(mm.group(1)) if mm else None
            if d:
                current["healed"] = None
                add(TermType.QUOTE_DATE, {"date": d.isoformat()}, f"Quote dated {d}", pg, ln, x, 0.7)
                break
    if any(t.type == TermType.FREIGHT_TERM and t.value.get("incoterm") for t in terms):
        # A stated Incoterm (FCA, DAP ...) is the delivery term; "prepaid & add" style codes then only describe billing.
        terms = [t for t in terms if not (t.type == TermType.FREIGHT_TERM and not t.value.get("incoterm"))]
    if not any(t.type == TermType.ORIGIN for t in terms):
        for page, line, place, quote in origin_from_table(doc):
            add(TermType.ORIGIN, {"place": place, "country": _country(place)}, f"Ships from {place}", page, line, quote, 0.75)
            break
    return terms
