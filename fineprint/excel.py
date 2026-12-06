"""The leveling as an Excel workbook, the way an estimator keeps it: bids side by side, every cost component as an input
cell (blue) with its source, and totals, ranks and gaps as live formulas, so changing an allowance re-levels the bids.

    from fineprint import excel
    excel.workbook(payload)            # payload = fineprint.web.payload(...); returns .xlsx bytes

Built only from the specialists' own output; the workbook computes nothing they did not.
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FONT = "Arial"
INK, MUTE, BLUE = "14213D", "6B7385", "0000FF"
HEAD_FILL = PatternFill("solid", fgColor="14213D")
LEAD_FILL = PatternFill("solid", fgColor="FBF1DA")
TOTAL_FILL = PatternFill("solid", fgColor="EFECE4")
THIN = Side(style="thin", color="D6D1C4")
MONEY_USD = '$#,##0;($#,##0);"-"'
MONEY_INR = '[>=10000000]"₹"##\\,##\\,##\\,##0;[>=100000]"₹"##\\,##\\,##0;"₹"##,##0'  # lakh and crore grouping
MONEY = MONEY_USD
STATUS = {"excluded": "left out", "priced_separately": "extra cost", "buyer_task": "your task", "not_needed": "not needed",
          "included": "included", "not_mentioned": "not said"}


def _f(bold=False, color=INK, size=10, italic=False):
    return Font(name=FONT, bold=bold, color=color, size=size, italic=italic)


def _short(v: str) -> str:
    return v.replace(" (fictional)", "").replace(" (USDA example)", "")


def _header(ws, row: int, values: list, widths: list | None = None) -> None:
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = _f(True, "FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    if widths:
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w


def _text(ws, row: int, col: int, value, **font) -> None:
    c = ws.cell(row=row, column=col, value=value)
    c.font = _f(**font)
    c.alignment = Alignment(vertical="top", wrap_text=True)


def _src(s: dict | None) -> str:
    if not s:
        return ""
    if s.get("kind") == "document":
        where = f"{s.get('ref')} p.{s.get('page')}" + (f" l.{s['line']}" if s.get("line") else "")
        return f"{where}: \"{(s.get('quote') or '')[:300]}\""
    return f"{s.get('ref')}: {s.get('detail') or ''}".strip()


def verdict(d: dict) -> tuple[str, str]:
    """The decision in one line and its reason, from the leveling's own result and findings."""
    R, F = d["level"]["result"], d["level"]["findings"]
    find = lambda code: next((f["message"] for f in F if f["code"] == code), "")  # noqa: E731
    prov = R.get("provisional") or {}
    if R.get("recommended"):
        return f"Recommended (a person approves): {_short(R['recommended'])}", find("cheapest_on_paper_is_not_cheapest") or find("breaking_point")
    if R.get("ranking_withheld") and prov.get("leader"):
        return f"Provisional award, not final: {_short(prov['leader'])}", prov.get("message", "")
    if R.get("ranking_withheld"):
        return "Not ranked yet: costs that could change the order are missing", find("cannot_rank_yet")
    if R.get("single_quote"):
        return "One quote reviewed: nothing to compare it with", ""
    return "Too close to call on cost alone: handed to a person", find("too_close_to_call")


