"""Official price index series: load dated snapshots, refresh them from the publisher.

Values are never typed in by hand at run time: they come from a dated snapshot file whose
header records the publisher URL and retrieval date, or from a live fetch.
"""
from __future__ import annotations

import csv
import io
import json
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

SNAPSHOTS = Path(__file__).parent / "snapshots"
BLS_V1 = "https://api.bls.gov/publicAPI/v1/timeseries/data/{sid}"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"


@dataclass
class Series:
    id: str
    title: str
    source_url: str
    retrieved: str
    values: dict[str, float]  # "YYYY-MM" -> value

    def value(self, month: str) -> float | None:
        return self.values.get(month)

    def nearest_before(self, month: str) -> tuple[str, float] | None:
        """Most recent published month at or before `month` (common contract fallback rule)."""
        keys = sorted(k for k in self.values if k <= month)
        return (keys[-1], self.values[keys[-1]]) if keys else None

    @property
    def months(self) -> list[str]:
        return sorted(self.values)


def month_of(d: date | str) -> str:
    return d.strftime("%Y-%m") if isinstance(d, date) else str(d)[:7]


def load(series_id: str, folder: Path | None = None) -> Series:
    path = (folder or SNAPSHOTS) / f"{series_id}.csv"
    if not path.exists():
        raise FileNotFoundError(
            f"No snapshot for {series_id}. Run: fineprint indices sync {series_id}"
        )
    meta, rows = {}, []
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            k, _, v = line[1:].strip().partition("=")
            meta[k.strip()] = v.strip()
        elif line.strip():
            rows.append(line)
    values = {}
    for r in csv.DictReader(io.StringIO("\n".join(rows))):
        values[r["date"][:7]] = float(r["value"])
    return Series(series_id, meta.get("title", series_id), meta.get("source_url", ""), meta.get("retrieved", ""), values)


def sync(series_id: str, folder: Path | None = None, title: str = "") -> Path:
    """Fetch the series from FRED (CSV) and write a dated snapshot. Needs internet access."""
    if not title:
        try:
            title = load(series_id, folder).title
        except FileNotFoundError:
            from fineprint.indices.catalog import load_catalog
            title = next((s["title"] for s in load_catalog() if s["id"] == series_id), series_id)
    url = FRED_CSV.format(sid=series_id)
    req = urllib.request.Request(url, headers={"User-Agent": "fineprint/0.1"})
    text = urllib.request.urlopen(req, timeout=30).read().decode()
    rows = list(csv.reader(io.StringIO(text)))
    out = [
        f"# series_id={series_id}",
        f"# title={title or series_id}",
        "# publisher=U.S. Bureau of Labor Statistics (via FRED, Federal Reserve Bank of St. Louis)",
        f"# source_url=https://fred.stlouisfed.org/data/{series_id}",
        f"# retrieved={date.today().isoformat()}",
        "date,value",
    ]
    for r in rows[1:]:
        if len(r) == 2 and r[1] not in (".", ""):
            out.append(f"{r[0]},{r[1]}")
    path = (folder or SNAPSHOTS) / f"{series_id}.csv"
    path.write_text("\n".join(out) + "\n")
    return path


def fetch_bls_v1(series_id: str) -> dict:
    """Raw JSON from the BLS public API v1 (no registration). Used to cross-check FRED values."""
    req = urllib.request.Request(BLS_V1.format(sid=series_id), headers={"User-Agent": "fineprint/0.1"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())
