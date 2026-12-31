"""Pydantic models of the drug-safety reference YAML (configuration spec:
module reference YAML is validated at load by an ``extra="forbid"`` model).

Cross-references are checked at load: drug classes and drug ids exist in the
drug catalog, rule ids are unique, and the reconciliation list names rules.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from clinosim.country_profile import supported_countries

# The severities a rule may assert ("allowed" is the verdict of no rule).
_RuleSeverity = Literal["minor", "moderate", "major", "contraindicated"]


def _catalog_classes() -> set[str]:
    from clinosim.codes.drugs import all_drug_ids, drug_classes

    return {c for d in all_drug_ids() for c in drug_classes(d)}


def _check_class(name: str) -> str:
    if name not in _catalog_classes():
        raise ValueError(f"drug class {name!r} is not a class of any catalog drug")
    return name


def _unique_ids(rules: list) -> list:
    ids = [r.id for r in rules]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise ValueError(f"duplicate rule ids: {dup}")
    return rules


class _Rationale(BaseModel):
    model_config = ConfigDict(extra="forbid")
    en: str = Field(min_length=1)
    ja: str = Field(min_length=1)


class _ExemptPair(BaseModel):
    """A pair of classes a rule does not apply to (Issue #3003): the drug on
    the rule's ``lhs`` side belongs to ``lhs`` and the other to ``rhs``."""

    model_config = ConfigDict(extra="forbid")
    lhs: str
    rhs: str
    source: str = Field(min_length=1)

    _classes = field_validator("lhs", "rhs")(classmethod(lambda cls, v: _check_class(v)))


class _YieldStop(BaseModel):
    """How the stay stops the drug of a rule's other side when the kept side starts
    (Issue #4249): the ``order_intent`` phrase of the stop marker (``{day}``, ``{drug}``:
    the started drug) and the ``safety_text`` phrase of its reason (``{drug}``)."""

    model_config = ConfigDict(extra="forbid")
    intent: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class _InteractionRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    lhs: str
    rhs: str
    severity: _RuleSeverity
    rationale: _Rationale
    source: str = Field(min_length=1)
    substitution_hint: str | None = None
    exempt: list[_ExemptPair] = []
    # Issue #4249 (formerly ``discharge_reconciliation_keeps``, Issue #3923): the side
    # (``lhs`` or ``rhs``) every path keeps when the pair meets; the other side leaves.
    keeps: str | None = None
    yield_stop: _YieldStop | None = None

    _classes = field_validator("lhs", "rhs")(classmethod(lambda cls, v: _check_class(v)))

    @model_validator(mode="after")
    def _keeps_one_side(self) -> _InteractionRule:
        if self.keeps is not None and self.keeps not in {self.lhs, self.rhs}:
            raise ValueError(f"rule {self.id!r}: keeps {self.keeps!r} is neither side of the rule")
        if self.keeps is not None and self.lhs == self.rhs:
            raise ValueError(f"rule {self.id!r}: keeps names a class both sides share")
        if self.yield_stop is not None and self.keeps is None:
            raise ValueError(f"rule {self.id!r}: yield_stop needs keeps")
        return self


class _TripleTherapyPlan(BaseModel):
    """Antithrombotic plan when a patient on an anticoagulant leaves on DAPT after ACS."""

    model_config = ConfigDict(extra="forbid")
    aspirin_days: StrictInt = Field(ge=1)
    p2y12_with_oac: str
    p2y12_dose: str = Field(min_length=1)
    # Issue #3234: the in-stay side of the plan (medication_pipeline gate).
    p2y12_order_dose: str = Field(min_length=1)
    p2y12_order_frequency: str = Field(min_length=1)
    replaces_rules: list[str] = Field(min_length=1)
    rationale: _Rationale

    @field_validator("p2y12_with_oac")
    @classmethod
    def _catalog_drug(cls, v: str) -> str:
        from clinosim.codes.drugs import get_drug

        if get_drug(v) is None:
            raise ValueError(f"p2y12_with_oac {v!r} is not in the drug catalog")
        return v


class ContraindicationsFile(BaseModel):
    """Shape of ``contraindications.yaml``."""

    model_config = ConfigDict(extra="forbid")
    rules: list[_InteractionRule] = Field(min_length=1)
    discharge_reconciliation_rules: list[str] = []
    # Issue #4284: reconciled rules whose discharge reconciliation keeps the agent the patient takes.
    discharge_reconciliation_keeps_taken: list[str] = []
    triple_therapy_after_acs: _TripleTherapyPlan

    _ids = field_validator("rules")(classmethod(lambda cls, v: _unique_ids(v)))

    @model_validator(mode="after")
    def _reconciliation_names_rules(self) -> ContraindicationsFile:
        ids = {r.id for r in self.rules}
        unknown = sorted(set(self.discharge_reconciliation_rules) - ids)
        if unknown:
            raise ValueError(f"discharge_reconciliation_rules names no rule: {unknown}")
        unknown = sorted(set(self.discharge_reconciliation_keeps_taken) - set(self.discharge_reconciliation_rules))
        if unknown:
            raise ValueError(f"discharge_reconciliation_keeps_taken names no reconciled rule: {unknown}")
        unknown = sorted(set(self.triple_therapy_after_acs.replaces_rules) - ids)
        if unknown:
            raise ValueError(f"triple_therapy_after_acs.replaces_rules names no rule: {unknown}")
        return self


class _DiseasePredicate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    icd_prefix: list[str] = Field(min_length=1)
    stage_in: list[str] = []


class _DiseaseRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    disease_predicate: _DiseasePredicate
    drug_class: str
    severity: _RuleSeverity
    rationale: _Rationale
    # Issue #3283: the condition the rule is about, named in the skip record
    # and the notes ("Ibuprofen avoided because of heart failure").
    condition: _Rationale
    source: str = Field(min_length=1)
    substitution_hint: str | None = None
    # Issue #3234: classes the rule does not fire on (aspirin, an NSAID by
    # class, given as an antiplatelet).
    exclude_classes: list[str] = []

    _class = field_validator("drug_class")(classmethod(lambda cls, v: _check_class(v)))
    _excluded = field_validator("exclude_classes")(classmethod(lambda cls, v: [_check_class(c) for c in v]))


class DiseaseContraindicationsFile(BaseModel):
    """Shape of ``disease_contraindications.yaml``."""

    model_config = ConfigDict(extra="forbid")
    rules: list[_DiseaseRule] = Field(min_length=1)

    _ids = field_validator("rules")(classmethod(lambda cls, v: _unique_ids(v)))


class _DemographicRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    drug_names: list[str] = Field(min_length=1)
    severity: _RuleSeverity
    rationale: _Rationale
    source: str = Field(min_length=1)
    min_age: StrictInt | None = Field(default=None, ge=0)
    sex: Literal["M", "F"] | None = None
    exception_indications: list[str] = []

    @model_validator(mode="after")
    def _gates_something(self) -> _DemographicRule:
        if self.min_age is None and self.sex is None:
            raise ValueError(f"demographic rule {self.id!r} gates neither age nor sex")
        return self


class DemographicGatesFile(BaseModel):
    """Shape of ``demographic_gates.yaml``."""

    model_config = ConfigDict(extra="forbid")
    rules: list[_DemographicRule] = Field(min_length=1)

    _ids = field_validator("rules")(classmethod(lambda cls, v: _unique_ids(v)))


class _Alternative(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drug_id: str
    default_dose: str = Field(min_length=1)
    default_frequency: str = Field(min_length=1)
    default_route: str = Field(min_length=1)

    @field_validator("default_frequency")
    @classmethod
    def _written_as_its_label(cls, value: str) -> str:
        from clinosim.codes.frequency import validate_yaml_frequency_label

        validate_yaml_frequency_label(value, source="drug_substitution.yaml")
        return value

    @field_validator("drug_id")
    @classmethod
    def _catalog_drug(cls, v: str) -> str:
        from clinosim.codes.drugs import get_drug

        if get_drug(v) is None:
            raise ValueError(f"drug_id {v!r} is not in the drug catalog")
        return v


class _Indication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1)
    alternatives: list[_Alternative] = Field(min_length=1)
    # Issue #3234: candidates of these classes get no alternative from this
    # pool (an analgesic never stands in for an antiplatelet).
    not_for_classes: list[str] = []

    _excluded = field_validator("not_for_classes")(classmethod(lambda cls, v: [_check_class(c) for c in v]))


class DrugSubstitutionFile(BaseModel):
    """Shape of ``drug_substitution.yaml``."""

    model_config = ConfigDict(extra="forbid")
    indications: dict[str, _Indication] = Field(min_length=1)


def _medication_allergen_codes() -> set[str]:
    from clinosim.modules.allergy.engine import load_allergens

    return {str(e["allergen_code"]) for e in load_allergens().get("medication", [])}


class _AllergyRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    allergen_code: str
    drug_classes: list[str] = Field(min_length=1)
    exclude_classes: list[str] = []
    severity: _RuleSeverity
    rationale: _Rationale
    source: str = Field(min_length=1)
    substitution_hint: str | None = None

    @field_validator("allergen_code")
    @classmethod
    def _medication_allergen(cls, v: str) -> str:
        if v not in _medication_allergen_codes():
            raise ValueError(f"allergen_code {v!r} is not a medication allergen of allergens.yaml")
        return v

    @field_validator("drug_classes", "exclude_classes")
    @classmethod
    def _classes(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]


class AllergyContraindicationsFile(BaseModel):
    """Shape of ``allergy_contraindications.yaml`` (Issue #2924): each rule
    names a medication allergen of ``allergens.yaml`` and catalog classes."""

    model_config = ConfigDict(extra="forbid")
    rules: list[_AllergyRule] = Field(min_length=1)

    _ids = field_validator("rules")(classmethod(lambda cls, v: _unique_ids(v)))


class _PregnancyRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    drug_classes: list[str] = Field(min_length=1)
    exclude_classes: list[str] = []
    from_gestational_week: int = Field(ge=0, le=42)
    severity: _RuleSeverity
    rationale: _Rationale
    source: str = Field(min_length=1)
    substitution_hint: str | None = None

    @field_validator("drug_classes", "exclude_classes")
    @classmethod
    def _classes(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]


class PregnancyContraindicationsFile(BaseModel):
    """Shape of ``pregnancy_contraindications.yaml``: drug classes not ordered
    from a gestational week of pregnancy onward."""

    model_config = ConfigDict(extra="forbid")
    rules: list[_PregnancyRule] = Field(min_length=1)

    _ids = field_validator("rules")(classmethod(lambda cls, v: _unique_ids(v)))


class _HyperkalemiaTreatment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drug_id: str
    dose: str = Field(min_length=1)
    dose_text: _Rationale
    # Ordered again on every day the potassium stays at or above the
    # threshold (the binder); other entries start an episode only.
    ongoing: bool = False

    @field_validator("drug_id")
    @classmethod
    def _catalog_drug(cls, v: str) -> str:
        from clinosim.codes.drugs import get_drug

        if get_drug(v) is None:
            raise ValueError(f"drug_id {v!r} is not in the drug catalog")
        return v


class _PotassiumSupplementHold(BaseModel):
    """The potassium supplement hold of ``hyperkalemia_response.yaml``
    (Issue #4758): the classes, the potassium level (mmol/L) at or above which
    a dose is held, and the reason charted while no potassium has resulted."""

    model_config = ConfigDict(extra="forbid")
    classes: list[str] = Field(min_length=1)
    hold_at_or_above_mmol_l: float = Field(gt=0)
    awaiting_result_reason: str = Field(min_length=1)

    @field_validator("classes")
    @classmethod
    def _classes(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]


class _PotassiumRaisingHold(BaseModel):
    """The potassium-raising drug hold of ``hyperkalemia_response.yaml`` (Issue
    #5262): the classes of drugs that raise potassium and the potassium level
    (mmol/L) at or above which a discharge prescription or an outpatient
    renewal leaves them off."""

    model_config = ConfigDict(extra="forbid")
    classes: list[str] = Field(min_length=1)
    hold_at_or_above_mmol_l: float = Field(gt=0)

    @field_validator("classes")
    @classmethod
    def _classes(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]


class HyperkalemiaResponseFile(BaseModel):
    """Shape of ``hyperkalemia_response.yaml`` (Issue #2981): the potassium
    threshold, the catalog classes held and each country's order set."""

    model_config = ConfigDict(extra="forbid")
    treat_threshold_mmol_l: float = Field(gt=0)
    hold_classes: list[str] = Field(min_length=1)
    # Issue #3232: held only while the latest potassium is at or above the
    # threshold (digoxin), not for the rest of the stay.
    hold_while_high_classes: list[str] = Field(default_factory=list)
    # Issue #4758: the potassium supplement held while the potassium is high.
    potassium_supplement_hold: _PotassiumSupplementHold
    # Issue #5262: drugs that raise potassium (co-trimoxazole), left off a
    # discharge prescription or renewal while the last potassium is high.
    potassium_raising_hold: _PotassiumRaisingHold
    # Keyed by upper-case country code (``clinosim.countries.country_code``).
    treatment: dict[str, list[_HyperkalemiaTreatment]] = Field(min_length=1)

    @field_validator("treatment")
    @classmethod
    def _countries(cls, v: dict[str, list[_HyperkalemiaTreatment]]) -> dict[str, list[_HyperkalemiaTreatment]]:
        unknown = sorted(set(v) - set(supported_countries()))
        if unknown:
            raise ValueError(f"treatment keys must be supported country codes, got {unknown}")
        return v

    @field_validator("hold_classes", "hold_while_high_classes")
    @classmethod
    def _classes(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]
