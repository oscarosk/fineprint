"""fineprint web: the buyer's page. Drop in quotes, get the deal sheet with every source, letters and a calendar.

It calls the same specialists as the MCP server and the command line; nothing here decides anything on its own.
Files are read in a temporary folder that is deleted when the answer is sent. Nothing is kept, and by default
nothing leaves the machine: the rules reader needs no network. Standard library only (no web framework).

    fineprint web                      open http://127.0.0.1:8765 in your browser
    fineprint web --port 9000 --no-browser
    fineprint web --host 0.0.0.0       to host it (for example in a container); see the Dockerfile
    fineprint web --llm                also let the model read (needs ANTHROPIC_API_KEY; documents are sent to the model)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import webbrowser
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fineprint import report
from fineprint import specialists as sp
from fineprint.docs import load

PAGE = Path(__file__).resolve().parent / "static" / "index.html"
SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample" / "project.json"
SAMPLES = {"SWGR-1": "Switchgear: three bids (sample, fictional vendors)", "XFMR-1": "Transformer: two bids (sample, fictional vendors)"}
MAX_FILES, MAX_BYTES, MAX_LINES = 12, 30 * 1024 * 1024, 1500


def payload(project_path: str, package_id: str, use_llm: bool = False, hide: str | None = None) -> dict:
    """Everything the page shows, from the specialists' own envelopes."""
    t0 = time.time()
    proj = json.loads(Path(project_path).read_text(encoding="utf-8"))
    pkg = next(p for p in proj["packages"] if p["id"] == package_id)
    base = Path(project_path).parent
    lv = sp.level_true_cost(project_path, package_id, use_llm=use_llm)
    nb = sp.negotiation_brief(project_path, package_id, use_llm=use_llm)
    sc = sp.check_scope([str(base / b["file"]) for b in pkg["bids"]], checklist=pkg.get("scope_checklist"),
                        vendors=[b["vendor"] for b in pkg["bids"]])
    sheet = report.deal_sheet(project_path, package_id, use_llm=use_llm)
    docs = []
    for b in pkg["bids"]:  # what the "Read" step shows: the bid's own text and what was found in it, line by line
        path = str(base / b["file"])
        env = sp.read_terms(path, use_llm=use_llm)
        pages, budget = [], MAX_LINES
        for pg in load(path).pages:
            lines = pg.lines[:budget]
            budget -= len(lines)
            pages.append({"n": pg.number, "lines": [ln[:300] for ln in lines]})
            if budget <= 0:
                break
        docs.append({"vendor": b["vendor"], "file": Path(b["file"]).name, "pages": pages, "truncated": budget <= 0,
                     "terms": [{"type": t["type"], "summary": t["summary"], "page": t["source"]["page"], "line": t["source"]["line"],
                                "quote": t["source"]["quote"], "by": t["extracted_by"], "standard_terms": t.get("standard_terms")}
                               for t in env.result["terms"]],
                     "flags": [f.model_dump(mode="json") for f in env.findings]})
    brief = nb.model_dump(mode="json")
    brief["result"].pop("level", None)  # already in "level"
    from fineprint.money import localize
    docs = localize(docs, lv.result.get("currency", "USD"))
    from fineprint.prequal import prequalify_vendor
    pq = prequalify_vendor([str(base / b["file"]) for b in pkg["bids"]], vendors=[b["vendor"] for b in pkg["bids"]],
                           award_date=pkg.get("award_date"))
    from fineprint.leadtime import forecast_lead_time
    lt = forecast_lead_time([str(base / b["file"]) for b in pkg["bids"]], vendors=[b["vendor"] for b in pkg["bids"]],
                            award_date=pkg.get("award_date"), need_by=pkg.get("need_on_site"),
                            transit_weeks=round(pkg["transit_days"] / 7, 1) if pkg.get("transit_days") else None)
    memo = ""
    try:
        if pkg.get("loss_factors"):  # the memo cannot price transformer losses yet, so it would rank differently
            raise ValueError("losses")
        from fineprint.award import award_package
        aw = award_package([str(base / b["file"]) for b in pkg["bids"]], vendors=[b["vendor"] for b in pkg["bids"]],
                           need_by=pkg.get("need_on_site"), award_by=pkg.get("award_date"), use_llm=False,
                           allowances={k: v for k, v in (pkg.get("allowances") or {}).items() if not k.startswith("_")} or None,
                           delay_cost_per_week=pkg.get("delay_cost_per_week"))
        memo = (aw.result or {}).get("memo_markdown", "")
    except Exception:  # the memo is an extra; never fail the page for it
        memo = ""
    out = {"package": package_id, "award_memo_md": memo, "prequal": pq.model_dump(mode="json"), "leadtime": lt.model_dump(mode="json"), "vendors": [b["vendor"] for b in pkg["bids"]],
           "files": [Path(b["file"]).name for b in pkg["bids"]],
           "documents": docs, "level": lv.model_dump(mode="json"), "brief": brief, "scope": sc.model_dump(mode="json"), "sheet_md": sheet,
           "mode": "rules + model" if use_llm else "rules only", "seconds": round(time.time() - t0, 2)}
    text = json.dumps(out, default=str)
    if hide:  # never show the server's temporary folder
        import os
        for h in (hide + os.sep, hide + "/", hide):
            text = text.replace(json.dumps(h)[1:-1], "")
    return json.loads(text)


