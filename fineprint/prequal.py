"""prequalify_vendor: can we award to this bidder, on what the bid itself shows?

For each bid it reads, with page, line and quote:

- whose terms govern: the seller's own terms of sale, the buyer's contract, both (a conflict), or neither;
- whether the quote is still open at the award date (from read_terms: validity and quote date);
- exceptions, clarifications or deviations the bidder lists;
- what the bid says about insurance, bonding, licences or registration, and references;
- whether a signature is visible in the text (a signature that is only an image is never called missing: a person
  looks at the PDF);
- who to contact (an email or phone number in the bid);
- optionally, what the buyer's RFQ requires (insurance, bonds, licences, references, forms), and whether each bid
  addresses it;
- optionally, a screen of the bidder names against a list the buyer supplies (an OFAC SDN or SAM.gov exclusions
  export, or the buyer's own list), with legal suffixes and punctuation normalised and near matches flagged.

It reports what the documents state. It does not verify a certificate, a licence or a list it was not given: an item
the bid does not mention is "not stated", never "fails", and a screen without a list is "not run", never "passed".
A person approves every award.
"""
from __future__ import annotations

import csv
import difflib
import re
from datetime import date, timedelta
from pathlib import Path

from fineprint.docs import Document, load
from fineprint.schema import Envelope, Finding, Source

TERMS_WORDS = re.compile(r"terms\s*(?:and|&)\s*conditions|\bT\s*&\s*Cs?\b|standard terms|conditions of sale|terms of sale|"
                         r"terms-\w+|maintenance agreement terms", re.I)
OWN_TRIGGER = re.compile(r"subject to|governed by|shall (?:apply|govern|prevail|constitute)|\bapply\b|supersede|incorporated|"
                         r"included by reference|integral part|entire agreement|you agree|\bour (?:full |standard )?terms|"
                         r"seller'?s?|of sale|standard terms|can be found at|available at|please go to|to access", re.I)
ACCEPT_BUYER = re.compile(r"\bagrees?\s+to\s+(?:all\s+)?(?:the\s+)?terms\s*(?:and|&)\s*conditions\s+of\s+(?:the\s+)?"
                          r"(?:document|contract|owner|city|town|county|village|district|buyer|purchaser|rfq|rfp|bid|"
                          r"invitation|specifications?|purchase order|materials contract)", re.I)
QUALIFIED = re.compile(r"\*|per attached|except(?:ion|ions| as)|with the following|subject to|clarifications?", re.I)
HEADING_TERMS = re.compile(r"^\s*(?:general\s+|standard\s+)?terms\s*(?:and|&)\s*conditions(?:\s+of\s+sale)?\s*:?\s*$", re.I)
EXC_HEADING = re.compile(r"^\s*[•\-\d.)\s]*(?:exceptions?|clarifications?|deviations?|exclusions\s+(?:and|&)\s+deviations|"
                         r"exceptions?\s*(?:and|&|/|I)\s*clarifications?|qualifications?)\b[^.]{0,30}:?\s*$", re.I)
EXC_INLINE = re.compile(r"with (?:the )?exceptions? (?:listed|noted|stated|below|as follows)|we take (?:the following )?exceptions?|"
                        r"takes? exception to|taking exception", re.I)
OWNER_FORM = re.compile(r"\b(?:materialman|bidder|proposer|contractor|vendor) (?:shall|must|may)\b|all (?:items or )?exceptions not listed|"
                        r"there shall be no exceptions|exceptions that the|deemed in full compliance|stated exceptions to the", re.I)
