"""Map an index named loosely in a clause to an exact official series, with a confidence score.

Exact series ids in the clause win outright. Otherwise titles are scored by word overlap.
Anything below the threshold is returned as unmatched so a person decides.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

CATALOG = Path(__file__).parent / "snapshots" / "catalog.json"
STOP = {"producer", "price", "index", "by", "commodity", "industry", "and", "the", "for", "of", "ppi", "bls", "u", "s", "us", "machinery", "equipment", "manufacturing"}
SYNONYMS = {"switchboards": "switchboard", "transformers": "transformer", "controls": "control"}
ID_RE = re.compile(r"\b(WPU[0-9A-Z]{2,10}|PCU[0-9A-Z]{6,14})\b")


@dataclass
class Match:
    series_id: str | None
    title: str | None
    confidence: float
    method: str
    alternatives: list[tuple[str, float]]


def _tokens(s: str) -> set[str]:
    words = re.findall(r"[a-z]+", s.lower())
    return {SYNONYMS.get(w, w) for w in words if w not in STOP and len(w) > 2}


def load_catalog(path: Path | None = None) -> list[dict]:
    return json.loads((path or CATALOG).read_text())["series"]


def match(text: str, catalog: list[dict] | None = None, threshold: float = 0.6) -> Match:
    cat = catalog or load_catalog()
    ids = {s["id"]: s for s in cat}
    m = ID_RE.search(text)
    if m:
        sid = m.group(1)
        if sid in ids:
            return Match(sid, ids[sid]["title"], 0.99, "exact_series_id", [])
        return Match(sid, None, 0.5, "series_id_not_in_catalog", [])
    q = _tokens(text)
    scored = []
    for s in cat:
        t = _tokens(s["title"])
        if not t or not q:
            continue
        overlap = len(q & t)
        score = overlap / len(q | t) if (q | t) else 0.0
        # reward covering every distinctive word in the clause
        coverage = overlap / len(q)
        scored.append((s["id"], round(0.5 * score + 0.5 * coverage, 3)))
    scored.sort(key=lambda x: -x[1])
    if not scored or scored[0][1] < threshold:
        return Match(None, None, scored[0][1] if scored else 0.0, "no_confident_match", scored[:3])
    best = scored[0]
    # ambiguous when the runner-up is close
    conf = best[1] if len(scored) == 1 or best[1] - scored[1][1] > 0.1 else min(best[1], 0.55)
    return Match(best[0], ids[best[0]]["title"], conf, "title_similarity", scored[1:3])
