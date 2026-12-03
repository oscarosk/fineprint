"""Load quotes and contracts, and locate verbatim text with page and line numbers.

Document text is treated strictly as data. Nothing in a document is ever followed as an
instruction (see INJECTION_PATTERNS and docs.suspicious_lines).
"""
from __future__ import annotations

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

    @property
    def text(self) -> str:
        return "\n".join("\n".join(p.lines) for p in self.pages)

    def iter_lines(self):
        for p in self.pages:
            for i, line in enumerate(p.lines, start=1):
                yield p.number, i, line


def load(path: str | Path) -> Document:
    """Load a PDF, .txt or .md file. Markdown/text files may mark pages with a line '--- page N ---'."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = [Page(i + 1, (pg.extract_text() or "").splitlines()) for i, pg in enumerate(reader.pages)]
        return Document(path.name, pages)
    raw = path.read_text(encoding="utf-8", errors="replace")
    return from_text(path.name, raw)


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
]


def suspicious_lines(doc: Document) -> list[tuple[int, int, str]]:
    """Lines that look like instructions aimed at an AI. Reported, never obeyed."""
    hits = []
    for page, line_no, line in doc.iter_lines():
        if any(re.search(p, line, re.I) for p in INJECTION_PATTERNS):
            hits.append((page, line_no, line.strip()))
    return hits
