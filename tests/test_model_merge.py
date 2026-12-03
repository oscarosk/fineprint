"""Rules and the model are two readers of the same text: agreement raises confidence, disagreement never overrides."""
from fineprint.docs import from_text
from fineprint.extract import llm, reader
from fineprint.schema import Source, Term, TermType as T

DOC = "Quotation valid for 30 days.\nPayment is net 30 days from invoice.\nFreight and start-up are excluded.\n"


def _fake(doc):
    mk = lambda typ, val, q: Term(type=typ, value=val, summary="model", source=Source(kind="document", ref="q.md", quote=q),  # noqa: E731
                                  confidence=0.7, extracted_by="llm")
    return ([mk(T.QUOTE_VALIDITY, {"days": 30}, "Quotation valid for 30 days."),          # agrees with rules
             mk(T.PAYMENT_TERMS, {"net_days": 45}, "Payment is net 30 days from invoice."),  # misread: 45 vs the text's 30
             mk(T.TARIFF_PASS_THROUGH, {"present": True}, "Freight and start-up are excluded."),  # model-only
             mk(T.BID_PRICE, {"amount": 1}, "This sentence is not in the document.")],     # not in the text
            {"model": "fake", "cost_usd": 0.0, "dropped_unverified": 0})


def test_merge(monkeypatch):
    monkeypatch.setattr(llm, "extract", _fake)
    r = reader.read(from_text("q.md", DOC), use_llm=True)
    by = {t.type: t for t in r["terms"]}
    assert by[T.QUOTE_VALIDITY].extracted_by == "rules+llm" and by[T.QUOTE_VALIDITY].confidence > 0.9
    assert [t.value for t in r["terms"] if t.type == T.PAYMENT_TERMS] == [{"net_days": 30}]   # rules' cited value stands
    assert by[T.TARIFF_PASS_THROUGH].extracted_by == "llm"                                    # kept, labelled model-only
    assert T.BID_PRICE not in by                                                              # unverifiable quote dropped
    assert r["run"]["llm_agreed_with_rules"] >= 1 and r["run"]["llm_only_terms"] == 1


def test_model_only_readings_never_change_the_money(monkeypatch):
    from pathlib import Path

    from fineprint import specialists as sp
    proj = str(Path(__file__).resolve().parent.parent / "data" / "sample" / "project.json")
    base = sp.level_true_cost(proj, "SWGR-1", use_llm=False)

    def fake(doc):
        # a verifiable quote, read by the model only, that would add an unpriced exclusion
        line = next(ln for p in doc.pages for ln in p.lines if ln.strip())
        return ([Term(type=T.EXCLUSION, value={"items": ["installation"]}, summary="model", confidence=0.7, extracted_by="llm",
                      source=Source(kind="document", ref=doc.name, page=1, line=1, quote=line.strip()))],
                {"model": "fake", "cost_usd": 0.0, "dropped_unverified": 0})
    monkeypatch.setattr(llm, "extract", fake)
    with_model = sp.level_true_cost(proj, "SWGR-1", use_llm=True)
    assert [r["true_cost"] for r in with_model.result["ranking"]] == [r["true_cost"] for r in base.result["ranking"]]
    assert with_model.result.get("ranking_withheld") is not True
    assert any(f.code == "model_read_unconfirmed" for f in with_model.findings)
