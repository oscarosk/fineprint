"""Get the Glenwood Springs 2026-05Q quotes: download the city's public-records PDF and split it into one file per vendor.

    python eval/blind/split.py                 # downloads the PDF from the city's site (URL in key.json), then splits it
    python eval/blind/split.py path/to.pdf     # or split a copy you already have

The vendors' quotes are not committed to this repository: they belong to the suppliers and the city, and they carry
people's contact details. The city publishes them; this script fetches them from there.
"""
import io
import json
import sys
import urllib.request
from pathlib import Path

from pypdf import PdfReader, PdfWriter

HERE = Path(__file__).parent
PAGES = {"border_states": range(8, 14), "rexel": range(14, 21), "wesco": range(23, 28), "western_united": range(28, 34)}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (fineprint eval; public records download)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        raise SystemExit(f"The city's site did not return a PDF. Download it in a browser from {url} and run:\n"
                         f"    python eval/blind/split.py path/to/the.pdf")
    return data


if __name__ == "__main__":
    if len(sys.argv) > 1:
        src = PdfReader(sys.argv[1])
    else:
        url = json.loads((HERE / "key.json").read_text(encoding="utf-8"))["source_url"]
        print(f"downloading {url}")
        try:
            src = PdfReader(io.BytesIO(fetch(url)))
        except OSError as e:
            raise SystemExit(f"Could not download ({e}). Download it in a browser from {url} and run:\n"
                             f"    python eval/blind/split.py path/to/the.pdf")
    if len(src.pages) < 34:
        raise SystemExit(f"Expected the 37-page release, got {len(src.pages)} pages.")
    out = HERE / "docs"
    out.mkdir(exist_ok=True)
    for name, pages in PAGES.items():
        w = PdfWriter()
        for p in pages:
            w.add_page(src.pages[p - 1])
        with open(out / f"{name}.pdf", "wb") as f:
            w.write(f)
        print(f"wrote {out / name}.pdf (pages {pages.start}-{pages.stop - 1})")
    print("now run: python eval/blind/run.py")
