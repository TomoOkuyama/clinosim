"""The ``hold_conditions`` of ``locale/shared/chronic_medications.yaml``
(Issue #4207): the per-drug hold parameters of the chronic regimen table, read
by the admission metformin threshold (``admission_holds``) and the vital-sign
dose holds (``vital_holds``). The table itself stays in the locale: it is the
chronic regimen, not only its holds. Draws nothing.
"""

from __future__ import annotations

import functools


@functools.cache
def hold_conditions() -> tuple[dict, ...]:
    """Every ``hold_conditions`` entry of ``chronic_medications.yaml``, in file order."""
    from clinosim.locale.loader import load_chronic_medications

    rules: list[dict] = []
    for block in load_chronic_medications().values():
        if isinstance(block, dict):
            rules.extend(r for r in block.get("hold_conditions") or [] if isinstance(r, dict))
    return tuple(rules)
