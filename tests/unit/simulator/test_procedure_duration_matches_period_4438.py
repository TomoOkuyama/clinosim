"""Issue #4438: the chemotherapy and radiation-therapy Procedure of an outpatient
visit state a ``duration_minutes`` equal to the length of their period, also
after the chemotherapy end moves to the last drug given in the clinic."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_chronic_followup
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.outpatient_oncology import radiation_therapy
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.encounter import Encounter
from clinosim.types.patient import PatientProfile
from clinosim.types.procedure import ProcedureRecord

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 2, 10, 10, 0)
_CHRONIC = {
    "FOLFOX": "C18",
    "CarboPem": "C34",
    "Trastuzumab_q3w": "C50",
    "LHRH_q28d": "C61",
    "GemNabP": "C25",
    "BCG_intravesical": "C67",
}


def _minutes(proc: ProcedureRecord) -> int:
    return int((proc.end_datetime - proc.start_datetime).total_seconds() // 60)


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("regimen", sorted(_CHRONIC))
def test_a_chemotherapy_procedure_states_the_length_of_its_period(regimen: str, country: str) -> None:
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    rec = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=_VISIT,
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code=_CHRONIC[regimen],
        followup_spec=chemo_visit_spec(f"chemo_regimens:{regimen}", 1),
        country=country,
    )
    procs = [p for p in rec.procedures if "CHEMO" in p.procedure_id]
    assert len(procs) == 1
    assert procs[0].duration_minutes == _minutes(procs[0]) > 0


def test_the_configured_length_is_stated_when_no_drug_moves_the_end() -> None:
    # A bladder instillation keeps the configured 30 minutes, not the default 90.
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    rec = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=_VISIT,
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code="C67",
        followup_spec=chemo_visit_spec("chemo_regimens:BCG_intravesical", 1),
        country="US",
    )
    [proc] = [p for p in rec.procedures if "CHEMO" in p.procedure_id]
    assert proc.duration_minutes == 30


def test_a_radiation_procedure_states_the_length_of_its_period() -> None:
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64)
    encounter = Encounter(encounter_id="ENC-RT-1", patient_id=patient.patient_id)
    spec = {"radiation_therapy_eligible": True}
    fired = 0
    for i in range(40):  # the visit fires on ~40% of follow-ups, by encounter id
        encounter.encounter_id = f"ENC-RT-{i}"
        for proc in radiation_therapy(patient, spec, "C61", encounter, _VISIT, "US"):
            fired += 1
            assert (
                proc.duration_minutes
                == _minutes(proc)
                == int((load_chronic_followup().get("_radiation_therapy") or {}).get("duration_minutes", 20))
            )
    assert fired > 0


def test_sync_duration_follows_the_period() -> None:
    proc = ProcedureRecord(start_datetime=_VISIT, end_datetime=_VISIT + timedelta(minutes=45))
    assert proc.duration_minutes == 90
    proc.sync_duration()
    assert proc.duration_minutes == 45
