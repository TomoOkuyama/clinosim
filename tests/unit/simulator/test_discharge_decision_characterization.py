"""Characterization table of the inpatient discharge decision (Issue #4132).

Every day of an inpatient stay ends with the discharge decision of ``_run_daily_loop``
(``clinosim/simulator/daily_loop.py``): release the patient early, extend the stay ceiling by one
day, stop at the ceiling, or carry on. This module pins today's decision over the combinations of
its inputs, so that turning the reasons into named discharge criteria (design
``docs/superpowers/specs/2026-11-28-modular-hooks-design.md`` section 4.3) can be proven against
every combination, whether or not a generated cohort happens to reach it.

How the inputs are pinned (no random course is involved):

* The phases of the day that draw random numbers or move the physiology are replaced by no-ops,
  so the physiological state is the one the case gives for the whole stay. The state is one of
  three classes, checked against the real gate in ``test_state_classes_mean_what_the_table_says``:
  ready for discharge, not ready but safe for home, and unsafe for home (uncontrolled autonomic
  symptoms).
* The four reasons are given as data, not as patched decision functions, so the table stays
  valid wherever their code moves: the ventilator or NIV period on the stay's oxygen course, a
  norepinephrine infusion order (running, or stopped at a given midnight), the ventricular-rate
  course of the atrial fibrillation protocol (``VentricularRateCourse.build`` returns a fixed
  course), and the unresolved findings that ``discharge_findings_unresolved`` and
  ``discharge_extension_days`` read: a fever (one temperature per evening), the rising creatinine course
  of AKI or a high potassium (one result per evening), or a recent hemodialysis session.
* A reason is held "until day k": present on hospital days ``0 .. k-1`` and gone from day ``k``
  (``NEVER`` = 0 days, ``ALWAYS`` = every day of the loop).

The expected outcome of each row comes from ``_expected``, a statement of today's rule written in
this module (not a call of the code under test), and the hand-computed rows in
``test_hand_computed_rows`` anchor that statement to explicit numbers. Each row compares the
length of stay, the number of ceiling extensions, the ``discharge.held.*`` counters and the flags
carried to ``DailyLoopResult``.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.modules.disease.protocol import DiseaseProtocol, load_disease_protocol
from clinosim.modules.drug_safety.hyperkalemia import HyperkalemiaResponse, load_hyperkalemia_rules
from clinosim.modules.observation.ventricular_rate import VentricularRateCourse
from clinosim.modules.renal.aki_response import load_aki_response_rules
from clinosim.modules.renal.renal_replacement import RenalReplacementStep, load_renal_replacement_rules
from clinosim.simulator import daily_loop
from clinosim.simulator.discharge_gate import _check_discharge_ready, is_unsafe_for_home
from clinosim.simulator.vasoactive_support import hospital_day_start, load_vasoactive_weaning_rules
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.encounter import Order, OrderResult, OrderStatus, OrderType, VitalSignRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 3, 1, 14, 0)
TARGET_LOS = 6
MIN_LOS = 3
NEVER = 0
ALWAYS = 10**6
COUNTRIES = ("us", "japan")
# max_los below, at and above the sampled target (the ceiling starts at the target), or none;
# TARGET_LOS + 5 makes the loop (max_los + 7 days) long enough for the fever cap to bind.
MAX_LOS_CASES = (None, TARGET_LOS - 2, TARGET_LOS, TARGET_LOS + 2, TARGET_LOS + 5)
STATE_CLASSES = ("ready", "not_ready", "unsafe")
VENTILATION_DEVICES = ("ventilator", "niv")
UNRESOLVED_KINDS = ("none", "fever", "aki", "potassium", "dialysis", "fever+aki")
HELD = ("ventilation", "vasoactive_support", "ventricular_rate", "findings_unresolved")
# Temperatures and creatinine values chosen far from the thresholds of aki_response.yaml.
FEVER_C, AFEBRILE_C = 38.6, 36.8
CREATININE_BASELINE, CREATININE_AKI = 1.0, 2.0
# Issue #4574: AKI keeps a patient only while the creatinine is still rising, so a held AKI reason
# is a creatinine that rises by this much every evening.
CREATININE_DAILY_RISE = 0.2
POTASSIUM_HIGH, POTASSIUM_NORMAL = 6.8, 4.2
# Ventricular rates far from the protocol's discharge_below_bpm.
RATE_FAST_BPM, RATE_CONTROLLED_BPM = 160.0, 70.0


def _state(state_class: str) -> PhysiologicalState:
    if state_class == "ready":
        return PhysiologicalState(patient_id="POP-4132")
    if state_class == "not_ready":
        # Above every country's discharge inflammation maximum, below the unsafe-for-home level.
        return PhysiologicalState(patient_id="POP-4132", inflammation_level=0.3)
    # Uncontrolled autonomic symptoms: unsafe for home (and not ready).
    return PhysiologicalState(patient_id="POP-4132", sympathetic_activation=0.5)


@dataclass(frozen=True)
class Case:
    """One row of the table. ``*_until`` is the first hospital day the reason is gone."""

    country: str
    state_based_discharge: bool
    max_los: int | None
    state_class: str
    ventilation_until: int = NEVER
    ventilation_device: str = "ventilator"
    support_until: int = NEVER
    rate_until: int = NEVER
    fever_until: int = NEVER
    aki_until: int = NEVER
    potassium_until: int = NEVER
    dialysis_until: int = NEVER

    def kidney_findings(self, day: int) -> bool:
        """AKI still worsening, a high potassium or a recent dialysis session (the AKI cap)."""
        return day < self.aki_until or day < self.potassium_until or day < self.dialysis_until

    def held(self, day: int) -> dict[str, bool]:
        return {
            "ventilation": day < self.ventilation_until,
            "vasoactive_support": day < self.support_until,
            "ventricular_rate": day < self.rate_until,
            "findings_unresolved": day < self.fever_until or self.kidney_findings(day),
        }


@dataclass(frozen=True)
class Outcome:
    actual_los: int
    ceiling_extensions: int
    held_days: dict[str, int]
    on_vasoactive_support: bool
    findings_unresolved_at_discharge: bool
    aki_at_discharge: bool


def _first_release_day(country: str) -> int:
    # locale/<cc>/care_practice.yaml hold_stable_patient_to_sampled_target: false (US), true (Japan).
    return MIN_LOS if country == "us" else max(MIN_LOS, TARGET_LOS - 1)


def _expected(case: Case) -> Outcome:
    """Today's discharge decision, stated independently of ``daily_loop``."""
    weaning_extension = load_vasoactive_weaning_rules().max_extension_days
    aki_rules = load_aki_response_rules()
    ready = case.state_class == "ready"
    unsafe = case.state_class == "unsafe"
    first_release_day = _first_release_day(case.country)
    loop_days = max(TARGET_LOS, case.max_los or 0) + weaning_extension
    ceiling, extensions = TARGET_LOS, 0
    held_days = dict.fromkeys(HELD, 0)
    day = 0
    for day in range(loop_days):
        held = case.held(day)
        for name, on in held.items():
            held_days[name] += on
        ventilated, support, rate, unresolved = (held[name] for name in HELD)
        # Release: from the first release day, a state-based protocol, rate controlled, off the
        # ventilator / NIV, and the gate: ready, off vasoactive support, no unresolved findings.
        if (
            day >= first_release_day
            and case.state_based_discharge
            and not rate
            and not ventilated
            and ready
            and not support
            and not unresolved
        ):
            break
        if day + 1 >= ceiling:
            if day < case.fever_until:
                cap = aki_rules.fever_max_extension_days
            elif case.kidney_findings(day):
                cap = aki_rules.max_extension_days
            else:
                cap = 0
            keep = (
                ventilated  # unbounded (the loop length bounds it)
                or (support and case.max_los is not None and ceiling < case.max_los + weaning_extension)
                or (not support and unsafe and case.max_los is not None and ceiling < case.max_los)
                or (rate and case.max_los is not None and ceiling < case.max_los)
                or (unresolved and ceiling < TARGET_LOS + cap)
            )
            if not keep:
                break
            extensions += 1
            ceiling += 1
    last = case.held(day)
    return Outcome(
        actual_los=day + 1,
        ceiling_extensions=extensions,
        held_days=held_days,
        on_vasoactive_support=last["vasoactive_support"],
        findings_unresolved_at_discharge=last["findings_unresolved"],
        aki_at_discharge=day < case.aki_until,
    )


