"""Score prequalify_vendor's terms reading against key.json (written before the code). Prints every bid."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fineprint.prequal import load, terms_position  # noqa: E402

key = json.loads((Path(__file__).parent / "key.json").read_text())
right = n = 0
for rel, want in key["bids"].items():
    p = ROOT / rel
    if not p.exists():
        print(f"missing document {rel} (see the blind tests for its public source)")
        continue
    got = terms_position(load(p))
    ok = got["position"] == want["terms_position"]
    right += ok
    n += 1
    ev = (got["own"] + got["accepts_buyer"])[:1]
    where = f"p{ev[0].page}: {ev[0].quote[:70]!r}" if ev else ""
    print(f"{'OK ' if ok else 'XX '} {Path(rel).name:20} key={want['terms_position']:13} got={got['position']:13} {where}")
print(f"\nterms position: {right} of {n} right")
