"""Scope reader: what each bid leaves out, with the exact words that say so.

Bid leveling starts with one question: what does each bid NOT include? Vendors say it in many ways:
"Training Not Included" (a table row), "Anchor bolts are not part of GE's scope of supply", "provided by others",
"Unloading is to be provided by others", "Bid bond is not provided", "Field service is not included in the price ...
See section 3 for service pricing". This module finds those statements on the proposal pages (not in the attached
standard terms, whose legal "excluding" language is not scope), and names the item.

Rules that keep it honest:
* Every item carries the verbatim sentence it came from (verified later like every other quote).
* An item the bid does not mention is reported as NOT MENTIONED, never as included or excluded.
* "Priced separately" (the vendor points to an option price) is kept apart from a plain exclusion.
* Items the vendor says are not needed ("does not add any functionality") are flagged for an engineer, not priced.
"""
from __future__ import annotations

import re

from fineprint.docs import Document, standard_terms_start
from fineprint.extract.rules import _heal, _sentences

# (key, label, words that name it, counts as cost?)  Non-cost items are requirements (bonds, samples) or commercial
# terms read elsewhere; they are reported but never added to a price.
CATEGORIES: list[tuple[str, str, str, bool]] = [
    ("freight", "freight", r"freight|shipping cost|transportation cost|delivery charges?", True),
    ("offloading", "unloading / offloading", r"un-?loading|off-?load(?:ing)?|receiving", True),
    ("rigging", "rigging / setting", r"rigging|setting in place|crane|hoisting", True),
    ("installation", "installation / assembly", r"install(?:ation)?|assembl(?:y|e)|erection|mounting of", True),
    ("field_service", "field service / supervision", r"field service|service engineer|field engineer|supervision|technical advisor", True),
    ("startup_commissioning", "start-up / commissioning", r"start-?up|commissioning|energi[sz]ation", True),
    ("testing", "field / witness testing", r"field test(?:ing)?|witness(?:ed)? test(?:ing)?|site test(?:ing)?|travel", True),
    ("training", "training", r"training", True),
    ("spare_parts", "spare parts", r"spare parts?|spares\b", True),
    ("cable", "cable / wiring", r"cable|cabling|wiring|conductors?|conduit", True),
    ("anchor_bolts", "anchor bolts / foundations", r"anchor bolts?|foundation|embed(?:ment|s)?|grouting", True),
    ("oil_gas", "oil / gas fill", r"\boil\b|sf6|gas fill", True),
    ("storage", "storage", r"stor(?:e|age|ing)\b|warehous", True),
    ("permits", "permits / studies", r"permit|arc[- ]flash|coordination study|short[- ]circuit study", True),
    ("bonds", "bid / performance bond", r"\bbonds?\b", False),
    ("samples", "samples", r"samples?", False),
    ("alternate", "alternate design", r"alternate design", False),
]
_CAT = [(k, lab, re.compile(rf"\b(?:{w})", re.I), cost) for k, lab, w, cost in CATEGORIES]

# Wording that says an item is outside this bid. Each pattern's text BEFORE the match names the item.
EXCLUDE = re.compile(
    r"\b(?:is|are|will be|shall be)?\s*not\s+(?:being\s+)?(?:included|provided|supplied|furnished|offered)\b"
    r"|\bnot\s+(?:part\s+of|in|within)\s+[\w'’ .]{0,30}?scope\b"
    r"|\b(?:to\s+be\s+|is\s+|are\s+|will\s+be\s+)?(?:provided|furnished|supplied|performed|done|installed)\s+by\s+others\b"
    r"|\bby\s+others\b"
    r"|\b(?:is|are)\s+excluded\s+from\s+(?:this|the|our)\s+(?:offer|proposal|quot\w*|price|scope)\b"
    r"|\bwill\s+not\s+be\s+(?:provided|supplied|furnished)\b"
    r"|\b(?:is|are)\s+excluded\b(?=\s*(?:[.;]|$))"
    r"|\bis\s+not\s+being\s+supplied\b", re.I)
INCLUDE = re.compile(r"\b(?:is|are)\s+included\b|\bincluded\s+in\s+(?:the\s+)?(?:base\s+|quoted\s+|bid\s+)?price\b|"
                     r"\(\s*included\b|\bprice\s+includes?\b|\bincludes?\b", re.I)
