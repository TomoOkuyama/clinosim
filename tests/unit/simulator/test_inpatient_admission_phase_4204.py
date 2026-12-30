"""The admission phase of an inpatient stay is one function (Issue #4204).

``_admit`` runs everything ``_simulate_patient`` did before the daily loop
(severity and archetype, the physiological state, the encounter, department,
staff, ward and bed, LOS, admission orders and imaging, the co-disease orders,
home medications, the drug-safety gate, surgery, bedside procedures, the
differential) and returns a frozen ``_Admission``. ``_simulate_patient`` calls
it and hands its values to the daily loop with the stay's RNG where ``_admit``
left it, so the draws keep their order.
"""

from __future__ import annotations

import dataclasses
from datetime import date, datetime

import pytest

from clinosim import determinism
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_demographics
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.healthcare_system.loader import load_healthcare_config
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.population.engine import LifeEvent
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator import inpatient
from clinosim.types.config import SimulatorConfig
from clinosim.types.patient import PatientProfile
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

DISEASE = "bacterial_pneumonia"
EVENT_DATE = datetime(2026, 3, 9)


class _LoopReachedError(Exception):
    """Raised by the stubbed daily loop with the arguments it was called with."""

    def __init__(self, args: tuple, kwargs: dict) -> None:
        super().__init__("daily loop reached")
        self.args_ = args
        self.kwargs = kwargs


def admitted_patient() -> PatientProfile:
    demo = load_demographics("US")
    person = PersonRecord(
        person_id="POP-T4204",
        household_id="HH-T4204",
        age=74,
        sex="F",
        date_of_birth=date(1951, 4, 2),
        family_name=t("module_text.test_family", lang_for("US")),
        given_name=t("module_text.test_given", lang_for("US"), n=1),
    )
    return activate_patient(person, determinism.default_rng(3), demo)


def stay_inputs() -> dict:
    config = SimulatorConfig(random_seed=5, country="US")
    patient = admitted_patient()
    event = LifeEvent(
        person_id=patient.patient_id,
        event_type="forced",
        event_date=EVENT_DATE,
        severity=0.6,
        disease_id=DISEASE,
        requires_hospital=True,
        condition_type="known_disease",
    )
    return {
        "patient": patient,
        "event": event,
        "protocol": load_disease_protocol(DISEASE),
        "roster": generate_roster(config.hospital_scale, "US", determinism.default_rng(5)),
        "config": config,
    }


def test_the_admission_is_frozen() -> None:
    assert dataclasses.is_dataclass(inpatient._Admission)
    assert inpatient._Admission.__dataclass_params__.frozen  # type: ignore[attr-defined]


def test_the_daily_loop_starts_from_the_admission(monkeypatch: pytest.MonkeyPatch) -> None:
    inputs = stay_inputs()
    rng = determinism.default_rng(11)
    admission = inpatient._admit(
        inputs["patient"],
        inputs["event"],
        DISEASE,
        inputs["protocol"],
        inputs["roster"],
        inputs["config"],
        rng,
    )
    next_draw_after_admission = rng.random()

    def stub_loop(*args: object, **kwargs: object) -> None:
        raise _LoopReachedError(args, kwargs)

    monkeypatch.setattr(inpatient, "_run_daily_loop", stub_loop)
    inputs = stay_inputs()
    with pytest.raises(_LoopReachedError) as reached:
        inpatient._simulate_patient(
            inputs["patient"],
            inputs["event"],
            DISEASE,
            inputs["protocol"],
            load_healthcare_config("US"),
            inputs["roster"],
            inputs["config"],
            determinism.default_rng(11),
        )
    args, kwargs = reached.value.args_, reached.value.kwargs
    # The stay's RNG reaches the loop exactly where the admission left it.
    assert args[11].random() == next_draw_after_admission
    assert [o.order_id for o in args[6]] == [o.order_id for o in admission.admission_orders]
    assert args[4] == admission.archetype
    assert args[7] == admission.admission_datetime
    assert args[8] == admission.target_los
    assert kwargs["encounter_id"] == admission.encounter.encounter_id
    assert kwargs["department"] == admission.department
    assert kwargs["attending_id"] == admission.attending_id
    assert kwargs["severity"] == admission.severity
    assert kwargs["min_los"] == int(admission.los_cfg.get("min", 3))
    assert kwargs["imaging_seq_counter"] == admission.imaging_seq_counter
    assert kwargs["ed_start"] == (admission.ed_period[0] if admission.ed_period else None)
    assert kwargs["surgery"] == admission.surgery_pain
    assert [p.procedure_id for p in kwargs["prior_procedures"]] == [p.procedure_id for p in admission.procedures]
