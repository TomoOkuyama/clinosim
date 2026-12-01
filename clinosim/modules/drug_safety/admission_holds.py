"""The admission renal holds of the home medications (Issues #2296, #3641, #4207).

``reference_data/renal_medication_rules.yaml`` maps each renally relevant drug
to its admission action under renal impairment (``hold`` / ``reduce``) and
names the reason logged for a held drug; the same list is the discharge
prescription's renal hold list (``simulator/discharge_rx.py::renal_hold_drugs``).
:func:`metformin_admission_hold_threshold` is the renal-function threshold of
the metformin admission hold, from the ``hold_conditions`` of
``chronic_medications.yaml``. The simulator's home-medication orders
(``medication_pipeline._generate_home_medication_orders``) apply them. Whether
a listed drug is held for renal function at admission, at discharge and at the
outpatient visit that re-evaluates a renal hold is :func:`renal_list_hold`
(Issue #4394): the label's creatinine-clearance limit of the drug in the
country, else the renal state rule for a label that names no clearance, else
no hold. No function draws a random number.
"""

from __future__ import annotations

import functools
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.fired_counters import count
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
    # Issue #4394: drug -> country -> the label's clearance limit (mL/min): the
    # drug is held when the rounded Cockcroft-Gault clearance is at or below it.
    withhold_max_crcl: dict[str, dict[Literal["US", "JP"], int]] = Field(default_factory=dict)
    # Issue #4394: country -> the drugs whose label rules them out in severe
    # renal impairment without a clearance (the renal state rule).
    renal_state_rule: dict[Literal["US", "JP"], list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _rules_name_listed_drugs(self) -> RenalMedicationRules:
        for drug, limits in self.withhold_max_crcl.items():
            if drug not in self.renal_drugs:
                raise ValueError(f"withhold_max_crcl names {drug!r}, not in renal_drugs")
            if any(limit <= 0 for limit in limits.values()):
                raise ValueError(f"withhold_max_crcl {drug!r}: a limit is a positive clearance")
        for country, drugs in self.renal_state_rule.items():
            for drug in drugs:
                if drug not in self.renal_drugs:
                    raise ValueError(f"renal_state_rule {country} names {drug!r}, not in renal_drugs")
                if country in self.withhold_max_crcl.get(drug, {}):
                    raise ValueError(f"{drug!r} {country}: a clearance limit and the renal state rule")
        return self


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


@functools.cache
def _renal_hold_rules() -> tuple[dict[tuple[str, str], int], frozenset[tuple[str, str]]]:
    """(drug key, country) -> clearance limit, and the (drug key, country)
    pairs of the renal state rule, from ``renal_medication_rules.yaml``."""
    from clinosim.codes.drugs import drug_key
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(_REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)
    limits = {
        (drug_key(str(drug)), str(country)): int(limit)
        for drug, by_country in (data.get("withhold_max_crcl") or {}).items()
        for country, limit in by_country.items()
    }
    state = frozenset(
        (drug_key(str(drug)), str(country))
        for country, drugs in (data.get("renal_state_rule") or {}).items()
        for drug in drugs
    )
    return limits, state


def renal_withhold_max_crcl(drug: str, country: str) -> int | None:
    """The label's clearance limit (mL/min) of the renal-list drug ``drug`` (a
    drug key) in ``country``: held at a rounded clearance at or below it;
    ``None`` when the label read names no clearance (Issue #4394)."""
    from clinosim.countries import country_code

    return _renal_hold_rules()[0].get((drug, country_code(country)))


def renal_list_hold(drug: str, country: str, crcl: float | None, *, impaired: bool) -> bool:
    """Whether the renal-list drug ``drug`` (a drug key) is held for renal
    function in ``country`` at a decision whose Cockcroft-Gault clearance is
    ``crcl`` (mL/min; ``None`` without a creatinine or weight) and whose renal
    state rule holds (``impaired``: discharge and visit, the renal function
    below ``DISCHARGE_RENAL_HOLD_THRESHOLD``; admission, a ``hold`` drug under
    renal impairment). Issue #4394: a drug whose label names a clearance
    (``withhold_max_crcl``) is held when the rounded clearance is at or below
    it, the renal state rule deciding only without a clearance; a drug whose
    label rules it out in severe renal impairment without a clearance
    (``renal_state_rule``) follows the renal state rule; any other drug is not
    held. Draws nothing."""
    from clinosim.countries import country_code

    limits, state = _renal_hold_rules()
    code = country_code(country)
    limit = limits.get((drug, code))
    if limit is not None:
        if crcl is None:
            count("drug_safety.renal_hold.clearance_fallback")
            return impaired
        count("drug_safety.renal_hold.clearance")
        return round(crcl) <= limit
    if (drug, code) in state:
        count("drug_safety.renal_hold.state_rule")
        return impaired
    count("drug_safety.renal_hold.no_label_rule")
    return False