BUYER_TASK = re.compile(r"\b(?:it\s+is\s+)?(?:the\s+)?(?:buyer|purchaser|customer|owner)'?s?\s+responsibility\s+to\s+(.{3,120})", re.I)
PRICED_SEPARATELY = re.compile(r"see\s+section\s+\d+[^.]{0,40}pric|for\s+(?:service\s+)?pricing|invoiced\s+at|priced\s+separately|"
                               r"\boption(?:al)?\b[^.]{0,30}(?:price|purchas)|estimated\s+\w+\s+cost\s+is\s+applicable|\badder\b|cost\s+plus\s+\d+", re.I)
NOT_NEEDED = re.compile(r"does not add any functionality|not required|not needed|no\s+\w+\s+(?:is|are)\s+required", re.I)
# Legal language that uses the same words but is not about scope.
NOT_SCOPE = re.compile(r"warrant|liabilit|consequential|indemn|remed|title\b|\btax|liquidated|damages|terms and conditions|"
                       r"lead time|delivery of \d+|not possible", re.I)
LEGAL = re.compile(r"\b(?:shall|seller|buyer|purchaser|obligation|hereunder|unless|agreed|responsib|notwithstanding|provision)\b|^\(", re.I)
ROW = re.compile(r"^\s*[*•\-]?\s*([A-Za-z][A-Za-z0-9 /&()'’.-]{2,60}?)\s{1,}(Not Included|NOT INCLUDED|Included|INCLUDED|Excluded|EXCLUDED|By Others|BY OTHERS|N/?A)\s*\.?\s*$")
PRICE_ROW = re.compile(r"^\s*(?P<item>[A-Za-z][^$]{0,80}?)?\s*(?P<opt>Optional\s+Price\s+Adder|Price\s+Adder|Adder|Optional|Option)?\s*"
                       r"(?:US\$|USD\s?|\$)\s?(?P<amt>\d[\d,]*(?:\.\d+)?)\s*(?:USD)?\s*$", re.I)
OPTION_HEADING = re.compile(r"optional\s+pric|price\s+adder|\boptions?\b|\badders?\b|suggested\s+spare", re.I)
EXCL_HEADING = re.compile(r"^\s*(?:\d+[.)]?\s*)?(?:scope\s+)?(?:exclusions?|items?\s+not\s+included|not\s+included|clarifications?\s+and\s+exclusions?)\s*:?\s*$", re.I)


def category(text: str) -> tuple[str, str, bool] | None:
    """The known scope item a phrase names, or None. The earliest mention wins ('Freight cost for field service')."""
    hits = [(m.start(), k, lab, cost) for k, lab, rx, cost in _CAT if (m := rx.search(text))]
    if not hits:
        return None
    if len(hits) > 1 and re.match(r"\s*field\s+service\b", text, re.I):
        hits = [h for h in hits if h[1] != "field_service"]  # "Field Service Offloading" is offloading done by the vendor
    _, k, lab, cost = min(hits)
    return k, lab, cost


def _clean_item(s: str) -> str:
    s = _MARK.sub("", s, count=1) if _MARK.match(s) else s  # "*", "2.", "D.10", "B.C.", "E.3.a"
    s = re.sub(r"^\s*(?:[*•\-]|\(?\d+[.)])\s*", "", s)
    s = re.split(r";|\btherefore\b|\bhowever\b|\bbut\b|(?<=\.)\s", s)[-1] if re.search(r";|\btherefore\b|\bhowever\b", s) else s
    s = re.sub(r"^\s*(?:the|a|an|any|all)\s+", "", s.strip(" ,.:-"), flags=re.I)
    s = re.sub(r"\s+(?:and|is|are|which|that)$", "", s.strip(" ,.:-"), flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" ,.:-")[:80]


def _proposal_pages(doc: Document) -> int | None:
    return standard_terms_start(doc)


_MARK = re.compile(r"^\s*(?:[*•\-]\s|\d{1,2}[.)](?!\d)|[A-Z](?:\.\d+|\.[A-Za-z]{1,2}(?=[.\s]))+\.?\s|[A-Z]\.\s)")
_SENT = re.compile(r"(?<!\b[A-Z])(?<!\bNo)(?<!\bInc)(?<!\bCo)(?<!\be\.g)(?<!\bi\.e)\.\s+(?=[A-Z*])")


