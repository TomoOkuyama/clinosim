"""Typed order-protocol and diagnostic blocks of disease protocols (Issue #4494).

``load_disease_protocol`` checks ``order_protocols``, ``diagnostic``, the
top-level ``likelihood_ratios`` and ``expected_lab_distributions`` against the
models of ``disease/protocol_blocks.py`` (they replace the allowlists of
``tests/unit/modules/disease/test_disease_yaml_key_coverage.py``): an unknown key at any level
fails at load naming the file and the key path.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.disease.protocol_blocks import validate_blocks
from tests.unit.modules.disease.protocol_block_helpers import load_edited, rejects

pytestmark = pytest.mark.unit


def _rename(path: tuple[Any, ...], old: str, new: str):
    def edit(data: dict[str, Any]) -> None:
        node = data
        for key in path:
            node = node[key]
        node[new] = node.pop(old)

    return edit


@pytest.mark.parametrize(
    ("disease_id", "path", "old", "new", "key_path"),
    [
        ("sepsis", ("order_protocols",), "admission_orders", "admision_orders", "order_protocols.admision_orders"),
        (
            "sepsis",
            ("order_protocols", "admission_orders"),
            "labs",
            "lab",
            "order_protocols.admission_orders.lab",
        ),
        (
            "sepsis",
            ("order_protocols", "admission_orders", "labs", 0),
            "urgency",
            "urgancy",
            "order_protocols.admission_orders.labs[0].urgancy",
        ),
        (
            "sepsis",
            ("order_protocols", "admission_orders", "supportive", 0),
            "detail",
            "details",
            "order_protocols.admission_orders.supportive[0].details",
        ),
        (
            "sepsis",
            ("order_protocols", "daily_monitoring", "labs", 0),
            "test",
            "tset",
            "order_protocols.daily_monitoring.labs[0].tset",
        ),
        (
            "heart_failure_exacerbation",
            ("diagnostic",),
            "diagnosis_progression",
            "diagnosis_progresion",
            "diagnostic.diagnosis_progresion",
        ),
        (
            "heart_failure_exacerbation",
            ("diagnostic", "differential", 0),
            "prior",
            "priors",
            "diagnostic.differential[0].priors",
        ),
        ("sepsis", ("expected_lab_distributions",), "admission", "admit", "expected_lab_distributions.admit"),
    ],
)
def test_a_misspelled_key_fails_at_load_naming_file_and_key_path(
    monkeypatch: pytest.MonkeyPatch, disease_id: str, path: tuple[Any, ...], old: str, new: str, key_path: str
) -> None:
    message = rejects(monkeypatch, disease_id, _rename(path, old, new))
    assert message.startswith(f"{disease_id}.yaml: invalid protocol blocks: ")
    assert key_path in message


def test_a_misspelled_likelihood_ratio_key_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        finding = next(iter(data["likelihood_ratios"].values()))
        ratios = next(v for v in finding.values() if isinstance(v, dict))
        ratios["positive_lr"] = ratios.pop("positive_LR")

    assert ".positive_lr: Extra inputs are not permitted" in rejects(monkeypatch, "sepsis", edit)


def test_the_protocol_keeps_the_blocks_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    protocol = load_edited(monkeypatch, "hip_fracture", lambda data: None)
    assert protocol.diagnostic["diagnosis_progression"]["hip_fracture"][0] == [0.0, "S72.0"]


@pytest.mark.parametrize(
    ("block", "value", "fragment"),
    [
        (
            "diagnostic",
            {"diagnosis_progression": {"a": [[0.5, "I50.9", "name"]]}},
            "diagnostic.diagnosis_progression.a[0]",
        ),
        ("diagnostic", {"diagnosis_progression": {"a": [["0.5", "I50.9"]]}}, "diagnosis_progression.a[0][0]"),
        ("diagnostic", {"likelihood_ratios": {"crp": {"a": {"pos": 2.0}}}}, "diagnostic.likelihood_ratios.crp.a"),
        (
            "diagnostic",
            {"differential": [{"disease": "a", "icd_code": "pneumonia", "name": "x", "prior": 0.5}]},
            "ICD-10",
        ),
        ("likelihood_ratios", {"crp": {"a": "high"}}, "only `note` is text"),
        ("likelihood_ratios", {"crp": {"a": {"pos": 2.0, "neg": 0.5}}}, "likelihood_ratios.crp.a"),
        ("order_protocols", {"admission_orders": {"labs": [{"test": "CRP", "probability": 2}]}}, "probability"),
        (
            "order_protocols",
            {"admission_orders": {"supportive": [{"type": "IV", "detail": "x", "locale_detail": {"japan": "y"}}]}},
            "unknown country slot",
        ),
        (
            "order_protocols",
            {"admission_orders": {"supportive": [{"type": "x", "detail": "y", "permissive_hypertension": {}}]}},
            "permissive_hypertension.sbp_limit_mmhg",
        ),
        ("expected_lab_distributions", {"admission": "CRP"}, "expected_lab_distributions.admission"),
    ],
)
def test_a_wrong_value_names_the_key_path(block: str, value: Any, fragment: str) -> None:
    with pytest.raises(ValueError, match=r"^custom\.yaml: invalid protocol blocks: ") as err:
        validate_blocks("x", {block: value}, source="custom.yaml")
    assert fragment in str(err.value)


def test_a_note_beside_the_ratios_is_accepted() -> None:
    validate_blocks("x", {"likelihood_ratios": {"crp": {"note": "n", "a": {"positive_LR": 2.0, "negative_LR": 0.5}}}})