TOPICS = {
    "insurance": re.compile(r"insurance|insured\b|certificate of (?:liability )?insurance|\bCOI\b|general liability|workers'? comp", re.I),
    "bonding": re.compile(r"\b(?:bid|performance|payment|surety|maintenance) bonds?\b|\bsurety\b|\bbonding\b", re.I),
    "licence": re.compile(r"licen[cs]e(?:d)?\s*(?:no\.?|#|number|:)|\blic\.?\s*#|contractor'?s?\s+licen[cs]e|\bUEI\b|\bDUNS\b|"
                          r"\bCAGE\b|\bEIN\b|federal (?:tax )?id|\bGSTIN\b|registration (?:no|number)", re.I),
    "references": re.compile(r"\breferences\b|years in business|in business since|established in \d{4}|similar projects", re.I),
}
SIGNED = re.compile(r"/s/|(?i:digitally signed|electronically signed)|(?i:signed by)\s*:?\s*[A-Z][a-z]+\s+[A-Z][a-z]+|"
                    r"^\s*(?i:signature|signed|by|authori[sz]ed (?:signature|by))\s*:\s*[A-Z][a-z]+\s+[A-Z]", re.M)
CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\(?\b\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b|\+\d{1,3}[\s-]?\d{2,5}[\s-]?\d{3,}")
REQ_WORDS = re.compile(r"\b(?:shall|must|required|requires|submit|provide|include|furnish)\b", re.I)
RFQ_TOPICS = dict(TOPICS) | {"signed forms": re.compile(r"signed (?:bid|proposal|quote) form|bid form|proposal form|affidavit|non-collusion|W-9", re.I)}
LEGAL = re.compile(r"\b(?:inc|incorporated|llc|l\.l\.c|ltd|limited|co|corp|corporation|company|plc|gmbh|ag|sa|s\.a|pvt|private|"
                   r"llp|lp|pte|bv|nv|srl|spa|the)\b\.?", re.I)


def _norm_name(s: str) -> str:
    s = re.sub(r"[^\w\s]", " ", s.lower().replace("&", " and "))
    s = LEGAL.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def _src(doc: Document, page: int, line_no: int, line: str) -> Source:
    return Source(kind="document", ref=doc.name, page=page, line=line_no, quote=line.strip()[:300])


def _lines(doc: Document):
    """Each line with the next one on the same page, so a clause split across two lines is still read."""
    for p in doc.pages:
        for i, line in enumerate(p.lines):
            nxt = p.lines[i + 1] if i + 1 < len(p.lines) else ""
            yield p.number, i + 1, line, nxt


def terms_position(doc: Document) -> dict:
    own, accept = [], []
    for page, ln, line, nxt in _lines(doc):
        if re.search(r"_{5,}", line):  # a blank acceptance line for the buyer to fill in is not the seller's statement
            continue
        if ACCEPT_BUYER.search(line):
            qualified = bool(QUALIFIED.search(line[ACCEPT_BUYER.search(line).end():]))
            accept.append((_src(doc, page, ln, line), qualified))
            continue
        if HEADING_TERMS.match(line) or (TERMS_WORDS.search(line) and OWN_TRIGGER.search(line + " " + nxt)):
            if re.search(r"\b(?:owner|city|town|county|buyer|purchaser)'?s? (?:terms|standard terms)", line, re.I):
                continue  # the buyer's own terms, named by the seller: not the seller's
            own.append(_src(doc, page, ln, line))
    qualified = any(q for _, q in accept)
    if own and accept or qualified:
        pos = "both"
    elif own:
        pos = "own"
    elif accept:
        pos = "accepts_buyer"
    else:
        pos = "silent"
    return {"position": pos, "own": own[:4], "accepts_buyer": [s for s, _ in accept][:3], "qualified": qualified}


def exceptions(doc: Document) -> list[Source]:
    out = []
    for page, ln, line, _ in _lines(doc):
        if OWNER_FORM.search(line):
            continue
        if EXC_HEADING.match(line) or EXC_INLINE.search(line):
            out.append(_src(doc, page, ln, line))
    return out[:5]


def _mentions(doc: Document, rx: re.Pattern) -> list[Source]:
    return [_src(doc, p, ln, line) for p, ln, line in doc.iter_lines() if rx.search(line)][:3]


def _quote_open(path: str, award: date | None) -> dict:
    from fineprint.specialists import read_terms
    env = read_terms(path, use_llm=False)
    terms = env.result.get("terms", [])
    val = next((t for t in terms if t["type"] == "quote_validity"), None)
    qd = next((t for t in terms if t["type"] == "quote_date"), None)
    expires = None
    if val and val["value"].get("expires"):
        expires = date.fromisoformat(val["value"]["expires"])
    elif val and val["value"].get("days") and qd and qd["value"].get("date"):
        expires = date.fromisoformat(qd["value"]["date"]) + timedelta(days=int(val["value"]["days"]))
    src = [Source(**t["source"]) for t in (val, qd) if t]
    if expires is None:
        return {"status": "not stated" if not val else "cannot tell", "expires": None, "sources": src,
                "says": val["summary"] if val else None}
    when = award or date.today()
    status = "open" if expires >= when else ("expired" if expires < date.today() else "closes before award")
    return {"status": status, "expires": expires.isoformat(), "sources": src, "says": val["summary"], "checked_against": when.isoformat()}


def rfq_requirements(rfq: Document) -> list[dict]:
    reqs = []
    for page, ln, line in rfq.iter_lines():
        if not REQ_WORDS.search(line):
            continue
        for topic, rx in RFQ_TOPICS.items():
            if rx.search(line) and not any(r["topic"] == topic for r in reqs):
                reqs.append({"topic": topic, "source": _src(rfq, page, ln, line)})
    return reqs


def load_screening_list(path: str) -> list[str]:
    p = Path(path)
    names: list[str] = []
    if p.suffix.lower() == ".csv":
        with open(p, newline="", encoding="utf-8", errors="ignore") as f:
            rows = list(csv.reader(f))
        if not rows:
            return []
        if _is_ofac_sdn(rows):
            return _ofac_names(rows)
        head = [h.strip().lower() for h in rows[0]]
        col = next((i for i, h in enumerate(head) if h in ("name", "sdn_name", "entity", "entity name", "firm", "company",
                                                            "legal business name", "exclusion name", "party name")), None)
        body = rows[1:] if col is not None else rows
        if col is None:  # no header: the first column that is mostly words, not record numbers
            width = max(len(r) for r in body[:50])
            col = next((i for i in range(width) if sum(1 for r in body[:50] if len(r) > i and re.search(r"[A-Za-z]{2}", r[i]))
                        > 0.6 * min(len(body), 50)), 0)
        names = [r[col] for r in body if len(r) > col and r[col].strip()]
    else:
        names = [l.strip() for l in p.read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
    return names


_AKA = re.compile(r"[af]\.k\.a\.,?\s*'([^']{3,})'", re.I)


def _is_ofac_sdn(rows: list[list[str]]) -> bool:
    """OFAC's SDN list (sdn.csv from treasury.gov): no header, 12 columns, record number first, '-0-' for blanks."""
    body = [r for r in rows[:20] if len(r) >= 12]
    return len(body) >= 5 and all(r[0].strip().isdigit() for r in body) and any(c.strip() == "-0-" for r in body for c in r)


def _ofac_names(rows: list[list[str]]) -> list[str]:
    """Entities and individuals with their a.k.a. names; vessels and aircraft are not bidders."""
    names: list[str] = []
    for r in rows:
        if len(r) < 12 or r[2].strip().lower() in ("vessel", "aircraft"):
            continue
        names.append(r[1].strip())
        names += [a.strip() for a in _AKA.findall(r[11])]
    return [n for n in names if n]


def screen(name: str, listed: list[str]) -> list[dict]:
    n = _norm_name(name)
    nt = set(n.split())
    hits = []
    for entry in listed:
        e = _norm_name(entry)
        if not e or not n:
            continue
        et = set(e.split())
        if not (nt & et) and 2 * min(len(n), len(e)) / (len(n) + len(e)) < 0.92:
            continue  # cannot match: no shared word and too different in length (keeps an 18,000-name list fast)
        sm = difflib.SequenceMatcher(None, n, e)
        ratio = sm.ratio() if sm.real_quick_ratio() >= 0.92 or (nt & et) else 0.0
        lead = len(nt) == 1 and len(n) >= 5 and e.split()[0] == n  # 'Wesco' against 'WESCO DISTRIBUTION, INC.'
        if e == n or (et == nt) or ratio >= 0.92 or lead or (len(et) >= 2 and et <= nt) or (len(nt) >= 2 and nt <= et):
            hits.append({"listed_as": entry, "score": round(ratio, 2), "exact": e == n})
    return sorted(hits, key=lambda h: -h["score"])[:5]


def prequalify_vendor(document_paths: list[str], vendors: list[str] | None = None, award_date: str | None = None,
                      rfq_path: str | None = None, screening_list: str | None = None) -> Envelope:
    names = vendors or [Path(p).stem.replace("_", " ").title() for p in document_paths]
    award = date.fromisoformat(award_date) if award_date else None
    rfq = load(rfq_path) if rfq_path else None
    reqs = rfq_requirements(rfq) if rfq else []
    listed = load_screening_list(screening_list) if screening_list else None
    findings: list[Finding] = []
    sources: list[Source] = [r["source"] for r in reqs]
    out: dict[str, dict] = {}
    decided = total = 0
    for name, path in zip(names, document_paths):
        doc = load(path)
        checks: dict[str, dict] = {}
        tp = terms_position(doc)
        checks["terms"] = {"status": tp["position"], "evidence": [s.model_dump(mode="json") for s in tp["own"] + tp["accepts_buyer"]]}
        q = _quote_open(path, award)
        checks["quote_open"] = {"status": q["status"], "expires": q["expires"], "evidence": [s.model_dump(mode="json") for s in q["sources"]]}
        exc = exceptions(doc)
        checks["exceptions"] = {"status": "listed" if exc else "none stated", "evidence": [s.model_dump(mode="json") for s in exc]}
        for topic, rx in TOPICS.items():
            ev = _mentions(doc, rx)
            checks[topic] = {"status": "stated" if ev else "not stated", "evidence": [s.model_dump(mode="json") for s in ev]}
        sig = [_src(doc, p, ln, line) for p, ln, line in doc.iter_lines() if SIGNED.search(line)][:2]
        checks["signature"] = {"status": "visible in text" if sig else "not visible in text (a person checks the PDF)",
                               "evidence": [s.model_dump(mode="json") for s in sig]}
        contact = [_src(doc, p, ln, line) for p, ln, line in doc.iter_lines() if CONTACT.search(line)][:2]
        checks["contact"] = {"status": "stated" if contact else "not stated", "evidence": [s.model_dump(mode="json") for s in contact]}
        for r in reqs:
            ev = _mentions(doc, RFQ_TOPICS[r["topic"]])
            checks[f"rfq: {r['topic']}"] = {"status": "addressed" if ev else "not addressed",
                                            "requirement": r["source"].model_dump(mode="json"),
                                            "evidence": [s.model_dump(mode="json") for s in ev]}
        if listed is None:
            checks["screening"] = {"status": "not run (no list supplied)", "evidence": []}
        else:
            hits = screen(name, listed)
            checks["screening"] = {"status": "possible match" if hits else "no match", "matches": hits, "list_size": len(listed),
                                   "list": Path(screening_list).name}

        hold, ask = [], []
        if checks["screening"]["status"] == "possible match":
            hold.append(f"its name is close to {checks['screening']['matches'][0]['listed_as']!r} on {Path(screening_list).name}")
            findings.append(Finding(code="screening_possible_match", severity="critical",
                                    message=f"{name}: possible match on the screening list ({checks['screening']['matches'][0]['listed_as']!r}, "
                                            f"score {checks['screening']['matches'][0]['score']}). Do not award until a person clears it."))
        if q["status"] in ("expired", "closes before award"):
            hold.append(f"the quote {'closed' if q['status'] == 'expired' else 'closes'} on {q['expires']}, before the award date")
            findings.append(Finding(code="quote_closed_at_award", severity="critical", sources=q["sources"],
                                    message=f"{name}: the quote is open only until {q['expires']}, before the award date "
                                            f"{q['checked_against']}. Ask for a written extension or a fresh quote first."))
        elif q["status"] in ("not stated", "cannot tell"):
            ask.append("how long the price holds")
        if tp["position"] in ("own", "both"):
            ask.append("whose terms govern" if tp["position"] == "both" else "acceptance of the buyer's terms, or which of its own terms it will drop")
            findings.append(Finding(code="seller_terms" if tp["position"] == "own" else "terms_conflict",
                                    severity="warning", sources=tp["own"][:2] + tp["accepts_buyer"][:1],
                                    message=(f"{name}: the bid says its own terms of sale apply. Awarding on it may accept them: "
                                             f"get its agreement to your terms, or review its terms, before the purchase order."
                                             if tp["position"] == "own" else
                                             f"{name}: the bid agrees to the buyer's contract and also attaches or qualifies it with its own "
                                             f"terms. A person settles which terms govern before award.")))
        if exc:
            ask.append("its listed exceptions")
            findings.append(Finding(code="exceptions_listed", severity="warning", sources=exc[:3],
                                    message=f"{name}: the bid lists exceptions or clarifications. Each one is reviewed before award."))
        for r in reqs:
            if checks[f"rfq: {r['topic']}"]["status"] == "not addressed":
                ask.append(f"the RFQ's {r['topic']}")
                findings.append(Finding(code="rfq_requirement_not_addressed", severity="warning", sources=[r["source"]],
                                        message=f"{name}: the RFQ asks for {r['topic']}, and the bid does not mention it. Ask {name} to submit it."))
        status = "hold" if hold else ("conditional" if ask else "clear on what the bid shows")
        card = {}
        for k, c in checks.items():
            st = str(c["status"])
            if st in ("possible match", "expired", "closes before award"):
                card[k] = "fail"
            elif st.startswith("not run"):
                card[k] = "not run"
            elif st in ("own", "both", "listed", "not stated", "cannot tell", "not addressed") or st.startswith("not visible"):
                card[k] = "flag"
            else:
                card[k] = "pass"
        overall = "fail" if hold else ("flag" if ask else "pass")
        out[name] = {"status": status, "scorecard": {"overall": overall, "checks": card}, "hold_because": hold,
                     "ask_for": ask, "checks": checks, "document": doc.name}
        for c in checks.values():
            total += 1
            decided += not str(c["status"]).startswith(("not", "cannot"))
            for ev in c.get("evidence", []):
                sources.append(Source(**ev))
    if listed is None:
        findings.append(Finding(code="screening_not_run", severity="info",
                                message="No sanctions or debarment list was supplied, so no bidder was screened. Supply one "
                                        "(an OFAC SDN or SAM.gov exclusions export, CSV) to screen the names."))
    order = {"critical": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order[f.severity])
    reasons = [f"{n}: {', '.join(v['hold_because'])}" for n, v in out.items() if v["hold_because"]]
    reasons += [f"{n}: ask for {', '.join(v['ask_for'])}" for n, v in out.items() if v["ask_for"] and not v["hold_because"]]
    return Envelope(specialist="prequalify_vendor",
                    result={"vendors": out, "rfq_requirements": [{"topic": r["topic"], "source": r["source"].model_dump(mode="json")} for r in reqs],
                            "award_date": award.isoformat() if award else None,
                            "note": "What the bids state, cited. Certificates, licences and lists not supplied are not verified."},
                    findings=findings, sources=sources[:200], confidence=round(decided / total, 2) if total else 0.0,
                    needs_human=True, review_reasons=reasons or ["A person approves every award"])