# ---------------------------------------------------------------- the harness


def _norepinephrine(support_until: int) -> Order:
    order = Order(
        order_id="ORD-4132-NE",
        encounter_id="ENC-4132",
        patient_id="POP-4132",
        order_type=OrderType.MEDICATION,
        display_name="Norepinephrine 0.1ug/kg/min IV drip",
        ordered_datetime=ADMIT,
        status=OrderStatus.PLACED,
        route="IV",
    )
    if support_until < ALWAYS:
        order.status = OrderStatus.STOPPED
        order.end_datetime = hospital_day_start(ADMIT, support_until)
    return order


def _evening(day: int) -> datetime:
    return hospital_day_start(ADMIT, day) + timedelta(hours=20)


def _rate_course(rate_until: int) -> VentricularRateCourse:
    if rate_until == NEVER:
        return VentricularRateCourse(RATE_CONTROLLED_BPM, RATE_CONTROLLED_BPM, None, 1.0)
    if rate_until >= ALWAYS:
        return VentricularRateCourse(RATE_FAST_BPM, RATE_CONTROLLED_BPM, None, 1.0)
    # Fast up to the end of day rate_until - 1, controlled a day later (the end of day rate_until).
    return VentricularRateCourse(RATE_FAST_BPM, RATE_CONTROLLED_BPM, ADMIT + timedelta(days=rate_until), 24.0)


