"""Typed coding, length-of-stay, procedure, benchmark, external-cause,
secondary-diagnosis and medication-hold blocks of disease protocols (Issue #4491).

``load_disease_protocol`` validates each block against its model in
``disease/protocol_blocks.py``: an unknown or misspelled key, or a wrong type,
at any depth fails at load naming the file and the key path. The protocol keeps
the blocks as the dicts written.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.disease import known_disease_ids
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.protocol_blocks import validate_blocks
from tests.unit.modules.disease.protocol_block_helpers import load_edited, rejects

pytestmark = pytest.mark.unit


def test_every_shipped_protocol_loads() -> None:
    for disease_id in known_disease_ids():
        load_disease_protocol(disease_id)


def test_the_protocol_keeps_the_dicts_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    protocol = load_edited(monkeypatch, "fall_from_height", lambda data: None)
    assert protocol.procedure["by_diagnosis"]["S06.9"]["by_severity"]["moderate"] == "none"
    assert list(protocol.target_los) == ["japan", "us"]
    assert "mild" not in protocol.target_los["us"]  # no default is added


def _set(path: tuple[Any, ...], value: Any):
    def edit(data: dict[str, Any]) -> None:
        node = data
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return edit


@pytest.mark.parametrize(
    ("disease_id", "path", "value", "key_path"),
    [
        ("sepsis", ("icd_codes", "primery"), "A41.9", "icd_codes.primery"),
        ("sepsis", ("icd_codes", "variants", 0, "probabilty"), 0.5, "icd_codes.variants[0].probabilty"),
        ("sepsis", ("target_los", "us", "moderate", "maen"), 5, "target_los.us.moderate.maen"),
        ("sepsis", ("target_los", "us", "critical"), {"mean": 9, "sd": 1, "min": 5, "max": 20}, "target_los.us"),
        ("sepsis", ("outcome_benchmarks", "us", "mortality"), 0.1, "outcome_benchmarks.us.mortality"),
        ("hip_fracture", ("procedure", "anaesthesia"), "general", "procedure.anaesthesia"),
        (
            "fall_from_height",
            ("procedure", "by_diagnosis", "S72.0", "implant"),
            ["nail"],
            "procedure.by_diagnosis.S72.0",
        ),
        ("industrial_burn_severe", ("secondary_diagnosis", 0, "wieght"), 1.0, "secondary_diagnosis[0].wieght"),
        ("heart_failure_exacerbation", ("medication_holds", 0, "drug"), ["typo"], "medication_holds[0].drug"),
    ],
)
def test_a_misspelled_key_fails_naming_file_and_key_path(
    monkeypatch: pytest.MonkeyPatch, disease_id: str, path: tuple[Any, ...], value: Any, key_path: str
) -> None:
    message = rejects(monkeypatch, disease_id, _set(path, value))
    assert message.startswith(f"{disease_id}.yaml: invalid protocol blocks: ")
    assert key_path in message


def test_a_misspelled_external_cause_key_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["external_cause"]["us"][0]["cod"] = data["external_cause"]["us"][0].pop("code")

    assert "external_cause.us[0].cod" in rejects(monkeypatch, "fall_from_height", edit)


@pytest.mark.parametrize(
    ("block", "value", "fragment"),
    [
        ("icd_codes", {"primary": "sepsis"}, "is not an ICD-10 shaped code"),
        ("icd_codes", {"primary": "A41.9", "sample_variants": "yes"}, "icd_codes.sample_variants"),
        ("target_los", {"us": {"moderate": {"mean": 3, "sd": 1, "min": 5, "max": 9}}}, "min <= mean <= max"),
        ("target_los", {"usa": {"moderate": {"mean": 6, "sd": 1, "min": 5, "max": 9}}}, "unknown country slot"),
        ("target_los", {"us": {"moderate": {"mean": "6", "sd": 1, "min": 5, "max": 9}}}, "target_los.us.moderate.mean"),
        ("outcome_benchmarks", {"us": {"in_hospital_mortality": 1.5, "thirty_day_readmission": 0.1}}, "less than"),
        ("procedure", {"time_to_surgery": {"jp": {"mean_hours": 24, "sd_hours": 6}}}, "unknown country slot"),
        ("procedure", {"by_diagnosis": {"S72.0": "never"}}, "procedure.by_diagnosis.S72.0"),
        ("external_cause", {"japan": [{"code": "W19", "weight": 1.0}]}, "unknown country slot"),
        ("secondary_diagnosis", [{"code": "T31.1", "weight": 0}], "greater than 0"),
        ("medication_holds", [{"drugs": ["Warfarin"], "reason": "x", "resume": {"when": "never"}}], "apply at"),
    ],
)
def test_a_wrong_value_fails(block: str, value: Any, fragment: str) -> None:
    with pytest.raises(ValueError, match="^custom.yaml: invalid protocol blocks: ") as err:
        validate_blocks("x", {block: value}, source="custom.yaml")
    assert fragment in str(err.value)


def test_the_file_defaults_to_the_disease_yaml() -> None:
    with pytest.raises(ValueError, match=r"^sepsis\.yaml: invalid protocol blocks: target_los\.us"):
        validate_blocks("sepsis", {"target_los": {"us": []}})


def test_an_absent_block_is_not_checked() -> None:
    validate_blocks("x", {})
