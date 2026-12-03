"""Turn commercial terms into dated deadlines and priced time risks against the project schedule."""
from __future__ import annotations

from datetime import date, timedelta


def add_months(d: date, months: float) -> date:
    whole = int(months)
    y, m = divmod(d.month - 1 + whole, 12)
    year, month = d.year + y, m + 1
    day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    out = date(year, month, day)
    frac = months - whole
    return out + timedelta(days=round(frac * 30.4375)) if frac else out


def months_between(a: date, b: date) -> float:
    return (b - a).days / 30.4375


def quote_expiry(quote_date: date, validity_days: int, award_date: date) -> dict:
    expires = quote_date + timedelta(days=validity_days)
    gap = (award_date - expires).days
    return {"expires": expires, "award_date": award_date, "days_after_expiry": gap,
            "expired_before_award": gap > 0,
            "steps": [f"{quote_date} + {validity_days} days = {expires}", f"award {award_date} is {gap:+d} days vs expiry"]}


def quote_expiry_on(expires: date, award_date: date) -> dict:
    """The quote names its own expiry date."""
    gap = (award_date - expires).days
    return {"expires": expires, "award_date": award_date, "days_after_expiry": gap, "expired_before_award": gap > 0,
            "steps": [f"quote valid until {expires}", f"award {award_date} is {gap:+d} days vs expiry"]}


def lead_time_check(award_date: date, max_weeks: float, need_by: date, basis: str) -> dict:
    """Latest quoted arrival if the order is placed on the award date, against the need-by date."""
    arrive = award_date + timedelta(days=round(max_weeks * 7))
    late = (arrive - need_by).days
    note = " plus the time you take to approve drawings" if basis == "drawing approval" else ""
    return {"latest_arrival": arrive, "days_late": late, "late": late > 0,
            "steps": [f"award {award_date} + {max_weeks:g} weeks{note} = {arrive}", f"needed {need_by}: {late:+d} days"]}


def warranty_end(rule: dict, ship_date: date, install_date: date | None) -> dict:
    """rule: {"from_install_months": 12, "from_shipment_months": 18, "whichever": "first"}
    Also supports commissioning as the install-side event."""
    ends = {}
    if rule.get("from_shipment_months") is not None:
        ends["shipment"] = add_months(ship_date, rule["from_shipment_months"])
    if rule.get("from_install_months") is not None and install_date is not None:
        ends["install"] = add_months(install_date, rule["from_install_months"])
    if not ends:
        return {"end": None, "basis": None, "steps": ["no usable warranty rule"]}
    pick = min if rule.get("whichever", "first") == "first" else max
    basis = pick(ends, key=lambda k: ends[k])
    steps = [f"{k}-based end = {v}" for k, v in ends.items()] + [f"whichever occurs {rule.get('whichever','first')} -> {ends[basis]} ({basis})"]
    return {"end": ends[basis], "basis": basis, "candidates": ends, "steps": steps}


def hold_exposure(vendor_ready: date, need_on_site: date, price: float,
                  hold_limit_months: float | None = None, delay_pct_per_month: float | None = None,
                  delay_cap_months: float | None = None) -> dict:
    """If the site is not ready when the vendor is, the order is 'held'. Price the consequences."""
    hold = max(0.0, months_between(vendor_ready, need_on_site))
    out = {"hold_months": round(hold, 2), "steps": [f"vendor ready {vendor_ready}, needed on site {need_on_site} -> hold {hold:.2f} months"]}
    if hold_limit_months is not None:
        out["exceeds_hold_limit"] = hold > hold_limit_months
        out["steps"].append(f"hold limit {hold_limit_months} months -> {'EXCEEDED' if hold > hold_limit_months else 'ok'}")
    if delay_pct_per_month:
        import math
        billable = math.ceil(hold) if hold > 0 else 0  # "per month or fraction thereof"
        if delay_cap_months is not None:
            billable = min(billable, delay_cap_months)
        cost = price * delay_pct_per_month / 100 * billable
        out["delay_escalation_usd"] = round(cost, 2)
        out["steps"].append(f"{delay_pct_per_month}% x {billable} months (fraction rounds up) x ${price:,.0f} = ${cost:,.2f}")
    return out
