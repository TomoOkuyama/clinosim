"""A visit renews a drug when its supply runs out, not while most of it is left (Issue #4785).

A discharge prescription of 30 days renewed by a visit 2 days later left two
active supplies of the same drug. The visit ledger records each drug's supply
end and dose; a renewing visit leaves out a drug whose supply runs more than the
refill margin past the visit, and renews it within the margin, after the end, or
when the dose changed.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from clinosim.locale.loader import load_chronic_followup
from clinosim.simulator.outpatient import _renewal_prescription
from clinosim.simulator.prescription_supply import note_supply, refill_margin_days
from clinosim.types.encounter import Encounter, EncounterType
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

DISCHARGE = date(2026, 6, 16)
PANTOPRAZOLE = HomeMedication(drug_name="Pantoprazole", dose="40mg", route="PO", frequency="daily")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")


def _with_meds(patient_factory, meds):
    p = patient_factory(patient_id="POP-4785", age=70, date_of_birth=date(1955, 1, 1), chronic_icds=["I10"])
    p.current_medications = list(meds)
    return p


def _renew(patient, visit: datetime):
    enc = Encounter(
        encounter_id="ENC-OPD-4785",
        patient_id="POP-4785",
        encounter_type=EncounterType.OUTPATIENT,
        attending_physician_id="DR",
    )
    return _renewal_prescription(
        patient,
        {"prescriptions_renewed": True},
        enc,
        visit,
        lab_results=[],
        country="US",
        post_discharge=False,
    )


def _discharge(patient, days: int = 30) -> None:
    item = {"drug_name": "Pantoprazole", "dose": "40mg", "duration_days": days}
    note_supply(patient.visit_ledger, [item], DISCHARGE, replace=True)


def _drugs(rx) -> list[str]:
    return [] if rx is None else [i["drug_name"] for i in rx.items]


def test_the_margin_is_read_from_the_yaml() -> None:
    assert refill_margin_days() == load_chronic_followup()["_prescription_renewal"]["refill_margin_days"] > 0


def test_a_visit_two_days_after_a_thirty_day_supply_does_not_renew_it(patient_factory) -> None:
    patient = _with_meds(patient_factory, [PANTOPRAZOLE, AMLODIPINE])
    _discharge(patient)
    rx = _renew(patient, datetime(2026, 6, 18, 10))
    assert _drugs(rx) == ["Amlodipine"]  # the other drug has no supply on record: renewed


def test_a_visit_within_the_margin_of_the_supply_end_renews_it(patient_factory) -> None:
    patient = _with_meds(patient_factory, [PANTOPRAZOLE])
    _discharge(patient)
    margin = refill_margin_days()
    end = datetime.combine(DISCHARGE + timedelta(days=30), datetime.min.time())
    assert _drugs(_renew(patient, end - timedelta(days=margin) + timedelta(hours=10))) == ["Pantoprazole"]
    assert _renew(patient, end - timedelta(days=margin + 1) + timedelta(hours=10)) is None


def test_a_visit_after_the_supply_end_renews_it(patient_factory) -> None:
    patient = _with_meds(patient_factory, [PANTOPRAZOLE])
    _discharge(patient, days=28)
    assert _drugs(_renew(patient, datetime(2026, 8, 20, 10))) == ["Pantoprazole"]


def test_a_changed_dose_is_written_even_inside_the_supply(patient_factory) -> None:
    patient = _with_meds(patient_factory, [HomeMedication(drug_name="Pantoprazole", dose="20mg", route="PO")])
    _discharge(patient)
    assert _drugs(_renew(patient, datetime(2026, 6, 18, 10))) == ["Pantoprazole"]


def test_a_renewal_records_its_supply_so_the_next_visit_inside_it_skips(patient_factory) -> None:
    patient = _with_meds(patient_factory, [AMLODIPINE])
    first = _renew(patient, datetime(2026, 7, 1, 10))
    assert _drugs(first) == ["Amlodipine"]
    assert _renew(patient, datetime(2026, 7, 5, 10)) is None
    assert _drugs(_renew(patient, datetime(2026, 7, 26, 10))) == ["Amlodipine"]
