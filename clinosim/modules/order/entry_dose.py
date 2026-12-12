"""Resolves the dose of a protocol drug entry for the discharge prescription and the ketoacidosis
transition: the home regimen resumed, else a start dose, else the entry's own fields. It is
deterministic and sets the doses of those prescriptions.

The dose of a protocol drug entry (Issues #3461, #3462, #4186).

One resolver shared by the discharge prescription (``discharge_oral`` entries)
and the ketoacidosis subcutaneous transition (the ``transition_to_subcutaneous``
basal entry): the home regimen resumed, else a start dose, else the entry's own
fields. Deterministic; draws nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from clinosim.codes.drugs import drug_key
from clinosim.modules.order.insulin_initiation import basal_insulin_start_dose

__all__ = ["resolve_entry_dose"]


def resolve_entry_dose(
    spec: dict[str, Any],
    home_meds: Iterable[Any],
    weight_kg: Callable[[], float],
) -> dict[str, str]:
    """The ``dose`` / ``route`` / ``frequency`` of a protocol drug entry
    (Issues #3461, #3462).

    An entry with ``home_dose: resume`` continues the regimen of the patient's
    home medication of the same drug (``drug_key``) when it has a recorded
    dose. Otherwise an entry's ``start_dose`` (a structured dose, or the
    weight-based basal-insulin rule of ``insulin_initiation.yaml``) is started;
    ``weight_kg`` is called only for that rule. An entry with neither keeps its
    own fields. Draws nothing.
    """
    own = {
        "dose": str(spec.get("dose", "") or ""),
        "route": str(spec.get("route", "PO")),
        "frequency": str(spec.get("frequency", "") or ""),
    }
    start = spec.get("start_dose")
    if not start:
        return own
    if spec.get("home_dose") == "resume":
        wanted = drug_key(str(spec.get("drug_id") or spec.get("drug") or ""))
        for med in home_meds:
            if med.dose and drug_key(med.drug_name) == wanted:
                return {"dose": med.dose, "route": med.route or own["route"], "frequency": med.frequency}
    if "rule" in start:
        return basal_insulin_start_dose(weight_kg())
    return {
        "dose": str(start["dose"]),
        "route": str(start.get("route") or own["route"]),
        "frequency": str(start.get("frequency") or own["frequency"]),
    }
