"""check_compliance: does each bid meet the specification's technical requirements?

Requirements are read from the specification (or RFQ) as ratings and standards: voltage class, BIL, amperes by part
(bus, switch, fuse, main, breaker), interrupting kA, kVA, phases, frequency, NEMA enclosure type, named standards (IEEE,
ANSI, UL, NEMA, IEC), bus material, named product styles ("SMU-20 style fuses") and minimum dimensions. Each bid is
read for the same parameters, each value with its page, line and quote. A requirement is:

- complies: the bid states a value that meets it, and nothing in the bid contradicts it;
- deviates: the bid states only values that do not meet it;
- unclear: the bid states values both ways (several options, or a typo); a person decides;
- not stated: the bid does not say. Never assumed to comply: a model number is not a rating.

Requirements the rules cannot read as a parameter are listed as "checked by a person", never silently passed.
Ratings are compared with code: "at least" for ratings (amperes, kA, kV class, BIL, kVA, inches), equal for phases,
frequency, enclosure type and material; a standard complies only when the bid names it, and deviates when the bid
names a different standard of the same family (UL 891 offered against UL 1558).
"""
from __future__ import annotations

import re
from pathlib import Path

from fineprint.docs import Document, load
from fineprint.schema import Envelope, Finding, Source

PART_WORDS = [("bus", r"\bbus(?:bar|sing)?\b"), ("switch", r"\bswitch(?:es)?\b(?!\s*gear)|\bswitch compartments?"),
              ("fuse", r"\bfuses?\b|\bfus(?:ed|ing)\b"), ("breaker", r"\bbreakers?\b|\bCB\b"),
              ("main", r"\bmain\b"), ("feeder", r"\bfeeders?\b"), ("load break", r"\bload[- ]?break")]
UL_FAMILIES = [{"UL 1558", "UL 891", "UL 67", "UL 1066", "UL 845", "UL 347"}]
STD_RE = re.compile(r"\b(IEEE\s*(?:Std\.?\s*)?C?\d{2,3}(?:\.\d+)+|ANSI\s*(?:/IEEE\s*)?C\d{2,3}(?:\.\d+)+|UL\s*\d{2,4}[A-Z]?|"
                    r"IEC\s*\d{4,5}(?:-\d+)*|NEMA\s+(?:Type\s+)?(?:1|2|3R?|3S|4X?|6P?|12K?|13))\b", re.I)
MIN_WORDS = re.compile(r"at least|minimum|min\.|not less than|or (?:greater|higher|more)|≥|>=", re.I)
MAX_WORDS = re.compile(r"maximum|max\.|not (?:to )?exceed|or less|no more than|≤|<=", re.I)
REQ_WORDS = re.compile(r"\b(?:must|shall|required?|requirements?|rated|rating|minimum|meets?|comply|provide)\b", re.I)


def _norm_std(s: str) -> str:
    s = re.sub(r"\s+", " ", s.upper().replace("STD.", "").replace("STD", "")).strip()
    s = re.sub(r"^(IEEE|ANSI|UL|IEC)\s*", r"\1 ", s)
    s = s.replace("ANSI /IEEE ", "ANSI ").replace("ANSI/IEEE ", "ANSI ")
    s = re.sub(r"NEMA (?:TYPE )?", "NEMA ", s)
    return re.sub(r"\s+", " ", s)


def _num(x: str) -> float:
    return float(x.replace(",", ""))


def _part(line: str, start: int, end: int) -> str | None:
    """The part an ampere rating belongs to: the nearest part word before it, else just after it."""
    before, after = line[max(0, start - 45):start].lower(), line[end:end + 30].lower()
    best = None
    for name, rx in PART_WORDS:
        for m in re.finditer(rx, before, re.I):
            if best is None or m.end() > best[0]:
                best = (m.end(), name)
    if best:
        return best[1]
    for name, rx in PART_WORDS:
        if re.search(rx, after, re.I):
            return name
    return None


