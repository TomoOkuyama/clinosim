"""The contract between the complication action handlers and the stay (Issue #4183, AD-72).

A handler is a ``ComplicationActionHandler``: a kind, an ``order`` and two functions,
``applies(entry)`` over the triggered complication entry and ``run(event, ctx)``, and, when its
actions have a discharge consequence, a third, ``discharge_effects`` (Issue #4201). The
handlers do not import the simulator; the simulator passes a ``ComplicationActionContext``
that exposes exactly the capabilities the handlers use, implemented over the stay it runs.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from clinosim.seeding import text_seed
from clinosim.types.complication_discharge import ComplicationDischargeEffects, StayBleedHold
from clinosim.types.drug_safety import SafetySkipEntry
from clinosim.types.encounter import Order, OrderResult
from clinosim.types.patient import PatientProfile

OXYGEN_SUPPORT_NIV = "niv"
"""The ``kind`` of ``ComplicationActionContext.start_oxygen_support`` that starts non-invasive ventilation."""

TREATMENT_ORDER = 20
"""The ``order`` of the treatment / stop step (``treatment.py``; a handler since Issue #4185): after
the antibiotic, before the oxygen support, airway, ICU and AKI kinds."""


@dataclass(frozen=True)
class ComplicationActionEvent:
    """One triggered complication on one hospital day."""

    entry: dict[str, Any]
    """The complication entry of the disease protocol, the plain dict as authored."""
    onset: datetime
    """The onset time of the complication (noon of its hospital day)."""
    day: int
    """The hospital day of the onset (0 = the admission day)."""


class ComplicationActionContext(Protocol):
    """What a handler may read and do on the stay; the simulator implements it.

    The orders are the stay's live list: a second complication of the same day sees what
    the first one changed.
    """

    @property
    def orders(self) -> list[Order]:
        """The stay's orders so far (live)."""
        ...

    @property
    def intubated(self) -> bool:
        """Whether the patient is intubated now (also by a handler run earlier for this complication)."""
        ...

    def airway_escalation_allowed(self) -> bool:
        """Whether the airway may be secured (the patient has not decided against intubation)."""
        ...

    def start_oxygen_support(self, kind: str, at: datetime) -> None:
        """Start the oxygen support ``kind`` (``OXYGEN_SUPPORT_NIV``) from ``at``."""
        ...

    def secure_airway(self, at: datetime) -> None:
        """Intubate and ventilate from ``at``."""
        ...

    def trigger_icu(self, day: int) -> None:
        """Mark ``day`` as a day an ICU-transfer complication began; the first such day is the transfer day."""
        ...

    @property
    def encounter_id(self) -> str:
        """The stay's encounter id (order ids, seeds)."""
        ...

    @property
    def patient_id(self) -> str:
        """The patient's id (the ``patient_id`` of a new order)."""
        ...

    @property
    def country(self) -> str:
        """The stay's country key (``us``, ``japan``): the country slot of a protocol drug block."""
        ...

    @property
    def attending_id(self) -> str:
        """The attending physician's id (the ``ordered_by`` of a new order)."""
        ...

    def running(self, drug: str) -> bool:
        """Whether a placed order of ``drug`` (a drug id or name) exists among the stay's orders."""
        ...

    def running_medication_names(self) -> list[str]:
        """The names of the stay's medication orders whose drug still runs, in order placed."""
        ...

    def gate_medication_orders(self, orders: list[Order], at: datetime, accepted: list[str]) -> list[Order]:
        """The ``orders`` the stay's drug-safety gate accepts at ``at``, checked against the home
        medications and then ``accepted``; the orders are not added to the stay."""
        ...

    def decide_doses_at_placement(self, orders: list[Order]) -> None:
        """Decide the dose of each of ``orders`` as it is placed (Issues #4179, #4340): a minor's
        weight-based dose, else for an antibiotic the renal dose for its first dose, from the
        creatinine resulted by then, else the patient's home creatinine."""
        ...

    def chart(self, orders: list[Order], seed: int) -> None:
        """Chart today's doses of ``orders`` started today, as placed; the staff draw uses a generator
        of its own from ``seed``."""
        ...

    def still_running(self, drug: str) -> bool:
        """Whether the latest medication order of ``drug`` (a drug id or name) still runs: no later
        ``DISCONTINUE: <drug>`` marker stops it (unlike ``running``, which ignores the markers)."""
        ...

    @property
    def dvt_prophylaxis_planned(self) -> bool:
        """Whether the stay plans pharmacological VTE prophylaxis."""
        ...

    @property
    def protocol_drugs(self) -> dict[str, Any]:
        """The ``drugs`` blocks of the stay's disease protocol (empty when it has none)."""
        ...

    def log_safety_skip(self, entry: SafetySkipEntry) -> None:
        """Append ``entry`` to the patient's safety-skip log (the notes render it)."""
        ...

    @property
    def patient(self) -> PatientProfile:
        """The patient (age, conditions and home medications of a treatment's recurrence risk and gate)."""
        ...

    @property
    def admission_time(self) -> datetime:
        """The stay's admission time (the age at admission, the hospital day of a note)."""
        ...

    @property
    def lab_results(self) -> list[OrderResult]:
        """The stay's lab results so far (live)."""
        ...

    @property
    def active_complications(self) -> set[str]:
        """The names of the stay's active complications (live; those triggered today included)."""
        ...

    @property
    def principal_icd_code(self) -> str:
        """The principal diagnosis code of the stay's disease protocol (empty when it has none)."""
        ...

    def encounter_weight_kg(self) -> float:
        """The body weight (kg) charted on the encounter."""
        ...

    def creatinine_clearance(self, at: datetime) -> float | None:
        """The patient's Cockcroft-Gault creatinine clearance (mL/min) at ``at`` from the stay's results
        (``renal.renal_antibiotic_dose.creatinine_clearance``); ``None`` when none is known."""
        ...

    def gate_medication_orders_against(self, orders: list[Order], at: datetime, active: list[str]) -> list[Order]:
        """The ``orders`` the stay's drug-safety gate accepts at ``at``, checked against the drug names
        ``active`` only (the caller lists the home medications it counts); the orders are not added to
        the stay."""
        ...

    @property
    def bleed_hold(self) -> StayBleedHold | None:
        """The stay's hold of antithrombotics for an intracranial bleed, ``None`` without one (Issue
        #4457, ``complication_actions.classes_held_for_stay`` reads it)."""
        ...

    def record_bleed_hold(self, stop_action: str, at: datetime) -> None:
        """Record that the stop action ``stop_action`` took effect at ``at``: the stay's bleed hold
        when it is the first whose hold is kept at discharge
        (``complication_actions.record_stay_bleed_hold``)."""
        ...


class ComplicationDischargeContribution(Protocol):
    """A handler's part of the discharge consequences of the stay's complications (Issue #4201):
    computed once at discharge from the stay's ``orders`` (the kind's own markers and orders among
    them), the patient, the country, the discharge time, the admission weight, the drug names
    active at discharge and the stay's bleed hold (Issue #4457). Draws nothing."""

    def __call__(
        self,
        orders: list[Order],
        patient: PatientProfile,
        country: str,
        *,
        discharge_time: datetime | None,
        weight_kg: float | None,
        active_drugs: Sequence[str],
        bleed_hold: StayBleedHold | None,
    ) -> ComplicationDischargeEffects: ...


@dataclass(frozen=True)
class ComplicationActionHandler:
    """One kind of complication action, run for a triggered complication when ``applies(entry)``.

    ``discharge_effects`` is the kind's contribution to the discharge prescription
    (``complication_discharge_effects``), ``None`` for a kind with no discharge consequence."""

    kind: str
    order: int
    applies: Callable[[dict[str, Any]], bool]
    run: Callable[[ComplicationActionEvent, ComplicationActionContext], None]
    discharge_effects: ComplicationDischargeContribution | None = None


def complication_action_seed(kind: str, encounter_id: str, day: int, complication: str) -> int:
    """The named digest seed of a complication action kind's randomness (AD-72 point 3).

    A handler that draws builds its generator from this seed (``determinism.default_rng``), never
    from the stay's RNG; the salt names the kind, so a new kind adds no entry to ``seeding.py``.
    """
    return text_seed(f"complication-action:{kind}:{encounter_id}:{day}:{complication}")
