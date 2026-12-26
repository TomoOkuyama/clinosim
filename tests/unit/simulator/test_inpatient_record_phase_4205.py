"""The record assembly of an inpatient stay is one function (Issue #4205).

``_assemble_record`` runs everything ``_simulate_patient`` did after the daily
loop (delirium and the escalation procedures, the final diagnosis and the coded
complications, ground truth, the discharge time, the discharge prescription,
the snapshot cut, the procedure and rehabilitation fits, microbiology, the
record and the post-encounter stage). ``_simulate_patient`` hands it the
``_Admission`` of the admission phase and the daily loop's result with the
stay's RNG where the loop left it, and the discharge-hour draw stays between
the final diagnosis and ``_finalize_discharge``, so the draws keep their order.
"""

from __future__ import annotations

import ast
import inspect

import pytest

from clinosim import determinism
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.simulator import inpatient
from clinosim.simulator._parameters import load_stay_parameters
from tests.unit.simulator.test_inpatient_admission_phase_4204 import DISEASE, stay_inputs

pytestmark = pytest.mark.unit

# Issue #4205: no function of inpatient.py is longer than this.
MAX_FUNCTION_LINES = 150


class _DischargeReachedError(Exception):
    """Raised by the stubbed ``_finalize_discharge``."""


def simulate(rng: object) -> object:
    inputs = stay_inputs()
    return inpatient._simulate_patient(
        inputs["patient"],
        inputs["event"],
        DISEASE,
        inputs["protocol"],
        load_healthcare_config("US"),
        inputs["roster"],
        inputs["config"],
        rng,
    )


def test_the_record_is_assembled_from_the_admission_and_the_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    real_loop = inpatient._run_daily_loop
    seen: dict = {}

    def recording_loop(*args: object, **kwargs: object) -> object:
        result = real_loop(*args, **kwargs)
        seen["loop_result"] = result
        seen["rng_state_after_loop"] = args[11].bit_generator.state  # type: ignore[attr-defined]
        return result

    sentinel = object()

    def stub_assemble(admission: object, loop_result: object, *args: object, **kwargs: object) -> object:
        seen["admission"] = admission
        seen["assembled_loop_result"] = loop_result
        seen["rng_state_at_assembly"] = kwargs["rng"].bit_generator.state  # type: ignore[attr-defined]
        return sentinel

    monkeypatch.setattr(inpatient, "_run_daily_loop", recording_loop)
    monkeypatch.setattr(inpatient, "_assemble_record", stub_assemble)
    assert simulate(determinism.default_rng(11)) is sentinel
    assert isinstance(seen["admission"], inpatient._Admission)
    assert seen["assembled_loop_result"] is seen["loop_result"]
    # The stay's RNG reaches the record assembly exactly where the loop left it.
    assert seen["rng_state_at_assembly"] == seen["rng_state_after_loop"]


def test_the_discharge_hour_is_drawn_after_the_diagnosis(monkeypatch: pytest.MonkeyPatch) -> None:
    real_loop = inpatient._run_daily_loop
    real_dx = inpatient._derive_final_diagnosis
    seen: dict = {}

    def recording_loop(*args: object, **kwargs: object) -> object:
        result = real_loop(*args, **kwargs)
        seen["death_occurred"] = result.death_occurred
        return result

    def recording_dx(**kwargs: object) -> object:
        result = real_dx(**kwargs)
        seen["rng"] = kwargs["rng"]
        seen["rng_state_after_dx"] = kwargs["rng"].bit_generator.state  # type: ignore[attr-defined]
        return result

    def stub_finalize(**kwargs: object) -> None:
        seen["rng_state_at_discharge"] = seen["rng"].bit_generator.state
        raise _DischargeReachedError

    monkeypatch.setattr(inpatient, "_run_daily_loop", recording_loop)
    monkeypatch.setattr(inpatient, "_derive_final_diagnosis", recording_dx)
    monkeypatch.setattr(inpatient, "_finalize_discharge", stub_finalize)
    with pytest.raises(_DischargeReachedError):
        simulate(determinism.default_rng(11))
    replay = determinism.default_rng(0)
    replay.bit_generator.state = seen["rng_state_after_dx"]
    if not seen["death_occurred"]:
        replay.normal(
            load_stay_parameters().planned_discharge_hour.mean, load_stay_parameters().planned_discharge_hour.sd
        )
    # Exactly the discharge-hour draw lies between the diagnosis and the discharge.
    assert replay.bit_generator.state == seen["rng_state_at_discharge"]


def test_no_inpatient_function_is_over_the_line_limit() -> None:
    tree = ast.parse(inspect.getsource(inpatient))
    lengths = {
        node.name: node.end_lineno - node.lineno + 1  # type: ignore[operator]
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert {name: n for name, n in lengths.items() if n > MAX_FUNCTION_LINES} == {}
