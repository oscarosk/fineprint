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


def _terms_of(lines):
    from fineprint.docs import Document, Page
    from fineprint.extract import rules
    out = {}
    for t in rules.extract(Document("q.pdf", [Page(1, lines)])):
        out.setdefault(t.type.value, t)
    return out


def test_dealer_quote_layout():
    t = _terms_of(["Quote 042823B 28-Apr-23", "Pricing good for 30 days Net 0 payment terms", "Genset 1 $78,778.00",
                   "Tax $6,302.20", "Total $154,802.20", "Block heater battery charger, 5 year warr",
                   "Accepted By:", "______________________ Authorized Signature Date"])
    assert t["bid_price"].value["amount"] == 154802.20  # the bare total line, the last one
    assert t["quote_date"].value["date"] == "2023-04-28" and t["quote_validity"].value["days"] == 30
    assert t["payment_terms"].value["net_days"] == 0
    assert t["warranty"].value["months"] == 60


def test_component_lead_times_and_included_freight():
    t = _terms_of(["Estimated lead time generator: ~10-12 weeks ATS: ~20 weeks Breaker: ~50 weeks",
                   "This proposal includes all freight for equipment supplied.", "Estimated taxes are NOT included.",
                   "Proposal price is firm for 30 days."])
    assert (t["lead_time"].value["min_weeks"], t["lead_time"].value["max_weeks"]) == (10, 50)
    assert t["freight_term"].value["freight_payer"] == "seller" and t["taxes_excluded"]
    assert t["price_basis"].value["basis"] == "firm"


def test_buyer_signature_blanks_are_not_unfilled_template_text():
    from fineprint.docs import Document, Page, placeholder_lines
    doc = Document("q.pdf", [Page(1, ["ACCEPTED BY:____________ P.O. #:__________ DATE:________",
                                      "___________________________________   ___________________________________",
                                      "FUSE SIZE AND SPEED TBD"])])
    assert [x[2] for x in placeholder_lines(doc)] == ["FUSE SIZE AND SPEED TBD"]


def test_bulleted_exclusion_reads_only_its_own_bullet():
    t = _terms_of(["1 GENERAL  Start-up, testing, and Customer Training  Includes 4-hour load bank test "
                   " Offloading, setting, installation, and fueling are not included."])
    assert set(t["exclusion"].value["items"]) == {"offloading", "installation"}


def _read(tmp_path, text):
    from fineprint import specialists as sp
    p = tmp_path / "q.md"
    p.write_text(text, encoding="utf-8")
    return {f.code: f for f in sp.read_terms(str(p)).findings}


def test_in_quote_contradictions_and_oddities(tmp_path):
    f = _read(tmp_path, "Total Price: $158,609.00.00 (applicable taxes not included)\n"
                        "Offloading, setting, installation, and fueling are not included.\n"
                        "Delta Industrial Electric Install  $   66,824\n"
                        "No PE stamps for precast pad. $5,000.00 adder\n"
                        "Freight: shipping to our branch for Customer pick up.\n")
    assert {"malformed_amount", "excluded_but_priced", "adders_outside_total", "buyer_collects"} <= set(f)


def test_estimates_and_optional_adders_are_not_contradictions(tmp_path):
    f = _read(tmp_path, "Total price: $1,200,000\nFreight is excluded.\nEstimated Freight Cost (Per Unit)  $42,000\n"
                        "Optional Price Adder  $120,186\n")
    assert not {"excluded_but_priced", "adders_outside_total"} & set(f)


def test_owner_form_text_is_not_the_vendors_terms():
    t = _terms_of(["The Owner requests an adder for a 4-year extension to the warranty specified in Section 16320.",
                   "The Materialman and Owner agree that liquidated damages are for costs associated with project delay and not "
                   "as a penalty and that proof of such losses or damages shall not be required. The DAMAGE AMOUNT shall be $500 per day.",
                   "The Materialman shall provide shop drawings, as specified in Section 01341, 34-38 weeks after receipt of order.",
                   "shall include the cost of: 1. Delivery to the job site.",
                   "Field Assembly Completion Date: shipment 96-100 wks. ARO"])
    assert "warranty" not in t  # an owner's request for an adder is not a warranty
    assert t["liquidated_damages"].value["present"] is True and t["liquidated_damages"].value["usd_per"] == 500
    assert (t["lead_time"].value["min_weeks"], t["lead_time"].value["max_weeks"]) == (96, 100)  # not the drawing time
    assert t["freight_term"].value["freight_payer"] == "seller"


def test_factory_fob_in_a_warranty_clause_is_not_freight():
    t = _terms_of(["Supplier's obligation shall be limited to such repair or replacement, F.O.B. its factory."])
    assert "freight_term" not in t


def test_a_sentence_mentioning_standard_terms_is_not_their_heading():
    from fineprint.docs import Document, Page, standard_terms_start
    pages = [Page(1, ["Quotation"]), Page(2, ["2. Howard Industries is quoting its standard Terms and Conditions of Sale, see the attached document."]),
             Page(3, ["PROPOSAL FORM", "TOTAL BID PRICE $1,046,000"]), Page(4, ["Standard Terms and Conditions of Sale"])]
    assert standard_terms_start(Document("q.pdf", pages)) == 4
