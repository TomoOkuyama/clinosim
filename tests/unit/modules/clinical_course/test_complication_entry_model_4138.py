"""The complication blocks of every disease protocol are validated at load by
a model that rejects unknown keys and wrong types, nested mappings included,
and the protocol keeps exposing the blocks exactly as written (Issue #4138)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease import protocol as protocol_module
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids

pytestmark = pytest.mark.unit


def _raw_complications(disease_id: str) -> list[dict[str, Any]]:
    return load_data_yaml(disease_yaml_path(disease_id)).get("complications") or []


@pytest.mark.parametrize("disease_id", known_disease_ids())
def test_loaded_complications_serialize_as_written(disease_id: str) -> None:
    """The loaded list is the YAML list: same keys, same values, same key order
    (strings are compared, so a reordered mapping fails; the key order of
    ``state_impact`` and ``risk_factors`` drives RNG and float-product order)."""
    loaded = load_disease_protocol(disease_id).complications
    assert json.dumps(loaded, sort_keys=False) == json.dumps(_raw_complications(disease_id), sort_keys=False)


@pytest.mark.parametrize("disease_id", known_disease_ids())
def test_validation_leaves_the_entries_untouched(disease_id: str) -> None:
    """Validation adds no defaults and reorders nothing in the list it checks."""
    from clinosim.modules.clinical_course.complication_entry import validate_complication_entries

    entries = _raw_complications(disease_id)
    before = json.dumps(entries, sort_keys=False)
    validate_complication_entries(disease_id, entries)
    assert json.dumps(entries, sort_keys=False) == before


def test_every_block_validates() -> None:
    """Every authored block of every protocol passes the model."""
    from clinosim.modules.clinical_course.complication_entry import ComplicationEntry

    count = 0
    for disease_id in known_disease_ids():
        for entry in _raw_complications(disease_id):
            ComplicationEntry.model_validate(entry)
            count += 1
    assert count > 0


def _load_with(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disease_id: str, edit: Any) -> None:
    """Load ``disease_id`` from a copy of its YAML changed by ``edit`` (uncached)."""
    data = yaml.safe_load(disease_yaml_path(disease_id).read_text(encoding="utf-8"))
    edit(data["complications"])
    (tmp_path / f"{disease_id}.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(protocol_module, "_REF_DIR", tmp_path)
    load_disease_protocol.__wrapped__(disease_id)


def _index_of(entries: list[dict[str, Any]], key: str) -> int:
    return next(i for i, e in enumerate(entries) if key in e)


@pytest.mark.parametrize(
    ("disease_id", "key", "edit", "path"),
    [
        # An unknown top-level key of a block.
        ("sepsis", "detection", lambda e, i: e[i].update(onset_day_rnage=[1, 3]), "onset_day_rnage"),
        # An unknown key inside a nested mapping.
        ("sepsis", "detection", lambda e, i: e[i]["detection"].update(tset="lactate"), "detection.tset"),
        (
            "sepsis",
            "risk_factors",
            lambda e, i: e[i]["risk_factors"][0].update(multiplyer=2.0),
            "risk_factors[0].multiplyer",
        ),
        (
            "sepsis",
            "sustained_state",
            lambda e, i: next(iter(e[i]["sustained_state"].values())).update(levle=0.5),
            "sustained_state.coagulation_status.levle",
        ),
        # A wrong type: a string probability, a non-name cascade child, a float day.
        ("sepsis", "probability_per_day", lambda e, i: e[i].update(probability_per_day="0.01"), "probability_per_day"),
        ("urinary_tract_infection", "cascade", lambda e, i: e[i]["cascade"].insert(0, {"name": "dic"}), "cascade[0]"),
        ("sepsis", "onset_day_range", lambda e, i: e[i].update(onset_day_range=[1.5, 3]), "onset_day_range[0]"),
    ],
)
def test_a_malformed_block_fails_naming_file_and_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disease_id: str, key: str, edit: Any, path: str
) -> None:
    def apply(entries: list[dict[str, Any]]) -> None:
        edit(entries, _index_of(entries, key))

    with pytest.raises(ValueError) as exc:
        _load_with(tmp_path, monkeypatch, disease_id, apply)
    message = str(exc.value)
    assert f"{disease_id}.yaml" in message
    assert f"complications[{_index_of(_raw_complications(disease_id), key)}]" in message
    assert path in message


def test_an_explicit_null_is_rejected() -> None:
    """``null`` is not a way to leave a key out: the engine's fallback is used
    only for an absent key, and ``.get(key, default)`` returns the null."""
    from clinosim.modules.clinical_course.complication_entry import validate_complication_entries

    entries = copy.deepcopy(_raw_complications("sepsis"))
    entries[0]["onset_day_range"] = None
    with pytest.raises(ValueError, match=r"complications\[0\].*onset_day_range"):
        validate_complication_entries("sepsis", entries)


def test_absent_optional_keys_stay_absent() -> None:
    """A block that leaves out ``onset_day_range`` validates and stays without
    it, so the engine keeps using ``COMPLICATION_ONSET_RANGE_DEFAULT``."""
    from clinosim.modules.clinical_course.complication_entry import validate_complication_entries

    entry = {"name": "x", "description": "d", "state_impact": {}, "actions": []}
    validate_complication_entries("demo", [entry])
    assert entry == {"name": "x", "description": "d", "state_impact": {}, "actions": []}
