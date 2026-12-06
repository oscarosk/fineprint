"""Currency for display. Fine Print computes in the bids' own currency; this module only writes the amounts.

Dollar amounts are written $1,234,567. Rupee amounts are written the Indian way, ₹12,34,567, and are never shown with
a dollar sign. Model cost is always in US dollars and is written US$, which the rupee rewrite leaves alone.
"""
from __future__ import annotations

import re

SYMBOL = {"USD": "$", "INR": "₹"}
_DOLLARS = re.compile(r"(?<![A-Za-z])\$(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?!\d)")


def indian(n: float | int | str) -> str:
    """12345678 -> '1,23,45,678' (lakh and crore grouping)."""
    s = str(n).replace(",", "")
    neg = s.startswith("-")
    s = s.lstrip("-")
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1])
        whole = head + "," + tail
    return ("-" if neg else "") + whole + ("." + frac if frac else "")


def fmt(x: float | None, cur: str = "USD") -> str:
    if x is None:
        return "n/a"
    if cur == "INR":
        return ("-" if x < 0 else "") + "₹" + indian(f"{abs(x):.0f}")
    return ("-" if x < 0 else "") + f"{SYMBOL.get(cur, cur + ' ')}{abs(x):,.0f}"


def localize(obj, cur: str):
    """Rewrite every '$1,234' written for a package priced in another currency. Numbers are left as numbers."""
    if cur in (None, "USD"):
        return obj
    sym = SYMBOL.get(cur, cur + " ")

    def one(text: str) -> str:
        text = _DOLLARS.sub(lambda m: sym + (indian(m.group(1)) if cur == "INR" else m.group(1)) + (m.group(2) or ""), text)
        return text.replace("US-dollar", f"{cur}").replace("dollar ", f"{cur} ")
    if isinstance(obj, str):
        return one(obj)
    if isinstance(obj, list):
        return [localize(x, cur) for x in obj]
    if isinstance(obj, dict):
        return {k: localize(v, cur) for k, v in obj.items()}
    return obj
