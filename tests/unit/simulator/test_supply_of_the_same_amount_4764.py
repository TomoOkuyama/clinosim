"""A visit does not renew a drug whose supply still runs, however its dose text is written (Issue #4764)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.simulator.prescription_supply import note_supply, supply_covers

pytestmark = pytest.mark.unit


def _ledger() -> SimpleNamespace:
    """A ledger holding celecoxib 200 mg until 1 February."""
    ledger = SimpleNamespace(prescription_supply={})
    note_supply(ledger, [{"drug_name": "Celecoxib", "dose": "200mg PO daily", "duration_days": 14}], date(2026, 1, 18))
    return ledger


def test_the_same_amount_is_the_same_dose() -> None:
    assert supply_covers(_ledger(), "Celecoxib", "200mg", date(2026, 1, 19))


def test_another_amount_is_renewed() -> None:
    assert not supply_covers(_ledger(), "Celecoxib", "100mg", date(2026, 1, 19))
