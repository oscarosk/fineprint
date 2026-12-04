"""Command line: fineprint <command> ...

  fineprint compare <quote> <quote> [...] [options] compare your own quotes in one step (PDF, .txt or .md)
      --need-by YYYY-MM-DD     date the equipment is needed on site (prices escalation, holds, storage)
      --award-by YYYY-MM-DD    planned award date (default: today) for quote-expiry checks
      --energize YYYY-MM-DD    energization date, for warranty cover
      --index SERIES_ID        official price index, e.g. WPU1175 (default: chosen from the equipment named)
      --allowance item=value   your estimate for excluded scope, e.g. freight=1.5% rigging=18000 (repeatable)
      --delay-cost 50000       what each week of late arrival after the need-by date costs you (prices lateness)
      --scope "a,b,c"          your scope list: each item is marked left out / extra cost / included / not said per bid
      --vendors "A,B,C"        vendor names (default: file names)
      --json                   structured output instead of the deal sheet
  fineprint terms <document>                       read the commercial terms of one document
  fineprint deadlines <project.json> <package>     dated risks against the schedule
  fineprint level <project.json> <package>         true-cost ranking (JSON)
  fineprint sheet <project.json> <package>         one-page deal risk sheet (Markdown)
  fineprint claim <contract> <letter>              audit a price-increase claim
  fineprint indices sync <SERIES_ID>               refresh an official index snapshot (needs internet)
  fineprint demo                                   run everything on the bundled sample project
Add --llm to use the optional model reader (needs ANTHROPIC_API_KEY).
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
    from fineprint.docs import load
    opts = {"--need-by": None, "--award-by": None, "--energize": None, "--index": None, "--vendors": None, "--as-of": None,
            "--scope": None, "--delay-cost": None}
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
    problems = []
    for f in files:
        p = Path(f)
        if not p.exists():
            problems.append(f"{f}: file not found")
        elif p.suffix.lower() not in (".pdf", ".txt", ".md"):
            problems.append(f"{f}: {p.suffix or 'this'} files are not supported yet; save it as PDF or text")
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
                                 scope=[x.strip() for x in opts["--scope"].split(",") if x.strip()] if opts["--scope"] else None,
                                 delay_cost_per_week=float(opts["--delay-cost"].replace(",", "").replace("$", "")) if opts["--delay-cost"] else None)
    if as_json:
        _dump(sp.level_true_cost(proj, pkg, use_llm=use_llm))
    else:
        print(report.deal_sheet(proj, pkg, use_llm=use_llm))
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
