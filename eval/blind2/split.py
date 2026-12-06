"""Split the Town of Bluffton generator-quotes PDF into one file per vendor (pages checked against the PDF: 8 pages).

    python eval/blind2/split.py path/to/ITEM-Attachment-001-8b720d16e6bf4562b4ced27dbabe0a32.pdf
"""
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

PAGES = {"EPS": range(1, 2), "PowerSecure": range(2, 5), "Blanchard": range(5, 9)}

if __name__ == "__main__":
    src = PdfReader(sys.argv[1])
    out = Path(__file__).parent / "docs"
    out.mkdir(exist_ok=True)
    for name, pages in PAGES.items():
        w = PdfWriter()
        for p in pages:
            w.add_page(src.pages[p - 1])
        with open(out / f"{name}.pdf", "wb") as f:
            w.write(f)
        print(f"wrote {out / name}.pdf (pages {pages.start}-{pages.stop - 1})")
