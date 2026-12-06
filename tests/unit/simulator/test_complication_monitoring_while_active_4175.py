"""A stay draws a complication's monitoring labs while the complication is active (Issue #4175).

The daily loop ordered a complication's ``monitoring_labs`` only while it held a
sustained state effect, so a complication without one was never monitored by its
own labs, and the disseminated intravascular coagulation (DIC) panel stopped the
morning its consumption had faded, before the draw that shows the recovery.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.types.encounter import OrderType

_DIC = "disseminated_intravascular_coagulation"
_ARDS = "acute_respiratory_distress_syndrome"


def _days(record: Any, admitted: datetime) -> list[int]:
    return sorted(
        {
            (o.ordered_datetime.date() - admitted.date()).days
            for o in record.orders
            if o.order_type == OrderType.LAB and "-CMP-D" in o.order_id
        }
    )


def _forced_dic_or_ards_stay(
    stay_factory: Any, name: str, day: int, alive_through_day: int, country: str = "US"
) -> tuple[Any, list[int], int]:
    """A severe sepsis stay with ``name`` forced on ``day``, alive and in hospital through ``alive_through_day``
    (Issue #4591: the course after the onset must be reached, not found by a seed)."""
    record = stay_factory(
        "sepsis",
        country=country,
        severity="severe",
        patient={"age": 70, "sex": "M"},
        complications={name: day},
        alive_through_day=alive_through_day,
    )
    encounter = record.encounters[0]
    last_day = (encounter.discharge_datetime.date() - encounter.admission_datetime.date()).days
    return record, _days(record, encounter.admission_datetime), last_day


@pytest.mark.unit
def test_complication_without_a_hold_is_monitored_every_day_from_onset_to_discharge(monkeypatch, stay_factory) -> None:
    import clinosim.simulator.engine as engine

    sepsis = load_disease_protocol("sepsis")
    entries: list[dict[str, Any]] = [
        {**c, "monitoring_labs": ["Fibrinogen"]} if c["name"] == _ARDS else c for c in sepsis.complications
    ]
    assert not next(c for c in entries if c["name"] == _ARDS).get("sustained_state")
    monitored = sepsis.model_copy(update={"complications": entries})
    monkeypatch.setattr(engine, "load_disease_protocol", lambda _disease_id: monitored)

    record, days, last_day = _forced_dic_or_ards_stay(stay_factory, _ARDS, 2, alive_through_day=10)
    onset = next(c["onset_day"] for c in record.complications_occurred if c["name"] == _ARDS)
    assert last_day > onset + 1
    # The death day ends the loop after its labs; a discharge day draws no morning labs of its own.
    assert days == list(range(onset + 1, last_day + (1 if record.deceased else 0)))


@pytest.mark.unit
def test_dic_panel_is_drawn_through_the_morning_its_resolution_is_recorded(stay_factory) -> None:
    record, days, _last_day = _forced_dic_or_ards_stay(stay_factory, _DIC, 2, alive_through_day=10)
    dic = next(c for c in record.complications_occurred if c["name"] == _DIC)
    resolved = dic.get("resolution_day")
    assert resolved is not None
    assert dic["duration_days"] == resolved - dic["onset_day"]
    assert days == list(range(dic["onset_day"] + 1, resolved + 1))
