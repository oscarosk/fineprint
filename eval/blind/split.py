"""Split the Glenwood Springs 2026-05Q public-records PDF into one file per vendor (pages listed in key.json).

    python eval/blind/split.py path/to/32526_Haga_CORA_2026-05Q.pdf
"""
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

PAGES = {"border_states": range(8, 14), "rexel": range(14, 21), "wesco": range(23, 28), "western_united": range(28, 34)}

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