_NO_OP_PHASES = (
    "decay_dialysis_clearance",
    "_place_daily_lab_and_imaging_orders",
    "_update_diagnosis",
    "_apply_archetype_modifications",
    "_apply_antithrombotic_plan",
    "_escalate_treatment",
    "_wean_vasoactive_support",
    "_transition_ketoacidosis_to_subcutaneous",
    "stop_maintenance_iv_fluid",
    "_order_diet",
    "apply_vital_holds",
    "_apply_complications",
    "_escalate_airway_and_icu",
    "_hold_oral_intake",
    "_record_icu_support",
    "_update_ventilation",
    "_update_niv",
    "_assess_adl_at_discharge",
)


def _install(monkeypatch: pytest.MonkeyPatch, case: Case) -> None:
    """Pin every input of the decision for ``case`` (each name must exist: ``raising=True``)."""
    for name in _NO_OP_PHASES:
        monkeypatch.setattr(daily_loop, name, lambda *a, **k: None)
    monkeypatch.setattr(daily_loop, "_is_dvt_prophylaxis_planned", lambda *a, **k: False)
    monkeypatch.setattr(daily_loop, "_dies_today", lambda *a, **k: False)
    monkeypatch.setattr(daily_loop, "_advance_state", lambda stay, run, day: None)
    monkeypatch.setattr(daily_loop, "generate_mar", lambda *a, **k: [])

    def arrive(stay, run) -> None:  # type: ignore[no-untyped-def]
        if case.ventilation_until == NEVER:
            return
        until = None if case.ventilation_until >= ALWAYS else hospital_day_start(ADMIT, case.ventilation_until)
        if case.ventilation_device == "niv":
            run.oxygen.niv_start, run.oxygen.niv_end = ADMIT, until
        else:
            run.oxygen.ventilation_start, run.oxygen.ventilation_end = ADMIT, until

    def evening_labs(stay, run, day) -> int:  # type: ignore[no-untyped-def]
        if case.aki_until != NEVER:
            lab = load_aki_response_rules().creatinine_lab
            if day == 0:
                run.lab_results.append(OrderResult(ADMIT - timedelta(hours=1), lab_name=lab, value=CREATININE_BASELINE))
            value = CREATININE_AKI + CREATININE_DAILY_RISE * day if day < case.aki_until else CREATININE_BASELINE
            run.lab_results.append(OrderResult(_evening(day), lab_name=lab, value=value))
        if case.potassium_until != NEVER:
            value = POTASSIUM_HIGH if day < case.potassium_until else POTASSIUM_NORMAL
            run.lab_results.append(
                OrderResult(_evening(day), lab_name=load_aki_response_rules().potassium_lab, value=value)
            )
        return len(run.lab_results)

    def no_hyperkalemia_response(results, day_results, *, hold, last_day, **_) -> HyperkalemiaResponse:  # type: ignore[no-untyped-def]
        return HyperkalemiaResponse(hold=hold, last_day=last_day)

    def dialysis(aki, day_results, state, *, day, first_indication_day, last_session_day, **_) -> RenalReplacementStep:  # type: ignore[no-untyped-def]
        # A session is recent for discharge_defer_days days: the last one is held that long before
        # dialysis_until, so the reason is gone from dialysis_until on.
        defer = load_renal_replacement_rules().discharge_defer_days
        if case.dialysis_until != NEVER:
            assert case.dialysis_until >= defer, "a dialysis reason shorter than discharge_defer_days"
            if day <= case.dialysis_until - defer:
                last_session_day = day
        return RenalReplacementStep(first_indication_day, last_session_day)

    def evening_vitals(stay, run, day) -> None:  # type: ignore[no-untyped-def]
        temperature = FEVER_C if day < case.fever_until else AFEBRILE_C
        run.vitals.append(VitalSignRecord(recorded_datetime=_evening(day), temperature_celsius=temperature))

    monkeypatch.setattr(daily_loop, "_escalate_on_arrival", arrive)
    monkeypatch.setattr(daily_loop, "_result_labs", evening_labs)
    monkeypatch.setattr(daily_loop, "respond_to_hyperkalemia", no_hyperkalemia_response)
    monkeypatch.setattr(daily_loop, "renal_replacement_step", dialysis)
    monkeypatch.setattr(daily_loop, "_record_bedside_observations", evening_vitals)
    course = _rate_course(case.rate_until)
    monkeypatch.setattr(VentricularRateCourse, "build", classmethod(lambda cls, *a, **k: course))