def parameters(line: str) -> list[dict]:
    """Every rating, standard or named choice stated on one line: {param, part, value, unit, text}."""
    out: list[dict] = []
    low = line.lower()
    for m in re.finditer(r"(\d{1,3}(?:\.\d+)?)\s*kV\s*BIL|BIL\s*(?:of\s*)?(\d{2,3})\s*kV", line, re.I):
        out.append({"param": "bil", "part": None, "value": _num(m.group(1) or m.group(2)), "unit": "kV", "span": m.span()})
    for m in re.finditer(r"(\d{1,3}(?:\.\d+)?)\s*kV\b(?!\s*A)(?!\s*BIL)", line, re.I):
        if not any(o["param"] == "bil" and o["span"][0] <= m.start() < o["span"][1] for o in out):
            out.append({"param": "voltage_class", "part": None, "value": _num(m.group(1)), "unit": "kV", "span": m.span()})
    for m in re.finditer(r"(\d{1,3}(?:,\d{3})?(?:\.\d+)?)\s*(kVA|MVA)\b", line, re.I):
        v = _num(m.group(1)) * (1000 if m.group(2).upper() == "MVA" else 1)
        out.append({"param": "kva", "part": None, "value": v, "unit": "kVA", "span": m.span()})
    for m in re.finditer(r"(\d{1,3}(?:\.\d+)?)\s*kA(?:IC)?\b", line, re.I):
        out.append({"param": "interrupting", "part": _part(line, *m.span()), "value": _num(m.group(1)), "unit": "kA", "span": m.span()})
    for m in re.finditer(r"(\d{2,5}(?:,\d{3})?)\s*(?:-\s*)?(?:A\b|Amps?\b|Amperes?\b)", line, re.I):
        if re.match(r"\s*(?:IC|BIL)", line[m.end():m.end() + 4], re.I):
            continue
        out.append({"param": "current", "part": _part(line, *m.span()), "value": _num(m.group(1)), "unit": "A", "span": m.span()})
    if re.search(r"\b(?:three|3)[- ]?(?:phase|ph)\b|\b3\s*Ø|\b3PH\b", line, re.I):
        out.append({"param": "phases", "part": None, "value": 3, "unit": "phase", "span": (0, 0)})
    elif re.search(r"\b(?:single|1)[- ]?(?:phase|ph)\b", line, re.I):
        out.append({"param": "phases", "part": None, "value": 1, "unit": "phase", "span": (0, 0)})
    for m in re.finditer(r"\b(50|60)\s*Hz\b", line, re.I):
        out.append({"param": "frequency", "part": None, "value": int(m.group(1)), "unit": "Hz", "span": m.span()})
    for m in STD_RE.finditer(line):
        out.append({"param": "standard", "part": None, "value": _norm_std(m.group(1)), "unit": None, "span": m.span()})
    if re.search(r"\b(?:copper|cu)\b[^.]{0,20}\bbus|\bbus[^.]{0,20}\b(?:copper|cu)\b", low):
        out.append({"param": "bus_material", "part": "bus", "value": "copper", "unit": None, "span": (0, 0)})
    elif re.search(r"\b(?:aluminum|aluminium|al)\b[^.]{0,20}\bbus|\bbus[^.]{0,20}\b(?:aluminum|aluminium)\b", low):
        out.append({"param": "bus_material", "part": "bus", "value": "aluminum", "unit": None, "span": (0, 0)})
    for m in re.finditer(r"\b([A-Z]{2,5}-?\d{1,3}[A-Z]?)\s+(?:style|type)\s+(fuses?|breakers?|switch(?:es)?|relays?)\b", line, re.I):
        out.append({"param": "style", "part": _part(m.group(0), 0, len(m.group(0))) or m.group(2).lower().rstrip("s"),
                    "value": m.group(1).upper().replace("-", ""), "unit": None, "span": m.span()})
    for m in re.finditer(r"(\d{1,3}(?:\.\d+)?)\s*(?:\"|in(?:ch(?:es)?)?\b)", line, re.I):
        out.append({"param": "length_in", "part": None, "value": _num(m.group(1)), "unit": "in", "span": m.span()})
    for o in out:
        o["text"] = line.strip()
    return out


def _mode(p: dict, line: str) -> str:
    if p["param"] in ("standard", "phases", "frequency", "bus_material", "style"):
        return "exact"
    if MAX_WORDS.search(line):
        return "max"
    return "min"  # ratings: a higher rating meets a lower requirement


def _drawing_pages(spec: Document) -> set[int]:
    """Pages that are drawings, not text: most lines are labels or OCR fragments, not words. Ratings on a drawing (a
    wiring diagram's "200 AMP MAIN") label one part of one example, so they are shown to a person, not required."""
    out = set()
    for p in spec.pages:
        lines = [x for x in p.lines if x.strip()]
        if len(lines) < 5:
            continue
        wordy = sum(1 for x in lines if len(re.findall(r"\b[A-Za-z][a-z]{2,}\b|\b[A-Z]{3,}\b", x)) >= 3)
        if wordy / len(lines) < 0.4:
            out.add(p.number)
    return out


