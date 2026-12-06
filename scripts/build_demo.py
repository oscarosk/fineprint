"""Build the read-only demo (docs/demo/index.html): the same page as `fineprint web`, with the sample bids' results
saved into it, so it opens with nothing to install. Re-run after changing the code: python scripts/build_demo.py"""
import json
from pathlib import Path

from fineprint import web

ROOT = Path(__file__).resolve().parent.parent
out = ROOT / "docs" / "demo" / "index.html"
data = {k: web.sample(k) for k in web.SAMPLES}
for k, d in data.items():
    assert not d.get("error"), (k, d)
    d["seconds"] = "under 1"  # timing of this build machine, not of the reader's
cfg = json.dumps({"live": False, "samples": web.SAMPLES, "data": data}, default=str).replace("</", "<\\/")
html = web.PAGE.read_text(encoding="utf-8").replace("/*FINEPRINT_CONFIG*/", "window.FP_CONFIG = " + cfg + ";")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html, encoding="utf-8")
from fineprint import excel  # noqa: E402
for k, d in data.items():  # the read-only copy has no server, so its workbooks are built here
    (out.parent / f"fineprint_{k}.xlsx").write_bytes(excel.workbook(d))
print(f"wrote {out} ({len(html) // 1024} KB)")
