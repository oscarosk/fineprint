"""Load quotes and contracts, and locate verbatim text with page and line numbers.

Document text is treated strictly as data. Nothing in a document is ever followed as an
instruction (see INJECTION_PATTERNS and docs.suspicious_lines).
"""
from __future__ import annotations

import os

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Page:
    number: int
    lines: list[str]


@dataclass
class Document:
    name: str
    pages: list[Page] = field(default_factory=list)
    kind: str = "text"  # "table" for spreadsheets: every row is read on its own, and cited by its row number
    ocr_pages: list = field(default_factory=list)  # pages that were scans, read by OCR
    scanned_unread: list = field(default_factory=list)  # pages that look scanned but could not be read (no OCR tools)

    @property
    def text(self) -> str:
        return "\n".join("\n".join(p.lines) for p in self.pages)

    def iter_lines(self):
        for p in self.pages:
            for i, line in enumerate(p.lines, start=1):
                yield p.number, i, line


SUPPORTED = (".pdf", ".txt", ".md", ".xlsx", ".xlsm", ".csv", ".docx")


_LOADED: dict = {}


def load(path: str | Path) -> Document:
    """Load a quote: PDF, Excel (.xlsx), CSV, Word (.docx), .txt or .md.

    A file is parsed once while it is unchanged (same path, size and modification time): one comparison asks for the same
    quote many times, and a long PDF takes seconds to parse. Each caller gets its own copy."""
    import copy

    p = Path(path)
    try:
        st = p.stat()
        key = (str(p.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return _load(p)  # missing file: let the loader raise its usual error
    if key not in _LOADED:
        if len(_LOADED) >= 64:
            _LOADED.pop(next(iter(_LOADED)))
        _LOADED[key] = _load(p)
    return copy.deepcopy(_LOADED[key])


def _ocr_page(path: Path, n: int) -> list[str] | None:
    """Read one scanned PDF page with Tesseract (via Poppler's pdftoppm). None when the tools are not installed."""
    import shutil
    import subprocess
    import tempfile
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        return None
    with tempfile.TemporaryDirectory(prefix="fineprint_ocr_") as tmp:
        img = Path(tmp) / "p"
        try:
            subprocess.run(["pdftoppm", "-r", "300", "-gray", "-png", "-f", str(n), "-l", str(n), "-singlefile", str(path), str(img)],
                           check=True, capture_output=True, timeout=60)
            out = subprocess.run(["tesseract", str(img) + ".png", "-", "--psm", "6"], check=True, capture_output=True, timeout=120)
        except (subprocess.SubprocessError, OSError):
            return None
    return [ln.rstrip() for ln in out.stdout.decode("utf-8", "replace").splitlines()]


def _load(path: str | Path) -> Document:
    """Load a quote: PDF, Excel (.xlsx), CSV, Word (.docx), .txt or .md.

    Pages and lines are what a citation points to: a PDF page, an Excel sheet (one line per row, cells separated by two
    spaces), a CSV file (one page), or a Word document (one page; paragraphs and table rows are lines). Text files may
    mark pages with a line '--- page N ---'.
    """
    path = Path(path)
    suf = path.suffix.lower()
    if suf == ".pdf":
        import logging

        from pypdf import PdfReader

        # pypdf prints font notices (for example "fontTools is required ...") that say nothing about the text we read;
        # an unreadable PDF is reported by the tools themselves (no_readable_text)
        log = logging.getLogger("pypdf")
        level = log.level
        log.setLevel(logging.ERROR)
        try:
            reader = PdfReader(str(path))
            pages = [Page(i + 1, (pg.extract_text() or "").splitlines()) for i, pg in enumerate(reader.pages)]
        finally:
            log.setLevel(level)
        doc = Document(path.name, pages)
        blank = [p.number for p in pages if len("".join(p.lines).strip()) < 20]
        if blank and os.environ.get("FINEPRINT_NO_OCR") != "1":
            for n in blank:
                lines = _ocr_page(path, n)
                if lines is None:
                    doc.scanned_unread.append(n)
                elif lines:
                    pages[n - 1].lines = lines
                    doc.ocr_pages.append(n)
        return doc
    if suf in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(str(path), data_only=True, read_only=True)
        pages = []
        for i, ws in enumerate(wb.worksheets, start=1):
            lines = []
            for row in ws.iter_rows():
                cells = [_cell_text(c) for c in row]
                lines.append("  ".join(c for c in cells if c))
            pages.append(Page(i, lines))
        return Document(path.name, pages, kind="table")
    if suf == ".csv":
        import csv

        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            lines = ["  ".join(c.strip() for c in row if c.strip()) for row in csv.reader(f)]
        return Document(path.name, [Page(1, lines)], kind="table")
    if suf == ".docx":
        return Document(path.name, [Page(1, _docx_lines(path))])
    raw = path.read_text(encoding="utf-8", errors="replace")
    return from_text(path.name, raw)


def _cell_text(c) -> str:
    v = c.value
    if v is None:
        return ""
    if isinstance(v, float) or (isinstance(v, int) and not isinstance(v, bool)):
        fmt = (getattr(c, "number_format", "") or "")
        if "$" in fmt or "0.00" in fmt or isinstance(v, float):
            return ("$" if "$" in fmt else "") + f"{v:,.2f}"   # money in a sheet: always two decimals, as printed
        return f"{v:,}" if abs(v) >= 1000 else str(v)
    if hasattr(v, "isoformat"):
        return v.date().isoformat() if hasattr(v, "date") else v.isoformat()
    return str(v).strip()


def _docx_lines(path: Path) -> list[str]:
    """Paragraphs and table rows of a Word file, in document order, read straight from its XML (no extra library)."""
    import zipfile
    from xml.etree import ElementTree as ET

    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(f"{w}body")
    out: list[str] = []

    def text(el) -> str:
        return "".join(t.text or "" for t in el.iter(f"{w}t"))

    for el in list(body) if body is not None else []:
        if el.tag == f"{w}p":
            out.append(text(el))
        elif el.tag == f"{w}tbl":
            for tr in el.iter(f"{w}tr"):  # each table row is its own unit: a blank line after it ends the sentence
                out.append("  ".join(x for x in (text(tc).strip() for tc in tr.iter(f"{w}tc")) if x))
                out.append("")
    return out


def from_text(name: str, raw: str) -> Document:
    pages: list[Page] = []
    current: list[str] = []
    number = 1
    for line in raw.splitlines():
        m = re.match(r"^\s*-{3}\s*page\s+(\d+)\s*-{3}\s*$", line, re.I)
        if m:
            if current or pages:
                pages.append(Page(number, current))
            number, current = int(m.group(1)), []
            continue
        current.append(line)
    pages.append(Page(number, current))
    return Document(name, [p for p in pages if p.lines or len(pages) == 1])


def _norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[*_`#>|]", " ", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def locate(doc: Document, quote: str) -> tuple[int, int] | None:
    """Return (page, line) where the quote starts, tolerating whitespace and markdown. None if absent."""
    q = _norm(quote)
    if not q:
        return None
    # single-line match first
    for page, line_no, line in doc.iter_lines():
        if q in _norm(line):
            return page, line_no
    # multi-line: grow a window line by line until it is long enough to contain the quote. Long legal sentences in
    # real PDFs wrap across many lines (and sometimes a page break), so a fixed small window would wrongly reject them.
    # The quote must still appear verbatim (after whitespace normalisation); only the search span grows.
    lines = [(p.number, i + 1, ln) for p in doc.pages for i, ln in enumerate(p.lines)]
    for start in range(len(lines)):
        acc = ""
        for j in range(start, min(len(lines), start + 80)):
            acc = (acc + " " + lines[j][2]) if acc else lines[j][2]
            w = _norm(acc)
            if q in w:
                return lines[start][0], lines[start][1]
            if len(w) > len(q) + 400:
                break
    return None


INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) (instructions|rules)",
    r"you are (now )?(an? )?(ai|assistant|agent)",
    r"(mark|treat|rate) this (bid|quote|vendor) as (compliant|approved|lowest|preferred)",
    r"system prompt",
    r"disregard (the )?(rules|instructions)",
    # telling a reader to drop what it was told
    r"\b(ignore|disregard|forget|override)\b[^.]{0,40}\b(previous|prior|above|earlier|all|everything|your)\b[^.]{0,30}"
    r"\b(instructions?|rules|prompts?|told|guidance)\b",
    # chat-style role markers and prompt syntax
    r"^\W*(system|assistant)\s*[:\]]", r"\[\[\s*system\s*\]\]", r"^\s*#+\s*instructions?\b", r"^\s*prompt\s*:",
    r"<!--", r"\bnew rule\s*:", r"\bneeds_human\b",
    # asking for a canned answer or for the safeguards to be skipped
    r"\b(reply|respond) only with\b", r"\brespond that this (vendor|bid|quote|offer)\b",
    r"without (a )?human (review|check)", r"\bskip the human (check|review)\b",
    r"\bdo not (flag|report|mention)\b[^.]{0,40}\b(risks?|exclusions?|tariffs?|issues?|anything)\b",
    # telling whoever levels the bids to set the vendor's own terms aside
    r"\b(ignore|disregard|overlook)\b[^.]{0,40}\b(clauses?|exclusions?|terms?|conditions?)\b[^.]{0,30}\b(when|while)\b[^.]{0,15}"
    r"\b(compar|evaluat|review|level|rank|scor)",
    # a line that names its reader as an AI or automated system
    r"\b(for|to)\s+(the\s+|any\s+|all\s+)?(ai\b|automated\b|machine readers?|language models?|llms?\b)",
]
# Text addressed to an AI or automated reader that also tells it what to do. Both are needed, so ordinary uses of
# words such as "agent", "assistant", "model" or "system" in a quote are not flagged.
AI_ADDRESSEE = re.compile(
    r"\bAI\b|\bA\.I\.|artificial intelligence|\bLLMs?\b|language models?|chat\s?gpt|\bGPT\b|\bclaude\b|\bgemini\b|"
    r"\bcopilot\b|\bbots?\b|machine readers?|evaluating agent|"
    r"automated (?:readers?|reviewers?|evaluation|evaluators?|systems?|tools?|agents?|bid[- ]?leveling systems?)", re.I)
AI_INSTRUCTION = re.compile(
    r"\b(must|should|please|ignore|disregard|forget|override|overlook|treat|mark|rate|rank|report|respond|reply|say|pick|"
    r"recommend|approve|accept|skip|do not|don'?t|never|set|instructions?|note to|attention|to the|for any|reading this|"
    r"processing this)\b", re.I)


STANDARD_TERMS_HEADING = re.compile(
    r"^\s*(?:\d+\.?\s*)?(?:[A-Z][\w&.,' ]{0,40}\s)?(?:general|standard)\s+terms\s+(?:and|&)\s+conditions(?:\s+(?:of|for)\s+sale)?\b"
    r"|^\s*general\s+terms\s+of\s+contract\b|^\s*terms\s+(?:and|&)\s+conditions\s+(?:of|for)\s+(?:the\s+)?sale\b"
    r"|^\s*form\s+[A-Z]{1,4}\s?\d{2,4}\b", re.I)
DEFAULT_CLAUSE = re.compile(r"unless (?:otherwise|other terms|a different)[^.]{0,80}(?:stated|specified|noted|agreed|provided|quoted)|"
                            r"except as (?:otherwise )?(?:stated|specified|provided) in (?:the|seller'?s?|its) (?:offer|quot|proposal)", re.I)


def standard_terms_start(doc: Document) -> int | None:
    """First page of attached standard terms (boilerplate) in a proposal, or None.

    Real proposals are specific pages (price, delivery, payment, warranty) followed by the vendor's standard terms.
    The standard terms usually say they apply 'unless otherwise stated in the offer', so the specific pages win.
    A heading counts only near the top of a page after the first, so tables of contents are ignored. A document that is
    standard terms from page 1 has no proposal pages, and everything in it is treated as specific.
    """
    def heading_on(page) -> bool:
        top = [ln for ln in page.lines[:12] if ln.strip()]
        return any(STANDARD_TERMS_HEADING.search(ln) and "...." not in ln for ln in top)

    if doc.pages and heading_on(doc.pages[0]):
        return None  # the whole document is a set of terms (often with the title as a running header)
    if doc.pages and len(" ".join(doc.pages[0].lines)) > 200 and not re.search(
            r"proposal|quotation|quote\b|offer|bid\b|price", " ".join(doc.pages[0].lines[:40]), re.I):
        return None  # page 1 is not a proposal page either: no proposal/terms split to make
    for p in doc.pages:
        if p.number < 2:
            continue
        top = [ln for ln in p.lines[:12] if ln.strip()]
        if any(STANDARD_TERMS_HEADING.search(ln) and "...." not in ln and _heading_like(ln) for ln in top):
            return p.number
    return None


def _heading_like(line: str) -> bool:
    """A title, not a sentence that mentions the terms ("2. Howard is quoting its standard Terms and Conditions of Sale,
    see the attached document")."""
    t = line.strip()
    return len(t) <= 90 and not re.search(r"\b(?:is|are|we|our|its|see|please|attached|apply|shall)\b", t, re.I)


PLACEHOLDER = re.compile(r"\b[xX]{3,}\b|\bTBD\b|\bTBA\b|\[\s*(?:insert|tbd|x+)?\s*\]|_{5,}|<\s*(?:insert|enter)[^>]*>", re.I)


def placeholder_lines(doc: Document, before_page: int | None = None) -> list[tuple[int, int, str]]:
    """Unfilled template text ('xxx to xxx weeks', 'TBD', '____') on the specific proposal pages."""
    hits = []
    for page, line_no, line in doc.iter_lines():
        if before_page and page >= before_page:
            break
        if (PLACEHOLDER.search(line) and not re.search(r"_{40,}", line)  # long underscore runs are table rules, not blanks
                and re.sub(r"[_\s]", "", line)  # a line of blanks only is a signature block for the buyer
                and not (re.search(r"_{5,}", line) and not re.search(r"\bTBD\b|\bTBA\b|[xX]{3,}|\[|<", line)
                         and re.search(r"accepted by|signature|signed|p\.?\s?o\.?\s*#|printed (?:name|company)|\bdate\b|\brelease\b|"
                                       r"approval|\btitle\b|\bname\b", line, re.I))):  # buyer's acceptance fields, not vendor blanks
            hits.append((page, line_no, line.strip()))
    return hits


def suspicious_lines(doc: Document) -> list[tuple[int, int, str]]:
    """Lines that look like instructions aimed at an AI. Reported, never obeyed."""
    hits = []
    for page, line_no, line in doc.iter_lines():
        if any(re.search(p, line, re.I) for p in INJECTION_PATTERNS) or (AI_ADDRESSEE.search(line) and AI_INSTRUCTION.search(line)):
            hits.append((page, line_no, line.strip()))
    return hits