def requirements(spec: Document) -> tuple[list[dict], list[dict]]:
    """(checkable requirements, requirement lines no rule can read). Each requirement keeps its source."""
    reqs, unread = [], []
    drawings = _drawing_pages(spec)
    for page, ln, line in spec.iter_lines():
        s = line.strip(" •*-·\t●▪e").strip()
        if len(s) < 4:
            continue
        if page in drawings:
            if parameters(s):
                unread.append({"text": s, "note": "on a drawing page", "source": Source(kind="document", ref=spec.name, page=page, line=ln, quote=s[:300])})
            continue
        ps = [p for p in parameters(s) if not (p["param"] == "length_in" and not MIN_WORDS.search(s) and not MAX_WORDS.search(s))]
        if ps:
            for p in ps:
                if p["param"] == "kva" and re.search(r"switch|bus|breaker|fuse", s, re.I) and not re.search(r"transformer|xfmr|\bups\b|generator|genset", s, re.I):
                    unread.append({"text": s, "note": "kVA is not a switchgear rating (perhaps kV was meant)",
                                   "source": Source(kind="document", ref=spec.name, page=page, line=ln, quote=s[:300])})
                    continue
                if p["param"] == "voltage_class" and re.search(r"\d\s*kV\s*/\s*\d|/\s*\d+(?:\.\d+)?\s*kV", s):
                    continue  # "13.2/7.6 kV" system voltages on drawings are not a rating requirement
                req = {"id": f"r{len(reqs) + 1}", "param": p["param"], "part": p["part"], "value": p["value"], "unit": p["unit"],
                       "mode": _mode(p, s), "text": s, "source": Source(kind="document", ref=spec.name, page=page, line=ln, quote=s[:300])}
                if not any(r["param"] == req["param"] and r["part"] == req["part"] and r["value"] == req["value"] for r in reqs):
                    reqs.append(req)
        elif REQ_WORDS.search(s) and len(s.split()) >= 3:
            unread.append({"text": s, "source": Source(kind="document", ref=spec.name, page=page, line=ln, quote=s[:300])})
    return reqs, unread


def _meets(req: dict, got: dict) -> bool:
    if req["mode"] == "exact":
        return got["value"] == req["value"]
    if req["mode"] == "max":
        return got["value"] <= req["value"]
    return got["value"] >= req["value"]


def _same_family(a: str, b: str) -> bool:
    if a.split()[0] != b.split()[0]:
        return False
    if a.startswith("NEMA"):
        return True
    return any(a in fam and b in fam for fam in UL_FAMILIES)


def check_one(req: dict, offers: list[dict]) -> tuple[str, list[dict]]:
    if req["param"] == "standard":
        named = [o for o in offers if o["param"] == "standard" and o["value"] == req["value"]]
        if named:
            return "complies", named[:2]
        other = [o for o in offers if o["param"] == "standard" and _same_family(o["value"], req["value"])]
        return ("deviates", other[:2]) if other else ("not stated", [])
    cand = [o for o in offers if o["param"] == req["param"] and (req["part"] is None or o["part"] == req["part"])]
    if req["param"] == "current" and req["part"] is None:
        cand = [o for o in cand if o["part"] is None]
    if not cand:
        return "not stated", []
    ok = [o for o in cand if _meets(req, o)]
    bad = [o for o in cand if not _meets(req, o)]
    if ok and not bad:
        return "complies", ok[:2]
    if bad and not ok:
        return "deviates", bad[:2]
    return "unclear", (ok[:1] + bad[:1])


def _say(req: dict) -> str:
    part = f"{req['part']} " if req["part"] else ""
    if req["param"] == "standard":
        return f"meets {req['value']}"
    if req["param"] == "style":
        return f"{req['value']}-style {part}".strip()
    if req["param"] == "phases":
        return f"{req['value']}-phase"
    if req["param"] == "bus_material":
        return f"{req['value']} bus"
    word = {"min": "at least", "max": "at most", "exact": ""}[req["mode"]]
    v = f"{req['value']:g}" if isinstance(req["value"], float) else str(req["value"])
    name = {"current": f"{part}rating", "interrupting": f"{part}interrupting rating", "voltage_class": "voltage class",
            "bil": "BIL", "kva": "rating", "frequency": "frequency", "length_in": "dimension"}.get(req["param"], req["param"])
    return f"{name} {word} {v} {req['unit']}".replace("  ", " ").strip()


