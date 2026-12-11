"""P1-8 (session 46) — clinosim eval unit tests.

Exercises the three axes against synthetic mini-cohorts written straight
to a temp dir: no `clinosim generate` is invoked (that's what the
end-to-end integration test does). Each mini-cohort is a handful of
NDJSON rows crafted to isolate a single check outcome.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from clinosim.eval.engine import (
    EvalAxisResult,
    EvalCheck,
    EvalEngine,
    Outcome,
    Severity,
)
from clinosim.modules.output.fhir_r4.demographics.patient import resolve_patient_id


def _write_ndjson(dir_: Path, resource_type: str, rows: list[dict]) -> None:
    (dir_ / "fhir_r4").mkdir(parents=True, exist_ok=True)
    with (dir_ / "fhir_r4" / f"{resource_type}.ndjson").open("w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


# --------------------------------------------------------------------------- #
# Score arithmetic


@pytest.mark.unit
def test_axis_score_all_pass_is_100() -> None:
    axis = EvalAxisResult(
        axis="x",
        country="US",
        checks=[
            EvalCheck(name="a", outcome=Outcome.PASS, severity=Severity.CRITICAL, message=""),
            EvalCheck(name="b", outcome=Outcome.PASS, severity=Severity.MAJOR, message=""),
            EvalCheck(name="c", outcome=Outcome.PASS, severity=Severity.MINOR, message=""),
        ],
    )
    assert axis.score == 100.0
    assert axis.status == "PASS"


@pytest.mark.unit
def test_axis_score_all_fail_is_0() -> None:
    axis = EvalAxisResult(
        axis="x",
        country="US",
        checks=[
            EvalCheck(name="a", outcome=Outcome.FAIL, severity=Severity.CRITICAL, message=""),
            EvalCheck(name="b", outcome=Outcome.FAIL, severity=Severity.MAJOR, message=""),
        ],
    )
    assert axis.score == 0.0
    assert axis.status == "FAIL"


@pytest.mark.unit
def test_warn_counts_as_half_pass() -> None:
    axis = EvalAxisResult(
        axis="x",
        country="US",
        checks=[
            EvalCheck(name="a", outcome=Outcome.WARN, severity=Severity.MAJOR, message=""),
        ],
    )
    assert axis.score == 50.0
    assert axis.status == "WARN"


@pytest.mark.unit
def test_severity_weighting_favours_critical_passes() -> None:
    # critical=3, major=2, minor=1 — one FAIL on the critical dominates.
    axis = EvalAxisResult(
        axis="x",
        country="US",
        checks=[
            EvalCheck(name="crit", outcome=Outcome.FAIL, severity=Severity.CRITICAL, message=""),
            EvalCheck(name="min", outcome=Outcome.PASS, severity=Severity.MINOR, message=""),
        ],
    )
    # weight: critical fail = 0/3, minor pass = 1/1. total = 4. pass_weight = 1.
    assert axis.score == pytest.approx(25.0, abs=0.1)


# --------------------------------------------------------------------------- #
# Structural axis


@pytest.mark.unit
def test_structural_detects_duplicate_ids(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "y"}]},
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import structural

    checks = structural.run(Cohort.open(tmp_path), "")
    dup = next(c for c in checks if c.name == "resource_id_uniqueness")
    assert dup.outcome is Outcome.FAIL


@pytest.mark.unit
def test_structural_dangling_reference(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p9-does-not-exist')}"},
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import structural

    checks = structural.run(Cohort.open(tmp_path), "")
    ref = next(c for c in checks if c.name == "reference_integrity")
    assert ref.outcome is Outcome.FAIL


@pytest.mark.unit
def test_structural_resource_type_consistency_detects_mismatch(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Observation", "id": "wrong-type"},  # deliberate
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import structural

    checks = structural.run(Cohort.open(tmp_path), "")
    rt = next(c for c in checks if c.name == "resource_type_consistency")
    assert rt.outcome is Outcome.FAIL


# --------------------------------------------------------------------------- #
# Clinical axis


@pytest.mark.unit
def test_clinical_flags_impossible_lab_value(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "obs1",
                "category": [{"coding": [{"code": "laboratory"}]}],
                "code": {"coding": [{"system": "http://loinc.org", "code": "6690-2"}]},
                "valueQuantity": {"value": 10000, "unit": "10^9/L"},
            },  # WBC 10k = impossible
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    lab = next(c for c in checks if c.name == "lab_values_physiological_range")
    assert lab.outcome is Outcome.FAIL


@pytest.mark.unit
def test_clinical_medication_before_birth_is_flagged(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {
                "resourceType": "Patient",
                "id": resolve_patient_id("p1"),
                "identifier": [{"value": "x"}],
                "birthDate": "2026-05-01",
            },
        ],
    )
    _write_ndjson(
        tmp_path,
        "MedicationRequest",
        [
            {
                "resourceType": "MedicationRequest",
                "id": "m1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "authoredOn": "2026-01-15",
            },  # BEFORE birth
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    med = next(c for c in checks if c.name == "medication_date_sanity")
    assert med.outcome is Outcome.FAIL


# --------------------------------------------------------------------------- #
# P1-9 — condition × lab coherence


@pytest.mark.unit
def test_clinical_sepsis_with_normal_lactate_is_flagged(tmp_path: Path) -> None:
    """The canonical case: A41.x sepsis Condition on the day of a normal
    lactate reading. Should register as a `condition_lab_coherence`
    violation."""
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "onsetDateTime": "2026-05-01T08:00:00Z",
                "code": {"coding": [{"code": "A41.9"}]},
            },
        ],
    )
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            # Lactate 1.0 — normal — but sepsis is present. Contradiction.
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "effectiveDateTime": "2026-05-01T08:30:00Z",
                "code": {"coding": [{"system": "http://loinc.org", "code": "2524-7"}]},
                "valueQuantity": {"value": 1.0, "unit": "mmol/L"},
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    coh = next(c for c in checks if c.name == "condition_lab_coherence")
    assert coh.outcome is Outcome.FAIL
    assert coh.detail["per_pairing"]["sepsis_lactate"]["violations"] == 1
    assert coh.detail["per_pairing"]["sepsis_lactate"]["eligible"] == 1


@pytest.mark.unit
def test_clinical_sepsis_with_elevated_lactate_passes(tmp_path: Path) -> None:
    """The correct-cohort case: sepsis + lactate ≥ 2.0 → PASS."""
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "onsetDateTime": "2026-05-01T08:00:00Z",
                "code": {"coding": [{"code": "A41.9"}]},
            },
        ],
    )
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "effectiveDateTime": "2026-05-01T08:30:00Z",
                "code": {"coding": [{"system": "http://loinc.org", "code": "2524-7"}]},
                "valueQuantity": {"value": 4.2, "unit": "mmol/L"},
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    coh = next(c for c in checks if c.name == "condition_lab_coherence")
    assert coh.outcome is Outcome.PASS


@pytest.mark.unit
def test_clinical_lab_outside_window_does_not_count(tmp_path: Path) -> None:
    """Lactate drawn 30 days before the sepsis onset should be
    excluded from the pairing (not a violation, not eligible)."""
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "onsetDateTime": "2026-06-01T00:00:00Z",
                "code": {"coding": [{"code": "A41.9"}]},
            },
        ],
    )
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "effectiveDateTime": "2026-05-01T00:00:00Z",  # 31 days before onset
                "code": {"coding": [{"system": "http://loinc.org", "code": "2524-7"}]},
                "valueQuantity": {"value": 1.0},
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    coh = next(c for c in checks if c.name == "condition_lab_coherence")
    # No eligible pair — outcome must be N/A, not FAIL.
    assert coh.outcome is Outcome.NA


@pytest.mark.unit
def test_clinical_warfarin_subtherapeutic_inr_is_flagged(tmp_path: Path) -> None:
    """Warfarin MedicationRequest exists; PT-INR reading past the induction
    window is 1.0 (subtherapeutic) → violation.

    Issue #737: readings inside the 5-day induction window are excluded
    from the axis; the reading here is on day 10 of therapy so the
    subtherapeutic value is a maintenance-phase failure, not induction.
    """
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "MedicationRequest",
        [
            {
                "resourceType": "MedicationRequest",
                "id": "mr1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "authoredOn": "2026-05-01",
                "medicationCodeableConcept": {
                    "coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": "11289"}]
                },
            },
        ],
    )
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "effectiveDateTime": "2026-05-11T09:00:00Z",  # day 10 — past induction
                "code": {"coding": [{"system": "http://loinc.org", "code": "6301-6"}]},
                "valueQuantity": {"value": 1.0},
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    warf = next(c for c in checks if c.name == "medication_lab_coherence_warfarin")
    assert warf.outcome is Outcome.FAIL
    assert warf.detail["violations"] == 1


@pytest.mark.unit
def test_clinical_warfarin_induction_period_reading_is_excluded(tmp_path: Path) -> None:
    """Issue #737: a subtherapeutic INR taken within 5 days of warfarin
    start is clinically correct (induction period) and MUST be excluded
    from the eligible count — not counted as a violation.

    Setup: one warfarin patient, one PT-INR reading on day 3 with value
    1.4 (clearly subtherapeutic, but clinically appropriate for
    induction). Expected: outcome NA (no eligible readings after
    induction filter), NOT FAIL.
    """
    _write_ndjson(
        tmp_path,
        "Patient",
        [{"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]}],
    )
    _write_ndjson(
        tmp_path,
        "MedicationRequest",
        [
            {
                "resourceType": "MedicationRequest",
                "id": "mr1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "authoredOn": "2026-05-01",
                "medicationCodeableConcept": {
                    "coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": "11289"}]
                },
            }
        ],
    )
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "effectiveDateTime": "2026-05-04T09:00:00Z",  # day 3 — inside induction
                "code": {"coding": [{"system": "http://loinc.org", "code": "6301-6"}]},
                "valueQuantity": {"value": 1.4},
            }
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    warf = next(c for c in checks if c.name == "medication_lab_coherence_warfarin")
    assert warf.outcome is Outcome.NA, "induction-period readings must be excluded, leaving zero eligible"


@pytest.mark.unit
def test_clinical_warfarin_therapeutic_inr_passes(tmp_path: Path) -> None:
    """Warfarin MedicationRequest + PT-INR 2.7 (in-band) past induction → PASS.

    Issue #737: reading is on day 8 (past the 5-day induction window),
    so it counts toward the eligible / non-violation total.
    """
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "MedicationRequest",
        [
            {
                "resourceType": "MedicationRequest",
                "id": "mr1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "authoredOn": "2026-05-01",
                "medicationCodeableConcept": {
                    "coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": "11289"}]
                },
            },
        ],
    )
    _write_ndjson(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "effectiveDateTime": "2026-05-09T09:00:00Z",  # day 8 — past induction
                "code": {"coding": [{"system": "http://loinc.org", "code": "6301-6"}]},
                "valueQuantity": {"value": 2.7},
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    warf = next(c for c in checks if c.name == "medication_lab_coherence_warfarin")
    assert warf.outcome is Outcome.PASS


_WARF_RXNORM = {"coding": [{"system": "http://www.nlm.nih.gov/research/umls/rxnorm", "code": "11289"}]}
_WARF_YJ = {"coding": [{"system": "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code", "code": "3332001F1024"}]}
_MEANING_URI = "http://terminology.hl7.org/CodeSystem/referencerange-meaning"
_THERAPEUTIC_TYPE = {"coding": [{"system": _MEANING_URI, "code": "therapeutic"}]}


def _warfarin_cohort(
    tmp_path: Path,
    readings: list[tuple[str, float]],
    *,
    start: str = "2026-05-01",
    end: str | None = None,
    birth: str | None = None,
    condition: str | None = None,
    ref_range: list[dict] | None = None,
    country: str = "",
) -> Any:
    tmp_path = tmp_path / country if country else tmp_path
    drug = _WARF_YJ if country == "JP" else _WARF_RXNORM
    pid = resolve_patient_id("p1")
    patient = {"resourceType": "Patient", "id": pid, "identifier": [{"value": "x"}]}
    if birth:
        patient["birthDate"] = birth
    _write_ndjson(tmp_path, "Patient", [patient])
    mr = {
        "resourceType": "MedicationRequest",
        "id": "mr1",
        "subject": {"reference": f"Patient/{pid}"},
        "authoredOn": start,
        "medicationCodeableConcept": drug,
    }
    if end:
        mr["dispenseRequest"] = {"validityPeriod": {"start": start, "end": end}}
    _write_ndjson(tmp_path, "MedicationRequest", [mr])
    if condition:
        _write_ndjson(
            tmp_path,
            "Condition",
            [
                {
                    "resourceType": "Condition",
                    "id": "c1",
                    "subject": {"reference": f"Patient/{pid}"},
                    "code": {"coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": condition}]},
                }
            ],
        )
    obs = []
    for i, (when, value) in enumerate(readings):
        row = {
            "resourceType": "Observation",
            "id": f"o{i}",
            "subject": {"reference": f"Patient/{pid}"},
            "effectiveDateTime": when,
            "code": {"coding": [{"system": "http://loinc.org", "code": "6301-6"}]},
            "valueQuantity": {"value": value},
        }
        if ref_range is not None:
            row["referenceRange"] = ref_range
        obs.append(row)
    _write_ndjson(tmp_path, "Observation", obs)
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path.parent if country else tmp_path), country)
    return next(c for c in checks if c.name == "medication_lab_coherence_warfarin")


@pytest.mark.unit
def test_clinical_warfarin_low_inr_at_steady_state_for_af_is_flagged(tmp_path: Path) -> None:
    """Issue #4768: the check still catches an on-warfarin INR of 1.2 at steady
    state for atrial fibrillation (target 2.0-3.0)."""
    warf = _warfarin_cohort(tmp_path, [("2026-05-20T09:00:00Z", 1.2)], condition="I48.91", birth="1950-01-01")
    assert warf.outcome is Outcome.FAIL
    assert warf.detail["violations"] == 1


@pytest.mark.unit
def test_clinical_warfarin_inr_is_judged_by_the_indication_range(tmp_path: Path) -> None:
    """Issue #4768: the JP VTE target is 1.5-2.5, so 1.8 is in range for VTE,
    out of range for atrial fibrillation under 70 (2.0-3.0) and in range from 70
    (1.6-2.6). The old fixed 2.0-3.5 band called 1.8 out of range for all."""
    reading = [("2026-05-20T09:00:00+09:00", 1.8)]
    vte = _warfarin_cohort(tmp_path / "vte", reading, condition="I82.401", birth="1990-01-01", country="JP")
    assert vte.outcome is Outcome.PASS
    af = _warfarin_cohort(tmp_path / "af", reading, condition="I48.91", birth="1990-01-01", country="JP")
    assert af.outcome is Outcome.FAIL
    old_af = _warfarin_cohort(tmp_path / "old", reading, condition="I48.91", birth="1940-01-01", country="JP")
    assert old_af.outcome is Outcome.PASS


@pytest.mark.unit
def test_clinical_warfarin_inr_after_the_course_ended_is_excluded(tmp_path: Path) -> None:
    """Issue #4768: an INR after warfarin was stopped (washout) is not judged."""
    warf = _warfarin_cohort(
        tmp_path,
        [("2026-05-25T09:00:00Z", 1.4)],
        end="2026-05-20",
        condition="I48.91",
    )
    assert warf.outcome is Outcome.NA


