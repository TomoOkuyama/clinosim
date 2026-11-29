"""The temporal allowance table of the encounter module (Issue #3983).

``encounter/reference_data/rules/temporal_allowances.yaml`` names the timed
item classes that may follow the end of their encounter, each with a bound in
hours and its reason; the record invariants of ``tests/invariants/`` read it.
It sits in a subdirectory because every ``*.yaml`` directly in
``encounter/reference_data`` is loaded as an encounter condition.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from clinosim.modules.encounter import TIMED_ITEM_CLASSES, TemporalAllowanceTable, load_temporal_allowances
from clinosim.modules.encounter.protocol import load_all_encounter_conditions
from clinosim.modules.encounter.temporal_allowances import ALLOWANCES_FILE


def _entry(**kw: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "item_class": "microbiology_report",
        "after_end_hours": 72,
        "basis": "modelling",
        "reason": "the culture is reported after its incubation, which can outlast the stay",
    }
    entry.update(kw)
    return entry


def test_the_table_loads_into_a_bound_per_item_class() -> None:
    load_temporal_allowances.cache_clear()
    table = load_temporal_allowances()
    assert table, "the allowance table is empty"
    # a class of TIMED_ITEM_CLASSES, or one document type (``document.<task_type>``, Issue #4068)
    assert all(name in TIMED_ITEM_CLASSES or name.startswith("document.") for name in table)
    assert all(a.after_end_hours > 0 and a.reason for entry in table.values() for a in entry.entries)
    assert all(a.item_class == name for name, entry in table.items() for a in entry.entries)


def test_an_allowance_limited_to_encounter_types_applies_only_to_them() -> None:
    (allowance,) = TemporalAllowanceTable.model_validate(
        {"allowances": [_entry(encounter_types=["outpatient"])]}
    ).allowances
    assert allowance.hours_for("outpatient") == 72.0
    assert allowance.hours_for("inpatient") == 0.0
    with pytest.raises(ValidationError, match="unknown encounter types"):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(encounter_types=["clinic"])]})


def test_the_file_is_outside_the_encounter_condition_glob() -> None:
    assert ALLOWANCES_FILE.parent.name == "rules"
    assert ALLOWANCES_FILE.parent.parent.name == "reference_data"
    assert ALLOWANCES_FILE.is_file()
    assert "temporal_allowances" not in load_all_encounter_conditions()


def test_the_model_rejects_an_unknown_key() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(max_hours=3)]})
    with pytest.raises(ValidationError, match="Extra inputs"):
        TemporalAllowanceTable.model_validate({"allowances": [], "notes": "x"})


def test_the_model_rejects_an_unknown_item_class() -> None:
    with pytest.raises(ValidationError, match="unknown item class"):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(item_class="microbiology")]})


def test_the_model_rejects_a_second_entry_for_one_class() -> None:
    with pytest.raises(ValidationError, match="more than one allowance"):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(), _entry(after_end_hours=24)]})


@pytest.mark.parametrize("hours", [0, -1])
def test_the_model_rejects_a_bound_that_is_not_positive(hours: int) -> None:
    with pytest.raises(ValidationError):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(after_end_hours=hours)]})


def test_an_allowance_states_its_reason_and_a_sourced_one_its_source() -> None:
    with pytest.raises(ValidationError):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(reason="")]})
    with pytest.raises(ValidationError, match="names its source"):
        TemporalAllowanceTable.model_validate({"allowances": [_entry(basis="source")]})
    TemporalAllowanceTable.model_validate({"allowances": [_entry(basis="source", source="a guideline, section 2")]})


def test_the_loader_validates_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from clinosim.modules.encounter import temporal_allowances

    bad = tmp_path / "temporal_allowances.yaml"
    bad.write_text(
        "allowances:\n  - item_class: nowhere\n    after_end_hours: 1\n    basis: modelling\n    reason: x\n"
    )
    monkeypatch.setattr(temporal_allowances, "ALLOWANCES_FILE", bad)
    load_temporal_allowances.cache_clear()
    try:
        with pytest.raises(ValidationError, match="unknown item class"):
            load_temporal_allowances()
    finally:
        load_temporal_allowances.cache_clear()


def test_one_class_may_have_entries_for_disjoint_encounter_types() -> None:
    # Issue #4067: a lab result after an outpatient visit and after an ED Encounter.
    rows = [
        _entry(item_class="lab_result", after_end_hours=2, encounter_types=["outpatient"]),
        _entry(item_class="lab_result", after_end_hours=3, encounter_types=["emergency"]),
    ]
    table = TemporalAllowanceTable.model_validate({"allowances": rows})
    lab = table.by_class()["lab_result"]
    assert (lab.hours_for("outpatient"), lab.hours_for("emergency"), lab.hours_for("inpatient")) == (2.0, 3.0, 0.0)


def test_the_model_rejects_entries_of_one_class_whose_encounter_types_overlap() -> None:
    with pytest.raises(ValidationError, match="more than one allowance"):
        TemporalAllowanceTable.model_validate(
            {"allowances": [_entry(encounter_types=["outpatient", "emergency"]), _entry(encounter_types=["emergency"])]}
        )
    with pytest.raises(ValidationError, match="more than one allowance"):  # no types: every type
        TemporalAllowanceTable.model_validate({"allowances": [_entry(), _entry(encounter_types=["emergency"])]})
