"""The sustained complication effects name their path in the fired counters (Issue #4188).

``clinical_course.sustained.started`` counts each hold a complication starts at
its onset and ``clinical_course.sustained.advanced`` each daily advance of a
hold, so a refactoring that moves these functions is proven on a run in which
they acted. The counters draw nothing.
"""

from __future__ import annotations

from clinosim import fired_counters
from clinosim.modules.clinical_course.sustained_complication import advance_holds, inflammation_push_hold, start_holds
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.types.clinical import PhysiologicalState


def _dic() -> dict:
    protocol = load_disease_protocol("sepsis")
    return next(c for c in protocol.complications if c["name"] == "disseminated_intravascular_coagulation")


def _delta(before: dict[str, int], path: str) -> int:
    return fired_counters.snapshot().get(path, 0) - before.get(path, 0)


def test_start_holds_counts_each_hold_started() -> None:
    before = fired_counters.snapshot()
    holds = start_holds(_dic(), PhysiologicalState(inflammation_level=0.9))
    assert len(holds) == 1
    assert _delta(before, "clinical_course.sustained.started") == 1


def test_a_complication_without_sustained_state_starts_nothing() -> None:
    before = fired_counters.snapshot()
    assert start_holds({"name": "x"}, PhysiologicalState()) == {}
    assert _delta(before, "clinical_course.sustained.started") == 0


def test_advance_holds_counts_each_hold_advanced() -> None:
    state = PhysiologicalState(inflammation_level=0.9, coagulation_status=0.1)
    holds = {("dic", var): hold for var, hold in start_holds(_dic(), state).items()}
    holds[("dic", "inflammation_level")] = inflammation_push_hold(0.1)
    before = fired_counters.snapshot()
    advance_holds(state, holds)
    assert _delta(before, "clinical_course.sustained.advanced") == 2
    before = fired_counters.snapshot()
    advance_holds(state, {})
    assert _delta(before, "clinical_course.sustained.advanced") == 0
