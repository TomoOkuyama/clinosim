"""Decides whether a renally relevant drug is held for kidney function at admission, at discharge and
at an outpatient visit that re-evaluates the hold, using the drug label's limit for the country and
the patient's eGFR (estimated kidney filtration rate) or creatinine clearance. It sets which home
medications are held or continued in generated stays.

``reference_data/renal_medication_rules.yaml`` lists each renally relevant
drug (each has a label rule below) and names the reason
logged for a drug held at admission; the same list is the discharge
prescription's renal hold list (``simulator/discharge_rx.py::renal_hold_drugs``).
Whether a listed drug is held for renal function at admission, at discharge
and at the outpatient visit that re-evaluates a renal hold is
:func:`renal_list_hold`: the label's limit of the drug in the country, read
with the patient's eGFR or creatinine clearance at the decision as the label
states it (Issue #4548: never a CKD diagnosis code or the unitless renal
state), else no hold. No function draws a random number.

See Issue #2296, #3641, #4207, #4394.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.fired_counters import count

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


class SevereRenalImpairment(BaseModel):
    """``severe_renal_impairment`` of ``renal_medication_rules.yaml`` (Issue #4548)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Country -> the clearance (mL/min) read as severe renal impairment: held
    # when the rounded Cockcroft-Gault clearance is at or below it.
    max_crcl: dict[Literal["US", "JP"], int] = Field(default_factory=dict)
    # Country -> the drugs whose label rules them out in severe renal
    # impairment without naming a value.
    drugs: dict[Literal["US", "JP"], list[str]] = Field(default_factory=dict)


class RenalMedicationRules(BaseModel):
    """Schema of ``reference_data/renal_medication_rules.yaml`` (Issue #2956)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # The drugs (catalog id or name) with a renal rule below (Issue #4623: a
    # list, the former hold / reduce category decided nothing).
    renal_drugs: list[str] = Field(min_length=1)
    # The reason recorded when a listed drug is not ordered at admission
    # (display table: ``locale/shared/medication_hold_reasons.yaml``).
    admission_hold_reason: str = Field(min_length=1)
    # Issue #4548: drug -> country -> the label's eGFR limit (mL/min/1.73 m2):
    # held when the rounded eGFR is at or below it.
    withhold_max_egfr: dict[str, dict[Literal["US", "JP"], int]] = Field(default_factory=dict)
    # Issue #4394: drug -> country -> the label's clearance limit (mL/min): the
    # drug is held when the rounded Cockcroft-Gault clearance is at or below it.
    withhold_max_crcl: dict[str, dict[Literal["US", "JP"], int]] = Field(default_factory=dict)
    # Issue #4548: the drugs whose label rules them out in severe renal
    # impairment without a value, and the clearance read as severe.
    severe_renal_impairment: SevereRenalImpairment = Field(default_factory=SevereRenalImpairment)

    @model_validator(mode="after")
    def _rules_name_listed_drugs(self) -> RenalMedicationRules:
        severe = self.severe_renal_impairment
        tables: list[tuple[str, dict[str, Any]]] = [
            ("withhold_max_egfr", self.withhold_max_egfr),
            ("withhold_max_crcl", self.withhold_max_crcl),
            (
                "severe_renal_impairment",
                {
                    d: {c: severe.max_crcl.get(c, 0) for c, ds in severe.drugs.items() if d in ds}
                    for ds in severe.drugs.values()
                    for d in ds
                },
            ),
        ]
        seen: dict[tuple[str, str], str] = {}
        for key, table in tables:
            for drug, by_country in table.items():
                if drug not in self.renal_drugs:
                    raise ValueError(f"{key} names {drug!r}, not in renal_drugs")
                for country, limit in by_country.items():
                    if limit <= 0:
                        raise ValueError(f"{key} {drug!r} {country}: a limit is a positive value")
                    if (drug, country) in seen:
                        raise ValueError(f"{drug!r} {country}: a limit in both {seen[(drug, country)]} and {key}")
                    seen[(drug, country)] = key
        return self


def _load_renal_rule_data() -> dict[str, Any]:
    from clinosim.datafiles import load_validated_yaml

    return load_validated_yaml(_REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)


@cache
def load_renal_medication_rules() -> frozenset[str]:
    """The drug keys (catalog drug_id, ``codes.drugs.drug_key``) of the renal
    drug list of ``renal_medication_rules.yaml`` (Issue #2296; keyed by
    identity, #2377; a set since Issue #4623)."""
    from clinosim.codes.drugs import drug_key
    from clinosim.datafiles import load_validated_yaml

    data = load_validated_yaml(_REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)
    return frozenset(drug_key(str(k)) for k in (data.get("renal_drugs") or []))


@cache
def renal_admission_hold_reason() -> str:
    """The reason logged when a renal-list drug is held at admission
    (``renal_medication_rules.yaml``, Issue #3641)."""
    return str(_load_renal_rule_data()["admission_hold_reason"])


RenalMeasure = Literal["egfr", "crcl"]
"""The renal value a label states: the eGFR (mL/min/1.73 m2) or the
Cockcroft-Gault creatinine clearance (mL/min)."""


@cache
def _load_renal_hold_rules() -> dict[tuple[str, str], tuple[RenalMeasure, int, str]]:
    """(drug key, country) -> (measure, limit, counter suffix) from
    ``renal_medication_rules.yaml``: the label's eGFR limit, its clearance
    limit, or the clearance read as severe renal impairment for a label that
    names no value."""
    from clinosim.codes.drugs import drug_key
    from clinosim.datafiles import load_validated_yaml

    data = RenalMedicationRules.model_validate(
        load_validated_yaml(_REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)
    )
    rules: dict[tuple[str, str], tuple[RenalMeasure, int, str]] = {}
    sources: tuple[tuple[dict[str, dict[Literal["US", "JP"], int]], RenalMeasure, str], ...] = (
        (data.withhold_max_egfr, "egfr", "egfr"),
        (data.withhold_max_crcl, "crcl", "clearance"),
    )
    for table, measure, suffix in sources:
        for drug, by_country in table.items():
            for country, limit in by_country.items():
                rules[(drug_key(drug), country)] = (measure, int(limit), suffix)
    severe = data.severe_renal_impairment
    for country, drugs in severe.drugs.items():
        for drug in drugs:
            rules[(drug_key(drug), country)] = ("crcl", int(severe.max_crcl[country]), "severe_impairment")
    return rules


def renal_hold_limit(drug: str, country: str) -> tuple[RenalMeasure, int] | None:
    """The renal limit of the renal-list drug ``drug`` (a drug key) in
    ``country``: the measure its label states and the limit at or below which
    the rounded value holds it; ``None`` when the labels read give no renal
    withhold (Issues #4394, #4548)."""
    from clinosim.countries import country_code

    rule = _load_renal_hold_rules().get((drug, country_code(country)))
    return None if rule is None else (rule[0], rule[1])


def has_renal_list_hold(drug: str, country: str, value_of: Callable[[RenalMeasure], float | None]) -> bool:
    """Whether the renal-list drug ``drug`` (a drug key) is held for renal
    function in ``country`` at a decision whose patient's renal value is
    ``value_of(measure)`` (the eGFR or the Cockcroft-Gault clearance of the
    decision's creatinine, ``None`` when it cannot be computed). Issue #4548:
    the label's limit in the measure the label states (``withhold_max_egfr``,
    ``withhold_max_crcl``; a label naming no value for severe renal impairment
    reads ``severe_renal_impairment.max_crcl``) holds the drug at a rounded
    value at or below it; without a value the drug is not held (counted
    ``drug_safety.renal_hold.no_value``); a drug whose labels give no renal
    withhold is not held. No CKD diagnosis code and no unitless renal state is
    an input. Draws nothing."""
    from clinosim.countries import country_code

    rule = _load_renal_hold_rules().get((drug, country_code(country)))
    if rule is None:
        count("drug_safety.renal_hold.no_label_rule")
        return False
    measure, limit, suffix = rule
    value = value_of(measure)
    if value is None:
        count("drug_safety.renal_hold.no_value")
        return False
    count(f"drug_safety.renal_hold.{suffix}")
    return round(value) <= limit