def _protocol(state_based_discharge: bool) -> DiseaseProtocol:
    protocol = load_disease_protocol("atrial_fibrillation_rvr")
    assert protocol.ventricular_rate is not None
    return protocol.model_copy(update={"state_based_discharge": state_based_discharge, "complications": []})


def _observe(monkeypatch: pytest.MonkeyPatch, case: Case) -> Outcome:
    with monkeypatch.context() as patch:
        _install(patch, case)
        orders = [_norepinephrine(case.support_until)] if case.support_until != NEVER else []
        fired_counters.reset()
        result = daily_loop._run_daily_loop(
            _state(case.state_class),
            PatientProfile(patient_id="POP-4132", age=70, sex="M"),
            "atrial_fibrillation_rvr",
            _protocol(case.state_based_discharge),
            "smooth_recovery",
            None,
            orders,
            ADMIT,
            TARGET_LOS,
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            np.random.default_rng(4132),
            country_key=case.country,
            min_los=MIN_LOS,
            encounter_id="ENC-4132",
            max_los=case.max_los,
            master_seed=0,
        )
        counts = fired_counters.snapshot()
        fired_counters.reset()
    return Outcome(
        actual_los=result.actual_los,
        ceiling_extensions=counts.get("discharge.ceiling_extended", 0),
        held_days={name: counts.get(f"discharge.held.{name}", 0) for name in HELD},
        on_vasoactive_support=result.on_vasoactive_support,
        findings_unresolved_at_discharge=result.findings_unresolved_at_discharge,
        aki_at_discharge=result.aki_at_discharge,
    )


def _check(monkeypatch: pytest.MonkeyPatch, cases: Iterator[Case]) -> int:
    mismatches, checked = [], 0
    for case in cases:
        observed, expected = _observe(monkeypatch, case), _expected(case)
        checked += 1
        if observed != expected:
            mismatches.append(f"{case}\n    observed {observed}\n    expected {expected}")
    assert not mismatches, f"{len(mismatches)} of {checked} rows differ:\n" + "\n".join(mismatches)
    return checked


