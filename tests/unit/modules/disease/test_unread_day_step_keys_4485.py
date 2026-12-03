"""The course archetypes' day steps carry the read keys only (Issue #4485).

Design section 6.4 of the modular-structure plan: an authored key that no code
reads is moved under ``planned:`` when it states intended but unmodelled
behavior, at the path it has outside the block. In a course archetype's
``order_modifications.day_N`` the daily loop reads ``add_labs`` and
``add_imaging`` (``_add_archetype_workup``); in ``treatment_modifications.day_N``
it reads ``start``, ``stop``, ``stop_action`` and ``complication_treatment``
(``_start_archetype_treatments``, ``_stop_archetype_medications``). Nothing reads
the consults, procedures, actions, notes, fluids and the other day-step keys;
they are under ``planned.course_archetypes.<name>.<section>.day_N``.

The day keys themselves are read even when their block is empty: the last
``treatment_modifications`` day sets a length-of-stay floor
(``simulator/inpatient.py``) and the start of the treatment response
(``clinical_course.engine``), and an ``order_modifications`` day key decides the
±1-day jitter (``simulator/daily_loop.py``). A day block whose keys all moved
therefore stays as ``day_N: {}``; ``_DAY_KEYS`` pins the day keys of every
archetype as they were before the move.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease import disease_yaml_path, known_disease_ids
from clinosim.modules.disease.protocol import load_disease_protocol

pytestmark = pytest.mark.unit

_READ = {
    "order_modifications": frozenset({"add_labs", "add_imaging"}),
    "treatment_modifications": frozenset({"start", "stop", "stop_action", "complication_treatment"}),
}
_IDS = known_disease_ids()

# (order_modifications days, treatment_modifications days) per archetype that has any.
_DAY_KEYS: dict[str, dict[str, tuple[str, str]]] = {
    "acute_appendicitis": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("4", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("1", "1"),
        "sudden_deterioration": ("1", "1"),
    },
    "acute_cholecystitis": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("2,3", ""),
        "treatment_resistant": ("2", "2"),
        "gradual_deterioration": ("1", "1,2"),
        "sudden_deterioration": ("1", "1"),
    },
    "acute_kidney_injury": {
        "dip_then_recovery": ("3", "3"),
        "plateau_then_recovery": ("7", "7"),
        "treatment_resistant": ("2,3", "3"),
        "gradual_deterioration": ("2,5", "2"),
        "sudden_deterioration": ("2", "2"),
    },
    "acute_mi": {
        "dip_then_recovery": ("1", "1"),
        "plateau": ("5", ""),
        "treatment_resistant": ("2,3", "3"),
        "gradual_deterioration": ("2,4", "2,4"),
        "sudden_deterioration": ("1", "1"),
    },
    "acute_pancreatitis": {
        "dip_then_recovery": ("3", "1"),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("5,10", "7"),
        "gradual_deterioration": ("2,5", "3,5"),
        "sudden_deterioration": ("1", "1"),
    },
    "alcohol_withdrawal": {"plateau_then_recovery": ("2", "")},
    "aspiration_pneumonia": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("5,7", "5"),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("3,5", "3,5"),
        "sudden_deterioration": ("1", "1"),
    },
    "asthma_exacerbation": {
        "dip_then_recovery": ("1", "1"),
        "plateau_then_recovery": ("3", ""),
        "treatment_resistant": ("2", "2"),
        "gradual_deterioration": ("2,3", "2,3"),
        "sudden_deterioration": ("1", "1"),
    },
    "atrial_fibrillation_rvr": {
        "dip_then_recovery": ("1", "1"),
        "plateau_then_recovery": ("3", "3"),
        "treatment_resistant": ("2", "2"),
        "gradual_deterioration": ("2", "2"),
        "sudden_deterioration": ("2", "2"),
    },
    "bacterial_pneumonia": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("3,5", "3,5"),
        "sudden_deterioration": ("2", "2"),
    },
    "cellulitis": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("4", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("2,4", "2,4"),
        "sudden_deterioration": ("1", "1"),
    },
    "cerebral_infarction": {
        "dip_then_recovery": ("2", "2"),
        "plateau": ("7", ""),
        "treatment_resistant": ("1,3", "1"),
        "gradual_deterioration": ("2,5", "2,5"),
        "sudden_deterioration": ("2", "2"),
    },
    "copd_exacerbation": {
        "dip_then_recovery": ("2", "2"),
        "plateau": ("5", "5"),
        "treatment_resistant": ("3", "2,3"),
        "gradual_deterioration": ("3,5", "2,5"),
        "sudden_deterioration": ("2", "2"),
    },
    "crush_injury_hand": {"dip_then_recovery": ("2", ""), "treatment_resistant": ("3", "")},
    "deep_vein_thrombosis": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("3,5", ""),
        "sudden_deterioration": ("2", "2"),
    },
    "depression_inpatient": {},
    "diabetic_ketoacidosis": {
        "dip_then_recovery": ("1", "1"),
        "plateau": ("2", "2"),
        "treatment_resistant": ("2,4", "2"),
        "gradual_deterioration": ("1,2", "2"),
        "sudden_deterioration": ("1", "1"),
    },
    "elective_knee_arthroplasty": {"dip_then_recovery": ("1", ""), "plateau_then_recovery": ("2", "")},
    "electrical_injury": {"dip_then_recovery": ("2", ""), "treatment_resistant": ("3", "")},
    "fall_from_height": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("3", ""),
        "treatment_resistant": ("3", ""),
    },
    "gi_bleeding": {
        "dip_then_recovery": ("2", "2"),
        "plateau": ("5", "3"),
        "treatment_resistant": ("2", "2"),
        "gradual_deterioration": ("3,5", "3,5"),
        "sudden_deterioration": ("1", "1"),
    },
    "heart_failure_exacerbation": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("3", ""),
        "treatment_resistant": ("3", ""),
    },
    "hemorrhagic_stroke": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("1", "1"),
        "gradual_deterioration": ("1,3", "1,3"),
        "sudden_deterioration": ("1", "1"),
    },
    "hip_fracture": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("3", ""),
        "treatment_resistant": ("3", ""),
    },
    "ileus": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("3", "4"),
        "gradual_deterioration": ("2", "2"),
        "sudden_deterioration": ("2", "2"),
    },
    "industrial_burn_severe": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("3", ""),
        "treatment_resistant": ("3", ""),
    },
    "influenza": {
        "dip_then_recovery": ("2", ""),
        "plateau_then_recovery": ("3", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("3,5", "3,5"),
        "sudden_deterioration": ("2", "2"),
    },
    "liver_cirrhosis_decompensated": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("5", "5"),
        "treatment_resistant": ("3,7", "3,7"),
        "gradual_deterioration": ("3,5", "3,5"),
        "sudden_deterioration": ("2", "2"),
    },
    "psychosis_inpatient": {},
    "pulmonary_embolism": {
        "dip_then_recovery": ("1", "1"),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("2", "3"),
        "sudden_deterioration": ("1", "1"),
    },
    "sepsis": {
        "dip_then_recovery": ("2,3", "1,2"),
        "plateau": ("5,7", "5,7"),
        "treatment_resistant": ("2,3", "3,5"),
        "gradual_deterioration": ("2,3,5,7", "1,3,5,7"),
        "sudden_deterioration": ("0,1", "0,1"),
    },
    "subdural_hematoma": {"dip_then_recovery": ("2", ""), "treatment_resistant": ("3", "")},
    "traffic_accident_severe": {"dip_then_recovery": ("2", ""), "treatment_resistant": ("3", "")},
    "urinary_tract_infection": {
        "dip_then_recovery": ("2", "2"),
        "plateau_then_recovery": ("5", ""),
        "treatment_resistant": ("3", "3"),
        "gradual_deterioration": ("3,5", "3,5"),
        "sudden_deterioration": ("2", "2"),
    },
    "vertebral_compression_fracture": {
        "dip_then_recovery": ("3", "3"),
        "plateau_then_recovery": ("7", "7"),
        "treatment_resistant": ("7", "10"),
        "gradual_deterioration": ("5", "5"),
        "sudden_deterioration": ("2", "2"),
    },
    "wrist_fracture_surgical": {"treatment_resistant": ("3", "")},
}


def _data(disease_id: str) -> dict[str, Any]:
    return load_data_yaml(Path(disease_yaml_path(disease_id)))


def _days(section: dict[str, Any] | None) -> str:
    return ",".join(key.removeprefix("day_") for key in (section or {}))


def test_the_pin_covers_every_disease() -> None:
    assert set(_DAY_KEYS) == set(_IDS)


@pytest.mark.parametrize("disease_id", _IDS)
def test_every_archetype_keeps_its_day_keys(disease_id: str) -> None:
    archetypes = _data(disease_id)["course_archetypes"]
    days = {
        name: (_days(arch.get("order_modifications")), _days(arch.get("treatment_modifications")))
        for name, arch in archetypes.items()
        if arch.get("order_modifications") or arch.get("treatment_modifications")
    }
    assert days == _DAY_KEYS[disease_id]


@pytest.mark.parametrize("disease_id", _IDS)
def test_the_day_steps_hold_the_read_keys_only(disease_id: str) -> None:
    unread = [
        f"{name}.{section}.{day}.{key}"
        for name, arch in _data(disease_id)["course_archetypes"].items()
        for section, read in _READ.items()
        for day, block in (arch.get(section) or {}).items()
        for key in block
        if key not in read
    ]
    assert not unread


@pytest.mark.parametrize("disease_id", _IDS)
def test_the_moved_keys_are_under_planned_at_their_path(disease_id: str) -> None:
    data = _data(disease_id)
    for name, arch in data.get("planned", {}).get("course_archetypes", {}).items():
        live = data["course_archetypes"][name]
        assert set(arch) <= {"triggers", *_READ}, name
        for section, read in _READ.items():
            for day, block in (arch.get(section) or {}).items():
                assert day in (live.get(section) or {}), f"{name}.{section}.{day}"
                assert block and not set(block) & read, f"{name}.{section}.{day}"


@pytest.mark.parametrize("disease_id", _IDS)
def test_the_protocol_loads_with_the_read_keys_only(disease_id: str) -> None:
    for arch in load_disease_protocol(disease_id).course_archetypes.values():
        for section, read in _READ.items():
            for block in (arch.get(section) or {}).values():
                assert set(block) <= read


def test_the_moved_keys_are_kept_under_planned() -> None:
    live = _data("sepsis")["course_archetypes"]["sudden_deterioration"]["treatment_modifications"]
    assert set(live["day_0"]) == {"start"}
    planned = _data("sepsis")["planned"]["course_archetypes"]
    assert planned["sudden_deterioration"]["treatment_modifications"]["day_0"] == {
        "action": "icu_transfer",
        "action_2": "intubation_evaluation",
    }
    assert planned["plateau"]["order_modifications"]["day_5"] == {"add_consult": ["infectious_disease"]}
    # A day whose keys all moved keeps its key with an empty block.
    assert _data("sepsis")["course_archetypes"]["plateau"]["treatment_modifications"]["day_5"] == {}
    assert planned["plateau"]["treatment_modifications"]["day_5"] == {"action": "reassess_source_control"}
