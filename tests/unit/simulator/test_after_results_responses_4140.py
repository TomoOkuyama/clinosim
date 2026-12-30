"""Issue #4140: the after-results responses of the inpatient day are named
functions of their owner modules, called in a fixed order from
``_run_daily_loop`` (the modular-hooks design, section 4.4): the hyperkalemia
response (``drug_safety``) -> the AKI course (``renal``) -> renal replacement
(``renal``) -> the lactate course (``critical_care``'s concept, today in
``renal.aki_response``).

The owner functions take explicit inputs and return what changed; the loop
applies the result to the stay. These tests pin the owner functions to the
behavior the loop had before the move (no draws, same orders, same
procedure, same state change) and the call order in the loop.
"""

from __future__ import annotations

import ast
import inspect
import subprocess
import sys
import textwrap
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import clinosim
from clinosim.modules.drug_safety.hyperkalemia import (
    HyperkalemiaResponse,
    PotassiumHold,
    load_hyperkalemia_rules,
    potassium_history,
    respond_to_hyperkalemia,
)
from clinosim.modules.order.engine import parse_dose_string
from clinosim.modules.renal.aki_response import AkiCourse
from clinosim.modules.renal.renal_replacement import (
    RenalReplacementStep,
    load_renal_replacement_rules,
    renal_replacement_step,
)
from clinosim.simulator import daily_loop
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import OrderResult

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent
_ADMIT = datetime(2026, 3, 1, 14, 0)
_HIGH_K = 6.8
_NORMAL_K = 4.2


def _potassium(day: int, value: float) -> OrderResult:
    return OrderResult(_ADMIT + timedelta(days=day, hours=4), lab_name="K", value=value)


def _respond(results: list[OrderResult], today: list[OrderResult], **kwargs: object) -> HyperkalemiaResponse:
    args: dict[str, object] = {
        "hold": None,
        "last_day": None,
        "day": 1,
        "patient_id": "POP-4140",
        "encounter_id": "ENC-4140",
        "country": "US",
        "ordered_by": "DR-1",
        "parse_dose": parse_dose_string,
    }
    args.update(kwargs)
    return respond_to_hyperkalemia(results, today, **args)  # type: ignore[arg-type]


# --- the owner modules import without the simulator ---------------------------------------------

