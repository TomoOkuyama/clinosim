"""Vital-sign, nursing and rehabilitation builders set the ED encounter (Issue #4234).

The vital-sign Observations, the NEWS2 / GCS nursing Observations and the
rehabilitation-session Procedures of a stay admitted through the emergency
department reference the ED bridge Encounter when their own time lies in the ED
window, through ``attributed_encounter_id``, as the builders of results, doses
and procedures do (Issue #4193). No resource of these builders fell in the ED
window in the refactoring corpus or the cohorts; the records here put one there.
A resource at or after the admission stays on the inpatient encounter.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_vitals
from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations
from clinosim.modules.output.fhir_r4.procedures.rehab_sessions import _bb_rehab_sessions
from clinosim.modules.triage.engine import admitted_ed_stay

pytestmark = pytest.mark.unit

_IMP = "ENC-POP-000001-111"
_ADM = "2026-03-24T10:37:00"
_IMP_REF = f"Encounter/{resolve_encounter_id(_IMP)}"
_ED_REF = f"Encounter/{resolve_encounter_id(f'{_IMP}-ED')}"


def _in_window() -> str:
    return (datetime.fromisoformat(_ADM) - admitted_ed_stay() / 2).isoformat()


def _after_admission() -> str:
    return (datetime.fromisoformat(_ADM) + timedelta(hours=2)).isoformat()


def _ctx(at: str, admit_source: str = "emd") -> BundleContext:
    record = {
        "encounters": [
            {
                "encounter_id": _IMP,
                "encounter_type": "inpatient",
                "admit_source": admit_source,
                "admission_datetime": _ADM,
                "discharge_datetime": "2026-03-30T10:00:00",
            }
        ],
        "vital_signs": [
            {
                "recorded_datetime": at,
                "heart_rate": 92,
                "systolic_bp": 128,
                "diastolic_bp": 76,
                "consciousness_level": "alert",
                "pain_score": 3,
                "on_supplemental_oxygen": True,
                "oxygen_flow_rate_lpm": 2,
                "news2_score": 4,
                "gcs_score": 15,
            }
        ],
        "rehab_sessions": [
            {
                "session_id": "RS-1",
                "patient_id": "POP-000001",
                "encounter_id": _IMP,
                "session_datetime": at,
                "therapy_type": "PT",
                "duration_minutes": 30,
            }
        ],
    }
    return BundleContext(
        record=record,
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={"patient_id": "POP-000001", "age": 70},
        patient_id="POP-000001",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id=_IMP,
        patient_sex="M",
    )


_BUILDERS = {"vital signs": _bb_vitals, "nursing scores": _bb_nursing_observations, "rehab": _bb_rehab_sessions}


@pytest.mark.parametrize("kind", sorted(_BUILDERS))
def test_a_resource_of_the_ed_phase_is_on_the_bridge(kind):
    out = _BUILDERS[kind](_ctx(_in_window()))
    assert out
    assert {r["encounter"]["reference"] for r in out} == {_ED_REF}


@pytest.mark.parametrize("kind", sorted(_BUILDERS))
def test_a_resource_after_admission_or_of_a_direct_admission_stays(kind):
    for ctx in (_ctx(_after_admission()), _ctx(_in_window(), admit_source="outp")):
        out = _BUILDERS[kind](ctx)
        assert out
        assert {r["encounter"]["reference"] for r in out} == {_IMP_REF}


def test_every_vital_sign_kind_is_routed():
    """Each vital-sign Observation kind (single value, BP panel, consciousness,
    pain, oxygen) is emitted, each on the bridge."""
    out = _bb_vitals(_ctx(_in_window()))
    codes = {r["code"]["coding"][0]["code"] for r in out}
    assert len(codes) == len(out) >= 5, sorted(codes)
