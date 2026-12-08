"""Command line: fineprint <command> ...

  fineprint compare <quote|folder> [...] [options]  compare your own quotes in one step (PDF, Excel, CSV, Word, .txt, .md)
      --need-by YYYY-MM-DD     date the equipment is needed on site (prices escalation, holds, storage)
      --award-by YYYY-MM-DD    planned award date (default: today) for quote-expiry checks
      --energize YYYY-MM-DD    energization date, for warranty cover
      --index SERIES_ID        official price index, e.g. WPU1175 (default: chosen from the equipment named)
      --allowance item=value   your estimate for excluded scope, e.g. freight=1.5% rigging=18000 (repeatable)
      --delay-cost 50000       what each week of late arrival after the need-by date costs you (prices lateness)
      --letters DIR            write a draft letter to each vendor (never sent): what to confirm or negotiate
      --calendar FILE.ics      every date to act on (quote expiries, arrivals, award) as a calendar file
      --xlsx FILE.xlsx         the leveling as an Excel workbook: bids side by side, totals as live formulas, every source
      --rfq rfq.pdf            read the scope list from the RFQ (known items: freight, start-up, training ...), and check
                               each bid against the ratings and standards it specifies
      --spec spec.pdf          check each bid against a specification's ratings and standards
      --scope "a,b,c"          your scope list: each item is marked left out / extra cost / included / not said per bid
      --vendors "A,B,C"        vendor names (default: file names)
      --json                   structured output instead of the deal sheet
  fineprint comply <spec> <bid> [...] [--json]     does each bid meet the spec's ratings and standards?
  fineprint prequal <bid> [...] [--award-by D] [--rfq rfq.pdf] [--list sdn.csv] [--vendors "A,B"] [--json]
                                                   can we award to each bidder, on what its bid shows?
  fineprint leadtime <bid> [...] [--award-by D] [--need-by D] [--approval-weeks N] [--json]
                                                   lead time against the public market: P10/P50/P90 and arrival dates
  fineprint award <bid> [...] [compare options] [--list sdn.csv] [--json]
                                                   bids to an award memo: cost, pre-qualification, spec, what to settle
  fineprint terms <document>                       read the commercial terms of one document
  fineprint deadlines <project.json> <package>     dated risks against the schedule
  fineprint level <project.json> <package>         true-cost ranking (JSON)
  fineprint sheet <project.json> <package>         one-page deal risk sheet (Markdown)
  fineprint claim <contract> <letter>              audit a price-increase claim
  fineprint indices sync <SERIES_ID>               refresh an official index snapshot (needs internet)
  fineprint demo                                   run everything on the bundled sample project
  fineprint web [--port 8765] [--no-browser]       the buyer's page in your browser: drop in quotes, get the deal sheet
Add --llm to use the optional model reader (needs ANTHROPIC_API_KEY, or FINEPRINT_LLM_PROVIDER=local for a model on your
own machine through Ollama or any OpenAI-compatible server: documents never leave it).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from fineprint import report
from fineprint import specialists as sp

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample"


def _dump(env) -> None:
    print(json.dumps(env.model_dump(mode="json"), indent=2, default=str))


def _allowance(spec: str) -> tuple[str, float]:
    item, _, val = spec.partition("=")
    from fineprint.extract.scope import category
    cat = category(item.strip())
    item = cat[0] if cat else re.sub(r"[^a-z0-9]+", "_", item.strip().lower()).strip("_")
    val = val.strip().replace(",", "").replace("$", "")
    if val.endswith("%"):
        return f"{item}_pct", float(val[:-1])
    return f"{item}_usd", float(val)


def _compare(args: list[str], use_llm: bool) -> int:
    from fineprint.docs import SUPPORTED, load
    opts = {"--need-by": None, "--award-by": None, "--energize": None, "--index": None, "--vendors": None, "--as-of": None,
            "--scope": None, "--delay-cost": None, "--rfq": None, "--spec": None, "--letters": None, "--calendar": None,
            "--xlsx": None}
    files, allowances, as_json, i = [], {}, False, 0
    while i < len(args):
        x = args[i]
        if x in opts and i + 1 < len(args):
            opts[x] = args[i + 1]
            i += 2
        elif x == "--allowance" and i + 1 < len(args):
            k, v = _allowance(args[i + 1])
            allowances[k] = v
            i += 2
        elif x == "--json":
            as_json, i = True, i + 1
        else:
            files.append(x)
            i += 1
    expanded = []
    for f in files:  # a folder stands for every quote in it
        p = Path(f)
        if p.is_dir():
            expanded += sorted(str(x) for x in p.iterdir() if x.suffix.lower() in SUPPORTED and not x.name.startswith(("~", ".")))
        else:
            expanded.append(f)
    files = expanded
    scope = [x.strip() for x in opts["--scope"].split(",") if x.strip()] if opts["--scope"] else []
    if opts["--rfq"]:
        from fineprint.extract.scope import rfq_checklist
        if not Path(opts["--rfq"]).exists():
            print(f"--rfq {opts['--rfq']}: file not found")
            return 2
        files = [f for f in files if Path(f).resolve() != Path(opts["--rfq"]).resolve()]  # the RFQ is not a bid
        scope = list(dict.fromkeys(scope + rfq_checklist(load(opts["--rfq"]))))
    if opts["--spec"]:
        if not Path(opts["--spec"]).exists():
            print(f"--spec {opts['--spec']}: file not found")
            return 2
        files = [f for f in files if Path(f).resolve() != Path(opts["--spec"]).resolve()]  # the spec is not a bid
    problems = []
    for f in files:
        p = Path(f)
        if not p.exists():
            problems.append(f"{f}: file not found")
        elif p.suffix.lower() not in SUPPORTED:
            problems.append(f"{f}: {p.suffix or 'this'} files are not supported yet; save it as PDF, Excel, Word or text")
        else:
            try:
                d = load(p)
                if len(d.text.strip()) < 40:
                    problems.append(f"{f}: no readable text (a scanned image?). Run OCR or save as a text PDF, then try again")
            except Exception as e:  # noqa: BLE001
                problems.append(f"{f}: could not be read ({type(e).__name__}: {e})")
    if not files:
        print("Give at least one quote: fineprint compare quote1.pdf quote2.pdf --need-by 2027-09-15")
        return 2
    if problems:
        print("Fine Print could not read every file, so nothing was compared:\n" + "\n".join(f"  - {m}" for m in problems))
        return 2
    vendors = [v.strip() for v in opts["--vendors"].split(",")] if opts["--vendors"] else None
    if vendors and len(vendors) != len(files):
        print(f"--vendors gave {len(vendors)} names for {len(files)} files")
        return 2
    proj, pkg = sp.quick_project(files, need_by=opts["--need-by"], award_by=opts["--award-by"], energize=opts["--energize"],
                                 index=opts["--index"], allowances=allowances or None, as_of=opts["--as-of"], vendors=vendors,
                                 scope=scope or None,
                                 delay_cost_per_week=float(opts["--delay-cost"].replace(",", "").replace("$", "")) if opts["--delay-cost"] else None)
    if as_json:
        _dump(sp.level_true_cost(proj, pkg, use_llm=use_llm))
    else:
        print(report.deal_sheet(proj, pkg, use_llm=use_llm))
        spec = opts["--spec"] or opts["--rfq"]  # an RFQ often carries the specification too
        if spec:
            from fineprint.compliance import check_compliance
            print("\n".join(report.compliance_section(check_compliance(spec, files, vendors=vendors or
                  [Path(f).stem.replace("_", " ").title() for f in files]))))
    if opts["--letters"] or opts["--calendar"]:
        nb = sp.negotiation_brief(proj, pkg, use_llm=use_llm)
        if opts["--letters"]:
            out = Path(opts["--letters"])
            out.mkdir(parents=True, exist_ok=True)
            for vendor, text in nb.result["letters"].items():
                if text:
                    f = out / (re.sub(r"[^A-Za-z0-9]+", "_", vendor).strip("_") + "_letter.txt")
                    f.write_text(text, encoding="utf-8")
                    print(f"draft letter (not sent): {f}", file=sys.stderr)
        if opts["--calendar"]:
            Path(opts["--calendar"]).write_text(nb.result["calendar_ics"], encoding="utf-8")
            print(f"calendar: {opts['--calendar']}", file=sys.stderr)
    if opts["--xlsx"]:
        from fineprint import excel, web
        Path(opts["--xlsx"]).write_bytes(excel.workbook(web.payload(proj, pkg, use_llm=use_llm)))
        print(f"workbook: {opts['--xlsx']}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    use_llm = "--llm" in a
    a = [x for x in a if x != "--llm"]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = a[0]
    if cmd == "compare":
        return _compare(a[1:], use_llm)
    if cmd in ("prequal", "award", "leadtime") and len(a) >= 2:
        val = {k: None for k in ("--award-by", "--need-by", "--rfq", "--spec", "--list", "--vendors", "--approval-weeks",
                                 "--transit-weeks", "--category")}
        files, i = [], 1
        while i < len(a):
            if a[i] in val and i + 1 < len(a):
                val[a[i]] = a[i + 1]
                i += 2
                continue
            if not a[i].startswith("--"):
                files.append(a[i])
            i += 1
        vendors = [v.strip() for v in val["--vendors"].split(",")] if val["--vendors"] else None
        if cmd == "leadtime":
            from fineprint.leadtime import forecast_lead_time
            env = forecast_lead_time(files, vendors=vendors, award_date=val["--award-by"], need_by=val["--need-by"],
                                     approval_weeks=float(val["--approval-weeks"]) if val["--approval-weeks"] else None,
                                     transit_weeks=float(val["--transit-weeks"]) if val["--transit-weeks"] else None,
                                     category=val["--category"])
            if "--json" in a:
                _dump(env)
            else:
                for n, b in env.result["bids"].items():
                    w, q, m = b.get("weeks"), b.get("quoted"), b.get("market")
                    print(f"{n}: {b['category']}; quoted {(str(q['min_weeks']) + '-' + str(q['max_weeks']) + ' wk from ' + q['starts']) if q else 'no lead time'}"
                          f"; market {(str(m['low_weeks']) + '-' + str(m['high_weeks']) + ' wk') if m else 'no public range'}"
                          + (f"; P10/P50/P90 {w['p10']:g}/{w['p50']:g}/{w['p90']:g} wk" if w else "")
                          + (f"; arrives {b['arrival']['p10']} to {b['arrival']['p90']}" if b.get("arrival") else ""))
                    for r in (m or {}).get("sources", []):
                        print(f"    source: {r['source']} — {r['url']}")
                for f in env.findings:
                    print(f"[{f.severity}] {f.message}")
            return 0
        if cmd == "prequal":
            from fineprint.prequal import prequalify_vendor
            env = prequalify_vendor(files, vendors=vendors, award_date=val["--award-by"], rfq_path=val["--rfq"],
                                    screening_list=val["--list"])
            if "--json" in a:
                _dump(env)
            else:
                for n, v in env.result["vendors"].items():
                    print(f"{n}: {v['status']}" + (f" | hold: {'; '.join(v['hold_because'])}" if v["hold_because"] else "")
                          + (f" | settle: {', '.join(v['ask_for'])}" if v["ask_for"] else ""))
                    for k, c in v["checks"].items():
                        ev = (c.get("evidence") or [{}])[0]
                        where = f"  (p.{ev.get('page')}: {str(ev.get('quote', ''))[:70]!r})" if ev.get("quote") else ""
                        print(f"    {k}: {c['status']}{where}")
                for f in env.findings:
                    print(f"[{f.severity}] {f.message}")
            return 0
        from fineprint.award import award_package
        env = award_package(files, vendors=vendors, need_by=val["--need-by"], award_by=val["--award-by"], rfq_path=val["--rfq"],
                            spec_path=val["--spec"], screening_list=val["--list"], use_llm=bool(use_llm))
        if "--json" in a:
            _dump(env)
        else:
            print(env.result.get("memo_markdown") or json.dumps(env.result, indent=2, default=str))
        return 0
    if cmd == "comply" and len(a) >= 3:
        from fineprint.compliance import check_compliance
        env = check_compliance(a[1], [x for x in a[2:] if not x.startswith("--")])
        if "--json" in a:
            _dump(env)
        else:
            print("\n".join(report.compliance_section(env)))
        return 0
    if cmd == "web":
        from fineprint import web
        return web.main(a[1:], use_llm)
    if cmd == "terms":
        _dump(sp.read_terms(a[1], use_llm=use_llm))
    elif cmd == "deadlines":
        _dump(sp.check_deadlines(a[1], a[2], use_llm=use_llm))
    elif cmd == "level":
        _dump(sp.level_true_cost(a[1], a[2], use_llm=use_llm))
    elif cmd == "sheet":
        print(report.deal_sheet(a[1], a[2], use_llm=use_llm))
    elif cmd == "claim":
        _dump(sp.audit_claim(a[1], a[2]))
    elif cmd == "indices" and a[1:2] == ["sync"]:
        from fineprint.indices.data import sync
        print(f"wrote {sync(a[2])}")
    elif cmd == "demo":
        proj = str(SAMPLE / "project.json")
        print(report.deal_sheet(proj, "SWGR-1", use_llm=use_llm))
        print(report.deal_sheet(proj, "XFMR-1", use_llm=use_llm))
        for c in ("claim1", "claim2"):
            env = sp.audit_claim(str(SAMPLE / "claims" / f"{c}_contract.md"), str(SAMPLE / "claims" / f"{c}_letter.md"))
            print(f"## Claim audit: {c}\n")
            print("\n".join(f"- {f.message}" for f in env.findings) or "- no issue found")
            print("\nWorking:\n" + "\n".join(f"  {s}" for s in env.result.get("steps", [])) + "\n")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
