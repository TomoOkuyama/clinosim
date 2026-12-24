"""The viewed records hold nothing dated after the end day (AD-32, Review Focus 3).

The simulation keeps stays whole; ``snapshot_view`` cuts them at the end date. Walk every viewed CIF record and
check that no ``date`` or ``datetime`` value is after the end day, except the keys that name a planned date.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.engine import finish_run, simulate_forward
from clinosim.types.config import SimulatorConfig

END = "2025-06-17"
END_DAY = date.fromisoformat(END)

# Keys whose value names a planned date (a plan or a rule, not a fact dated after the end), each with its reason.
PLANNED_DATE_KEYS: dict[str, str] = {
    "course_end": (
        "the last day a prescribed medication is planned to be taken (the prescription's duration), a plan "
        "that the patient is still on at the end date"
    ),
    "scheduled_datetime": (
        "the slot a dose was scheduled for; the dose is dated and kept by when it was given (actual_datetime), "
        "which may be a little before a slot after midnight"
    ),
    "administer_from": "the planned start of a medication order that was placed before the end date",
    "administer_until": "the planned stop of a medication order that was placed before the end date",
    "state_periods": (
        "the pregnancy periods of the patient profile are drawn for the year when it starts and hold the plan "
        "of the calendar (last menstrual period, due date, planned and drawn delivery date), a plan and not a fact"
    ),
}

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _day_of(value: Any) -> date | None:
    """The calendar day of a ``date`` / ``datetime`` or an ISO date string; None for anything else."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and _ISO.match(value):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _walk(node: Any, path: str, found: list[str]) -> None:
    """Collect the ``path = value`` of every date after the end day under ``node`` whose key is not planned."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in PLANNED_DATE_KEYS:
                continue
            _walk(value, f"{path}.{key}", found)
    elif isinstance(node, (list, tuple)):
        for i, value in enumerate(node):
            _walk(value, f"{path}[{i}]", found)
    else:
        day = _day_of(node)
        if day is not None and day > END_DAY:
            found.append(f"{path} = {node}")


def _viewed(country: str) -> list:
    cfg = SimulatorConfig(
        catchment_population=300, time_range=("2025-01-01", END), random_seed=42, country=country, snapshot_date=END
    )
    return finish_run(simulate_forward(cfg)).patients


@pytest.mark.integration
@pytest.mark.parametrize("country", ["US", "JP"])
def test_viewed_records_hold_no_date_after_the_end_day(country: str) -> None:
    records = _viewed(country)
    found: list[str] = []
    for rec in records:
        _walk(cif_record_dict(rec), rec.patient.patient_id, found)
    assert not found, f"{len(found)} date(s) after {END}; first: {found[:15]}"


@pytest.mark.integration
@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_given_dose_is_after_the_end_day(country: str) -> None:
    """The ``scheduled_datetime`` exemption must not hide a dose given after the end day."""
    for rec in _viewed(country):
        for m in rec.medication_administrations:
            assert m.actual_datetime is None or m.actual_datetime.date() <= END_DAY, rec.patient.patient_id


@pytest.mark.integration
@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_person_shown_alive_at_the_end_day_has_a_death(country: str) -> None:
    for rec in _viewed(country):
        died_after = rec.patient.date_of_death is not None and rec.patient.date_of_death > END_DAY
        assert not died_after, rec.patient.patient_id
        if rec.deceased:
            assert rec.encounters[0].discharge_datetime is not None
            assert rec.encounters[0].discharge_datetime.date() <= END_DAY


@pytest.mark.integration
@pytest.mark.parametrize("country", ["US", "JP"])
def test_no_stopped_order_lacks_an_end_or_ends_after_the_end_day(country: str) -> None:
    """A stop after the end day has not happened: the order still runs (not stopped, with no end)."""
    from clinosim.types.encounter import OrderStatus

    for rec in _viewed(country):
        for o in rec.orders:
            if o.status == OrderStatus.STOPPED:
                assert o.end_datetime is not None, (rec.patient.patient_id, o.order_id)
                assert o.end_datetime.date() <= END_DAY, (rec.patient.patient_id, o.order_id)
