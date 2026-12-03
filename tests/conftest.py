"""Pin tests to a frozen copy of the index data, so `fineprint indices sync` can never change test results."""
from pathlib import Path

import pytest

from fineprint.indices import data

FROZEN = Path(__file__).parent / "fixtures" / "snapshots"


@pytest.fixture(autouse=True)
def frozen_index_data(monkeypatch):
    monkeypatch.setattr(data, "SNAPSHOTS", FROZEN)
