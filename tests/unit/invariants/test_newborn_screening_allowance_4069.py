"""A newborn screening result returns after the birth stay (Issue #4069).

The dried blood spot of the metabolic screen is collected during the birth stay
and reported by the screening laboratory days later
(``newborn_screening.yaml`` ``metabolic_screen.result_turnaround``). The result
stays on the birth Encounter (the specimen was collected there and no reviewing
encounter is modelled), so the allowance table admits it after the end of that
stay by the longest modelled turnaround; an ordinary lab result stays strict.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from clinosim.modules.encounter import load_temporal_allowances
from clinosim.modules.newborn import load_newborn_config
from tests.invariants import registry
from tests.invariants.cif import RecordView
from tests.invariants.fhir import find, records_from_resources, sample_resources

SNAPSHOT = date(2026, 6, 30)
NEWBORN_SR_KEY = "urn:clinosim:identifier:newborn-metabolic-screen-sr-key"
DISCHARGE = "2025-08-05T11:00:00"


def _violations(res: dict) -> list[registry.Violation]:
    allowances = load_temporal_allowances()
    return [
        v
        for record in records_from_resources(res)
        for v in registry.check_record(RecordView.of(record, SNAPSHOT, allowances))
    ]


def _result_after_discharge(hours: float, *, newborn: bool) -> dict:
    """The clean stay whose lab request is issued ``hours`` after the discharge."""
    res = sample_resources()
    if newborn:
        find(res, "ServiceRequest", "sr-1")["identifier"] = [{"system": NEWBORN_SR_KEY, "value": "POP-1-BABY-nmscr-sr"}]
    issued = (datetime.fromisoformat(DISCHARGE) + timedelta(hours=hours)).isoformat() + "Z"
    find(res, "Observation", "lab-1")["issued"] = issued
    find(res, "DiagnosticReport", "dr-lab")["issued"] = issued
    return res


def _longest_turnaround_hours() -> float:
    turnarounds = load_newborn_config()["metabolic_screen"]["result_turnaround"]
    return float(max(max(int(d) for d in t["days"]) * 24 + int(t["hour_range"][1]) for t in turnarounds.values()))


def test_the_allowance_is_the_longest_modelled_turnaround() -> None:
    load_temporal_allowances.cache_clear()
    (allowance,) = load_temporal_allowances()["newborn_screening_result"].entries
    assert allowance.basis == "modelling"
    assert allowance.after_end_hours == _longest_turnaround_hours()


def test_a_screening_result_after_the_birth_stay_is_admitted_up_to_the_turnaround() -> None:
    bound = _longest_turnaround_hours()
    assert _violations(_result_after_discharge(bound, newborn=True)) == []
    (v,) = _violations(_result_after_discharge(bound + 2, newborn=True))
    assert v.rule == "window.after_end"
    assert v.item.startswith("newborn_screening_result ")


def test_an_ordinary_lab_result_after_the_stay_stays_a_violation() -> None:
    (v,) = _violations(_result_after_discharge(24 * 10, newborn=False))
    assert (v.rule, v.item.split()[0]) == ("window.after_end", "lab_result")
