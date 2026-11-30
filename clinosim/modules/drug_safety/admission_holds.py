"""The admission renal holds of the home medications (Issues #2296, #3641, #4207).

``reference_data/renal_medication_rules.yaml`` maps each renally relevant drug
to its admission action under renal impairment (``hold`` / ``reduce``) and
names the reason logged for a held drug; the same list is the discharge
prescription's renal hold list (``simulator/discharge_rx.py::renal_hold_drugs``).
:func:`metformin_admission_hold_threshold` is the renal-function threshold of
the metformin admission hold, from the ``hold_conditions`` of
``chronic_medications.yaml``. The simulator's home-medication orders
(``medication_pipeline._generate_home_medication_orders``) apply them. No
function draws a random number.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from clinosim.modules.drug_safety.hold_conditions import hold_conditions
from clinosim.modules.physiology.renal_thresholds import METFORMIN_ADMISSION_HOLD_THRESHOLD

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


def metformin_admission_hold_threshold() -> float:
    """Renal-function threshold for holding metformin on admission, from the
    Metformin ``hold_conditions`` entry of ``chronic_medications.yaml``
    (Issue #2296); the code constant is the fallback."""
    for rule in hold_conditions():
        if str(rule.get("drug", "")).lower() == "metformin" and rule.get("field") == "renal_function":
            return float(rule["threshold"])
    return METFORMIN_ADMISSION_HOLD_THRESHOLD


class RenalMedicationRules(BaseModel):
    """Schema of ``reference_data/renal_medication_rules.yaml`` (Issue #2956)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Drug (catalog id or name) -> admission action for renal impairment.
    renal_drugs: dict[str, Literal["hold", "reduce"]] = Field(min_length=1)
    # The reason recorded when a ``hold`` drug is not ordered at admission
    # (display table: ``locale/shared/medication_hold_reasons.yaml``).
    admission_hold_reason: str = Field(min_length=1)


@functools.cache
def renal_medication_rules() -> dict[str, str]:
    """Drug key (catalog drug_id, ``codes.drugs.drug_key``) -> admission action
    ("hold" / "reduce") for renal impairment, from
    ``renal_medication_rules.yaml`` (Issue #2296; keyed by identity, #2377)."""
    from clinosim.codes.drugs import drug_key
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(_REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)
    return {drug_key(str(k)): str(v) for k, v in (data.get("renal_drugs") or {}).items()}


@functools.cache
def renal_admission_hold_reason() -> str:
    """The reason logged when a renal ``hold`` drug is not ordered at admission
    (``renal_medication_rules.yaml``, Issue #3641)."""
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(_REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)
    return str(data["admission_hold_reason"])
