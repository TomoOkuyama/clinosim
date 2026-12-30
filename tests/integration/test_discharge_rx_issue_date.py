"""Regression guard for Issue #466: inpatient discharge prescription's
`issue_datetime` must equal the encounter's `discharge_datetime`, not the
admission time.

Pre-fix behavior: `_build_discharge_rx` ran before `planned_discharge` was
computed, so the CIF stored `admission_datetime` as `issue_datetime`. Every
inpatient discharge_prescription in a JP p=300 seed=42 cohort was 7-15 days
too early. The FHIR adapter carried a workaround
(`fhir_r4_adapter.py::_bb_discharge_medication_requests` overrode
`authoredOn` for inpatient), which this fix retires.

Guards two invariants:

  1. **Inpatient**: `discharge_prescription.issue_datetime == discharge_datetime`
     (the backfill assignment fires).
  2. **Outpatient**: `discharge_prescription.issue_datetime` is unchanged
     — should still equal the visit start (`admission_datetime`), since the
     backfill runs only on the completed-inpatient branch of
     `_simulate_patient`.
  3. **ED** (Issue #2155): the take-home prescription is written when the
     patient leaves, so `issue_datetime == discharge_datetime`.
"""

from __future__ import annotations

import pytest

from clinosim.simulator.engine import run_beta
from clinosim.types.config import SimulatorConfig
from clinosim.types.encounter import EncounterType


@pytest.fixture(scope="module")
def _jp_cohort_records() -> list:
    """Deterministic small cohort — one run_beta() shared by both tests
    in this module (was two independent sims × ~78 s each pre-consolidation,
    S115 slow-test fixture consolidation, #1420 follow-up). Size chosen
    to reliably produce both inpatient (with discharge_rx) and
    outpatient encounters."""
    # Issue #2206: this used `population_size=` / `start_date=`, which are
    # not SimulatorConfig fields and were silently ignored (the run used the
    # hospital's recommended population and the default window).
    config = SimulatorConfig(
        country="JP",
        catchment_population=2000,
        random_seed=42,
        time_range=("2025-01-01", "2025-12-31"),
        snapshot_date="2025-12-31",
    )
    return run_beta(config).patients


@pytest.mark.integration
def test_inpatient_discharge_rx_issue_date_equals_discharge_datetime(_jp_cohort_records):
    """Every completed inpatient encounter with a discharge_prescription
    must carry `issue_datetime == encounter.discharge_datetime`."""
    records = _jp_cohort_records

    offenders = []
    checked = 0
    for r in records:
        if not r.encounters:
            continue
        enc = r.encounters[0]
        if enc.encounter_type != EncounterType.INPATIENT:
            continue
        if r.discharge_prescription is None:
            continue
        if enc.discharge_datetime is None:
            continue  # snapshot-truncated (in-progress) — no discharge_rx expected either
        checked += 1
        if r.discharge_prescription.issue_datetime != enc.discharge_datetime:
            offenders.append(
                (
                    r.patient.patient_id,
                    r.discharge_prescription.issue_datetime,
                    enc.discharge_datetime,
                    enc.admission_datetime,
                )
            )

    assert checked > 0, "cohort produced no inpatient discharge prescriptions — test is not exercising the code path"
    assert not offenders, (
        f"{len(offenders)}/{checked} inpatient discharge_prescription.issue_datetime != discharge_datetime "
        f"(Issue #466 regression). Examples: {offenders[:3]}"
    )


@pytest.mark.integration
def test_outpatient_discharge_rx_issue_date_still_matches_visit_start(_jp_cohort_records):
    """The Issue #466 fix must NOT touch outpatient/ED behavior. Their
    `issue_datetime` is the visit start (== admission_datetime), because the
    backfill only fires on the completed-inpatient branch (or, for a renewal
    that restarts a held drug, the time its creatinine is reported, Issue #4435)."""
    records = _jp_cohort_records

    offenders = []
    checked = 0
    for r in records:
        if not r.encounters:
            continue
        enc = r.encounters[0]
        if enc.encounter_type in (EncounterType.INPATIENT, EncounterType.ICU, EncounterType.REHAB_INPATIENT):
            continue
        if r.discharge_prescription is None:
            continue
        checked += 1
        expected = enc.discharge_datetime if enc.encounter_type == EncounterType.EMERGENCY else enc.admission_datetime
        # Issue #4435: a renewal that restarts a held drug is issued when the visit's
        # creatinine is reported, the time its restart was decided.
        resulted = {lab.result_datetime for lab in r.lab_results}
        if r.discharge_prescription.issue_datetime != expected and not (
            enc.encounter_type == EncounterType.OUTPATIENT and r.discharge_prescription.issue_datetime in resulted
        ):
            offenders.append(
                (
                    r.patient.patient_id,
                    str(enc.encounter_type),
                    r.discharge_prescription.issue_datetime,
                    expected,
                )
            )

    # No assertion on `checked > 0` here — outpatient/ED discharge_prescription
    # emission is subject to Issue #445; on some cohorts none appear.
    assert not offenders, (
        f"{len(offenders)}/{checked} outpatient / ED discharge_prescription.issue_datetime off its visit time "
        f"(Issue #466 fix over-reached into outpatient path). Examples: {offenders[:3]}"
    )
