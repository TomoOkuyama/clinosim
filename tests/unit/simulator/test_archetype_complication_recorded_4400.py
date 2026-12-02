"""Issue #4400: the complication an archetype day treats is recorded.

The ``sudden_deterioration`` course of a vertebral compression fracture is a
pulmonary embolism on day 2, treated by the complication handlers
(``complication_treatment``, Issue #4302). The stay was anticoagulated but the
embolism itself was not recorded: no complication entry, so no dated working
diagnosis (I26) and no Condition. The archetype step now records the
complication with its onset, through the same helper as a complication the
daily loop draws, unless the stay already has it; when the protocol's own draw
of it fires later, it is not recorded or treated a second time, and the draws
of the stay are the same as before.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest

from clinosim.modules.clinical_course.complication_dx import complication_diagnoses
from clinosim.simulator import daily_loop as dl
from tests.unit.simulator.test_archetype_pe_anticoagulation_4302 import (  # noqa: F401
    _DAY,
    _fracture_stay,
    _meds,
    _no_administrations,
    _pe_day,
)
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run

pytestmark = pytest.mark.unit

_PE = "pulmonary_embolism"
_ONSET = (ADMIT + timedelta(days=_DAY)).replace(hour=12, minute=0)


def _pe_entries(run) -> list[dict]:
    return [c for c in run.complications if c["name"] == _PE]


@pytest.mark.parametrize("country", ["japan", "us"])
def test_the_archetype_complication_is_recorded_once_with_its_onset(country: str) -> None:
    stay, run = _fracture_stay(country), _run(creatinine=0.8)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    assert _pe_entries(run) == [
        {"name": _PE, "onset_day": _DAY, "onset_datetime": _ONSET.isoformat(), "source": "daily_loop"}
    ]
    # The protocol's draws read the active set; recording changes none of them.
    assert _PE not in run.active_complications
    # The treatment the record explains is placed as before.
    assert _meds(run)


def test_the_archetype_and_the_drawn_complication_write_the_same_record(monkeypatch) -> None:
    archetype_stay, archetype_run = _fracture_stay("japan"), _run(creatinine=0.8)
    dl._start_archetype_treatments(archetype_stay, archetype_run, _DAY, _pe_day())

    drawn = {"name": _PE, "actions": ["start_anticoagulation"]}

    def _fires(day, state, patient, comps, active, rng, **kw):
        active.add(_PE)
        return [drawn]

    monkeypatch.setattr(dl, "evaluate_complications", _fires)
    drawn_stay, drawn_run = _fracture_stay("japan"), _run(creatinine=0.8)
    dl._apply_complications(drawn_stay, drawn_run, _DAY, [drawn])
    assert _pe_entries(archetype_run) == _pe_entries(drawn_run) != []


def test_an_active_complication_is_not_recorded_again() -> None:
    stay, run = _fracture_stay("japan"), _run(creatinine=0.8)
    run.active_complications.add(_PE)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    assert _pe_entries(run) == []


def test_a_recorded_complication_is_not_recorded_again() -> None:
    stay, run = _fracture_stay("japan"), _run(creatinine=0.8)
    earlier = {"name": _PE, "onset_day": 1, "onset_datetime": "2026-06-19T12:00:00", "source": "daily_loop"}
    run.complications.append(dict(earlier))
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    assert _pe_entries(run) == [earlier]


def test_the_protocols_draw_does_not_record_or_treat_the_archetype_complication_again() -> None:
    """The fracture protocol's own embolism (a cascade of a deep vein thrombosis)
    firing after the archetype day recorded one adds no second entry and no second
    treatment; its draw is still made, so the stay's stream is unchanged."""
    stay, run = _fracture_stay("japan"), _run(creatinine=0.8)
    stay.rng = np.random.default_rng(0)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    orders_before = list(run.orders)
    certain = [
        {"name": _PE, "probability_per_day": 1.0, "onset_day_range": [1, 30], "actions": ["start_anticoagulation"]}
    ]
    dl._apply_complications(stay, run, _DAY + 3, certain)
    assert [c["onset_day"] for c in _pe_entries(run)] == [_DAY]
    assert run.orders == orders_before
    one_draw = np.random.default_rng(0)
    one_draw.random()
    assert stay.rng.random() == one_draw.random()


def test_the_recorded_complication_is_a_dated_working_diagnosis() -> None:
    stay, run = _fracture_stay("us"), _run(creatinine=0.8)
    dl._start_archetype_treatments(stay, run, _DAY, _pe_day())
    entries, carried = complication_diagnoses(run.complications, ["M80.08XA"], (), "vertebral_compression_fracture")
    assert [(e["disease_id"][:3], e["onset_datetime"]) for e in entries] == [("I26", _ONSET.isoformat())]
    assert carried == []