@pytest.mark.unit
def test_clinical_warfarin_inr_with_a_non_warfarin_reference_range_is_excluded(tmp_path: Path) -> None:
    """Issue #4768: a reading whose own referenceRange carries no therapeutic
    range was judged by the generator as not on warfarin."""
    general = [{"low": {"value": 0.8}, "high": {"value": 1.1}, "text": "general"}]
    warf = _warfarin_cohort(tmp_path, [("2026-05-20T09:00:00Z", 1.0)], ref_range=general)
    assert warf.outcome is Outcome.NA


@pytest.mark.unit
def test_clinical_warfarin_onset_ramp_uses_the_onset_reference_data(tmp_path: Path) -> None:
    """Issue #4768: the ramp is the observation reference data's onset (4 days
    for warfarin), not a second constant: day 3 is excluded, day 4 is judged."""
    ranged = [{"low": {"value": 2.0}, "high": {"value": 3.0}, "type": _THERAPEUTIC_TYPE}]
    day3 = _warfarin_cohort(tmp_path / "a", [("2026-05-04T09:00:00Z", 1.4)], ref_range=ranged)
    assert day3.outcome is Outcome.NA
    day4 = _warfarin_cohort(tmp_path / "b", [("2026-05-05T09:00:00Z", 1.4)], ref_range=ranged)
    assert day4.outcome is Outcome.FAIL


