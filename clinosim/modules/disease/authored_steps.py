"""Finds the day that the authored steps of a course archetype reach, which is the single source for
the stay length and the discharge-release gate. It sets the length of stay of generated inpatients.

It makes a stay last long enough for the steps a course archetype authors, and keeps an early
release from cutting one short (Issues #4551, #4633).
"""

from __future__ import annotations

from clinosim.modules.disease.protocol import DiseaseProtocol


def authored_step_los_floor(protocol: DiseaseProtocol, archetype: str) -> int | None:
    """The shortest stay that reaches the archetype's last authored step (Issue #4551).

    Also the earliest day the state-based early release may open (Issue #4633).

    The step days are the ``day_N`` keys of the archetype's ``treatment_modifications`` and
    ``order_modifications`` in the disease YAML, whatever the archetype is called; the stay runs two
    days past the latest one so a step jittered a day late still fires. ``None`` when the archetype
    authors no step.
    """
    arc_data = (protocol.course_archetypes or {}).get(archetype) or {}
    step_days = [
        int(key.split("_")[1])
        for block in ("treatment_modifications", "order_modifications")
        for key in (arc_data.get(block) or {})
        if key.startswith("day_")
    ]
    return max(step_days) + 2 if step_days else None