def check_compliance(spec_path: str, document_paths: list[str], vendors: list[str] | None = None) -> Envelope:
    spec = load(spec_path)
    reqs, unread = requirements(spec)
    names = vendors or [Path(p).stem.replace("_", " ").title() for p in document_paths]
    findings: list[Finding] = []
    matrix: dict[str, dict] = {}
    sources = [r["source"] for r in reqs]
    counts = {"complies": 0, "deviates": 0, "unclear": 0, "not stated": 0}
    if len(spec.text.strip()) < 40:
        findings.append(Finding(code="spec_unreadable", severity="critical",
                                message=f"{spec.name} has no readable text: no requirement could be read. Check the file (a scan needs OCR)."))
    for name, path in zip(names, document_paths):
        doc = load(path)
        offers = []
        for page, ln, line in doc.iter_lines():
            for p in parameters(line):
                p["source"] = Source(kind="document", ref=doc.name, page=page, line=ln, quote=line.strip()[:300])
                offers.append(p)
        for r in [q for q in reqs if q["param"] == "style"]:  # a named product ("SMU-20") counts wherever the bid names it
            tok = re.compile(r"\b" + re.sub(r"(\d)", r"-?\1", r["value"], count=1) + r"\b", re.I)
            for page, ln, line in doc.iter_lines():
                if tok.search(line) and not any(o["param"] == "style" and o["source"].page == page and o["source"].line == ln for o in offers):
                    offers.append({"param": "style", "part": r["part"], "value": r["value"], "unit": None,
                                   "source": Source(kind="document", ref=doc.name, page=page, line=ln, quote=line.strip()[:300])})
        row = {}
        for r in reqs:
            status, ev = check_one(r, offers)
            counts[status] += 1
            row[r["id"]] = {"status": status, "evidence": [{"value": e["value"], "unit": e["unit"], "source": e["source"].model_dump(mode="json")} for e in ev]}
            srcs = [r["source"]] + [e["source"] for e in ev]
            if status == "deviates":
                got = ", ".join(f"{e['value']:g} {e['unit']}" if isinstance(e["value"], float) else str(e["value"]) for e in ev)
                findings.append(Finding(code="spec_deviation", severity="critical", sources=srcs,
                    message=f"{name}: the specification requires {_say(r)}; the bid states {got}. Not compliant as written: "
                            f"ask {name} to confirm or correct before award."))
            elif status == "unclear":
                findings.append(Finding(code="spec_unclear", severity="warning", sources=srcs,
                    message=f"{name}: the bid states values both meeting and not meeting {_say(r)}. A person checks which one is offered."))
            elif status == "not stated":
                findings.append(Finding(code="spec_not_stated", severity="warning", sources=srcs,
                    message=f"{name}: the bid does not state {_say(r)}. Not assumed to comply: ask {name} to confirm it in writing."))
            sources += [e["source"] for e in ev]
        matrix[name] = row
    for u in unread:
        findings.append(Finding(code="spec_checked_by_person", severity="info", sources=[u["source"]],
                                message=f"Not checked automatically ({u.get('note') or 'no rating or standard the rules can compare'}): \"{u['text'][:140]}\". A person checks it."))
    decided = counts["complies"] + counts["deviates"]
    total = sum(counts.values())
    order = {"critical": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: order[f.severity])
    reasons = []
    if counts["deviates"]:
        reasons.append(f"{counts['deviates']} stated deviation(s) from the specification")
    if counts["not stated"] or counts["unclear"]:
        reasons.append(f"{counts['not stated'] + counts['unclear']} requirement check(s) the bids leave open")
    if unread:
        reasons.append(f"{len(unread)} specification line(s) need a person to check")
    return Envelope(specialist="check_compliance",
                    result={"specification": spec.name,
                            "requirements": [{k: (v.model_dump(mode="json") if isinstance(v, Source) else v) for k, v in r.items()} | {"says": _say(r)} for r in reqs],
                            "checked_by_person": [u["text"] for u in unread], "matrix": matrix, "counts": counts},
                    findings=findings, sources=sources, confidence=round(decided / total, 2) if total else 0.0,
                    needs_human=bool(reasons) or not reqs, review_reasons=reasons or (["No checkable requirement found in the specification"] if not reqs else []))
