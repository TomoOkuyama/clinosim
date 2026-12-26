"""The tunable values of the inpatient, emergency and outpatient simulators are read from reference_data and checked
at load (Issue #4753)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from clinosim.datafiles import data_metadata, load_data_yaml
from clinosim.simulator import _parameters as parameters

pytestmark = pytest.mark.unit

_LOADERS = {
    "vitals": (parameters.load_vitals_schedule, "_VITALS_YAML"),
    "discharge": (parameters.load_discharge_gate, "_DISCHARGE_YAML"),
    "daily_loop": (parameters.load_daily_loop, "_DAILY_LOOP_YAML"),
    "stay": (parameters.load_stay_parameters, "_STAY_YAML"),
    "ed": (parameters.load_ed_workflow, "_ED_YAML"),
    "outpatient": (parameters.load_outpatient_visit, "_OUTPATIENT_YAML"),
}


@pytest.fixture(autouse=True)
def fresh_caches():
    for loader, _ in _LOADERS.values():
        loader.cache_clear()
    yield
    for loader, _ in _LOADERS.values():
        loader.cache_clear()


@pytest.mark.parametrize("name", _LOADERS)
def test_the_shipped_file_loads_and_records_its_sources(name: str) -> None:
    loader, path_name = _LOADERS[name]
    loader()
    kinds = {s["kind"] for s in data_metadata(getattr(parameters, path_name))["sources"]}
    assert "modelling_choice" in kinds


def test_the_values_read_are_those_of_the_files() -> None:
    assert parameters.load_vitals_schedule().charting_hours.unstable == [2, 6, 10, 14, 18, 22]
    assert parameters.load_discharge_gate().mortality.daily_rate.severe == 0.003
    assert parameters.load_daily_loop().morning_lab_draw.early.hour == 5
    assert parameters.load_stay_parameters().elective_surgery_admission.weights == [0.3, 0.5, 0.2]
    assert parameters.load_ed_workflow().default_workup.panel[0].test == "WBC"
    assert parameters.load_outpatient_visit().prescription_duration_days == 30


_CHANGES: dict[str, list[Callable[[dict[str, Any]], Any]]] = {
    "vitals": [
        lambda t: t.pop("days"),
        lambda t: t["days"].update(extra=1),
        lambda t: t["charting_hours"].update(unstable=[2, 24]),
        lambda t: t["monitoring_hours"].update(start=23, end_exclusive=23),
        lambda t: t["nursing_note"].update(improving_min_day="3"),
    ],
    "discharge": [
        lambda t: t.pop("mortality"),
        lambda t: t["discharge"].pop("anemia_below"),
        lambda t: t["readmission"].update(base_rate_default=2.0),
        lambda t: t["readmission"]["days_after_discharge"].update(min=28),
        lambda t: t["mortality"]["old_age"].update(from_years=90),
    ],
    "daily_loop": [
        lambda t: t.pop("diet"),
        lambda t: t.update(airway_escalation_hour=24),
        lambda t: t["morning_lab_draw"].update(minute_start=45),
        lambda t: t["lab_frequency"]["severity"].pop("other"),
    ],
    "stay": [
        lambda t: t["elective_surgery_admission"].update(weights=[0.5, 0.5]),
        lambda t: t["elective_surgery_admission"].update(weights=[0.3, 0.5, 0.3]),
        lambda t: t["urgent_admission_hour"].update(min=23),
        lambda t: t.pop("planned_discharge_hour"),
    ],
    "ed": [
        lambda t: t["default_workup"].update(panel=[]),
        lambda t: t["release"].update(pain_max=11),
        lambda t: t["lab"].update(minimum_turnaround_minutes=15.5),
        lambda t: t.update(unknown=1),
    ],
    "outpatient": [
        lambda t: t.pop("procedure_default_minutes"),
        lambda t: t.update(prescription_duration_days=0),
        lambda t: t.update(lab_order_offset_minutes="10"),
    ],
}


@pytest.mark.parametrize(("name", "index"), [(n, i) for n, changes in _CHANGES.items() for i in range(len(changes))])
def test_a_malformed_file_fails_at_load(name: str, index: int, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    loader, path_name = _LOADERS[name]
    table = load_data_yaml(getattr(parameters, path_name))
    _CHANGES[name][index](table)
    path = tmp_path / "changed.yaml"
    path.write_text(yaml.safe_dump(table), encoding="utf-8")
    monkeypatch.setattr(parameters, path_name, path)
    with pytest.raises(ValidationError):
        loader()


@pytest.mark.parametrize("name", _LOADERS)
def test_a_missing_file_fails(name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    loader, path_name = _LOADERS[name]
    monkeypatch.setattr(parameters, path_name, tmp_path / "absent.yaml")
    with pytest.raises(OSError):
        loader()
