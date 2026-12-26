"""Tracks the supply a patient holds of each home medication (the day the latest prescription's supply ends and its
dose), so a visit that renews prescriptions reviews a drug whose supply still runs past the refill margin without
writing a second prescription.

No random numbers are drawn.

A prescription covers the patient for its ``duration_days``. The visit ledger
(``OutpatientVisitLedger.prescription_supply``) records, per drug, the day the
latest prescription's supply ends and the dose it was written for; a visit
that renews prescriptions reads it, so a drug whose supply still runs past the
refill margin is reviewed without a second prescription (two supplies of the
same drug are never active at once). The margin is
``chronic_followup.yaml::_prescription_renewal.refill_margin_days``.

Nothing here draws from a random stream.

Background: see Issue #4785 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from clinosim.codes.drugs import drug_key
from clinosim.fired_counters import count
from clinosim.locale.loader import load_chronic_followup
from clinosim.modules.order.dose_text import split_phases
from clinosim.modules.order.engine import parse_dose_string

__all__ = ["note_supply", "refill_margin_days", "supply_covers"]


def refill_margin_days() -> int:
    """Days before the end of a supply from which a visit renews the drug."""
    return int(load_chronic_followup()["_prescription_renewal"]["refill_margin_days"])


def note_supply(ledger: Any, items: Iterable[Any], start: date, *, replace: bool = False) -> None:
    """Record the supply of each prescription item (a dict with ``drug_name``, ``dose``,
    ``duration_days``) written on ``start``. ``replace`` drops the earlier records: a discharge
    prescription replaces the patient's medication list."""
    if ledger is None:
        return
    if replace:
        ledger.prescription_supply = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("drug_name"):
            continue
        try:
            days = int(item.get("duration_days") or 0)
        except (TypeError, ValueError):
            continue
        if days <= 0:
            continue
        ledger.prescription_supply[drug_key(str(item["drug_name"]))] = (
            start + timedelta(days=days),
            str(item.get("dose") or ""),
        )


def _amount(dose: str) -> object:
    """What a dose text is compared by: its amount and unit ("200mg PO daily" and "200mg" are the same
    dose, Issue #4764), else the text itself (no amount, or a phased regimen)."""
    parsed = parse_dose_string(dose) if split_phases(dose) is None else {}
    quantity = parsed.get("dose_quantity")
    return dose if quantity is None else (quantity, parsed.get("dose_unit"))


def supply_covers(ledger: Any, drug_name: str, dose: str, visit_day: date) -> bool:
    """True when the patient's supply of ``drug_name`` (at ``dose``) still runs more than the refill
    margin past ``visit_day``: the visit does not write another prescription for it. A drug with no
    recorded supply, a changed dose or a supply within the margin of its end is renewed."""
    held = ledger.prescription_supply.get(drug_key(drug_name)) if ledger is not None else None
    if held is None:
        return False
    end, written_dose = held
    covered = _amount(written_dose) == _amount(dose) and (end - visit_day).days > refill_margin_days()
    count("outpatient_renewal.supply_covered", when=covered)
    return covered
