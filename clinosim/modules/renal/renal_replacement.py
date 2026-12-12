"""Renal replacement therapy for acute kidney injury whose hyperkalemia (high potassium) or severe
metabolic acidosis persists: an intermittent hemodialysis session is due on a hospital day when the
potassium or total CO2 meets the indication, kidney function has not recovered and the indication
already held a set number of days earlier. A session lowers potassium and urea and wears off daily.
It adds dialysis sessions to generated stays and draws no random number.

Renal replacement therapy for AKI whose hyperkalemia or severe metabolic
acidosis persists (Issue #3830).

A session of intermittent hemodialysis is due on a hospital day when the day's
potassium or total CO2 meets the indication, the kidney function has not
recovered and the indication already held ``medical_response_days`` earlier (the
medical response comes first). A session sets the state's ``dialysis_clearance``
(``start_session``); the physiology derives the potassium, bicarbonate,
creatinine and urea from the effective renal function and acid-base balance,
and the effect wears off daily (``decay_dialysis_clearance``). Values live in
``reference_data/renal_replacement.yaml``. Everything here is RNG-free.
``renal_replacement_step`` is the inpatient day's renal replacement response
after the day's results (Issue #4140): the daily loop calls it and applies the
returned indication day, session day and procedure to the stay.
"""

from __future__ import annotations

import functools
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.procedure.engine import build_dialysis_session_procedure
from clinosim.modules.renal.aki_response import AkiCourse
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import OrderResult
from clinosim.types.procedure import ProcedureRecord


class RenalReplacementRules(BaseModel):
    """Schema of ``reference_data/renal_replacement.yaml`` (Issue #3830)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    procedure_type: str = Field(min_length=1)
    potassium_lab: str = Field(min_length=1)
    total_co2_lab: str = Field(min_length=1)
    renal_function_below: float = Field(gt=0, le=1)
    medical_response_days: int = Field(ge=0)
    session_hour: int = Field(ge=0, le=23)
    discharge_day_session_hour: int = Field(ge=0, le=23)
    discharge_day_session_gap_minutes: int = Field(ge=0)
    clearance_per_session: float = Field(gt=0, le=1)
    daily_decay: float = Field(ge=0, lt=1)
    discharge_defer_days: int = Field(ge=0)
    negligible_clearance: float = Field(gt=0, lt=1)


@functools.cache
def renal_replacement_rules() -> RenalReplacementRules:
    """The validated renal replacement rules."""
    return RenalReplacementRules.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "renal_replacement.yaml")
    )


def indication_present(results: Iterable[OrderResult]) -> bool:
    """True when the results (a day's) show a potassium at or above the
    hyperkalemia treatment threshold or a total CO2 at or below the unresolved
    limit of the AKI gate."""
    from clinosim.modules.drug_safety.hyperkalemia import hyperkalemia_rules
    from clinosim.modules.renal.aki_response import aki_response_rules

    rules = renal_replacement_rules()
    potassium_limit = hyperkalemia_rules().treat_threshold_mmol_l
    co2_limit = aki_response_rules().unresolved_total_co2_mmol_l
    for r in results:
        if not isinstance(r.value, (int, float)):
            continue
        if r.lab_name == rules.potassium_lab and r.value >= potassium_limit:
            return True
        if r.lab_name == rules.total_co2_lab and r.value <= co2_limit:
            return True
    return False


def renal_replacement_due(
    day_results: Iterable[OrderResult],
    state: PhysiologicalState,
    *,
    day: int,
    first_indication_day: int | None,
) -> bool:
    """True when a session is due on ``day``: the day's results show the
    indication, the kidney function has not recovered, and the indication was
    first seen at least ``medical_response_days`` days ago."""
    rules = renal_replacement_rules()
    if first_indication_day is None or day - first_indication_day < rules.medical_response_days:
        return False
    if state.renal_function >= rules.renal_function_below:
        return False
    due = indication_present(day_results)
    count("renal_replacement.due", when=due)
    return due


def start_session(state: PhysiologicalState) -> None:
    """A session clears ``clearance_per_session`` of the kidney failure (never
    less than the effect still left from the last one)."""
    state.dialysis_clearance = max(state.dialysis_clearance, renal_replacement_rules().clearance_per_session)


def decay_dialysis_clearance(state: PhysiologicalState) -> None:
    """The effect of the last session wears off by ``daily_decay`` per day."""
    if state.dialysis_clearance > 0.0:
        count("renal_replacement.clearance_decayed")
        rules = renal_replacement_rules()
        state.dialysis_clearance *= rules.daily_decay
        if state.dialysis_clearance < rules.negligible_clearance:
            state.dialysis_clearance = 0.0


@dataclass(frozen=True)
class RenalReplacementStep:
    """What the day's renal replacement response changed (Issue #4140): the
    first day the indication was seen, the day of the latest session, and the
    session performed today (``None`` without one)."""

    first_indication_day: int | None
    last_session_day: int | None
    procedure: ProcedureRecord | None = None


def renal_replacement_step(
    aki: AkiCourse,
    day_results: Sequence[OrderResult],
    state: PhysiologicalState,
    *,
    day: int,
    first_indication_day: int | None,
    last_session_day: int | None,
    patient_id: str,
    encounter_id: str,
    country: str,
    day_start: datetime,
    performer_id: str,
) -> RenalReplacementStep:
    """The inpatient day's renal replacement response (Issues #3830, #4140):
    intermittent hemodialysis while the hyperkalemia or severe acidosis of an
    AKI persists after the medical response.

    ``aki`` is the stay's AKI course after today's results, ``day_results`` the
    results of loop day ``day``; ``first_indication_day`` and
    ``last_session_day`` are the stay's values before today. A due session
    clears part of the kidney failure from ``state`` (``start_session``, so the
    next days' potassium and total CO2 improve and rebound) and is returned as
    a Procedure performed by ``performer_id`` at ``day_start`` (midnight of the
    hospital day) plus ``session_hour``. No draws."""
    unchanged = RenalReplacementStep(first_indication_day, last_session_day)
    if not aki.points or not any(p[2] for p in aki.points):
        return unchanged
    if not indication_present(day_results):
        return unchanged
    if first_indication_day is None:
        first_indication_day = day
    if not renal_replacement_due(day_results, state, day=day, first_indication_day=first_indication_day):
        return RenalReplacementStep(first_indication_day, last_session_day)
    rules = renal_replacement_rules()
    count("response.renal_replacement.session")
    start_session(state)
    procedure = build_dialysis_session_procedure(
        patient_id,
        encounter_id,
        day_start + timedelta(hours=rules.session_hour),
        country,
        f"PROC-{encounter_id}-HD{day:02d}",
        rules.procedure_type,
        performer_id=performer_id,
    )
    return RenalReplacementStep(first_indication_day, day, procedure)
