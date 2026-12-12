"""Builds the subcutaneous basal-insulin order that follows resolved diabetic ketoacidosis, at the
patient's home dose or else a weight-based start dose, with the first dose given before the
intravenous infusions end. It adds this order to the generated stay.

The subcutaneous basal-insulin order of a resolved diabetic ketoacidosis
(Issues #3450, #4186).

When ``ketoacidosis_resolution.ketoacidosis_transition_due`` says the stay
switches at the start of a hospital day, the protocol's basal entry of
``transition_to_subcutaneous`` is ordered at the patient's home dose, else at
the weight-based start dose (``order.entry_dose.resolve_entry_dose``). The
caller places the orders and ends the infusions
(``ketoacidosis_resolution.stop_ketoacidosis_infusions``) ``overlap_hours``
later. The first basal dose is given at the order time, before the infusions
end (Issue #4402: the consensus report's 1-2 h overlap of subcutaneous and
intravenous insulin), not at the order's daily slot; the next doses follow every
24 hours at that time (Issue #4440). Draws nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from clinosim.countries import country_code
from clinosim.fired_counters import count
from clinosim.locale.i18n import t
from clinosim.modules.metabolic.ketoacidosis_resolution import basal_regimen_entry
from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.order.entry_dose import resolve_entry_dose
from clinosim.types.encounter import Order


def ketoacidosis_subcutaneous_orders(
    protocol_drugs: dict[str, Any],
    *,
    country_key: str,
    encounter_id: str,
    patient_id: str,
    attending_id: str,
    day: int,
    day_start: datetime,
    home_meds: Iterable[Any],
    weight_kg: Callable[[], float],
) -> list[Order] | None:
    """The subcutaneous basal-insulin order(s) started at ``day_start`` of
    hospital day ``day``, first given at ``day_start`` (``administer_from`` with
    ``first_dose_at_start``, Issue #4402); ``None`` when the protocol lists no
    basal entry for ``country_key``. ``weight_kg`` is called only when the weight-based start
    dose is resolved (no home dose to resume). Draws nothing."""
    entry = basal_regimen_entry(protocol_drugs or {}, country_key)
    if entry is None:
        return None
    regimen = resolve_entry_dose(
        {**entry, "home_dose": "resume", "start_dose": {"rule": "basal_insulin"}}, home_meds, weight_kg
    )
    spec = {**entry, "dose": f"{regimen['dose']} {regimen['route']} {regimen['frequency']}".strip()}
    basal = protocol_medication_orders(
        spec,
        order_id=f"ORD-{encounter_id}-DKA-SC-D{day}",
        encounter_id=encounter_id,
        patient_id=patient_id,
        country=country_code(country_key),
        ordered_datetime=day_start,
        ordered_by=attending_id,
        urgency="urgent",
        order_set="",
    )
    for order in basal:
        order.drug_id = str(entry.get("drug_id") or "")
        order.clinical_intent = t("order_intent.ketoacidosis_sc_transition", "en", day=day)
        order.clinical_intent_ja = t("order_intent.ketoacidosis_sc_transition", "ja", day=day)
        # Issue #4402: the first dose at the transition, before the infusions
        # end, whatever the daily slot of the order's frequency.
        order.administer_from = day_start
        order.first_dose_at_start = True
    count("ketoacidosis.basal_first_dose.at_transition", len(basal))
    return basal