def _summary(wb, d: dict) -> None:
    ws = wb.active
    ws.title = "Summary"
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 110
    R, lv = d["level"]["result"], d["level"]
    title, why = verdict(d)
    _text(ws, 1, 1, "Fine Print: bid leveling on the commercial terms", bold=True, size=14)
    rows = [("Package", d.get("package")), ("As of", R.get("as_of")), ("Bids", ", ".join(_short(v) for v in d["vendors"])),
            ("Read by", d.get("mode")), ("Decision", title), ("Why", why)]
    bp = R.get("breaking_point")
    if bp:
        rows.append(("What would change it", next((f["message"] for f in lv["findings"] if f["code"] == "breaking_point"), "")))
    rows.append(("A person is needed because", "; ".join(lv.get("review_reasons") or [])))
    for a in R.get("assumptions") or []:
        rows.append(("Assumption (check it)", a))
    for i, (k, v) in enumerate(rows, 3):
        _text(ws, i, 1, k, bold=True)
        _text(ws, i, 2, v, bold=(k == "Decision"))
        if k == "Decision":
            ws.cell(row=i, column=2).fill = LEAD_FILL
    n = len(rows) + 4
    _text(ws, n, 1, "How to use this workbook", bold=True)
    _text(ws, n, 2, "On the Leveling sheet, blue cells are inputs taken from the bids and from Fine Print's pricing (each has its "
                    "source in a note). Totals, ranks and gaps are formulas: change an allowance or an estimate and the bids "
                    "re-level. Escalation comes from the official index scenarios and is not recomputed here.", color=MUTE)


