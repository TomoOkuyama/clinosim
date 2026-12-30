"""Data types for what a stay's complications change at discharge (for example antithrombotic drugs held after a bleed).

The value is computed from the stay's orders and passed to the discharge prescription builder; it is not stored in
the CIF.

Computed by ``clinosim.modules.clinical_course.complication_handlers.complication_discharge_effects``
from the stay's orders (each complication action handler contributes its part, in registry
order) and passed unchanged to ``simulator/discharge_rx.py::build_discharge_rx``. Not stored in
CIF; it generates nothing.

Background: see Issue #4201 for the discussion behind this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

__all__ = ["ComplicationDischargeEffects", "StayBleedHold"]


@dataclass(frozen=True)
class StayBleedHold:
    """The stay's hold of antithrombotics for an intracranial bleed (Issue #4457), recorded once,
    by the first stop whose action keeps its hold at discharge (``complication_actions.yaml``
    ``stop_actions.<action>.discharge_hold``: the hemorrhagic transformation's
    ``hold_antithrombotics``), whether a complication or a course archetype's stop wrote it and
    whether or not a running order was there to hold. Not stored in CIF.

    Attributes:
        stop_action: the key of the stop action.
        at: the time the hold takes effect (the time of the action's stop markers).
        classes: the drug classes it holds (the action's ``classes``).
        discharge_reason: the ``order_intent`` phrase of the action's ``discharge_hold``.
    """

    stop_action: str
    hold_datetime: datetime
    classes: frozenset[str]
    discharge_reason: str


@dataclass(frozen=True)
class ComplicationDischargeEffects:
    """What the complications of a stay decide for its discharge prescription.

    Attributes:
        extra_specs: ``discharge_oral``-style entries the prescription adds (the
            anticoagulant a complication started, the rest of an oral antibiotic or PPI
            course; Issues #3864, #3896); they pass the same checks as the protocol's.
        excluded_classes: the drug classes a complication's stop action rules out at
            discharge (every systemic antibiotic once the inciting one was stopped for
            C. difficile colitis); such a drug is held and logged, except a
            ``from_complication`` entry.
        spared_classes: the classes of ``excluded_classes`` the stop action spares.
        held_anticoagulants: the home anticoagulants a complication held in hospital, in
            marker order; each gets an explicit discharge decision (Issue #3896).
        held_antithrombotics: the anticoagulants and antiplatelets a bleed held in hospital
            and that no order of the stay gives again (Issue #4294), in marker order: the stroke
            plan prescribes none at discharge, and each one that is not a home medication is
            logged as not restarted.
        discharge_held: ``(drug, reason phrase)`` of each drug of ``held_antithrombotics`` whose
            hold is kept at discharge (Issue #4337: an intracranial bleed's hold, the stop
            action's ``discharge_hold``), in marker order: a home medication among them is left off
            the discharge prescription and logged with the reason instead of being resumed.
        bleed_hold: the stay's hold of antithrombotics for an intracranial bleed (Issue #4457),
            ``None`` without one: the stroke plan prescribes no antithrombotic at discharge and a
            home medication of its classes is left off with its reason, even when no order was
            there to hold.
    """

    extra_specs: tuple[dict[str, Any], ...] = ()
    excluded_classes: frozenset[str] = frozenset()
    spared_classes: frozenset[str] = frozenset()
    held_anticoagulants: tuple[str, ...] = ()
    held_antithrombotics: tuple[str, ...] = ()
    discharge_held: tuple[tuple[str, str], ...] = ()
    bleed_hold: StayBleedHold | None = None

    def combined_with(self, other: ComplicationDischargeEffects) -> ComplicationDischargeEffects:
        """These effects followed by ``other``'s: the entries and held drugs of ``other``
        after these (a held drug already named is not repeated), the class sets united, the
        stay's bleed hold of these, else of ``other``."""
        return ComplicationDischargeEffects(
            extra_specs=self.extra_specs + other.extra_specs,
            excluded_classes=self.excluded_classes | other.excluded_classes,
            spared_classes=self.spared_classes | other.spared_classes,
            held_anticoagulants=self.held_anticoagulants
            + tuple(name for name in other.held_anticoagulants if name not in self.held_anticoagulants),
            held_antithrombotics=self.held_antithrombotics
            + tuple(name for name in other.held_antithrombotics if name not in self.held_antithrombotics),
            discharge_held=self.discharge_held
            + tuple(pair for pair in other.discharge_held if pair[0] not in {n for n, _ in self.discharge_held}),
            bleed_hold=self.bleed_hold or other.bleed_hold,
        )