# ---------------------------------------------------------------- the tables


def test_state_classes_mean_what_the_table_says() -> None:
    for country in COUNTRIES:
        assert _check_discharge_ready(_state("ready"), TARGET_LOS, country)
        assert not is_unsafe_for_home(_state("ready"), None)
        assert not _check_discharge_ready(_state("not_ready"), TARGET_LOS, country)
        assert not is_unsafe_for_home(_state("not_ready"), None)
        assert not _check_discharge_ready(_state("unsafe"), TARGET_LOS, country)
        assert is_unsafe_for_home(_state("unsafe"), None)


def test_extension_caps_differ_so_the_table_tells_them_apart() -> None:
    rules = load_aki_response_rules()
    assert 0 < rules.max_extension_days < rules.fever_max_extension_days
    # The fever cap binds before the loop ends only with the longest max_los of the table.
    weaning_extension = load_vasoactive_weaning_rules().max_extension_days
    assert TARGET_LOS + rules.fever_max_extension_days < max(MAX_LOS_CASES, key=lambda m: m or 0) + weaning_extension


def test_finding_values_are_far_from_their_thresholds() -> None:
    rules = load_aki_response_rules()
    assert FEVER_C >= rules.fever_celsius > AFEBRILE_C
    assert CREATININE_AKI >= rules.ratio * CREATININE_BASELINE
    assert POTASSIUM_HIGH >= load_hyperkalemia_rules().treat_threshold_mmol_l > POTASSIUM_NORMAL
    spec = _protocol(True).ventricular_rate
    assert spec is not None and RATE_FAST_BPM >= spec.discharge_below_bpm > RATE_CONTROLLED_BPM


def _unresolved(kind: str, until: int) -> dict[str, int]:
    return {f"{name}_until": until for name in kind.split("+") if name != "none"}


@pytest.mark.parametrize("country", COUNTRIES)
@pytest.mark.parametrize("state_based_discharge", (True, False))
@pytest.mark.parametrize("max_los", MAX_LOS_CASES, ids=lambda m: f"max_los={m}")
def test_every_combination_of_reasons_held_for_the_whole_stay(
    monkeypatch: pytest.MonkeyPatch, country: str, state_based_discharge: bool, max_los: int | None
) -> None:
    """Each reason absent or present on every day, times the state class, the protocol's
    ``state_based_discharge``, ``max_los`` against the ceiling and the country's first release day."""

    def cases() -> Iterator[Case]:
        for state_class, ventilation, support, rate, unresolved in itertools.product(
            STATE_CLASSES, ("none", *VENTILATION_DEVICES), (NEVER, ALWAYS), (NEVER, ALWAYS), UNRESOLVED_KINDS
        ):
            yield Case(
                country,
                state_based_discharge,
                max_los,
                state_class,
                ventilation_until=NEVER if ventilation == "none" else ALWAYS,
                ventilation_device="ventilator" if ventilation == "none" else ventilation,
                support_until=support,
                rate_until=rate,
                **_unresolved(unresolved, ALWAYS),
            )

    assert _check(monkeypatch, cases()) == 3 * 3 * 2 * 2 * 6


@pytest.mark.parametrize("country", COUNTRIES)
@pytest.mark.parametrize("max_los", (None, TARGET_LOS + 2), ids=lambda m: f"max_los={m}")
def test_one_reason_that_clears_before_at_and_after_the_first_release_day(
    monkeypatch: pytest.MonkeyPatch, country: str, max_los: int | None
) -> None:
    """One reason held until a day before, at or after the first release day, or past the ceiling."""
    first = _first_release_day(country)
    clear_days = sorted({first - 1, first, first + 1, TARGET_LOS + 1})
    reasons = ("ventilator", "niv", "support", "rate", "fever", "aki", "potassium", "dialysis")

    def cases() -> Iterator[Case]:
        for state_class, reason, until in itertools.product(("ready", "unsafe"), reasons, clear_days):
            fields: dict = {}
            if reason in VENTILATION_DEVICES:
                fields = {"ventilation_until": until, "ventilation_device": reason}
            elif reason == "support":
                fields = {"support_until": until}
            elif reason == "rate":
                fields = {"rate_until": until}
            else:
                fields = _unresolved(reason, until)
            yield Case(country, True, max_los, state_class, **fields)

    assert _check(monkeypatch, cases()) == 2 * len(reasons) * len(clear_days)


