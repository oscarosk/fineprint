"""Download the manufacturers' published terms of sale listed in answer_key.json.

The documents are the publishers' copyright, so they are not stored in this repository.
This script fetches them from the publishers' own URLs into eval/realdocs/docs/ (git-ignored).
Web pages are converted to plain text; PDFs are saved as they are.

    python eval/realdocs/fetch.py

If a site refuses the download, open the URL in a browser, save the page or PDF into
eval/realdocs/docs/ as <id>.pdf or <id>.txt, and run the evaluation.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).parent
DOCS = HERE / "docs"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"


class _Text(HTMLParser):
    BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "header", "footer", "noscript"):
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "header", "footer", "noscript"):
            self.skip = max(0, self.skip - 1)
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    text = "".join(p.out)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip() + "\n"


def main() -> int:
    key = json.loads((HERE / "answer_key.json").read_text(encoding="utf-8"))
    DOCS.mkdir(exist_ok=True)
    failed = []
    for d in key["documents"]:
        out = DOCS / (d["id"] + (".pdf" if d["kind"] == "pdf" else ".txt"))
        if out.exists() and out.stat().st_size > 1000:
            print(f"  have     {out.name}")
            continue
        try:
            req = urllib.request.Request(d["url"], headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
            if d["kind"] == "pdf":
                if not body.startswith(b"%PDF"):
                    raise ValueError("response is not a PDF")
                out.write_bytes(body)
            else:
                out.write_text(html_to_text(body.decode("utf-8", errors="replace")), encoding="utf-8")
            print(f"  fetched  {out.name}  ({len(body):,} bytes)")
        except Exception as e:  # noqa: BLE001
            failed.append(d)
            print(f"  FAILED   {d['id']}: {e}")
    if failed:
        print("\nSave these by hand (browser: open the URL, Save As into eval/realdocs/docs/):")
        for d in failed:
            print(f"  {d['id']}{'.pdf' if d['kind'] == 'pdf' else '.txt'}  <-  {d['url']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