@pytest.mark.unit
def test_clinical_reversed_encounter_period_is_flagged(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Encounter",
        [
            {
                "resourceType": "Encounter",
                "id": "e1",
                "status": "finished",
                "period": {"start": "2026-05-01", "end": "2026-04-15"},
            },  # reversed
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import clinical

    checks = clinical.run(Cohort.open(tmp_path), "")
    period = next(c for c in checks if c.name == "encounter_temporal_ordering")
    assert period.outcome is Outcome.FAIL


# --------------------------------------------------------------------------- #
# Locale axis


@pytest.mark.unit
def test_locale_flags_english_leak_on_jp_condition_display(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}], "address": [{"country": "JP"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "code": {
                    "text": "Type 2 diabetes",  # English on a JP cohort
                    "coding": [{"code": "E11", "display": "Type 2 diabetes"}],
                },
            },
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import locale

    checks = locale.run(Cohort.open(tmp_path), "")
    disp = next(c for c in checks if c.name == "japanese_displays_on_condition")
    assert disp.outcome is Outcome.FAIL


@pytest.mark.unit
def test_locale_us_no_japanese_leakage(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}], "address": [{"country": "US"}]},
        ],
    )
    _write_ndjson(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{resolve_patient_id('p1')}"},
                "code": {"coding": [{"code": "E11", "display": "2型糖尿病"}]},
            },  # JP leaks into US
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes import locale

    checks = locale.run(Cohort.open(tmp_path), "")
    leak = next(c for c in checks if c.name == "no_japanese_leakage")
    assert leak.outcome is Outcome.FAIL


