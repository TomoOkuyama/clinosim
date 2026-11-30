"""The complication action handler registry of ``clinical_course`` (Issue #4183, AD-72).

For every complication triggered on an inpatient day, the day loop
(``simulator/daily_loop.py::_apply_complications``) applies the state impact, the sustained
holds, the complication record and the lowered consciousness, starts the complication's
antibiotic and its treatment or stop (orders 10 and 20, still called directly), and then runs
``run_complication_handlers``: every handler of ``COMPLICATION_ACTION_HANDLERS`` whose
``applies(entry)`` is true, in ``order``. Since Issue #4182 the antibiotic is handler 10: the day
loop runs the handlers below ``TREATMENT_ORDER``, then the treatment or stop step (20, still called
directly), then the handlers after it. The handlers act on the stay only through the
``ComplicationActionContext`` (``context.py``) the simulator passes.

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

COMPLICATION_ACTION_HANDLERS: tuple[ComplicationActionHandler, ...] = tuple(
    sorted((ANTIBIOTIC, NIV, AIRWAY, ICU_TRANSFER, AKI_DRUG_CANCELLATION), key=lambda h: h.order)
)
"""The registered complication action handlers, in run order."""


def run_complication_handlers(
    event: ComplicationActionEvent,
    ctx: ComplicationActionContext,
    *,
    before: int | None = None,
    after: int | None = None,
) -> None:
    """Run, in ``order``, every handler that applies to the triggered complication ``event.entry``.

    Each ``applies`` is evaluated just before its handler would run, so a handler sees what the
    handlers before it did (the ICU transfer sees the intubation of the airway handler). With
    ``before`` / ``after``, only the handlers whose ``order`` is below ``before`` / above ``after``
    run (the day loop passes ``TREATMENT_ORDER`` around its direct treatment / stop call).
    """
    for handler in COMPLICATION_ACTION_HANDLERS:
        if before is not None and handler.order >= before:
            continue
        if after is not None and handler.order <= after:
            continue
        if handler.applies(event.entry):
            handler.run(event, ctx)
