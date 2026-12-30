"""Decides whether a scheduled dose on the medication administration record (MAR) is held, by running
the hold checks in a fixed order; the reason recorded is the last applying check. It sets which
doses are marked as held and why in the generated MAR.

The inpatient MAR (``modules/order/mar.py::generate_mar``) asks
one function, :func:`mar_hold_reason`, whether a scheduled dose is held. The
checks run in a fixed order and each one that applies counts
``mar_hold.<kind>`` and replaces the reason of the ones before it, so the
reason recorded is that of the last applying check:

1. ``vasoactive`` — a vasopressor / inotrope infusion runs at the dose and the
   drug is in the held classes (the rule is :func:`vasoactive_hold.vasoactive_hold_reason`,
   passed in by the caller as ``MarHolds.vasoactive_rule``);
2. ``sodium`` — a thiazide while the latest sodium before the dose is below the
   level of ``low_sodium_hold.yaml`` (Issue #5346); the reason is that sodium;
3. ``potassium`` — a hyperkalemia hold: a ``hold_classes`` drug from the
   potassium result on, a ``hold_while_high_classes`` drug while the latest
   potassium is high, a ``potassium_supplement_hold`` drug while the latest
   potassium is at or above its lower level or none has resulted (Issue
   #4758); the reason is the latest potassium before the dose;
4. ``aki`` — the creatinine meets the AKI definition at the dose;
5. ``lactate`` — metformin while the latest lactate is high.

:class:`MarHolds` is the stay's hold state, built once per ``generate_mar``
call from its own arguments. Which checks can apply to a drug
(:func:`mar_hold_flags`) depends only on the drug and on which hold sources are
present, so the caller evaluates it once per order; the time conditions are
evaluated per dose. No check draws a random number.

See Issue #4135.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from clinosim.fired_counters import count
from clinosim.modules.drug_safety.hyperkalemia import (
    PotassiumHold,
    holds_for_hyperkalemia,
    holds_potassium_supplement,
    holds_while_hyperkalemic,
)
from clinosim.modules.drug_safety.sodium_hold import SodiumCourse, holds_for_low_sodium

if TYPE_CHECKING:
    from clinosim.modules.renal.aki_response import AkiCourse, LactateCourse

Infusions = tuple[tuple[datetime, datetime | None], ...]
"""``(start, end)`` of each vasopressor / inotrope infusion (``None`` = still running)."""

VasoactiveHoldRule = Callable[[str, datetime, Infusions], "str | None"]
"""``(drug, scheduled, infusions) -> reason | None``: the vasoactive hold rule."""


@dataclass(frozen=True)
class MarHolds:
    """The hold state one ``generate_mar`` call charts against.

    ``infusions``: the vasoactive infusions of the call's own order list;
    ``vasoactive_rule``: the rule that judges a dose against them (``None``:
    no vasoactive check); ``potassium`` / ``aki`` / ``lactate`` / ``sodium``: the
    stay's hyperkalemia hold, creatinine course, lactate course and sodium course
    (``None``: the check does not run).
    """

    infusions: Infusions = ()
    vasoactive_rule: VasoactiveHoldRule | None = None
    potassium: PotassiumHold | None = None
    aki: AkiCourse | None = None
    lactate: LactateCourse | None = None
    sodium: SodiumCourse | None = None


@dataclass(frozen=True)
class MarHoldFlags:
    """Which of the time-conditioned checks can hold one drug."""

    potassium: bool = False
    potassium_while_high: bool = False
    potassium_supplement: bool = False
    aki: bool = False
    lactate: bool = False
    sodium: bool = False


def mar_hold_flags(drug: str, holds: MarHolds) -> MarHoldFlags:
    """The checks that can hold ``drug`` (catalog id, name or order string),
    given which hold sources ``holds`` carries."""
    from clinosim.modules.renal.aki_response import holds_for_aki, holds_for_lactate

    return MarHoldFlags(
        potassium=holds.potassium is not None and holds_for_hyperkalemia(drug),
        potassium_while_high=holds.potassium is not None and holds_while_hyperkalemic(drug),
        potassium_supplement=holds.potassium is not None and holds_potassium_supplement(drug),
        aki=holds.aki is not None and holds_for_aki(drug),
        lactate=holds.lactate is not None and holds_for_lactate(drug),
        sodium=holds.sodium is not None and holds_for_low_sodium(drug),
    )


def mar_hold_reason(drug: str, scheduled: datetime, holds: MarHolds, flags: MarHoldFlags | None = None) -> str | None:
    """The hold reason of a dose of ``drug`` scheduled at ``scheduled``, or
    None when it is given: the reason of the last applying check, in the order
    vasoactive, sodium, potassium, AKI, lactate. Each applying check counts
    ``mar_hold.<kind>``.

    ``flags``: :func:`mar_hold_flags` of the order, when the caller evaluated
    it once for the order (``generate_mar`` takes it from the drug as ordered,
    before a renal dose adjustment rewrites the order's name); computed from
    ``drug`` when omitted.
    """
    if flags is None:
        flags = mar_hold_flags(drug, holds)
    reason: str | None = None
    if holds.vasoactive_rule is not None:
        vasoactive = holds.vasoactive_rule(drug, scheduled, holds.infusions)
        if vasoactive:
            count("mar_hold.vasoactive")
            reason = vasoactive
    if flags.sodium and holds.sodium is not None:
        low_sodium = holds.sodium.reason_at(scheduled)
        if low_sodium is not None:
            count("mar_hold.sodium")
            reason = low_sodium
    potassium = holds.potassium
    # The reason names the potassium the hold rests on: the triggering value for a
    # drug held to discharge (Issue #4764), the latest value for one held only
    # while the potassium stays high.
    if potassium is not None and flags.potassium and potassium.holds_from(scheduled):
        count("mar_hold.potassium")
        reason = potassium.reason
    elif potassium is not None and flags.potassium_while_high and potassium.is_high_at(scheduled):
        count("mar_hold.potassium")
        reason = potassium.reason_at(scheduled)
    if potassium is not None and flags.potassium_supplement:
        supplement = potassium.supplement_reason_at(scheduled)
        if supplement is not None:
            count("mar_hold.potassium")
            reason = supplement
    if flags.aki and holds.aki is not None and holds.aki.is_active_at(scheduled):
        from clinosim.modules.renal.aki_response import load_aki_response_rules

        count("mar_hold.aki")
        reason = load_aki_response_rules().reason
    if flags.lactate and holds.lactate is not None and holds.lactate.is_active_at(scheduled):
        from clinosim.modules.renal.aki_response import load_aki_response_rules

        count("mar_hold.lactate")
        reason = load_aki_response_rules().lactate_hold.reason
    return reason
