"""Pin tests to a frozen copy of the index data, so `fineprint indices sync` can never change test results."""
from pathlib import Path

import pytest

from fineprint.indices import data

FROZEN = Path(__file__).parent / "fixtures" / "snapshots"


@pytest.fixture(autouse=True)
def frozen_index_data(monkeypatch):
    monkeypatch.setattr(data, "SNAPSHOTS", FROZEN)


@pytest.fixture(autouse=True)
def fresh_caches():
    """Each test reads its documents afresh (a test may swap the model reader for a stand-in)."""
    from fineprint.extract.reader import clear_caches
    clear_caches()
    yield
    clear_caches()