def _logical_lines(doc: Document, stop: int | None):
    """(page, line, text) units for scope reading: one bullet, numbered clause, table row or sentence each.

    Proposal pages are lists and tables more than prose, so lines are joined only when one clearly continues the last
    (no bullet or clause number, previous line not finished). Each unit is then split into sentences.
    """
    if getattr(doc, "kind", "text") == "table":
        for p in doc.pages:
            for i, line in enumerate(p.lines, start=1):
                if line.strip():
                    yield p.number, i, line.strip(), line.strip()
        return
    for p in doc.pages:
        if stop and p.number >= stop:
            return
        buf, start = "", None

        def flush():
            nonlocal buf, start
            if buf.strip():
                text = buf.strip()
                for part in _SENT.split(text):
                    if part.strip():
                        yield p.number, start, part.strip(), text
            buf, start = "", None

        for i, line in enumerate(p.lines, start=1):
            s = line.strip()
            short_heading = len(s) < 50 and not re.search(r"[.,;:]$", s) and not re.search(r"\b(?:of|the|and|to|for|in|is|are)$", s, re.I)
            if not s or _MARK.match(line) or ROW.match(line) or re.search(r"[.;:]\s*$", buf) or (short_heading and not buf.endswith((",", " of", " the", " and"))):
                yield from flush()
            if not s:
                continue
            if start is None:
                start = i
            buf += " " + s
            if short_heading or ROW.match(line):
                yield from flush()
        yield from flush()