def _leveling(wb, d: dict) -> None:
    ws = wb.create_sheet("Leveling")
    rows = d["level"]["result"].get("ranking") or []
    vend = [r["vendor"] for r in rows]
    n = len(vend)
    ws.column_dimensions["A"].width = 44
    for j in range(n):
        ws.column_dimensions[get_column_letter(j + 2)].width = 22
    ws.column_dimensions[get_column_letter(n + 2)].width = 60
    _header(ws, 1, ["All figures USD"] + [_short(v) for v in vend] + ["How it is priced"])
    first_lines = {r["vendor"]: (r.get("lines") or [""])[0] for r in rows}
    comps = [("Bid price", "bid_price", "The bid's own stated total"),
             ("Priced exclusions", "exclusions_usd", "Items the bid leaves out that another bid includes, priced from your "
                                                     "allowance, else the bid's own option price, else other bidders' prices"),
             ("Delay escalation", "delay_escalation_usd", "What the bid's own delay clause charges for holding the order"),
             ("Lateness", "late_cost_usd", "Weeks late past your need-by date x your cost of a week's delay"),
             ("Energy losses (lifetime)", "energy_losses_usd", "Guaranteed losses valued by USDA RUS Bulletin 1724E-301"),
             ("Escalation, most likely", ("escalation", "p50"), "Price movement before shipment under the bid's own price "
                                                                  "clause, from the official producer price index (median scenario)")]
    comps = [c for c in comps if any(_val(r, c[1]) for r in rows) or c[1] in ("bid_price", ("escalation", "p50"))]
    r0 = 2
    for i, (label, key, how) in enumerate(comps):
        row = r0 + i
        _text(ws, row, 1, label, bold=True)
        _text(ws, row, n + 2, how, color=MUTE)
        for j, r in enumerate(rows):
            c = ws.cell(row=row, column=j + 2, value=_val(r, key) or 0)
            c.number_format, c.font = MONEY, _f(color=BLUE)
            if key == "bid_price" and first_lines[r["vendor"]]:
                c.comment = Comment(f"From the bid: {first_lines[r['vendor']]}", "Fine Print")
            if key == ("escalation", "p50"):
                c.comment = Comment((r.get("escalation") or {}).get("note") or (r.get("escalation") or {}).get("basis", ""), "Fine Print")
    last = r0 + len(comps) - 1
    t = last + 1
    withheld = bool(d["level"]["result"].get("ranking_withheld"))
    _text(ws, t, 1, "Cost priced so far (at least)" if withheld else "True cost, most likely", bold=True)
    _text(ws, t, n + 2, "Sum of the rows above", color=MUTE)
    for j in range(n):
        col = get_column_letter(j + 2)
        c = ws.cell(row=t, column=j + 2, value=f"=SUM({col}{r0}:{col}{last})")
        c.number_format, c.font, c.fill = MONEY, _f(True), TOTAL_FILL
    span = f"$B${t}:${get_column_letter(n + 1)}${t}"
    rank_row, gap_row = t + 1, t + 2
    _text(ws, rank_row, 1, "Order so far (not a ranking: see Not priced yet)" if withheld else "Rank (1 = lowest true cost)", bold=True)
    _text(ws, gap_row, 1, "Above the lowest", bold=True)
    for j in range(n):
        col = get_column_letter(j + 2)
        ws.cell(row=rank_row, column=j + 2, value=f"=RANK({col}{t},{span},1)").font = _f()
        g = ws.cell(row=gap_row, column=j + 2, value=f"={col}{t}-MIN({span})")
        g.number_format, g.font = MONEY, _f()
    esc_row = gap_row + 2
    _text(ws, esc_row, 1, "Escalation range (80% of scenarios)", bold=True, color=MUTE)
    for k, label in enumerate(("Escalation, low (P10)", "Escalation, high (P90)")):
        rr = esc_row + 1 + k
        _text(ws, rr, 1, label, bold=True)
        for j, r in enumerate(rows):
            c = ws.cell(row=rr, column=j + 2, value=(r.get("escalation") or {}).get("p10" if k == 0 else "p90") or 0)
            c.number_format, c.font = MONEY, _f(color=BLUE)
    lo_row, hi_row = esc_row + 3, esc_row + 4
    esc_mid = r0 + [c[1] for c in comps].index(("escalation", "p50"))
    for rr, label, src in ((lo_row, "Priced so far, low" if withheld else "True cost, low", esc_row + 1),
                           (hi_row, "Priced so far, high" if withheld else "True cost, high", esc_row + 2)):
        _text(ws, rr, 1, label, bold=True)
        for j in range(n):
            col = get_column_letter(j + 2)
            c = ws.cell(row=rr, column=j + 2, value=f"={col}{t}-{col}{esc_mid}+{col}{src}")
            c.number_format, c.font = MONEY, _f()
    info = hi_row + 2
    _text(ws, info, 1, "Terms that decide it", bold=True, color=MUTE)
    facts = [("Price basis", lambda r: (r.get("escalation") or {}).get("basis", "").replace("_", " ")),
             ("Quote expires", lambda r: r.get("quote_expires") or "not stated"),
             ("Arrives", lambda r: (r.get("arrival") or {}).get("latest") or "not stated"),
             ("Days late", lambda r: (r.get("arrival") or {}).get("days_late") or 0),
             ("New duties per 10 points (not added)", lambda r: r.get("tariff_per_10pct_usd")),
             ("Not priced yet", lambda r: ", ".join(r.get("unpriced") or []) or "none")]
    for k, (label, fn) in enumerate(facts, 1):
        _text(ws, info + k, 1, label, bold=True)
        for j, r in enumerate(rows):
            v = fn(r)
            c = ws.cell(row=info + k, column=j + 2, value=v)
            c.font = _f()
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(v, float):
                c.number_format = MONEY
    for k, v in enumerate(d["level"]["result"].get("not_compared") or [], info + len(facts) + 2):
        why = (d["level"]["result"].get("not_compared_why") or {}).get(v, "no price found in the bid")
        _text(ws, k, 1, f"Not compared: {_short(v)} ({why})", color=MUTE)
    ws.freeze_panes = "B2"


def _val(r: dict, key):
    if isinstance(key, tuple):
        return (r.get(key[0]) or {}).get(key[1])
    return r.get(key)


def _scope(wb, d: dict) -> None:
    ws = wb.create_sheet("Scope")
    vend = d["vendors"]
    _header(ws, 1, ["Item"] + [_short(v) for v in vend] + ["Sources"], [26] + [16] * len(vend) + [90])
    for i, r in enumerate(d["scope"]["result"].get("matrix") or [], 2):
        _text(ws, i, 1, r["item"], bold=True)
        srcs = []
        for j, v in enumerate(vend):
            cell = (r.get("bids") or {}).get(v) or {"status": "not_mentioned"}
            _text(ws, i, j + 2, STATUS.get(cell["status"], cell["status"]))
            if cell.get("quote"):
                srcs.append(f"{_short(v)} p.{cell.get('page')} l.{cell.get('line')}: \"{cell['quote'][:160]}\"")
        _text(ws, i, len(vend) + 2, "\n".join(srcs), color=MUTE)
    ws.freeze_panes = "B2"


