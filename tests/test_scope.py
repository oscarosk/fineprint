"""Scope reader: what each bid leaves out. Wording below is taken from real public proposals (GE Grid Solutions to
Greencove, VTC to the City of Holland) and from the sample bids; the documents themselves are not committed."""
import json
from pathlib import Path

from fineprint import specialists as sp
from fineprint.docs import from_text
from fineprint.extract.scope import match_checklist, scope_items


def items(text):
    return {x["key"] or x["item"]: x for x in scope_items(from_text("bid.md", text))}


def test_table_rows_and_inclusions():
    got = items("Item 1\nInterphase Cable Not Included\nTraining Not Included\nInsulating medium SF6 (Included for first fill)\n")
    assert got["cable"]["status"] == "excluded" and got["training"]["status"] == "excluded"
    assert got["oil_gas"]["status"] == "included"


def test_scope_of_supply_by_others_and_bonds():
    got = items("B.C. Anchor bolts are not part of GE's scope of supply, therefore not provided.\n\n"
                "D.10 Wiring for control from remote location is not part of GE's scope of supply, provided by others.\n\n"
                "* Bid bond is not provided.\n\nShipment to site. Unloading is to be provided by others.\n")
    assert got["anchor_bolts"]["status"] == "excluded" and got["anchor_bolts"]["item"] == "Anchor bolts"
    assert got["cable"]["item"].startswith("Wiring for control")
    assert got["bonds"]["status"] == "excluded" and got["bonds"]["cost"] is False  # a requirement, never priced
    assert got["offloading"]["status"] == "excluded"


def test_lists_split_and_positive_parts_are_not_exclusions():
    got = items("- Shipment FCA Harbor plant, Monterrey. Freight, rigging and start-up are excluded.\n")
    assert {"freight", "rigging", "startup_commissioning"} <= set(got)
    got = items("Delivery DAP Atlas DC-1 site, freight included, off-loading by others.\n")
    assert "freight" not in got and got["offloading"]["status"] == "excluded"


def test_conditions_are_not_exclusions():
    got = items("Transformer Oil (If Field Service by others, VTC to get Minimum 4 weeks Notice to Ship the Oil at Site)\n")
    assert not [x for x in got.values() if x["status"] == "excluded"]


def test_priced_separately_in_the_next_sentence_and_option_rows_with_prices():
    got = items("* Field service is not included in the price of the circuit breaker.   See section 3 for service pricing.\n")
    assert got["field_service"]["status"] == "priced_separately"
    got = items("Optional Price Adder -Field Service\nParticulars  Remarks  Price (USD/Per Unit)\n"
                "Field Service Assembly,Testing & Oil\nFilling\nOptional Price Adder  $120,186\n"
                "Field Service Offloading  Optional Price Adder  $42,170\n")
    assert got["offloading"]["price_usd"] == 42170 and got["offloading"]["status"] == "priced_separately"
    assert got["installation"]["price_usd"] == 120186 and "Assembly" in got["installation"]["item"]


def test_vendor_says_not_needed_goes_to_an_engineer():
    got = items("E.3.a The contacts of the proposed DT circuit breakers do not require adjustment; therefore, a slow close "
                "device does not add any functionality to the DT breakers and is not included.\n")
    assert [x for x in got.values() if x["status"] == "not_needed"]


def test_legal_terms_are_not_scope():
    got = items("Seller assumes no responsibility for freight unless otherwise agreed to in writing by Seller.\n\n"
                "(b) ABB shall have no obligation hereunder and this provision shall not apply to goods provided by others.\n\n"
                "Warranties exclude wear and tear. Liquidated damages are excluded from this offer.\n")
    assert not [x for x in got.values() if x["status"] != "included"]


def test_silence_is_never_filled_in():
    doc = from_text("bid.md", "Training Not Included\n")
    rows = {r["item"]: r for r in match_checklist(scope_items(doc), doc, ["training", "start-up and commissioning"])}
    assert rows["training"]["status"] == "excluded"
    assert rows["start-up and commissioning"]["status"] == "not_mentioned" and rows["start-up and commissioning"]["quote"] is None