def scope_items(doc: Document) -> list[dict]:
    """Every scope statement on the proposal pages: excluded, priced separately, buyer's task, not needed, or included."""
    stop = _proposal_pages(doc)
    out: list[dict] = []

    def put(status, item, page, line, quote, note=None):
        cat = category(item) or category(quote) if status != "included" else category(item)
        if not item or len(item) < 3:
            return
        out.append({"status": status, "item": item, "key": cat[0] if cat else None, "label": cat[1] if cat else item.lower(),
                    "cost": cat[2] if cat else True, "page": page, "line": line, "quote": quote.strip(), "note": note})

    # 1. Table rows: "Interphase Cable   Not Included" / "SF6 (Included for first fill)" / "Field Service Offloading
    #    Optional Price Adder $42,170" (an item outside the base price that the bid prices itself).
    in_list, option_ctx, recent = False, None, []
    for page, line_no, line in doc.iter_lines():
        if stop and page >= stop:
            break
        if OPTION_HEADING.search(line) and "$" not in line and len(line.strip()) < 60:
            option_ctx = line.strip()
        pm = PRICE_ROW.match(line)
        if pm and not re.search(r"\b(?:total|base|unit|bid|contract|net)\s+price\b|^\s*(?:total|subtotal)\b", line, re.I):
            item = _clean_item(pm.group("item") or "")
            if re.match(r"(?:optional|option|price\s+adder|adder)\b", item, re.I):
                item = ""
            if (not item or len(item) < 4) and recent:
                item = _clean_item(" ".join(recent[-2:]))  # "Field Service Assembly, Testing & Oil / Filling / Optional Price Adder $120,186"
            estimated = re.search(r"\bestimated\b", item, re.I)
            if item and (pm.group("opt") or option_ctx or estimated) and not NOT_SCOPE.search(item):
                cat = category(item) or (category(option_ctx) if option_ctx else None)
                amt = float(pm.group("amt").replace(",", ""))
                put("priced_separately", item, page, line_no, line,
                    f"outside the base price; the bid prices it at ${amt:,.0f}" + (" (an estimate)" if estimated else ""))
                if out and out[-1]["item"] == item:
                    out[-1]["price_usd"] = amt
                    if cat and not category(item):
                        out[-1].update(key=cat[0], label=cat[1])
            recent = []
            continue
        if line.strip() and "$" not in line:
            recent = (recent + [line.strip()])[-3:]
        if not line.strip():
            recent = []
        if EXCL_HEADING.match(line):
            in_list = True
            continue
        if in_list:
            if not line.strip() or re.match(r"^\s*[A-Z][A-Za-z ]{2,40}:\s*$", line) or len(line.strip()) > 140:
                in_list = False
            elif re.match(r"^\s*(?:[*•\-]|\d+[.)]|[a-z][.)])\s+\S", line):
                item = _clean_item(line)
                if not NOT_SCOPE.search(item):
                    put("excluded", item, page, line_no, line, "listed under an Exclusions heading")
                continue
            else:
                in_list = False
        m = ROW.match(line)
        if m and not NOT_SCOPE.search(m.group(1)):
            word = m.group(2).lower()
            status = "included" if word == "included" else "excluded"
            put(status, _clean_item(m.group(1)), page, line_no, line)
        elif re.search(r"\(\s*included\b", line, re.I):
            item = _clean_item(line.split("(")[0])
            if item and not NOT_SCOPE.search(item):
                put("included", item, page, line_no, line)

    # 2. Sentences: "Anchor bolts are not part of GE's scope of supply", "Unloading is to be provided by others".
    seen_rows = {(x["page"], x["line"]) for x in out}
    for page, line, s, unit in _logical_lines(doc, stop):
        if (page, line) in seen_rows and ROW.match(s):
            continue
        h, hu = _heal(s), _heal(unit)
        if NOT_SCOPE.search(h) and not re.search(r"freight|unload|field service|spare|training|anchor|wiring|bond", h, re.I):
            continue
        bt = BUYER_TASK.search(h)
        if bt:
            for task in re.split(r",|\band\b", bt.group(1).split(".")[0]):
                task = _clean_item(task)
                cat = category(task)
                if cat:  # only known tasks: "inspect" is not a scope item, "offload" is
                    put("buyer_task", task, page, line, s, "the bid makes this the buyer's responsibility")
        m = EXCLUDE.search(h)
        if not m:
            continue
        before = h[:m.start()]
        if re.search(r"\bif\b[^.]{0,40}$", before, re.I):
            continue  # "(If field service by others, ...)" is a condition, not an exclusion
        item = _clean_item(before)
        if not item:  # "Not included: freight, rigging"
            after = h[m.end():]
            item = _clean_item(after.split(".")[0])
        if not item or NOT_SCOPE.search(item):
            continue
        parts = [_clean_item(x) for x in re.split(r",|\band\b|\bor\b", item) if _clean_item(x)
                 and not re.search(r"(?<!not )\bincluded\b", x, re.I)]  # "freight included, off-loading by others"
        named = [x for x in parts if category(x)]
        if len(named) >= 2:
            items_here = named            # "Freight, rigging and start-up are excluded"
        elif parts and category(parts[-1]):
            items_here = [parts[-1]]      # "freight included, off-loading by others"
        elif category(item):
            items_here = [item]           # "For witness testing, cost for travel ... are not included"
        elif NOT_NEEDED.search(hu) and not LEGAL.search(item):
            items_here = [item]           # "a slow close device does not add any functionality ... is not included"
        elif len(item.split()) <= 7 and not LEGAL.search(item):
            items_here = [item]           # an item we have no name for, stated plainly ("Painting of skids")
        else:
            continue                      # a long legal clause, not a scope item
        after = h[m.end():] + " " + hu
        if NOT_NEEDED.search(hu):
            status, note = "not_needed", "the vendor says it is not needed; an engineer should confirm"
        elif PRICED_SEPARATELY.search(after):
            status, note = "priced_separately", "excluded from the base price, priced separately in the bid: " + PRICED_SEPARATELY.search(after).group(0)
        else:
            status, note = "excluded", None
        for it in items_here:
            put(status, it, page, line, s, note)
    return _dedupe(out)


SPLIT_OK = {"cable", "permits", "anchor_bolts", None}  # categories that hold several different items
RANK = {"excluded": 0, "priced_separately": 1, "buyer_task": 2, "not_needed": 3, "included": 4}


