"""Distributor quotes in invoice layout (the format of the first blind test). Wording is generic, not copied per vendor."""
from fineprint import specialists as sp
from fineprint.docs import from_text
from fineprint.extract.reader import alternate_sets, read


def terms(text):
    r = read(from_text("q.md", text), use_llm=False)
    return {t.type.value: t for t in r["terms"]}, r


def test_validity_forms():
    assert terms("Quote: 1234\nValid From: 02/25/2026 To: 03/04/2026\n")[0]["quote_validity"].value["expires"] == "2026-03-04"
    assert terms("Bid Date : Feb 26, 2026\nExpiration Date : Mar 28, 2026\n")[0]["quote_validity"].value["expires"] == "2026-03-28"
    assert terms("*This quotation is valid until 3/20/26. Prices may change.\n")[0]["quote_validity"].value["expires"] == "2026-03-20"


def test_hours_against_a_date_is_flagged():
    _, r = terms("Quotation valid for 24 hours, unless otherwise stated.\n\n*This quotation is valid until 3/20/26.\n")
    assert r["conflicts"] and r["conflicts"][0]["type"] == "quote_validity"


def test_price_basis_wording():
    t, _ = terms("Seller reserves the exclusive right to change its pricing at the time of shipping.\n")
    assert t["price_basis"].value["basis"] == "price_at_shipment"
    t, _ = terms("All items are subject to price increases through time of shipment unless stated firm.\n")
    assert t["price_basis"].value["basis"] == "price_at_shipment"
    t, _ = terms("We reserve the right to update our pricing at the time of order.\n")
    assert t["price_basis"].value["basis"] == "seller_revisable"


def test_freight_codes_and_incoterm_priority():
    assert terms("Inco Terms:\nPPA prepaid & allow freight\n")[0]["freight_term"].value["freight_payer"] == "seller"
    assert terms("Unless provided as a line item, shipping is PRE-PAID and ADD\n")[0]["freight_term"].value["freight_payer"] == "buyer"
    t, _ = terms("Freight  PREPAID & ADD\n\nINCO Terms  DAP(Holland, Michigan)\n")
    assert t["freight_term"].value["incoterm"] == "DAP"


def test_lead_time_lines():
    v = terms("000010 1 EA 30,067.27\nDelivery: 31 Weeks\n")[0]["lead_time"].value
    assert (v["min_weeks"], v["max_weeks"], v["from"]) == (31, 31, "not stated")
    v = terms("Lead time of 24 to 28 weeks ARO\n")[0]["lead_time"].value
    assert (v["min_weeks"], v["max_weeks"], v["from"]) == (24, 28, "order")


def test_invoice_prices_and_mismatch(tmp_path):
    t, r = terms("Gear Subtotal $336,822.73\nGrand Total $336,822.73\n\nBid Amount: $336,882.73\n")
    assert t["bid_price"].value["amount"] == 336822.73
    assert [c for c in r["conflicts"] if c["type"] == "bid_price"]
    p = tmp_path / "q.md"
    p.write_text("Grand Total $336,822.73\n\nBid Amount: $336,882.73\n")
    f = next(f for f in sp.read_terms(str(p)).findings if f.code == "conflicting_terms")
    assert "differ by $60.00" in f.message and f.severity == "critical"
    t, r = terms("Total $ 109,846.81\nNet Amount $ 110,121.42\n\nBid Amount: $110,121.42\n")
    assert not [c for c in r["conflicts"] if c["type"] == "bid_price"]  # before-tax "Total" is not read as a price


def test_alternate_product_sets():
    doc = from_text("q.md", "URD SWTCH AIS-6\nAIS-9\nAIS-11\nPME - 6\nPME-9\nPME-11\nPSE-6-43212\nPSE-9-44222\n")
    assert set(alternate_sets(doc)) == {"AIS", "PME", "PSE"}
    assert alternate_sets(from_text("q.md", "PME-6\nPME-9\nPME-11\nIEEE 693\nIEEE 80\nANSI 37\nANSI 20\n")) is None


def test_amount_extracted_before_its_label():
    t, r = terms("SUB-TOTAL:\n0.00TAX: U.S. Dollars 254,626.58AMOUNT DUE: Effective July 1, 2025.\n\nBid Amount: $75,763.61\n")
    assert t["bid_price"].value["amount"] == 254626.58 and [c for c in r["conflicts"] if c["type"] == "bid_price"]
