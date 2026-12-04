"""Model reading without a network: a stand-in client checks quote verification, number support, reuse and failure."""
import sys
import types

import pytest

from fineprint.docs import Document, Page
from fineprint.extract import llm
from fineprint.schema import TermType

DOC = Document("q.txt", [Page(1, ["Payment Terms: NET 25TH PROX (31)", "Payment: Net 30 days from invoice",
                                  "Delivery: 31 Weeks", "30% with order"])])


class _Client:
    calls = 0
    reply = ""
    stop = "end_turn"

    def __init__(self):
        self.messages = self

    def create(self, **kw):
        type(self).calls += 1
        return types.SimpleNamespace(content=[types.SimpleNamespace(text=self.reply)], stop_reason=self.stop,
                                     usage=types.SimpleNamespace(input_tokens=1000, output_tokens=200))


@pytest.fixture
def model(monkeypatch, tmp_path):
    _Client.calls, _Client.stop = 0, "end_turn"
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=_Client))
    monkeypatch.setenv("FINEPRINT_CACHE", str(tmp_path))
    monkeypatch.delenv("FINEPRINT_NO_CACHE", raising=False)
    llm._MEMORY.clear()
    return _Client


REPLY = ('{"terms": ['
         '{"type": "payment_terms", "value": {"net_days": 31}, "quote": "Payment Terms: NET 25TH PROX (31)"},'
         '{"type": "payment_terms", "value": {"net_days": 30}, "quote": "Payment: Net 30 days from invoice"},'
         '{"type": "payment_terms", "value": {"milestone_pct": 40, "milestone": "order"}, "quote": "30% with order"},'
         '{"type": "lead_time", "value": {"min_weeks": 31, "max_weeks": 31, "from": "order"}, "quote": "Delivery: 31 Weeks"},'
         '{"type": "bid_price", "value": {"amount": 5, "currency": "USD"}, "quote": "not in the document"}]}')


def test_only_supported_quotes_survive(model):
    model.reply = REPLY
    terms, info = llm.extract(DOC)
    got = {(t.type, str(t.value)) for t in terms}
    assert (TermType.PAYMENT_TERMS, "{'net_days': 30}") in got
    assert not any(t.value.get("net_days") == 31 for t in terms)       # 'NET 25TH PROX (31)' is not net 31 days
    assert not any(t.value.get("milestone_pct") == 40 for t in terms)  # the quote says 30%
    assert not any(t.type == TermType.BID_PRICE for t in terms)        # quote not in the document
    assert any(t.type == TermType.LEAD_TIME for t in terms)
    assert info["dropped_unverified"] == 3 and info["cost_usd"] > 0


def test_same_document_is_read_once(model, monkeypatch):
    model.reply = REPLY
    first, info1 = llm.extract(DOC)
    llm._MEMORY.clear()  # a new process: the reply comes from disk
    second, info2 = llm.extract(DOC)
    assert model.calls == 1 and not info1["cached"] and info2["cached"] and info2["cost_usd"] == 0.0
    assert [t.value for t in first] == [t.value for t in second]
    monkeypatch.setenv("FINEPRINT_NO_CACHE", "1")
    llm._MEMORY.clear()
    llm.extract(DOC)
    assert model.calls == 2  # disk copy off: asked again


def test_cut_off_reply_is_not_kept(model):
    model.reply, model.stop = REPLY[:200], "max_tokens"
    llm.extract(DOC)
    llm._MEMORY.clear()
    llm.extract(DOC)
    assert model.calls == 2


def test_api_failure_returns_nothing_and_says_why(monkeypatch):
    class Broken:
        def __init__(self):
            raise RuntimeError("no credit")
    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=Broken))
    monkeypatch.setenv("FINEPRINT_NO_CACHE", "1")
    llm._MEMORY.clear()
    terms, info = llm.extract(Document("other.txt", [Page(1, ["x"])]))
    assert terms == [] and "no credit" in info["error"]
