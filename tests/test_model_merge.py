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
