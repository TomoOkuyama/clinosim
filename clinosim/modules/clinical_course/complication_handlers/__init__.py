"""The complication action handler registry of ``clinical_course`` (Issue #4183, AD-72).

For every complication triggered on an inpatient day, the day loop
(``simulator/daily_loop.py::_apply_complications``) applies the state impact, the sustained
holds, the complication record and the lowered consciousness, and then runs
``run_complication_handlers``: every handler of ``COMPLICATION_ACTION_HANDLERS`` whose
``applies(entry)`` is true, in ``order``. The antibiotic is handler 10 (Issue #4182) and the
treatment or stop step handler 20 (``TREATMENT_ORDER``, Issue #4185), so every action kind is a
registry entry. The handlers act on the stay only through the ``ComplicationActionContext``
(``context.py``) the simulator passes.

A new action kind is one file here with its ``ComplicationActionHandler`` and one entry in
the list, at the ``order`` where it runs. A kind that draws a random number derives its seed
with ``context.complication_action_seed`` and never draws from the stay's RNG.
"""

from __future__ import annotations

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
