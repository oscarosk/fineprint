"""Split the two public PDFs into one file per vendor. Page ranges were checked against the real PDFs before the first
run (the key's ranges were estimates from text extraction; no expected value was changed).

    python eval/blind3/split.py HAMBURG.pdf TUPELO.pdf
"""
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

PAGES = {0: {"H1": (2, 8), "H2": (9, 13), "H3": (14, 15)},
         1: {"T1": (4, 24), "T2": (25, 32), "T3": (33, 39), "T4": (40, 46)}}

if __name__ == "__main__":
    out = Path(__file__).parent / "docs"
    out.mkdir(exist_ok=True)
    for i, src in enumerate(sys.argv[1:3]):
        r = PdfReader(src)
        for name, (a, b) in PAGES[i].items():
            w = PdfWriter()
            for p in range(a, b + 1):
                w.add_page(r.pages[p - 1])
            with open(out / f"{name}.pdf", "wb") as f:
                w.write(f)
            print(f"{name}: pages {a}-{b}")
