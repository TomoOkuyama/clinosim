"""Guards of docs/design-guides/encounter-lifecycle-and-export-spec.md (Issue #2730)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_PKG = Path(__file__).resolve().parents[2] / "clinosim"
_ENCOUNTER_SIMULATORS = ("emergency.py", "inpatient.py", "outpatient.py", "perinatal.py", "unknown_condition.py")
# The per-resource finishing passes run only inside builder._finalize_resource.
_FINISH_PASSES = (
    "_apply_jp_core_profile",
    "_apply_jp_clins_profile",
    "_apply_us_core_profile",
    "_normalize_jp_observation_category",
    "_populate_jp_medication_dosage_ecs_fields",
    "_strip_forbidden_observation_reference_range_extensions",
)


def _code_lines(path: Path) -> list[tuple[int, str]]:
    return [
        (i, line)
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if not line.lstrip().startswith("#")
    ]


@pytest.mark.parametrize("name", _ENCOUNTER_SIMULATORS)
def test_every_encounter_simulator_builds_its_diagnosis_through_encounter_setup(name: str) -> None:
    assert "encounter_diagnosis(" in (_PKG / "simulator" / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", _ENCOUNTER_SIMULATORS)
def test_every_encounter_simulator_links_its_orders_through_encounter_setup(name: str) -> None:
    assert "attach_orders(" in (_PKG / "simulator" / name).read_text(encoding="utf-8")


def test_clinical_diagnosis_is_constructed_only_in_encounter_setup() -> None:
    offenders = [
        f"{p.name}:{i}"
        for p in sorted((_PKG / "simulator").rglob("*.py"))
        if p.name != "encounter_setup.py"
        for i, line in _code_lines(p)
        if "ClinicalDiagnosis(" in line
    ]
    assert not offenders, offenders


def test_condition_resources_start_from_the_skeleton() -> None:
    offenders = [
        f"{p.relative_to(_PKG)}:{i}"
        for p in sorted((_PKG / "modules/output/fhir_r4").rglob("*.py"))
        if p.name != "conditions.py"
        for i, line in _code_lines(p)
        if re.search(r'"resourceType":\s*"Condition"', line)
    ]
    assert not offenders, offenders


def test_finishing_passes_run_only_in_finalize_resource() -> None:
    text = (_PKG / "modules/output/fhir_r4/builder.py").read_text(encoding="utf-8")
    start = text.index("def _finalize_resource(")
    end = text.index("\ndef ", start + 1)
    outside = text[:start] + text[end:]
    calls = [p for p in _FINISH_PASSES if re.search(rf"\b{p}\(", outside)]
    assert not calls, calls


def test_observation_ids_are_never_built_from_list_position() -> None:
    """The structural key of a vital-sign set Observation comes from `vital_sign_structural_key` (Issue #4347)."""
    obs = (_PKG / "modules/output/fhir_r4/labs/observations.py").read_text(encoding="utf-8")
    nursing = (_PKG / "modules/output/fhir_r4/procedures/nursing.py").read_text(encoding="utf-8")
    assert not re.search(r"_structural_key = f\".*index", obs), "a vital-sign key built from `index`"
    for var in ("_news2_structural_key", "_gcs_structural_key"):
        assert re.search(rf"{var} = vital_sign_structural_key\(", nursing), var
    for var in ("_vs", "_bp", "_loc", "_pain", "_o2"):
        assert re.search(rf"{var}_structural_key = vital_sign_structural_key\(", obs), var
    for var, measure in (
        ("_braden", "braden"),
        ("_morse", "morse"),
        ("_barthel", "barthel"),
        ("_intake", "intake"),
        ("_urine", "urine"),
        ("_output", "output"),
    ):
        assert re.search(rf"{var}_key = dated_record_structural_key\(", nursing), var
        assert f'"{measure}"' in nursing, measure
    assert not re.search(r"_key = f\".*-\{i\}", nursing), "a nursing key built from the list position"


def test_medication_administration_ids_are_never_built_from_list_position() -> None:
    """The key of a MedicationAdministration comes from `medication_administration_structural_key` (Issue #4390)."""
    meds = (_PKG / "modules/output/fhir_r4/medications/medications.py").read_text(encoding="utf-8")
    inline = (_PKG / "modules/output/fhir_r4/lib/inline_bb.py").read_text(encoding="utf-8")
    assert not re.search(r"_ma_structural_key = f\"", meds), "a MedicationAdministration key built from `index`"
    assert re.search(r"_ma_structural_key = medication_administration_structural_key\(", meds)
    assert "occurrence=_ma_occurrences[i]" in inline


def test_immunization_and_culture_ids_are_never_built_from_list_position() -> None:
    """The keys of an Immunization and of a culture come from `ids.py` helpers, not the list index (Issue #4391)."""
    imm = (_PKG / "modules/output/fhir_r4/procedures/immunization.py").read_text(encoding="utf-8")
    mb = (_PKG / "modules/output/fhir_r4/labs/microbiology.py").read_text(encoding="utf-8")
    assert not re.search(r"_imm_structural_key = f\"", imm), "an Immunization key built from `i`"
    assert re.search(r"_imm_structural_key = immunization_structural_key\(", imm)
    assert not re.search(r"\bbase = f\"", mb), "a culture key built from `i`"
    assert re.search(r"\bbase = culture_structural_key\(", mb)
    assert not re.search(r"_mb_sus_structural_key = f\"", mb), "a susceptibility key built from `j`"
    assert re.search(r"_mb_sus_structural_key = susceptibility_structural_key\(", mb)


def test_panel_procedure_and_problem_list_ids_are_never_built_from_list_position() -> None:
    """Panel, CIF-procedure fallback and chronic keys come from stable facts (Issue #4392)."""
    sr = (_PKG / "modules/output/fhir_r4/labs/service_request.py").read_text(encoding="utf-8")
    procs = (_PKG / "modules/output/fhir_r4/procedures/procedures.py").read_text(encoding="utf-8")
    refs = (_PKG / "modules/output/fhir_r4/conditions/primary_ref.py").read_text(encoding="utf-8")
    assert "{idx}" not in sr.split("def _order_to_sr_structural_key", 1)[1].split("def order_to_sr_id", 1)[0]
    assert re.search(r"if not code and not stamp:\n\s+base_pid = f\"proc-\{patient_id\}-\{index", procs), (
        "the `index` fallback of a Procedure key must stay behind the no-code-no-time condition"
    )
    assert not re.search(r"chronic-\{patient_id\}-\{idx", refs), "a chronic Condition key built from `idx`"
    assert "def chronic_condition_ids(" in refs and "def procedure_occurrences(" in procs