# (case, actual_los, ceiling extensions), computed by hand from daily_loop.py with
# TARGET_LOS 6, MIN_LOS 3, max_extension_days 7 (vasoactive_weaning.yaml), the AKI cap 5 and the
# fever cap 10 (aki_response.yaml), discharge_defer_days 2 (renal_replacement.yaml). The loop runs
# max(target, max_los) + 7 days at most.
HAND_COMPUTED = [
    # Ready, nothing held: released on the first release day (day 3 in the US, day 5 in Japan).
    (Case("us", True, None, "ready"), 4, 0),
    (Case("japan", True, None, "ready"), 6, 0),
    # A protocol without state-based discharge stops at the sampled ceiling.
    (Case("us", False, None, "ready"), 6, 0),
    # Not ready: stops at the ceiling; unsafe extends up to max_los, never past it.
    (Case("us", True, None, "not_ready"), 6, 0),
    (Case("us", True, TARGET_LOS + 2, "unsafe"), 8, 2),
    (Case("us", True, TARGET_LOS - 2, "unsafe"), 6, 0),
    # Vasoactive support: up to max_los + 7 (also when max_los is below the target); no max_los: no extension.
    (Case("us", True, TARGET_LOS + 2, "ready", support_until=ALWAYS), 15, 9),
    (Case("us", True, TARGET_LOS - 2, "ready", support_until=ALWAYS), 11, 5),
    (Case("us", True, None, "ready", support_until=ALWAYS), 6, 0),
    # Uncontrolled rate: up to max_los; at or below the ceiling, or no max_los: stops at the ceiling.
    (Case("us", True, TARGET_LOS + 2, "ready", rate_until=ALWAYS), 8, 2),
    (Case("us", True, TARGET_LOS, "ready", rate_until=ALWAYS), 6, 0),
    (Case("us", True, None, "ready", rate_until=ALWAYS), 6, 0),
    # Unresolved findings: AKI up to target + 5; a fever up to target + 10, bounded by the 13-day loop.
    (Case("us", True, None, "ready", aki_until=ALWAYS), 11, 5),
    (Case("us", True, None, "ready", fever_until=ALWAYS), 13, 8),
    (Case("us", True, None, "ready", fever_until=ALWAYS, aki_until=ALWAYS), 13, 8),
    (Case("us", True, TARGET_LOS + 5, "ready", fever_until=ALWAYS), 16, 10),
    (Case("us", True, None, "ready", potassium_until=ALWAYS), 11, 5),
    (Case("us", True, None, "ready", dialysis_until=ALWAYS), 11, 5),
    # Ventilated (or on NIV): kept for the whole loop.
    (Case("us", True, None, "ready", ventilation_until=ALWAYS), 13, 8),
    (Case("us", True, TARGET_LOS + 2, "ready", ventilation_until=ALWAYS, ventilation_device="niv"), 15, 10),
    # A reason that clears: released on the day it is gone, not before the first release day.
    (Case("us", True, None, "ready", support_until=2), 4, 0),
    (Case("us", True, None, "ready", support_until=4), 5, 0),
    (Case("japan", True, None, "ready", rate_until=4), 6, 0),
    (Case("us", True, None, "ready", fever_until=7), 8, 2),
    (Case("us", True, None, "ready", aki_until=8), 9, 3),
    (Case("us", True, None, "ready", dialysis_until=5), 6, 0),
]


@pytest.mark.parametrize(("case", "actual_los", "extensions"), HAND_COMPUTED, ids=lambda v: None)
def test_hand_computed_rows(monkeypatch: pytest.MonkeyPatch, case: Case, actual_los: int, extensions: int) -> None:
    observed = _observe(monkeypatch, case)
    assert (observed.actual_los, observed.ceiling_extensions) == (actual_los, extensions), case
    assert observed == _expected(case), case