def test_check_scope_side_by_side(tmp_path):
    a = tmp_path / "a.md"
    a.write_text("Proposal\n\nTraining Not Included\n\nStart-up and commissioning are included in the price.\n")
    b = tmp_path / "b.md"
    b.write_text("Proposal\n\nTraining is included.\n\nStart-up is not included.\n")
    env = sp.check_scope([str(a), str(b)], checklist=["training", "start-up", "spare parts"], vendors=["A", "B"])
    m = {r["item"]: r["bids"] for r in env.result["matrix"]}
    assert m["training"]["A"]["status"] == "excluded" and m["training"]["B"]["status"] == "included"
    assert m["start-up"]["A"]["status"] == "included" and m["start-up"]["B"]["status"] == "excluded"
    assert m["spare parts"]["A"]["status"] == "not_mentioned"
    gaps = [f for f in env.findings if f.code == "scope_gap"]
    assert len(gaps) == 2 and all(f.sources and f.sources[0].quote for f in gaps)
    assert env.needs_human  # spare parts: nobody says, so a person asks


def _project(tmp_path, bids, allowances=None):
    for name, text in bids.items():
        (tmp_path / f"{name}.md").write_text(text)
    proj = {"as_of": "2026-12-03", "packages": [{"id": "P", "award_date": "2026-12-10", "allowances": allowances or {},
                                                 "bids": [{"vendor": n, "file": f"{n}.md"} for n in bids]}]}
    (tmp_path / "project.json").write_text(json.dumps(proj))
    return str(tmp_path / "project.json")


def test_leveling_uses_the_bids_own_price_and_ignores_items_every_bid_excludes(tmp_path):
    p = _project(tmp_path, {
        "A": "Quotation\n\nTotal price: $100,000\n\nPrice is firm.\n\nTraining Not Included\n\n"
             "Field Service Offloading  Optional Price Adder  $9,000\n",
        "B": "Quotation\n\nTotal price: $104,000\n\nPrice is firm.\n\nTraining Not Included\n\nOffloading is included in the price.\n"})
    env = sp.level_true_cost(p, "P")
    r = {x["vendor"]: x for x in env.result["ranking"]}
    assert r["A"]["exclusions_usd"] == 9000 and any("priced in the bid itself" in ln for ln in r["A"]["lines"])
    assert not env.result.get("ranking_withheld")  # training is left out by both, so it cannot change the order
    assert any(f.code == "excluded_by_every_bid" and "training" in f.message for f in env.findings)
    assert env.result["ranking"][0]["vendor"] == "B"  # 104,000 beats 100,000 + 9,000 once offloading is priced


def _terms(text):
    from fineprint.extract.reader import read
    return {t.type.value: t for t in read(from_text("bid.md", text), use_llm=False)["terms"]}


def test_origin_from_label_incoterm_and_split_table():
    assert _terms("Shipping Point:  Charleroi, Pennsylvania, USA.\n")["origin"].value["country"] == "US"
    assert _terms("- Shipment FCA Harbor plant, Monterrey. Freight is excluded.\n")["origin"].value["country"] == "MX"
    t = _terms("INCO Terms  DAP(Holland, Michigan)\nProposed Manufacturing Location / Point of\nOrigin\nPOCATELLO, ID USA\n")
    assert t["origin"].value["place"] == "POCATELLO, ID USA"
    assert "origin" not in _terms("4.4 If any Products ship from Seller for repair, or to an agreed freight forwarder, Buyer pays.\n")


def test_legal_duty_is_not_a_customs_duty():
    assert "tariff_pass_through" not in _terms("Siemens will have no duty or obligation under this Article 11 if the Buyer modifies it.\n")
    assert "tariff_pass_through" in _terms("The prices for the Goods exclude all tariffs, duties and taxes, which the Buyer pays.\n")
