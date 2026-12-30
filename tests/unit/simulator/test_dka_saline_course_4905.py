"""The DKA saline runs a bounded course, not 250 mL/h until the next day's resolution check (Issue #4905).

The second saline step ran at 250 mL/h until the ketoacidosis transition (checked at the start of a day on the
labs of the day before) or its 48 hour limit: 6.4 L a day and 9 to 20 L a stay on the real daily loop.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_demographics
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator.enrichers import register_builtin_enrichers
from clinosim.simulator.inpatient import _simulate_patient
from clinosim.types.config import SimulatorConfig
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit


def _forced_dka_record(country: str, i: int):
    config = SimulatorConfig(random_seed=7, country=country, snapshot_date="2027-01-01")
    rng = determinism.default_rng(7 + i)
    roster = generate_roster(config.hospital_scale, country, rng)
    register_builtin_enrichers()
    person = PersonRecord(
        person_id=f"POP-F{i}",
        household_id=f"HH-F{i}",
        age=45 + i % 40,
        sex="M" if i % 2 else "F",
        date_of_birth=date(1980 - i % 30, 1, 1),
        family_name="F",
        given_name="G",
    )
    patient = activate_patient(person, rng, load_demographics(country))
    event = LifeEvent(
        person_id=patient.patient_id,
        event_type="forced",
        event_date=datetime(2026, 3, 2),
        severity=0.2 + 0.6 * ((i % 7) / 6),
        disease_id="diabetic_ketoacidosis",
        requires_hospital=True,
        condition_type="known_disease",
    )
    return _simulate_patient(
        patient,
        event,
        "diabetic_ketoacidosis",
        load_disease_protocol("diabetic_ketoacidosis"),
        load_healthcare_config(country),
        roster,
        config,
        determinism.default_rng(1000 + i),
    )


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_ketoacidosis_stay_is_not_given_fluid_at_250_ml_an_hour_for_a_whole_day(country: str) -> None:
    for i in range(4):
        record = _forced_dka_record(country, i)
        iv = [r.intake_iv_ml for r in record.intake_output_records]
        assert max(iv) <= 5000, (i, iv)
        assert sum(iv[:3]) <= 9500, (i, iv)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_infusions_end_at_the_resolving_lab_not_the_next_day(country: str) -> None:
    """Issue #4913: the transition to subcutaneous insulin is dated at the first lab result that meets
    the resolution criteria (plus the protocol's overlap), not at the start of the next day."""
    from clinosim.modules.metabolic.ketoacidosis_resolution import (
        is_ketoacidosis_resolved,
        load_ketoacidosis_resolution_rules,
    )

    rules = load_ketoacidosis_resolution_rules()
    checked = 0
    for i in range(6):
        record = _forced_dka_record(country, i)
        insulin = [o for o in record.orders if o.drug_id == rules.infusion_insulin_drug_id and o.end_datetime]
        if not insulin:
            continue
        times = sorted({r.result_datetime for r in record.lab_results})
        resolving = next(
            (t for t in times if is_ketoacidosis_resolved(record.lab_results, t + timedelta(seconds=1))), None
        )
        if resolving is None:
            continue
        first_day = datetime.combine(record.encounters[0].admission_datetime.date() + timedelta(days=1), time())
        resolving = max(resolving, first_day)  # no transition on the day of admission
        checked += 1
        assert insulin[0].end_datetime <= max(resolving, insulin[0].ordered_datetime) + timedelta(
            hours=rules.overlap_hours, minutes=1
        ), (i, resolving, insulin[0].end_datetime)
    assert checked >= 2
