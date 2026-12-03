"""Command line: fineprint <command> ...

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
import sys
from pathlib import Path

from fineprint import report
from fineprint import specialists as sp

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample"


def _dump(env) -> None:
    print(json.dumps(env.model_dump(mode="json"), indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    use_llm = "--llm" in a
    a = [x for x in a if x != "--llm"]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = a[0]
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