def _dedupe(items: list[dict]) -> list[dict]:
    """One entry per item. The first statement is kept; later statements about the same item are attached."""
    by: dict[str, dict] = {}
    generic = {"cost", "costs", "price", "parts", "the", "for", "and", "from", "with", "any", "all", "unit", "units"}

    def words(t):
        return {w[:6] for w in re.findall(r"[a-z]{3,}", t.lower())} - generic

    for x in items:
        k = x["key"] or x["item"].lower()
        if k in by and x["key"] in SPLIT_OK and not (words(by[k]["item"]) & words(x["item"])):
            n = 2
            while f"{k}#{n}" in by and not (words(by[f"{k}#{n}"]["item"]) & words(x["item"])):
                n += 1
            k = f"{k}#{n}"  # same category, different item ("interphase cable" vs "control wiring")
        if k not in by:
            by[k] = {**x, "also": []}
        else:
            keep = by[k]
            if RANK[x["status"]] < RANK[keep["status"]] and keep["status"] != "priced_separately":
                x = {**x, "also": keep["also"] + [{"page": keep["page"], "line": keep["line"], "quote": keep["quote"]}]}
                by[k] = x
            elif (x["key"] == "spare_parts" and x.get("price_usd") and keep.get("price_usd") and x["page"] == keep["page"]):
                keep["price_usd"] += x["price_usd"]  # a list of separately priced spares adds up; alternatives do not
                keep["note"] = f"outside the base price; {len(keep['also']) + 2} spare items priced, ${keep['price_usd']:,.0f} in total"
                keep["also"].append({"page": x["page"], "line": x["line"], "quote": x["quote"]})
            elif x["status"] == "priced_separately" and keep["status"] in ("excluded", "priced_separately", "buyer_task"):
                if keep["status"] != "priced_separately" or (x.get("price_usd") and not keep.get("price_usd")):
                    keep.update(status="priced_separately", note=x["note"], price_usd=x.get("price_usd"))
                keep["also"].append({"page": x["page"], "line": x["line"], "quote": x["quote"]})
            else:
                keep["also"].append({"page": x["page"], "line": x["line"], "quote": x["quote"]})
    return list(by.values())


def match_checklist(items: list[dict], doc: Document, checklist: list[str]) -> list[dict]:
    """Status of each checklist line in one bid: excluded / priced separately / buyer's task / included / not mentioned.

    'Not mentioned' is never turned into included or excluded: the bid is silent, so a person asks the vendor.
    """
    rows = []
    for want in checklist:
        cat = category(want)
        key = cat[0] if cat else None
        words = [w for w in re.findall(r"[a-z0-9]{3,}", want.lower()) if w not in {"and", "the", "for", "with", "per"}]
        hit = None
        for x in items:
            if (key and x["key"] == key) or (not key and words and all(re.search(rf"\b{re.escape(w[:5])}", x["item"].lower()) for w in words)):
                hit = x
                break
        if hit:
            rows.append({"item": want, "status": hit["status"], "page": hit["page"], "line": hit["line"], "quote": hit["quote"],
                         "note": hit.get("note")})
            continue
        # Positive statements not caught above: "Price includes start-up", "Freight included".
        rx = (next(r for k, _, r, _ in _CAT if k == key) if key else
              re.compile(r"\b" + r"\w*\W+(?:\w+\W+){0,3}".join(re.escape(w[:5]) for w in words), re.I) if words else None)
        found = None
        stop = standard_terms_start(doc)
        if rx:
            for page, line, s in _sentences(doc):
                if stop and page >= stop:
                    break
                for clause in re.split(r"[,;]", _heal(s)):  # "freight included, off-loading by others": judge each clause
                    if rx.search(clause) and INCLUDE.search(clause) and not EXCLUDE.search(clause) and not re.search(r"\bnot\b|\bexclud", clause, re.I):
                        found = (page, line, s)
                        break
                if found:
                    break
        if found:
            rows.append({"item": want, "status": "included", "page": found[0], "line": found[1], "quote": found[2], "note": None})
        else:
            rows.append({"item": want, "status": "not_mentioned", "page": None, "line": None, "quote": None,
                         "note": "the bid does not say; ask the vendor before comparing"})
    return rows


def rfq_checklist(doc: Document) -> list[str]:
    """The scope items an RFQ names, as a checklist for leveling: every known item it mentions, in order of first mention.

    Only items from the known vocabulary are taken, so a long RFQ never becomes a list of sentences. Items the RFQ asks
    for but this vocabulary does not know still need the buyer's --scope list.
    """
    seen: list[str] = []
    for _, _, line in doc.iter_lines():
        for k, lab, rx, _cost in _CAT:
            if rx.search(line) and lab not in seen:
                seen.append(lab)
    return seen