@pytest.mark.unit
def test_locale_detects_jp_from_flat_cohort_via_address(tmp_path: Path) -> None:
    """The country auto-detection must pick JP when the flat cohort's first
    Patient address.country is JP."""
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}], "address": [{"country": "JP"}]},
        ],
    )
    from clinosim.audit.types import Cohort
    from clinosim.eval.axes.locale import _detect_country_from_cohort

    assert _detect_country_from_cohort(Cohort.open(tmp_path), "") == "JP"


# --------------------------------------------------------------------------- #
# Report shape


@pytest.mark.unit
def test_report_serialises_json_round_trip(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    engine = EvalEngine(tmp_path)
    report = engine.run()

    from clinosim.eval.report import render_json

    d = json.loads(render_json(report))
    assert d["eval_version"]
    assert d["overall_score"] >= 0
    assert isinstance(d["axes"], list)
    assert all("score" in a for a in d["axes"])


@pytest.mark.unit
def test_report_markdown_contains_headers(tmp_path: Path) -> None:
    _write_ndjson(
        tmp_path,
        "Patient",
        [
            {"resourceType": "Patient", "id": "p1", "identifier": [{"value": "x"}]},
        ],
    )
    from clinosim.eval.report import render_markdown

    engine = EvalEngine(tmp_path)
    md = render_markdown(engine.run())
    assert md.startswith("# clinosim eval report")
    assert "Overall score" in md
    assert "Axis: structural" in md
    assert "Axis: clinical" in md
    assert "Axis: locale" in md


@pytest.mark.unit
def test_engine_raises_on_empty_cohort(tmp_path: Path) -> None:
    engine = EvalEngine(tmp_path / "nonexistent")
    with pytest.raises(FileNotFoundError):
        engine.run()
