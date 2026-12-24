"""The condition-lab and warfarin checks find the labs of a Japanese cohort by their JLAC10 coding (Issue #5080)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clinosim.audit.types import Cohort
from clinosim.eval.axes import clinical
from clinosim.eval.engine import Outcome
from clinosim.modules.output.fhir_r4.demographics.patient import resolve_patient_id
from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package
from clinosim.modules.output.fhir_r4.labs.coding_strategy import select_lab_coding_strategy

pytestmark = pytest.mark.unit

_CORELABO_SYSTEM_PART = "JP_CLINS_ObsLabResult_CoreLabo_CS"
_WARFARIN_YJ = {"coding": [{"system": "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code", "code": "3332001F1024"}]}


def _jlac10_only(lab_name: str) -> dict:
    """The code of a Japanese lab Observation as the generator writes it, with its LOINC dropped."""
    strategy = select_lab_coding_strategy(lab_name, "JP")
    kwargs = {"lab_name": lab_name, "order": {}, "result": {}, "country": "JP"}
    codings = [c for c in strategy.emit_codings(**kwargs) if c["system"] != "http://loinc.org"]
    return {"coding": codings}


def _write(root: Path, name: str, rows: list[dict]) -> None:
    (root / "JP" / "fhir_r4").mkdir(parents=True, exist_ok=True)
    (root / "JP" / "fhir_r4" / f"{name}.ndjson").write_text("".join(json.dumps(r) + "\n" for r in rows))


@pytest.fixture(autouse=True)
def _require_jp_clins_package() -> None:
    if not load_lab_coding_package().is_available():
        pytest.skip("the JP-CLINS lab coding package is not installed")


def test_analyte_index_reads_the_jlac10_code_of_a_paired_analyte() -> None:
    index = clinical._analyte_index("JP", frozenset({"4548-4", "6301-6"}))
    hba1c = _jlac10_only("HbA1c")["coding"][0]
    inr = _jlac10_only("PT_INR")["coding"][0]
    assert _CORELABO_SYSTEM_PART in hba1c["system"]
    assert index[(hba1c["system"], hba1c["code"])] == "4548-4"
    assert index[(inr["system"], inr["code"])] == "6301-6"
    # The Uncoded slice shared by several analytes names none of them.
    assert not any(code == "99999999999999999" for _, code in index)


def test_condition_lab_check_scores_a_jlac10_only_hba1c(tmp_path: Path) -> None:
    pid = resolve_patient_id("p1")
    _write(
        tmp_path,
        "Condition",
        [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{pid}"},
                "onsetDateTime": "2026-03-01T00:00:00Z",
                "code": {"coding": [{"code": "E119"}]},
            }
        ],
    )
    _write(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{pid}"},
                "effectiveDateTime": "2026-03-02T00:00:00Z",
                "code": _jlac10_only("HbA1c"),
                "valueQuantity": {"value": 7.4},
            }
        ],
    )
    check = clinical._check_condition_lab_coherence(Cohort.open(tmp_path), "JP")
    assert check.outcome is Outcome.PASS
    assert check.detail["per_pairing"]["t2dm_hba1c"]["eligible"] == 1


def test_warfarin_check_scores_a_jlac10_only_pt_inr(tmp_path: Path) -> None:
    pid = resolve_patient_id("p1")
    _write(tmp_path, "Patient", [{"resourceType": "Patient", "id": pid, "birthDate": "1950-01-01"}])
    _write(
        tmp_path,
        "MedicationRequest",
        [
            {
                "resourceType": "MedicationRequest",
                "id": "mr1",
                "subject": {"reference": f"Patient/{pid}"},
                "authoredOn": "2026-05-01",
                "medicationCodeableConcept": _WARFARIN_YJ,
            }
        ],
    )
    _write(
        tmp_path,
        "Observation",
        [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{pid}"},
                "effectiveDateTime": "2026-05-20T09:00:00Z",
                "code": _jlac10_only("PT_INR"),
                "valueQuantity": {"value": 1.2},
            }
        ],
    )
    check = clinical._check_medication_lab_coherence_warfarin(Cohort.open(tmp_path), "JP")
    assert check.outcome is not Outcome.NA
    assert check.detail["eligible_inr_readings"] == 1


def test_a_flat_cohort_is_read_in_the_country_its_patients_name(tmp_path: Path) -> None:
    """A single-country export has no country directory: the country is found from its Patient."""
    pid = resolve_patient_id("p1")
    base = tmp_path / "fhir_r4"
    base.mkdir()
    rows = {
        "Patient": [{"resourceType": "Patient", "id": pid, "address": [{"country": "JP"}]}],
        "Condition": [
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": f"Patient/{pid}"},
                "onsetDateTime": "2026-03-01T00:00:00Z",
                "code": {"coding": [{"code": "E119"}]},
            }
        ],
        "Observation": [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{pid}"},
                "effectiveDateTime": "2026-03-02T00:00:00Z",
                "code": _jlac10_only("HbA1c"),
                "valueQuantity": {"value": 7.4},
            }
        ],
    }
    for name, content in rows.items():
        (base / f"{name}.ndjson").write_text("".join(json.dumps(r) + "\n" for r in content))
    check = clinical._check_condition_lab_coherence(Cohort.open(tmp_path), "")
    assert check.outcome is Outcome.PASS


def test_warfarin_check_judges_a_flat_japanese_cohort_by_the_japanese_range(tmp_path: Path) -> None:
    """An export with no country directory is judged by the table of the country its Patients name (Issue #5141).

    An INR of 2.8 for a patient aged 70 or over sits in the US range (2.0 to 3.0)
    and outside the Japanese one (1.6 to 2.6).
    """
    pid = resolve_patient_id("p1")
    base = tmp_path / "fhir_r4"
    base.mkdir()
    rows = {
        "Patient": [{"resourceType": "Patient", "id": pid, "birthDate": "1950-01-01", "address": [{"country": "JP"}]}],
        "MedicationRequest": [
            {
                "resourceType": "MedicationRequest",
                "id": "mr1",
                "subject": {"reference": f"Patient/{pid}"},
                "authoredOn": "2026-05-01",
                "medicationCodeableConcept": _WARFARIN_YJ,
            }
        ],
        "Observation": [
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": f"Patient/{pid}"},
                "effectiveDateTime": "2026-05-20T09:00:00Z",
                "code": _jlac10_only("PT_INR"),
                "valueQuantity": {"value": 2.8},
            }
        ],
    }
    for name, content in rows.items():
        (base / f"{name}.ndjson").write_text("".join(json.dumps(r) + "\n" for r in content))
    check = clinical._check_medication_lab_coherence_warfarin(Cohort.open(tmp_path), "")
    assert check.detail["eligible_inr_readings"] == 1
    assert check.detail["violations"] == 1
    assert check.detail["therapeutic_ranges_judged"] == [[1.6, 2.6]]
