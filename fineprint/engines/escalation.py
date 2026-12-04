"""Price escalation: contract formula checks, reasonableness benchmarks and honest scenario ranges.

Two audit modes, because real terms come in two kinds:
  * index-linked clauses name an index, so the allowed increase can be computed exactly;
  * discretionary clauses ("price in effect at time of shipment", "seller's reasonable estimate of
    cost increases") name none, so the claim is benchmarked against the official index over the
    same period. That is negotiation evidence, not proof of a breach, and is labelled as such.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from fineprint.indices.data import Series


@dataclass
class IndexClause:
    series_id: str
    base_month: str            # "YYYY-MM"
    adjustment_month: str      # "YYYY-MM"
    adjustable_share: float = 1.0   # share of price subject to adjustment (e.g. 0.70)
    deadband_pct: float = 0.0       # no adjustment unless the index moves more than this
    cap_pct: float | None = None    # maximum total adjustment, percent of price
    floor_pct: float | None = None  # minimum (negative) adjustment


@dataclass
class Calc:
    value: float
    steps: list[str] = field(default_factory=list)


def index_change_pct(series: Series, start: str, end: str) -> Calc:
    a = series.nearest_before(start)
    b = series.nearest_before(end)
    if a is None or b is None:
        raise ValueError(f"{series.id} has no published value at or before {start if a is None else end}")
    pct = (b[1] / a[1] - 1) * 100
    steps = [
        f"{series.id} {a[0]} = {a[1]}" + ("" if a[0] == start else f" (latest published at or before {start})"),
        f"{series.id} {b[0]} = {b[1]}" + ("" if b[0] == end else f" (latest published at or before {end})"),
        f"change = {b[1]} / {a[1]} - 1 = {pct:.4f}%",
    ]
    return Calc(pct, steps)


def allowed_adjustment_pct(clause: IndexClause, series: Series) -> Calc:
    ch = index_change_pct(series, clause.base_month, clause.adjustment_month)
    steps = list(ch.steps)
    move = ch.value
    if abs(move) <= clause.deadband_pct:
        steps.append(f"|{move:.4f}%| within deadband {clause.deadband_pct}% -> no adjustment")
        return Calc(0.0, steps)
    if clause.deadband_pct:
        move = math.copysign(abs(move) - clause.deadband_pct, move)
        steps.append(f"after deadband: {move:.4f}%")
    pct = move * clause.adjustable_share
    steps.append(f"x adjustable share {clause.adjustable_share} = {pct:.4f}%")
    if clause.cap_pct is not None and pct > clause.cap_pct:
        steps.append(f"capped at {clause.cap_pct}%")
        pct = clause.cap_pct
    if clause.floor_pct is not None and pct < clause.floor_pct:
        steps.append(f"floored at {clause.floor_pct}%")
        pct = clause.floor_pct
    return Calc(pct, steps)


def scenario_range_pct(series: Series, months_ahead: int, n: int = 4000, seed: int = 7,
                       window: int | None = None, return_samples: bool = False) -> dict:
    """Bootstrap historical monthly changes into P10/P50/P90 cumulative change.

    A scenario range from history, not a forecast: it answers "if prices keep moving the way the
    official index has moved, where could this land?"
    """
    months = series.months if window is None else series.months[-(window + 1):]
    rets = [math.log(series.values[b] / series.values[a]) for a, b in zip(months, months[1:])]
    if len(rets) < 6:
        raise ValueError("need at least 6 months of history for a scenario range")
    if months_ahead <= 0:
        return {"p10": 0.0, "p50": 0.0, "p90": 0.0, "history_months": len(rets), "months_ahead": 0,
                "history_from": months[0], "history_to": months[-1], **({"samples": [0.0]} if return_samples else {})}
    rng = random.Random(seed)
    sims = sorted((math.exp(sum(rng.choice(rets) for _ in range(months_ahead))) - 1) * 100 for _ in range(n))
    q = lambda p: round(sims[int(p * (n - 1))], 2)  # noqa: E731
    out = {"p10": q(0.10), "p50": q(0.50), "p90": q(0.90), "history_months": len(rets),
           "months_ahead": months_ahead, "history_from": months[0], "history_to": months[-1]}
    if return_samples:
        out["samples"] = sims
    return out


def history_share_above(series: Series, months_ahead: int, threshold_pct: float, years: int = 10) -> dict:
    """How often the index really rose more than threshold_pct over any months_ahead-long period in the last `years`.

    Counts actual published history (overlapping windows), not simulations, so a buyer can check it by hand.
    """
    months = series.months[-(years * 12 + 1):]
    if months_ahead <= 0 or len(months) <= months_ahead:
        return {"periods": 0, "above": 0, "from": months[0] if months else None, "to": months[-1] if months else None}
    changes = [(series.values[months[i + months_ahead]] / series.values[months[i]] - 1) * 100
               for i in range(len(months) - months_ahead)]
    return {"periods": len(changes), "above": sum(c > threshold_pct for c in changes), "from": months[0], "to": months[-1],
            "largest_pct": round(max(changes), 1), "smallest_pct": round(min(changes), 1)}
