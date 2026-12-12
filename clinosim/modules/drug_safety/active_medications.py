"""Builds the list of active medications (home medications plus running orders) against which the
drug-safety gate checks a candidate drug, replacing hand-built lists in the prescribing paths. It
decides which new prescriptions are blocked in the generated data.

The active-medication list the drug-safety gate checks a candidate against (Issue #4191).

One function replaces the hand-built "home medications plus running orders"
lists the prescribing paths passed to ``check_candidate_against_active``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any


def active_medications(
    patient: Any,
    running: Iterable[str] = (),
    *,
    exclude: Callable[[str], bool] | None = None,
) -> list[str]:
    """The drug names a candidate is checked against: the patient's home
    medications (an empty name dropped; ``exclude(name)`` true drops the name),
    then the ``running`` names, in that order. ``running`` is taken as given
    (the caller names its own running orders); no name is de-duplicated.

    Not a gate input, so not served by this function: the dedup key set of the
    discharge prescription and the hospitalization summary's medication list.
    """
    home = [
        m.drug_name
        for m in (patient.current_medications or [])
        if m.drug_name and not (exclude is not None and exclude(m.drug_name))
    ]
    return [*home, *running]
