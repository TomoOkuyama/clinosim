"""No antithrombotic after a stroke's intracranial bleed, in the stay or at discharge (Issue #4457).

Forced cerebral infarction stays: the ``sudden_deterioration`` course (its day-2 stop is the
hemorrhagic transformation's ``hold_antithrombotics``, Issue #4429) of men aged 74 with atrial
fibrillation, where a deep vein thrombosis drawn on a later day started heparin and the discharge
continued edoxaban or rivaroxaban; and the seed-901 stays of the discharge test, one of whose
hemorrhagic transformations came before the stroke plan's aspirin, held nothing and left the
discharge prescribing aspirin. Every bleed now records the stay's hold, read when a later
complication would start an anticoagulant and at discharge.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim.codes.drugs import drug_classes
from clinosim.modules._shared import COMPLICATION_ANTICOAGULATION_WITHHELD_RULE
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.encounter import OrderType

pytestmark = pytest.mark.integration

_HELD = {"anticoagulant", "antiplatelet"}


def _bleed_time(record) -> datetime | None:  # type: ignore[no-untyped-def]
    """The first intracranial-bleed hold of the stay: a hemorrhagic transformation's onset or a
    ``hold_antithrombotics`` stop marker (the archetype's included)."""
    times = [
        datetime.fromisoformat(str(c["onset_datetime"]))
        for c in record.complications_occurred
        if isinstance(c, dict) and c.get("name") == "hemorrhagic_transformation" and c.get("onset_datetime")
    ]
    times += [
        o.ordered_datetime for o in record.orders if is_stop_marker(o) and o.stop_action == "hold_antithrombotics"
    ]
    return min(times, default=None)


def _started_after(record, bleed: datetime) -> list[str]:  # type: ignore[no-untyped-def]
    return [
        o.order_id
        for o in record.orders
        if o.order_type == OrderType.MEDICATION
        and not is_stop_marker(o)
        and "-DVT-" not in o.order_id  # the planned VTE prophylaxis (Issue #4384)
        and o.ordered_datetime >= bleed
        and _HELD & set(drug_classes(o.drug_id or o.display_name))
    ]


def _discharge_antithrombotics(record) -> list[str]:  # type: ignore[no-untyped-def]
    items = record.discharge_prescription.items if record.discharge_prescription else []
    return [str(it["drug_name"]) for it in items if _HELD & set(drug_classes(str(it["drug_name"])))]


def _check(records) -> int:  # type: ignore[no-untyped-def]
    bled = 0
    for record in records:
        bleed = _bleed_time(record)
        if bleed is None:
            continue
        bled += 1
        enc = record.encounters[0].encounter_id
        assert _started_after(record, bleed) == [], enc
        assert _discharge_antithrombotics(record) == [], enc
    return bled


# US seed 54 since the perfusion readers of Issue #4539 changed the random course: with seed 42
# none of the five US stays draws a deep vein thrombosis after the decline any more (the draw is
# rare: 2 of 100 such stays at seeds 42-61 before the change, 3 of 100 after).
# US seed 55 since Issue #4546 (labs and vital signs at their own time) moved the course again: with
# seed 54 no US stay draws the deep vein thrombosis after the decline.
@pytest.mark.parametrize(("country", "count", "seed"), [("JP", 10, 42), ("US", 5, 55)])
def test_no_dvt_anticoagulant_after_the_strokes_sudden_decline(country: str, count: int, seed: int) -> None:
    dataset = run_forced(
        ForcedScenario(
            disease_id="cerebral_infarction",
            count=count,
            severity="moderate",
            archetype="sudden_deterioration",
            patient_overrides={"age": 74, "sex": "M", "chronic_conditions": ["I48"]},
        ),
        SimulatorConfig(random_seed=seed, country=country),
    )
    assert _check(dataset.patients) >= count - 1
    dvt = [r for r in dataset.patients if any(c.get("name") == "dvt" for c in r.complications_occurred)]
    assert dvt, "the seed draws a deep vein thrombosis after the decline"
    for record in dvt:
        withheld = [
            e for e in record.patient.safety_skip_log if e.verdict.rule_id == COMPLICATION_ANTICOAGULATION_WITHHELD_RULE
        ]
        assert withheld, f"{record.encounters[0].encounter_id}: the withheld treatment is recorded"


def test_no_aspirin_at_discharge_after_a_bleed_that_held_nothing() -> None:
    dataset = run_forced(
        ForcedScenario(
            disease_id="cerebral_infarction",
            count=8,
            severity="moderate",
            patient_overrides={"chronic_conditions": []},
        ),
        # Seed 902 since Issue #4546 moved the course: with seed 901 no stay bleeds.
        SimulatorConfig(random_seed=902, country="JP"),
    )
    assert _check(dataset.patients) >= 1


def test_the_stroke_plan_starts_no_anticoagulant_after_the_sudden_decline() -> None:
    """Mild strokes on the sudden decline: the plan's anticoagulant for atrial fibrillation
    (seventh stay, apixaban on day 4) is not started after the day-2 hold."""
    dataset = run_forced(
        ForcedScenario(
            disease_id="cerebral_infarction",
            count=7,
            severity="mild",
            archetype="sudden_deterioration",
            patient_overrides={"age": 74, "sex": "M"},
        ),
        SimulatorConfig(random_seed=42, country="US"),
    )
    assert _check(dataset.patients) >= 5
