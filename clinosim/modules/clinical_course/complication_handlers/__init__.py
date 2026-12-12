"""Registry of the handlers that act on a triggered complication of an inpatient day (antibiotic,
treatment and stop orders, airway, ICU transfer and so on), run in a fixed order. It decides which
orders and events a complication adds to the generated stay.

The complication action handler registry of ``clinical_course`` (Issue #4183, AD-72).

For every complication triggered on an inpatient day, the day loop
(``simulator/daily_loop.py::_apply_complications``) applies the state impact, the sustained
holds, the complication record and the lowered consciousness, and then runs
``run_complication_handlers``: every handler of ``COMPLICATION_ACTION_HANDLERS`` whose
``applies(entry)`` is true, in ``order``. The antibiotic is handler 10 (Issue #4182) and the
treatment or stop step handler 20 (``TREATMENT_ORDER``, Issue #4185), so every action kind is a
registry entry. The handlers act on the stay only through the ``ComplicationActionContext``
(``context.py``) the simulator passes.

A new action kind is one file here with its ``ComplicationActionHandler`` and one entry in
the list, at the ``order`` where it runs. A kind whose actions carry over to the discharge
prescription also sets the handler's ``discharge_effects``: at discharge the simulator calls
``complication_discharge_effects``, which combines the contributions in ``order`` into the one
``ComplicationDischargeEffects`` value ``build_discharge_rx`` takes (Issue #4201). A kind that
draws a random number draws from the stay's RNG, through a method of the context (``chart``
makes the staff draw of its doses on the stay's stream).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from clinosim.modules.clinical_course.complication_handlers.airway import AIRWAY
from clinosim.modules.clinical_course.complication_handlers.aki_drug_cancellation import AKI_DRUG_CANCELLATION
from clinosim.modules.clinical_course.complication_handlers.antibiotic import ANTIBIOTIC
from clinosim.modules.clinical_course.complication_handlers.context import (
    ComplicationActionContext,
    ComplicationActionEvent,
    ComplicationActionHandler,
)
from clinosim.modules.clinical_course.complication_handlers.icu_transfer import ICU_TRANSFER
from clinosim.modules.clinical_course.complication_handlers.niv import NIV
from clinosim.modules.clinical_course.complication_handlers.treatment import TREATMENT
from clinosim.types.complication_discharge import ComplicationDischargeEffects, StayBleedHold
from clinosim.types.encounter import Order
from clinosim.types.patient import PatientProfile

COMPLICATION_ACTION_HANDLERS: tuple[ComplicationActionHandler, ...] = tuple(
    sorted((ANTIBIOTIC, TREATMENT, NIV, AIRWAY, ICU_TRANSFER, AKI_DRUG_CANCELLATION), key=lambda h: h.order)
)
"""The registered complication action handlers, in run order."""


def run_complication_handlers(event: ComplicationActionEvent, ctx: ComplicationActionContext) -> None:
    """Run, in ``order``, every handler that applies to the triggered complication ``event.entry``.

    Each ``applies`` is evaluated just before its handler would run, so a handler sees what the
    handlers before it did (the ICU transfer sees the intubation of the airway handler).
    """
    for handler in COMPLICATION_ACTION_HANDLERS:
        if handler.applies(event.entry):
            handler.run(event, ctx)


def complication_discharge_effects(
    orders: list[Order],
    patient: PatientProfile,
    country: str,
    *,
    discharge_time: datetime | None,
    weight_kg: float | None,
    active_drugs: Sequence[str],
    bleed_hold: StayBleedHold | None = None,
) -> ComplicationDischargeEffects:
    """The discharge consequences of the stay's complications (Issue #4201): the
    ``discharge_effects`` of every handler that has one, called in ``order`` with the stay's
    ``orders`` and combined (``ComplicationDischargeEffects.combined_with``). ``bleed_hold`` is the
    stay's hold of antithrombotics for an intracranial bleed (Issue #4457), which the stay records
    whether or not an order was there to hold. Draws nothing."""
    effects = ComplicationDischargeEffects()
    for handler in COMPLICATION_ACTION_HANDLERS:
        if handler.discharge_effects is not None:
            effects = effects.combined_with(
                handler.discharge_effects(
                    orders,
                    patient,
                    country,
                    discharge_time=discharge_time,
                    weight_kg=weight_kg,
                    active_drugs=active_drugs,
                    bleed_hold=bleed_hold,
                )
            )
    return effects
