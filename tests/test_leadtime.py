from fineprint.leadtime import categorise, forecast_lead_time


def _w(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_quote_shorter_than_market_moves_p90(tmp_path):
    a = _w(tmp_path, "a.md", "Quote for 15 kV metal-clad switchgear lineup\nLead time: 30-34 weeks after receipt of order.")
    env = forecast_lead_time([a], vendors=["A"], award_date="2026-03-02", need_by="2026-12-01")
    b = env.result["bids"]["A"]
    assert b["market"]["low_weeks"] == 52 and b["market"]["high_weeks"] == 80  # the 15 kV class row, not 38 kV
    assert b["weeks"]["p10"] == 30 and b["weeks"]["p50"] == 34 and b["weeks"]["p90"] == 80
    assert b["arrival"]["p50"] == "2026-10-26" and b["late_at"] == "p90"
    assert any(f.code == "lead_time_below_market" for f in env.findings)
    assert all(s["url"].startswith("https://") for s in b["market"]["sources"])  # every reference has its source


def test_liquidated_damages_keep_the_vendor_date(tmp_path):
    a = _w(tmp_path, "a.md", "Quote for 15 kV metal-clad switchgear\nLead time: 30-34 weeks after receipt of order.\n"
                             "Liquidated damages of $1,000 per day apply for late delivery.")
    env = forecast_lead_time([a], vendors=["A"], award_date="2026-03-02")
    assert env.result["bids"]["A"]["weeks"]["p90"] == 34


def test_generator_size_and_unknown_equipment(tmp_path):
    g = _w(tmp_path, "g.md", "500 kW standby diesel generator set\nLead time: 20 weeks from order.")
    env = forecast_lead_time([g], vendors=["G"])
    assert env.result["bids"]["G"]["status"] == "within the public market range"
    x = _w(tmp_path, "x.md", "Office chairs, 40 units.\nLead time: 6 weeks.")
    env = forecast_lead_time([x], vendors=["X"])
    assert env.result["bids"]["X"]["market"] is None  # never borrows a range for equipment it cannot place
    assert categorise("Pad-mount transformer, 750 kVA")[0] == "distribution_transformer"
    assert categorise("161 kV power transformer, 50 MVA")[0] == "power_transformer"