def _terms(wb, d: dict) -> None:
    ws = wb.create_sheet("Terms")
    _header(ws, 1, ["Vendor", "Term", "What it says", "Page", "Line", "Exact words in the bid", "Read by"], [22, 18, 50, 6, 6, 80, 10])
    i = 2
    for doc in d.get("documents") or []:
        for t in doc["terms"]:
            for col, v in enumerate((_short(doc["vendor"]), t["type"].replace("_", " "), t["summary"], t["page"], t["line"],
                                     t["quote"], t.get("by")), 1):
                _text(ws, i, col, v, color=MUTE if col == 6 else INK)
            i += 1
    ws.freeze_panes = "A2"


def _asks(wb, d: dict) -> None:
    ws = wb.create_sheet("Asks")
    _header(ws, 1, ["Vendor", "Ask for", "Worth about (USD)", "Up to (USD)", "Why", "Market standard terms", "Source"],
            [22, 40, 16, 14, 60, 40, 70])
    nb = d["brief"]["result"]
    i = 2
    for c in nb.get("concessions_that_change_the_award") or []:
        _text(ws, i, 1, _short(c["vendor"]), bold=True)
        _text(ws, i, 2, f"Changes the award: {c.get('concession')}", bold=True)
        cell = ws.cell(row=i, column=3, value=c.get("saves_usd"))
        cell.number_format, cell.font = MONEY, _f(True)
        _text(ws, i, 5, c.get("message"))
        for col in range(1, 8):
            ws.cell(row=i, column=col).fill = LEAD_FILL
        i += 1
    for a in nb.get("asks") or []:
        _text(ws, i, 1, _short(a["vendor"]))
        _text(ws, i, 2, a.get("ask"))
        for col, key in ((3, "value_usd"), (4, "value_high_usd")):
            cell = ws.cell(row=i, column=col, value=a.get(key))
            cell.number_format, cell.font = MONEY, _f()
        _text(ws, i, 5, a.get("why"))
        _text(ws, i, 6, a.get("norm"), color=MUTE)
        _text(ws, i, 7, "\n".join(_src(s) for s in (a.get("sources") or [])[:2]), color=MUTE)
        i += 1
    ws.freeze_panes = "A2"


def _findings(wb, d: dict) -> None:
    ws = wb.create_sheet("Findings")
    _header(ws, 1, ["Severity", "Finding", "Money (USD)", "Sources"], [10, 90, 14, 80])
    order = {"critical": 0, "warning": 1, "info": 2}
    fs = sorted(d["level"]["findings"] + d["scope"]["findings"], key=lambda f: order.get(f["severity"], 3))
    seen = set()
    i = 2
    for f in fs:
        if f["message"] in seen:
            continue
        seen.add(f["message"])
        _text(ws, i, 1, f["severity"], bold=f["severity"] == "critical", color="B42318" if f["severity"] == "critical" else INK)
        _text(ws, i, 2, f["message"])
        if f.get("money_usd") is not None:
            c = ws.cell(row=i, column=3, value=f["money_usd"])
            c.number_format, c.font = MONEY, _f()
        _text(ws, i, 4, "\n".join(_src(s) for s in (f.get("sources") or [])[:2]), color=MUTE)
        i += 1
    ws.freeze_panes = "A2"


def workbook(d: dict) -> bytes:
    global MONEY
    cur = ((d.get("level") or {}).get("result") or {}).get("currency", "USD")
    MONEY = MONEY_INR if cur == "INR" else MONEY_USD
    wb = Workbook()
    _summary(wb, d)
    _leveling(wb, d)
    _scope(wb, d)
    _terms(wb, d)
    _asks(wb, d)
    _findings(wb, d)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
