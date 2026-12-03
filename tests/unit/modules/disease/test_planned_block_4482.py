"""A disease protocol accepts a ``planned:`` block and the report lists its paths (Issue #4482).

``planned:`` holds authored data for behavior that is intended but not yet
modelled (configuration spec, design section 6.4 of the modular-structure
plan). The typed model accepts it, nothing else of the protocol changes, and
``clinosim.datafiles.planned_keys`` lists the dotted paths of its leaves.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from clinosim.datafiles import PLANNED_KEY, load_data_yaml, planned_keys, planned_keys_report, without_planned
from clinosim.modules.disease import protocol as disease_protocol

_DISEASE = "bacterial_pneumonia"
_PLANNED_YAML = (
    "planned:\n"
    "  order_protocols:\n"
    "    trigger_orders:\n"
    "      - {trigger: fever, order: blood_culture}\n"
    "    discharge_criteria: {afebrile_hours: 24}\n"
    "  drug_interactions: []\n"
)


def _text_without_planned(text: str) -> str:
    """``text`` cut before its top-level ``planned:`` block and the comment
    lines that head it (the shipped protocol has one since Issue #4483)."""
    lines = text.split("\n")
    if "planned:" not in lines:
        return text
    lines = lines[: lines.index("planned:")]
    while lines and (not lines[-1].strip() or lines[-1].startswith("#")):
        lines.pop()
    return "\n".join(lines) + "\n"


@pytest.fixture
def ref_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the shipped protocol without its ``planned:`` block, read by
    the loader from ``tmp_path``."""
    source = disease_protocol._REF_DIR / f"{_DISEASE}.yaml"
    text = _text_without_planned(source.read_text(encoding="utf-8"))
    (tmp_path / source.name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(disease_protocol, "_REF_DIR", tmp_path)
    disease_protocol.load_disease_protocol.cache_clear()
    yield tmp_path
    disease_protocol.load_disease_protocol.cache_clear()


def _append(path: Path, text: str) -> None:
    path.write_text(path.read_text(encoding="utf-8") + "\n" + text, encoding="utf-8")


def test_a_protocol_with_a_planned_block_loads(ref_dir: Path) -> None:
    plain = disease_protocol.load_disease_protocol(_DISEASE)
    disease_protocol.load_disease_protocol.cache_clear()
    _append(ref_dir / f"{_DISEASE}.yaml", _PLANNED_YAML)

    loaded = disease_protocol.load_disease_protocol(_DISEASE)

    assert loaded.planned == {
        "order_protocols": {
            "trigger_orders": [{"trigger": "fever", "order": "blood_culture"}],
            "discharge_criteria": {"afebrile_hours": 24},
        },
        "drug_interactions": [],
    }
    # The content reaches no other field, and the dump the order placement
    # reads is the same as without the block.
    assert loaded.order_protocols == plain.order_protocols
    assert loaded.model_dump() == plain.model_dump()
    assert PLANNED_KEY not in loaded.model_dump()


def test_a_protocol_without_a_planned_block_has_an_empty_one(ref_dir: Path) -> None:
    assert disease_protocol.load_disease_protocol(_DISEASE).planned == {}


def test_planned_must_be_a_mapping(ref_dir: Path) -> None:
    _append(ref_dir / f"{_DISEASE}.yaml", "planned: [order_protocols]\n")
    with pytest.raises(ValidationError, match="planned"):
        disease_protocol.load_disease_protocol(_DISEASE)


def test_an_unknown_top_level_key_still_fails(ref_dir: Path) -> None:
    _append(ref_dir / f"{_DISEASE}.yaml", "planed:\n  drug_interactions: []\n")
    with pytest.raises(ValidationError, match="planed"):
        disease_protocol.load_disease_protocol(_DISEASE)


def test_the_report_lists_the_leaf_paths(ref_dir: Path) -> None:
    path = ref_dir / f"{_DISEASE}.yaml"
    _append(path, _PLANNED_YAML)

    assert planned_keys(load_data_yaml(path)) == [
        "order_protocols.trigger_orders",
        "order_protocols.discharge_criteria.afebrile_hours",
        "drug_interactions",
    ]
    assert planned_keys_report([path]) == {
        str(path): [
            "order_protocols.trigger_orders",
            "order_protocols.discharge_criteria.afebrile_hours",
            "drug_interactions",
        ]
    }


def test_the_report_omits_files_without_a_planned_block(ref_dir: Path) -> None:
    path = ref_dir / f"{_DISEASE}.yaml"
    assert planned_keys(load_data_yaml(path)) == []
    assert planned_keys_report([path]) == {}


def test_planned_keys_paths() -> None:
    data = {"planned": {"a": {"b": {}, "c": {"d": 1}}, 3: "x"}}
    assert planned_keys(data) == ["a.b", "a.c.d", "3"]
    assert planned_keys({"planned": {}}) == []
    with pytest.raises(TypeError, match="planned"):
        planned_keys({"planned": ["a"]})


def test_without_planned() -> None:
    data = {"condition_id": "x", "planned": {"a": 1}}
    assert without_planned(data) == {"condition_id": "x"}
    assert data == {"condition_id": "x", "planned": {"a": 1}}
    plain = {"condition_id": "x"}
    assert without_planned(plain) is plain