def sample(package_id: str = "SWGR-1") -> dict:
    if not SAMPLE.exists():
        return {"error": "The sample bids ship with the repository (data/sample). Install from a clone: pip install -e ."}
    if package_id not in SAMPLES:
        return {"error": f"Unknown sample {package_id!r}"}
    return payload(str(SAMPLE), package_id)


def _number(s: str | None) -> float | None:
    s = (s or "").replace(",", "").replace("$", "").strip()
    return float(s) if s else None


def compare(files: list[tuple[str, str, bytes]], form: dict[str, str], use_llm: bool = False) -> dict:
    """The page's 'compare' button: the same checks and the same one-package project as `fineprint compare`.
    files are (form field, file name, bytes); the field 'rfq_file' marks the RFQ, which is read for scope, not as a bid."""
    from fineprint.cli import _allowance
    from fineprint.docs import SUPPORTED, load
    from fineprint.extract.scope import rfq_checklist
    if not files:
        return {"error": "Add at least one quote."}
    if len(files) > MAX_FILES + 1:
        return {"error": f"At most {MAX_FILES} files at a time."}
    work = Path(tempfile.mkdtemp(prefix="fineprint_web_"))
    try:
        paths, problems, rfq = [], [], None
        for i, (field, name, data) in enumerate(files):
            safe = re.sub(r"[^A-Za-z0-9._ -]+", "_", Path(name or f"quote{i + 1}").name).strip() or f"quote{i + 1}"
            p = work / safe
            if p.exists():
                p = work / f"{i + 1}_{safe}"
            p.write_bytes(data)
            if p.suffix.lower() not in SUPPORTED:
                problems.append(f"{safe}: {p.suffix or 'this'} files are not supported yet; save it as PDF, Excel, Word or text")
                continue
            try:
                if len(load(p).text.strip()) < 40:
                    problems.append(f"{safe}: no readable text (a scanned image?). Run OCR or save it as a text PDF, then try again")
                    continue
            except Exception as e:  # noqa: BLE001
                problems.append(f"{safe}: could not be read ({type(e).__name__})")
                continue
            if field == "rfq_file":
                rfq = p
            else:
                paths.append(str(p))
        if problems:
            return {"error": "Fine Print could not read every file, so nothing was compared.", "problems": problems}
        if not paths:
            return {"error": "Only the RFQ was given: add the quotes too."}
        vendors = [v.strip() for v in form.get("vendors", "").split(",") if v.strip()] or None
        if vendors and len(vendors) != len(paths):
            return {"error": f"{len(vendors)} vendor names for {len(paths)} quotes: give one name per quote, in order, or none."}
        scope = [x.strip() for x in form.get("scope", "").split(",") if x.strip()]
        if rfq:
            scope = list(dict.fromkeys(scope + rfq_checklist(load(rfq))))
        allowances = dict(_allowance(a) for a in re.split(r"[,\n]", form.get("allowances", "")) if "=" in a)
        try:
            delay = _number(form.get("delay_cost"))
        except ValueError:
            return {"error": "Cost of a week's delay: give a number, for example 50000."}
        for k in ("need_by", "award_by", "energize"):
            if form.get(k) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", form[k]):
                return {"error": f"{k.replace('_', ' ')}: use YYYY-MM-DD."}
        proj, pkg = sp.quick_project(paths, need_by=form.get("need_by") or None, award_by=form.get("award_by") or None,
                                     energize=form.get("energize") or None, index=form.get("index") or None,
                                     allowances=allowances or None, vendors=vendors, workdir=str(work), scope=scope or None,
                                     delay_cost_per_week=delay)
        out = payload(proj, pkg, use_llm=use_llm, hide=str(work))
        if rfq and not out.get("error"):  # the RFQ's ratings and standards, checked against every bid
            from fineprint.compliance import check_compliance
            env = check_compliance(str(rfq), paths, vendors=out["vendors"])
            out["compliance"] = json.loads(json.dumps(env.model_dump(mode="json"), default=str).replace(json.dumps(str(work))[1:-1], ""))
            out["sheet_md"] += "\n" + "\n".join(report.compliance_section(env))
        return out
    except Exception as e:  # noqa: BLE001  (the page always gets words, never a stack trace)
        return {"error": f"Something went wrong while comparing ({type(e).__name__}: {str(e)[:200]}). Nothing was kept."}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _parse_multipart(content_type: str, body: bytes) -> tuple[list[tuple[str, str, bytes]], dict[str, str]]:
    msg = BytesParser(policy=email_policy).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    files, form = [], {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        data = part.get_payload(decode=True) or b""
        if filename:
            files.append((name or "quotes", filename, data))
        elif name:
            form[name] = data.decode("utf-8", "replace").strip()
    return files, form


_RUNS: dict[str, int] = {}


def hosted_model_on() -> bool:
    """On the hosted copy, the model reader may be switched on for uploads with FINEPRINT_HOSTED_LLM=1 and an API key,
    within a daily cap of uploads (FINEPRINT_LLM_DAILY_RUNS, default 150: about $1 a day at Claude Haiku 5.5 prices).
    Past the cap, uploads are read by rules only, and the page says so."""
    if not (os.getenv("FINEPRINT_HOSTED_LLM") and os.getenv("ANTHROPIC_API_KEY")):
        return False
    from datetime import date as _date
    return _RUNS.get(_date.today().isoformat(), 0) < int(os.getenv("FINEPRINT_LLM_DAILY_RUNS", "150"))


def _count_run() -> None:
    from datetime import date as _date
    k = _date.today().isoformat()
    _RUNS.clear() if k not in _RUNS else None
    _RUNS[k] = _RUNS.get(k, 0) + 1


def make_handler(use_llm: bool = False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "fineprint"

        def log_message(self, fmt, *args):  # quiet: no file names in the console
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj: dict, code: int = 200) -> None:
            self._send(code, json.dumps(obj, default=str).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                html = PAGE.read_text(encoding="utf-8").replace("/*FINEPRINT_CONFIG*/", "window.FP_CONFIG = " + json.dumps(
                    {"live": True, "samples": SAMPLES, "model": use_llm or hosted_model_on(),
                     "hosted": bool(os.getenv("FINEPRINT_HOSTED"))}) + ";")
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            elif path.startswith("/api/sample"):
                pkg = (self.path.split("package=")[1].split("&")[0] if "package=" in self.path else "SWGR-1")
                self._json(sample(pkg))
            elif path == "/healthz":
                self._json({"ok": True})
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):  # noqa: N802
            if self.path.split("?")[0] == "/api/xlsx":  # the page sends back the result it shows; the workbook is built from it
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BYTES:
                    return self._json({"error": "Result too large."}, 413)
                try:
                    from fineprint import excel
                    data = excel.workbook(json.loads(self.rfile.read(n)))
                except Exception as e:  # noqa: BLE001
                    return self._json({"error": f"Could not build the workbook ({type(e).__name__})."}, 400)
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.send_header("Content-Disposition", 'attachment; filename="fineprint_leveling.xlsx"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if self.path.split("?")[0] != "/api/compare":
                return self._send(404, b"not found", "text/plain")
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BYTES:
                return self._json({"error": f"Files too large together (limit {MAX_BYTES // 1024 // 1024} MB)."}, 413)
            ctype = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in ctype:
                return self._json({"error": "Send the quotes as a form upload."}, 400)
            files, form = _parse_multipart(ctype, self.rfile.read(n))
            on = use_llm or hosted_model_on()
            if on and not use_llm:
                _count_run()
            self._json(compare(files, form, use_llm=on))

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True, use_llm: bool = False) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(use_llm))
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}"
    print(f"Fine Print is running at {url}  ({'rules + model' if use_llm else 'rules only: offline, nothing leaves this machine'}). "
          f"Ctrl+C to stop.")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main(args: list[str], use_llm: bool = False) -> int:
    host, port, browser = "127.0.0.1", 8765, True
    i = 0
    while i < len(args):
        if args[i] == "--host" and i + 1 < len(args):
            host, i = args[i + 1], i + 2
        elif args[i] == "--port" and i + 1 < len(args):
            port, i = int(args[i + 1]), i + 2
        elif args[i] == "--no-browser":
            browser, i = False, i + 1
        else:
            print(__doc__)
            return 2
    serve(host, port, browser, use_llm)
    return 0