_PROBE = """
import sys

sys.path.insert(0, {root!r})

from clinosim.modules.drug_safety.hyperkalemia import HyperkalemiaResponse, respond_to_hyperkalemia
from clinosim.modules.renal.renal_replacement import RenalReplacementStep, renal_replacement_step

leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_the_owner_functions_import_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


# --- the loop calls them in the fixed order ----------------------------------------------------

_FIXED_ORDER = ("respond_to_hyperkalemia", "aki_course", "renal_replacement_step", "lactate_course")


def _called_names(function: ast.FunctionDef) -> list[str]:
    calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
    calls.sort(key=lambda node: (node.lineno, node.col_offset))
    return [node.func.id for node in calls if isinstance(node.func, ast.Name)]


def test_the_daily_loop_calls_the_after_results_responses_in_the_fixed_order() -> None:
    tree = ast.parse(textwrap.dedent(inspect.getsource(daily_loop._run_daily_loop)))
    loop = tree.body[0]
    assert isinstance(loop, ast.FunctionDef)
    names = [name for name in _called_names(loop) if name in _FIXED_ORDER]
    assert names == list(_FIXED_ORDER)


def test_the_simulator_no_longer_holds_the_response_bodies() -> None:
    assert not hasattr(daily_loop, "_respond_to_hyperkalemia")
    assert not hasattr(daily_loop, "_renal_replacement")


# --- hyperkalemia: today's behavior ------------------------------------------------------------


def test_no_high_potassium_places_no_order_and_triggers_no_hold() -> None:
    """Issue #4758: the stay's hold state carries the potassium history from the
    first result (for the potassium supplement hold), but nothing is ordered and
    no ``hold_classes`` drug is held while no potassium reaches the threshold."""
    results = [_potassium(1, _NORMAL_K)]
    response = _respond(results, results, last_day=None)
    assert response == HyperkalemiaResponse(
        hold=PotassiumHold(hold_start=None, value=_NORMAL_K, history=potassium_history(results)),
        last_day=None,
        orders=(),
    )


def test_a_first_high_potassium_starts_the_hold_and_the_full_order_set() -> None:
    results = [_potassium(0, _NORMAL_K), _potassium(1, _HIGH_K)]
    response = _respond(results, results[1:], day=1)
    assert response.hold is not None
    assert response.hold.value == _HIGH_K and response.hold.hold_start == results[1].result_datetime
    assert response.hold.history == potassium_history(results)
    assert response.last_day == 1
    expected = [entry.drug_id for entry in load_hyperkalemia_rules().treatment["US"]]
    assert len(response.orders) == len(expected) > 1
    assert all("HYPERK-D1" in order.order_id for order in response.orders)
    assert all(order.ordered_by == "DR-1" for order in response.orders)


def test_a_high_potassium_on_the_next_day_orders_only_the_ongoing_entries() -> None:
    day1 = [_potassium(1, _HIGH_K)]
    first = _respond(day1, day1, day=1)
    day2 = [*day1, _potassium(2, _HIGH_K)]
    second = _respond(day2, day2[1:], hold=first.hold, last_day=first.last_day, day=2)
    ongoing = [entry for entry in load_hyperkalemia_rules().treatment["US"] if entry.ongoing]
    assert len(second.orders) == len(ongoing) < len(first.orders)
    assert second.last_day == 2
    # The hold keeps its trigger and carries every potassium resulted so far.
    assert second.hold is not None and first.hold is not None
    assert second.hold.hold_start == first.hold.hold_start and second.hold.history == potassium_history(day2)


def test_a_normal_potassium_under_a_hold_only_refreshes_the_history() -> None:
    day1 = [_potassium(1, _HIGH_K)]
    first = _respond(day1, day1, day=1)
    day3 = [*day1, _potassium(3, _NORMAL_K)]
    third = _respond(day3, day3[1:], hold=first.hold, last_day=first.last_day, day=3)
    assert third.orders == () and third.last_day == 1
    assert third.hold is not None and third.hold.history == potassium_history(day3)


# --- renal replacement: today's behavior -------------------------------------------------------


def _aki(active: bool) -> AkiCourse:
    return AkiCourse(((_ADMIT, 3.2, active),))


def _step(
    aki: AkiCourse, today: list[OrderResult], state: PhysiologicalState, **kwargs: object
) -> RenalReplacementStep:
    args: dict[str, object] = {
        "day": 3,
        "first_indication_day": None,
        "last_session_day": None,
        "patient_id": "POP-4140",
        "encounter_id": "ENC-4140",
        "country": "US",
        "day_start": datetime(2026, 3, 4),
        "performer_id": "DR-1",
    }
    args.update(kwargs)
    return renal_replacement_step(aki, today, state, **args)  # type: ignore[arg-type]


def _failing_kidneys() -> PhysiologicalState:
    return PhysiologicalState(renal_function=0.05, ph_status=-1.0)


def test_no_active_aki_changes_nothing() -> None:
    state = _failing_kidneys()
    today = [_potassium(3, _HIGH_K)]
    step = _step(_aki(False), today, state, first_indication_day=None, last_session_day=1)
    assert step == RenalReplacementStep(first_indication_day=None, last_session_day=1, procedure=None)
    assert state.dialysis_clearance == 0.0


def test_the_first_indication_is_recorded_and_the_medical_response_comes_first() -> None:
    state = _failing_kidneys()
    step = _step(_aki(True), [_potassium(3, _HIGH_K)], state, day=3)
    assert step.first_indication_day == 3 and step.procedure is None and step.last_session_day is None
    assert state.dialysis_clearance == 0.0


def test_a_due_session_clears_the_state_and_returns_the_procedure() -> None:
    rules = load_renal_replacement_rules()
    state = _failing_kidneys()
    day = 2 + rules.medical_response_days
    step = _step(_aki(True), [_potassium(day, _HIGH_K)], state, day=day, first_indication_day=2)
    assert step.first_indication_day == 2 and step.last_session_day == day
    assert state.dialysis_clearance == rules.clearance_per_session
    assert step.procedure is not None
    assert step.procedure.procedure_id == f"PROC-ENC-4140-HD{day:02d}"
    assert step.procedure.procedure_type == rules.procedure_type
    assert step.procedure.start_datetime == datetime(2026, 3, 4) + timedelta(hours=rules.session_hour)
    assert step.procedure.primary_surgeon_id == "DR-1"
