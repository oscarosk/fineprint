"""The Excel workbook: inputs add up to the engine's true cost, totals are live formulas, withheld rankings say so."""
import io
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from openpyxl import load_workbook

from fineprint import cli, excel, web


def _leveling(d):
    return load_workbook(io.BytesIO(excel.workbook(d)))["Leveling"]


def test_inputs_add_up_to_the_true_cost_and_totals_are_formulas():
    d = web.sample("SWGR-1")
    ws = _leveling(d)
    rows = d["level"]["result"]["ranking"]
    labels = {ws.cell(r, 1).value: r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value}
    total = labels["True cost, most likely"]
    for j, r in enumerate(rows, 2):
        inputs = sum(ws.cell(i, j).value or 0 for i in range(2, total))
        assert abs(inputs - r["true_cost"]["p50"]) < 1
        assert str(ws.cell(total, j).value).startswith("=SUM(")
        assert str(ws.cell(labels["Rank (1 = lowest true cost)"], j).value).startswith("=RANK(")
    assert {"Summary", "Leveling", "Scope", "Terms", "Asks", "Findings"} <= set(load_workbook(io.BytesIO(excel.workbook(d))).sheetnames)


def test_a_withheld_ranking_is_labelled_as_lower_bounds(tmp_path):
    d = web.sample("SWGR-1")
    d["level"]["result"]["ranking_withheld"] = True
    labels = [c.value for c in _leveling(d)["A"] if c.value]
    assert "Cost priced so far (at least)" in labels and not any(str(x).startswith("Rank (1") for x in labels)


def test_cli_and_page_both_hand_over_a_workbook(tmp_path):
    bids = web.SAMPLE.parent / "bids"
    out = tmp_path / "level.xlsx"
    assert cli.main(["compare", str(bids / "xfmr_a.md"), str(bids / "xfmr_b.md"), "--xlsx", str(out)]) == 0
    assert "Leveling" in load_workbook(out).sheetnames
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler())
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/xlsx", method="POST",
                                     data=json.dumps(web.sample("XFMR-1")).encode(), headers={"Content-Type": "application/json"})
        body = urllib.request.urlopen(req).read()
        assert "Leveling" in load_workbook(io.BytesIO(body)).sheetnames
    finally:
        httpd.shutdown()
