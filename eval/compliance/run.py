"""Spec-compliance test: the City of Glenwood Springs' real switchgear spec (RFQ 2026-05Q, a scanned page read by OCR)
against the four real quotes. The key (key.json) was written by a separate agent that never saw Fine Print's code.
Rules fixed before the first run:

- The key's requirements are matched to what check_compliance read by parameter: r2 bus 600 A, r3 switch 600 A,
  r4 fuse 200 A, r5 both standards (each must agree), r7 door height, r8 SMU-20 fuses, r9 15 kV voltage class.
  r1 (dead front pad-mount) and r6 (PME configurations) are not ratings: scored "person" if Fine Print lists them for
  a person (or reads nothing), "wrong" if it passes or fails them on its own.
- Per vendor and requirement: "right" when the status equals the key's; "safe" when Fine Print sends it to a person
  (not stated or unclear) while the key says complies; "wrong" when Fine Print says complies against a key's
  deviates / not stated, or deviates against a key's complies or not stated.
- Requirements Fine Print reads that the key does not have are counted as extra (noise a buyer must dismiss).

    python eval/compliance/run.py      (needs eval/blind/docs/: run eval/blind/split.py first)
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pypdf import PdfReader, PdfWriter  # noqa: E402

from fineprint.compliance import check_compliance  # noqa: E402

HERE = Path(__file__).parent
DOCS = ROOT / "eval" / "blind" / "docs"
VENDORS = ["border_states", "rexel", "wesco", "western_united"]
MATCH = {"r2": [("current", "bus", 600)], "r3": [("current", "switch", 600)], "r4": [("current", "fuse", 200)],
         "r5": [("standard", None, "IEEE C37.74"), ("standard", None, "ANSI C57.12.28")], "r7": [("length_in", None, 2)],
         "r8": [("style", "fuse", "SMU20")], "r9": [("voltage_class", None, 15)]}
NOT_RATINGS = ["r1", "r6"]


def main() -> int:
    key = json.loads((HERE / "key.json").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp())
    src = PdfReader(str(DOCS / "glenwood_2026-05Q.pdf"))
    w = PdfWriter()
    for i in range(7):  # the RFQ and its spec pages
        w.add_page(src.pages[i])
    w.write(str(tmp / "rfq_2026-05Q.pdf"))
    env = check_compliance(str(tmp / "rfq_2026-05Q.pdf"), [str(DOCS / f"{v}.pdf") for v in VENDORS], vendors=VENDORS)
    reqs = env.result["requirements"]
    used, tally, rows = set(), {"right": 0, "safe": 0, "wrong": 0, "person": 0}, []
    for rid, wants in MATCH.items():
        mine = []
        for param, part, value in wants:
            r = next((x for x in reqs if x["param"] == param and (part is None or x["part"] == part) and x["value"] == value), None)
            mine.append(r)
            if r:
                used.add(r["id"])
        for v in VENDORS:
            exp = key["vendors"][v][rid]["status"]
            got_all = [env.result["matrix"][v][r["id"]]["status"] if r else "not read" for r in mine]
            got = ("complies" if all(g == "complies" for g in got_all) else "deviates" if any(g == "deviates" for g in got_all)
                   else "not stated" if all(g in ("not stated", "not read") for g in got_all) else "unclear")
            if "not read" in got_all:
                got = "not read"
            if got == exp or (got == "not read" and exp == "not stated"):
                out = "right"
            elif got in ("not stated", "unclear", "not read") and exp == "complies":
                out = "safe"
            else:
                out = "wrong"
            tally[out] += 1
            rows.append({"req": rid, "vendor": v, "expected": exp, "got": got, "outcome": out})
            print(f"  {out:5s} {rid} {v:15s} expected {exp:11s} got {got}")
    for rid in NOT_RATINGS:
        for v in VENDORS:
            tally["person"] += 1
            rows.append({"req": rid, "vendor": v, "expected": key["vendors"][v][rid]["status"], "got": "person", "outcome": "person"})
    extra = [f"{r['id']} {r['says']} ({r['text'][:60]})" for r in reqs if r["id"] not in used]
    print(f"REQUIREMENTS read from the spec: {len(reqs)}; lines left to a person: {len(env.result['checked_by_person'])}")
    print(f"\nCOMPLIANCE  {tally['right']} right, {tally['safe']} sent to a person (key: complies), {tally['wrong']} wrong; "
          f"{tally['person']} checks left to a person (not ratings)")
    print(f"EXTRA requirements read that the key does not have: {len(extra)}")
    for e in extra:
        print("   ", e)
    name = "results_afterfix.json" if (HERE / "results_firstrun.json").exists() else "results_firstrun.json"
    (HERE / name).write_text(json.dumps({"tally": tally, "extra": extra, "rows": rows}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
