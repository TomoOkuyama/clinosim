"""Encounter condition protocol loader — YAML-driven ED/outpatient conditions."""

from __future__ import annotations

import calendar
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date, datetime
from functools import cache, lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.country_profile import SupportedCountry, supported_countries
from clinosim.datafiles import load_data_yaml, without_planned
from clinosim.modules._shared import get_attr_or_key

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"


# ---------------------------------------------------------------------------
# Narrative spec — Tier 1 #3 α-min-2 Task 6
# ---------------------------------------------------------------------------


class OutpatientSoapTemplate(BaseModel):
    """Outpatient SOAP note template fields for narrative generation. Each
    field is a language map (Issue #2507)."""

    model_config = ConfigDict(extra="forbid")

    subjective: dict[str, str] = Field(default_factory=dict)
    objective: dict[str, str] = Field(default_factory=dict)
    assessment: dict[str, str] = Field(default_factory=dict)
    plan: dict[str, str] = Field(default_factory=dict)


class EdPhysicalExam(BaseModel):
    """ED physical exam section templates."""

    model_config = ConfigDict(extra="forbid")

    general: str = ""
    cardiovascular: str = ""
    respiratory: str = ""
    abdominal: str = ""
    neurological: str = ""
    musculoskeletal: str = ""
    psychiatric: str = ""  # mental status examination (Issue #2129)
    skin: str = ""  # wound / burn / rash (Issue #3244)
    heent: str = ""  # head, eye, ear, nose, throat (Issue #3244)


class EdNoteTemplate(BaseModel):
    """ED physician note template fields for narrative generation."""

    model_config = ConfigDict(extra="forbid")

    # Language maps (Issue #2507); `physical_exam` maps a language to the
    # per-body-system findings.
    chief_complaint: dict[str, str] = Field(default_factory=dict)
    hpi: dict[str, str] = Field(default_factory=dict)
    physical_exam: dict[str, EdPhysicalExam] = Field(default_factory=dict)
    ed_workup_summary: dict[str, str] = Field(default_factory=dict)
    disposition: dict[str, str] = Field(default_factory=dict)
    # Issue #3251 / #3244: findings that differ by visit, as parallel language
    # lists. ``{<name>_<lang>}`` in any template text of the note resolves to
    # the entry the encounter id picks, the same one in every section and in
    # every language.
    variants: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    # Variant groups (the ``group`` of ``group__name``) keyed to the protocol's
    # ``diagnosis_variants`` (Issue #3251): the entry at index i of each of their
    # lists belongs to diagnosis variant i, and a visit states the entry of the
    # variant its diagnosis code was drawn from (a burn's site agrees with the
    # coded site). A visit with no recorded diagnosis variant falls back to the
    # per-encounter draw.
    variants_by_diagnosis: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _variants_are_parallel(self) -> EdNoteTemplate:
        for name, by_lang in self.variants.items():
            if "en" not in by_lang or not by_lang["en"]:
                raise ValueError(f"variants.{name}: needs a non-empty 'en' list")
            sizes = {lang: len(items) for lang, items in by_lang.items()}
            if len(set(sizes.values())) != 1 or not all(i.strip() for items in by_lang.values() for i in items):
                raise ValueError(f"variants.{name}: language lists must be non-empty and the same length ({sizes})")
        return self


class EdTriageTemplate(BaseModel):
    """ED triage template (Issue #2864): the ESI / JTAS levels the condition is
    triaged at (they bound the triage draw) and the treatment orders that mark
    an ESI v4 high-risk presentation (level 2, e.g. IM epinephrine for
    anaphylaxis)."""

    model_config = ConfigDict(extra="forbid")

    common_triage_levels: list[str] = Field(default_factory=list)
    high_risk_orders: list[str] = Field(default_factory=list)

    @field_validator("common_triage_levels")
    @classmethod
    def _levels_one_to_five(cls, levels: list[str]) -> list[str]:
        bad = [lv for lv in levels if lv not in {"1", "2", "3", "4", "5"}]
        if bad:
            raise ValueError(f"common_triage_levels must be '1'-'5', got {bad}")
        return levels

    @model_validator(mode="after")
    def _high_risk_reaches_level_two(self) -> EdTriageTemplate:
        if self.high_risk_orders and not any(int(lv) <= 2 for lv in self.common_triage_levels):
            raise ValueError("high_risk_orders need a common_triage_levels entry of '1' or '2'")
        return self


class SymptomOnset(BaseModel):
    """How long before arrival the presenting problem began (Issue #2871).

    ``unit`` is ``hours`` for an injury or an abrupt illness and ``days`` for
    an illness that developed over days; ``range`` is the inclusive
    ``[low, high]`` span the narrative draws the number from (RNG-neutral,
    keyed on the encounter).
    """

    model_config = ConfigDict(extra="forbid")

    unit: Literal["hours", "days"]
    range: tuple[int, int]

    @model_validator(mode="after")
    def _check_range(self) -> SymptomOnset:
        low, high = self.range
        if not 1 <= low <= high:
            raise ValueError(f"onset range must satisfy 1 <= low <= high, got {list(self.range)}")
        return self


# Onset of a protocol that declares none: an illness of one to three days.
DEFAULT_SYMPTOM_ONSET = SymptomOnset(unit="days", range=(1, 3))


class EncounterNarrativeSpec(BaseModel):
    """α-min-2 encounter narrative wrapper.

    Only the sub-block relevant to the encounter type is populated:
    - outpatient: ``outpatient_soap_template``
    - emergency: ``ed_note_template`` + ``ed_triage_template``

    ``onset`` (any encounter type) sets the ``{onset_*}`` placeholders; a
    protocol without it gets ``DEFAULT_SYMPTOM_ONSET``.
    """

    model_config = ConfigDict(extra="forbid")

    onset: SymptomOnset | None = None
    outpatient_soap_template: OutpatientSoapTemplate | None = None
    ed_note_template: EdNoteTemplate | None = None
    ed_triage_template: EdTriageTemplate | None = None


# ---------------------------------------------------------------------------
# Protocol sections (Issue #2845: every YAML key is declared)
# ---------------------------------------------------------------------------


class _MeanSd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mean: float
    sd: float


class _AdmittedWithInpatientUnit(BaseModel):
    """Severities a hospital with an inpatient unit of ``department`` admits
    instead of treating them in the ED (Issue #2132); read as a raw dict by
    ``phases/_ed_slot.py::ed_severity_restriction``."""

    model_config = ConfigDict(extra="forbid")

    department: str
    severities: list[Literal["mild", "moderate", "severe"]]


class _ResultDistribution(BaseModel):
    """Condition-specific categorical result of a qualitative lab (Issue #2138)."""

    model_config = ConfigDict(extra="forbid")

    options: list[str] = Field(min_length=1)
    weights: list[float] = Field(min_length=1)


class _WorkupLab(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test: str
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    note: str | None = None  # authoring note, not read
    # Repeat the test (serial troponin etc.) ``interval_hours`` later.
    serial: bool = False
    interval_hours: float | None = None
    # Severity -> true value of the test for this presentation.
    value_by_severity: dict[str, float] = Field(default_factory=dict)
    result_distribution: _ResultDistribution | None = None


class _ImagingRedFlag(BaseModel):
    """One red flag that makes an ED study mandatory (Issue #3238). Every
    criterion given must hold: age at least ``min_age``, a chronic condition
    in each ``conditions`` value-set group, none in the ``without_conditions``
    groups, and a home medication of one of the ``medication_classes``."""

    model_config = ConfigDict(extra="forbid")

    min_age: int | None = Field(default=None, ge=0)
    conditions: list[str] = Field(default_factory=list)
    without_conditions: list[str] = Field(default_factory=list)
    medication_classes: list[str] = Field(default_factory=list)

    @field_validator("conditions", "without_conditions")
    @classmethod
    def _known_groups(cls, groups: list[str]) -> list[str]:
        from clinosim.codes.valuesets import concept_group

        for group in groups:
            try:
                concept_group(group)
            except KeyError as exc:
                raise ValueError(str(exc)) from None
        return groups

    @field_validator("medication_classes")
    @classmethod
    def _known_classes(cls, classes: list[str]) -> list[str]:
        from clinosim.codes.drugs import all_drug_ids, drug_classes

        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        unknown = sorted(set(classes) - known)
        if unknown:
            raise ValueError(f"required_if: drug classes {unknown} name no catalog drug")
        return classes

    @model_validator(mode="after")
    def _has_a_criterion(self) -> _ImagingRedFlag:
        if self.min_age is None and not (self.conditions or self.medication_classes):
            raise ValueError("required_if: a red flag needs min_age, conditions or medication_classes as a criterion")
        return self


class _WorkupImaging(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test: str
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    note: str | None = None  # authoring note, not read
    # Issue #2870: countries the study is ordered in (empty = all), and the
    # share of screens read abnormal by severity.
    countries: list[SupportedCountry] = []
    abnormal_rate_by_severity: dict[str, float] = {}
    # Issue #3238: any one red flag orders the study regardless of probability.
    required_if: list[_ImagingRedFlag] = Field(default_factory=list)
    # Issue #3680: the study is ordered only for a visit whose diagnosis
    # variant has one of these ``site`` groups (empty = every visit).
    sites: list[str] = []


def matching_diagnosis_variant_indices(variants: Sequence[Any], code: str) -> list[int]:
    """Indices of the ``diagnosis_variants`` whose code (in any country slot)
    is ``code``: one when the code tells the variants apart, several when it
    does not (a JP burn code has no side), none for no code. The one lookup
    of a visit's variant from its diagnosis code (Issues #3251, #3680)."""
    bare = str(code or "").replace(".", "").upper()
    if not bare:
        return []
    return [
        i
        for i, variant in enumerate(variants)
        if bare in {str(c).replace(".", "").upper() for c in (get_attr_or_key(variant, "codes") or {}).values()}
    ]


def visit_body_site(variants: Sequence[Any], code: str) -> str:
    """SNOMED CT body structure of the wound of a visit coded ``code``: the
    ``body_site_snomed`` of the variant the code names, ``""`` when the code
    names none or the matching variants disagree (Issue #3680)."""
    sites = {
        str(get_attr_or_key(variants[i], "body_site_snomed") or "")
        for i in matching_diagnosis_variant_indices(variants, code)
    }
    return sites.pop() if len(sites) == 1 else ""


def visit_follow_up(protocol: Any, ordered: Any, site: str | None) -> Any:
    """The follow-up language map of a visit (Issue #3681): the first
    ``follow_up_by_closure`` entry whose ``treatments`` the visit ordered
    (``ordered``: order display names) and whose ``sites`` include the visit's
    site group, else the protocol's ``follow_up`` (the advice without a
    closure). ``None`` for a protocol with no follow-up."""
    entry = closure_follow_up_entry(protocol, ordered, site)
    if entry is not None:
        return {"en": get_attr_or_key(entry, "en"), "ja": get_attr_or_key(entry, "ja")}
    return get_attr_or_key(protocol, "follow_up")


def closure_follow_up_entry(protocol: Any, ordered: Any, site: str | None) -> Any:
    """The first ``follow_up_by_closure`` entry whose ``treatments`` the visit
    ordered (case-folded names in ``ordered``) and whose ``sites`` include the
    visit's site group; ``None`` when no entry applies (Issues #3681, #4682)."""
    names = {str(n).casefold() for n in ordered}
    for entry in get_attr_or_key(protocol, "follow_up_by_closure") or []:
        if not {str(t).casefold() for t in get_attr_or_key(entry, "treatments") or []} & names:
            continue
        sites = get_attr_or_key(entry, "sites") or []
        if sites and site not in sites:
            continue
        return entry
    return None


def is_study_in_site(spec: Mapping[str, Any], variant: Mapping[str, Any] | None) -> bool:
    """True when the workup entry ``spec`` applies to the visit's diagnosis
    variant: an entry without ``sites`` applies to every visit (Issue #3680)."""
    sites = spec.get("sites")
    return not sites or (variant is not None and variant.get("site") in set(sites))


def is_study_in_country(spec: Mapping[str, Any], country: str) -> bool:
    """True when the workup entry ``spec`` applies in ``country``: an entry
    without ``countries`` applies everywhere (Issue #3294)."""
    from clinosim.countries import country_slot

    countries = spec.get("countries")
    return not countries or country_slot(country) in {str(c).lower() for c in countries}


def has_imaging_red_flag(spec: Mapping[str, Any], patient: Any, when: datetime) -> bool:
    """True when ``patient`` meets one of the ``required_if`` red flags of the
    workup imaging entry ``spec`` at the visit time ``when`` (Issue #3238)."""
    from clinosim.codes.drugs import medication_matches
    from clinosim.codes.valuesets import has_condition
    from clinosim.modules.population.encounter_anthropometry import age_at_measurement

    meds = list(getattr(patient, "current_medications", None) or [])
    age = age_at_measurement(patient, when)[0]
    for flag in spec.get("required_if") or ():
        min_age = flag.get("min_age")
        if min_age is not None and age < int(min_age):
            continue
        if not all(has_condition(patient, g) for g in flag.get("conditions") or ()):
            continue
        if any(has_condition(patient, g) for g in flag.get("without_conditions") or ()):
            continue
        classes = tuple(flag.get("medication_classes") or ())
        if classes and not any(medication_matches(m, classes=classes) for m in meds):
            continue
        return True
    return False


class _AgeGatedProcedure(BaseModel):
    """A bedside procedure the visit performs for patients aged
    ``min_age_days``-``max_age_days`` days (Issue #3063: lumbar puncture for
    febrile infants 8-21 days old)."""

    model_config = ConfigDict(extra="forbid")

    procedure: str = Field(min_length=1)
    min_age_days: int = Field(ge=0)
    max_age_days: int = Field(ge=0)


class _Workup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    labs: list[_WorkupLab] = Field(default_factory=list)
    imaging: list[_WorkupImaging] = Field(default_factory=list)
    vitals: bool = False  # not read: ED vitals are always generated


class _TreatmentDose(BaseModel):
    """A dose of a visit treatment drug stated by the label of one country
    (Issue #4655): ``amount`` of ``unit``, per kg of the patient's weight when
    ``per_kg``, rounded to a multiple of ``round_to``."""

    model_config = ConfigDict(extra="forbid")

    amount: float = Field(gt=0.0)
    unit: str = Field(min_length=1)
    per_kg: bool = False
    round_to: float = Field(default=1.0, gt=0.0)


class _GivenWhen(BaseModel):
    """The condition under which a visit treatment drug is given (Issue #4655):
    the visit's true value of ``lab`` is below the ``below`` limit of the
    patient's country slot (``us`` / ``jp``); a country with no limit gives it
    without the condition."""

    model_config = ConfigDict(extra="forbid")

    lab: str = Field(min_length=1)
    below: dict[str, float] = Field(min_length=1)


class _Treatment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    route: str | None = None
    intent: str | None = None
    # Issue #2870: a scheduled visit orders and administers the catalogued drug.
    drug_id: str | None = None
    # Issue #4694: the drug a country gives instead of ``drug_id`` (keyed by country slot).
    locale_drug_id: dict[str, str] = Field(default_factory=dict)
    dose: str | None = None
    # Issue #4655: ``given_as`` says what the drug is given for: ``sedation``
    # (the default; a procedure's sedation) or ``treatment`` (a drug of the
    # visit's standing treatment, stated with ``purpose``, a text per language).
    # ``locale_dose`` (keyed by country slot) replaces ``dose`` with the
    # label's dose of that country; ``given_when`` gates the drug on a lab.
    given_as: Literal["sedation", "treatment"] = "sedation"
    purpose: dict[str, str] = Field(default_factory=dict)
    locale_dose: dict[str, _TreatmentDose] = Field(default_factory=dict)
    given_when: _GivenWhen | None = None
    locale_name: dict[str, str] = Field(default_factory=dict)
    locale_exclude: list[str] = Field(default_factory=list)
    # Issue #4889: entries sharing one group name are drawn on their own, and a
    # visit that drew none of them orders one more, chosen by ``probability``
    # as a relative weight (a painful visit always has an analgesic).
    at_least_one: str | None = None


class _FollowUpByClosure(BaseModel):
    """Follow-up advice that depends on how a wound was closed (Issue #3681):
    it applies to a visit that ordered any of ``treatments`` (names of the
    protocol's ``treatment``) and, when ``sites`` is given, whose diagnosis
    variant has one of those site groups. The first matching entry is used."""

    model_config = ConfigDict(extra="forbid")

    treatments: list[str] = Field(min_length=1)
    sites: list[str] = []
    en: str = Field(min_length=1)
    ja: str = Field(min_length=1)
    # Issue #4682: the advised return, in days after the visit, as the
    # inclusive ``[first, last]`` range the text states (one day when equal);
    # absent when the advice names no visit.
    return_days: list[int] = Field(default_factory=list, max_length=2)

    @field_validator("return_days")
    @classmethod
    def _range(cls, value: list[int]) -> list[int]:
        if value and (len(value) != 2 or value[0] < 1 or value[0] > value[1]):
            raise ValueError(f"return_days {value}: give [first, last] with 1 <= first <= last")
        return value


class _DiagnosisVariant(BaseModel):
    """One weighted ED diagnosis of a protocol whose code varies per visit
    (Issue #3279: the site and side of a minor burn). ``codes`` is keyed by
    country slot (``us`` / ``jp``, as ``locale_name``) and holds the code in
    that country's diagnosis system (ICD-10-CM / MHLW ICD-10)."""

    model_config = ConfigDict(extra="forbid")

    weight: float = Field(gt=0.0)
    codes: dict[str, str]
    # Issue #3680: the site group of the wound (the workup is gated on it) and
    # the SNOMED CT body structure that is the Procedure bodySite.
    site: str | None = None
    body_site_snomed: str | None = None

    @field_validator("codes")
    @classmethod
    def _every_country_has_a_code(cls, value: dict[str, str]) -> dict[str, str]:
        missing = sorted(c.lower() for c in supported_countries() if not value.get(c.lower()))
        if missing:
            raise ValueError(f"diagnosis variant {value} has no code for {missing}")
        return value


class _ExternalCause(BaseModel):
    """One weighted external-cause code of an ED injury visit (Issue #5086),
    drawn per visit by ``simulator.injury_coding.external_cause_code``."""

    model_config = ConfigDict(extra="forbid")

    code: str
    weight: float = Field(gt=0.0)


# A strength written in a drug name ("Ibuprofen 400mg", "Amoxicillin/clavulanate
# 875/125mg"); a discharge prescription item carries it as its dose unless the
# entry declares one.
DOSE_IN_NAME = re.compile(r"\d[\d.]*(?:/\d[\d.]*)*\s*(?:mg|mcg|g|mL|%)", re.IGNORECASE)


def prescription_dose(spec: Mapping[str, Any], name: str, country_key: str | None) -> str:
    """Dose of a take-home prescription entry (Issue #3594): the country's
    ``locale_dose``, else the declared ``dose``, else the strength written in
    ``name``. Empty when the entry gives the amount per administration
    nowhere (a dose quantity or, for drops and creams, a sig text)."""
    declared = (spec.get("locale_dose") or {}).get(country_key or "") or spec.get("dose")
    if declared:
        return str(declared)
    m = DOSE_IN_NAME.search(name)
    return m.group(0) if m else ""


class _Unavailable(BaseModel):
    """The days a country cannot supply a drug: from ``from`` up to the day before ``until``, the first day it
    is available again (Issue #4692: varenicline in Japan). ``source`` quotes where the dates come from."""

    model_config = ConfigDict(extra="forbid")

    from_date: date = Field(alias="from")
    until_date: date = Field(alias="until")
    source: str

    @model_validator(mode="after")
    def _order(self) -> _Unavailable:
        if self.until_date <= self.from_date:
            raise ValueError("locale_unavailable: until is not after from")
        return self


class _Prescription(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drug_name: str
    dose: str | None = None
    route: str | None = None
    frequency: str | None = None
    duration_days: int | None = None
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    # Prescriptions sharing a group name are alternatives: one is written.
    choose_one: str | None = None
    locale_name: dict[str, str] = Field(default_factory=dict)
    # Country-specific frequency (Issue #3012: the JP ibuprofen label allows
    # three doses a day), keyed like ``locale_name``.
    locale_frequency: dict[str, str] = Field(default_factory=dict)
    locale_exclude: list[str] = Field(default_factory=list)
    # Dates a country cannot supply the drug (Issue #4692), keyed like ``locale_name``.
    locale_unavailable: dict[str, _Unavailable] = Field(default_factory=dict)
    # Country-specific dose (Issue #3594), keyed like ``locale_name``: a dose
    # quantity ("10mL") or a sig text ("1 drop in the affected eye").
    locale_dose: dict[str, str] = Field(default_factory=dict)
    # Youngest age (years) the product is labelled for (Issue #3594); a
    # younger patient is not prescribed it.
    min_age_years: int | None = Field(default=None, ge=0)


# ---------------------------------------------------------------------------
# Scheduled (healthcare-calendar) visit blocks — Issue #2870
# ---------------------------------------------------------------------------

_Sex = Literal["any", "F", "M"]


def _closed_band(value: str) -> str:
    from clinosim.age_bands import parse_closed_age_band

    parse_closed_age_band(value)
    return value


class ScreeningSchedule(BaseModel):
    """Who is offered a calendar screening and how often: the persons of
    ``sex`` whose age in the year is in ``eligible_age``, in the years the
    screening is due (every ``interval_years``), attending with probability
    ``annual_uptake`` in a due year."""

    model_config = ConfigDict(extra="forbid")

    eligible_age: str
    sex: _Sex = "any"
    interval_years: int = Field(ge=1)
    annual_uptake: float = Field(ge=0.0, le=1.0)

    @field_validator("eligible_age")
    @classmethod
    def _band(cls, value: str) -> str:
        return _closed_band(value)


class ConditionFollowUp(BaseModel):
    """The return visit of a calendar visit (Issue #4692): ``min_days`` to ``max_days`` after the visit
    (the day drawn uniformly from a hash of the person, protocol and year), attended with probability
    ``attendance``. ``source`` quotes where the window and the attendance come from."""

    model_config = ConfigDict(extra="forbid")

    min_days: int = Field(ge=1)
    max_days: int = Field(ge=1)
    attendance: float = Field(ge=0.0, le=1.0)
    source: str

    @model_validator(mode="after")
    def _window(self) -> ConditionFollowUp:
        if self.max_days < self.min_days:
            raise ValueError("condition_schedule.follow_up: max_days is below min_days")
        return self


class ConditionSchedule(BaseModel):
    """A calendar visit of a person who carries a fixed attribute (Issue #4679):
    a current smoker (``smoking_status``) or a person with a chronic condition
    (``chronic_condition``). A person aged ``min_age`` or more attends one visit
    a year with probability ``annual_probability``, drawn from the person's own
    hash (no random stream moves); two visits are never closer than
    ``min_interval_days``. ``source`` quotes where the rate and the interval come from."""

    model_config = ConfigDict(extra="forbid")

    smoking_status: str | None = None
    chronic_condition: str | None = None
    min_age: int = Field(ge=0)
    annual_probability: float = Field(ge=0.0, le=1.0)
    min_interval_days: int = Field(default=0, ge=0)
    source: str
    # Issue #4694: a country's own yearly chance (keyed ``us`` / ``jp`` like ``locale_name``) and where it
    # comes from; a country without an entry uses ``annual_probability``.
    locale_annual_probability: dict[str, float] = Field(default_factory=dict)
    locale_source: dict[str, str] = Field(default_factory=dict)
    # Issue #4694: the age from which a country's own yearly chance applies (its source's population);
    # below it, ``annual_probability`` applies.
    locale_probability_min_age: dict[str, int] = Field(default_factory=dict)
    follow_up: ConditionFollowUp | None = None

    def probability_for(self, country: str | None, age: int) -> float:
        """The yearly chance of a person of ``country`` aged ``age``: ``annual_probability`` when the country has
        none of its own, or the person is below the age it applies from."""
        if country is not None:
            from clinosim.countries import country_slot

            slot = country_slot(country)
            own = self.locale_annual_probability.get(slot)
            if own is not None and age >= self.locale_probability_min_age.get(slot, 0):
                return own
        return self.annual_probability

    @model_validator(mode="after")
    def _one_trigger(self) -> ConditionSchedule:
        if (self.smoking_status is None) == (self.chronic_condition is None):
            raise ValueError("condition_schedule: name exactly one of smoking_status and chronic_condition")
        for slot, value in self.locale_annual_probability.items():
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"condition_schedule: locale_annual_probability[{slot}] is not between 0 and 1")
            if slot not in self.locale_source:
                raise ValueError(f"condition_schedule: locale_annual_probability[{slot}] has no locale_source")
        for slot in self.locale_probability_min_age:
            if slot not in self.locale_annual_probability:
                raise ValueError(f"condition_schedule: locale_probability_min_age[{slot}] has no probability")
        return self


class PreadmissionSchedule(BaseModel):
    """The outpatient visit that precedes every elective admission (Issue #4681):
    held ``min_lead_days`` to ``max_lead_days`` before the admission day (the
    day drawn uniformly from the visit's outpatient-calendar stream, on the latest clinic day
    not after it), attended with probability ``attendance``. ``source`` quotes
    where the window and the attendance come from."""

    model_config = ConfigDict(extra="forbid")

    min_lead_days: int = Field(ge=1)
    max_lead_days: int = Field(ge=1)
    attendance: float = Field(ge=0.0, le=1.0)
    source: str

    @model_validator(mode="after")
    def _window(self) -> PreadmissionSchedule:
        if self.max_lead_days < self.min_lead_days:
            raise ValueError("preadmission_schedule: max_lead_days is below min_lead_days")
        return self


class RecurringSchedule(BaseModel):
    """A protocol that recurs on a fixed weekly schedule for a patient on a
    standing treatment (maintenance hemodialysis, Issue #4645): the patient
    attends ``visits_per_week`` visits on the weekdays of one of the
    ``weekday_patterns`` (Monday 0 to Sunday 6; one pattern per patient, chosen
    from the patient id). The length of a visit is the protocol's
    ``visit_types`` entry of ``locale/<country>/ambulatory_visit_length.yaml``."""

    model_config = ConfigDict(extra="forbid")

    visits_per_week: int = Field(ge=1, le=7)
    weekday_patterns: list[list[int]] = Field(min_length=1)

    @model_validator(mode="after")
    def _patterns_match_frequency(self) -> RecurringSchedule:
        for pattern in self.weekday_patterns:
            if len(pattern) != self.visits_per_week or len(set(pattern)) != len(pattern):
                raise ValueError(f"weekday_patterns {pattern}: need {self.visits_per_week} distinct weekdays")
            if not all(0 <= day < len(calendar.day_name) for day in pattern):
                raise ValueError(f"weekday_patterns {pattern}: weekdays are 0 (Monday) to 6 (Sunday)")
        return self


class ScheduledAfter(BaseModel):
    """A protocol reached as the planned return after an emergency visit
    (Issue #4682, ``wound_care_followup`` after ``minor_laceration``): when a
    visit of ``source_protocol`` ordered one of the ``removal_by_closure``
    treatments, the patient attends one visit of this protocol on the day the
    matching ``follow_up_by_closure`` entry of the source advises
    (``return_days``), with probability ``attendance``. ``visit_reason`` is the
    visit's reason with ``{removal}`` replaced by the removals of the closures
    the visit ordered, joined by ``removal_joiner``."""

    model_config = ConfigDict(extra="forbid")

    source_protocol: str = Field(min_length=1)
    attendance: float = Field(ge=0.0, le=1.0)
    removal_by_closure: dict[str, dict[str, str]] = {}
    visit_reason: dict[str, str]
    removal_joiner: dict[str, str] = {}

    @model_validator(mode="after")
    def _languages(self) -> ScheduledAfter:
        langs = {"en", "ja"}
        texts = [("visit_reason", self.visit_reason)] + [
            (f"removal_by_closure {c!r}", m) for c, m in self.removal_by_closure.items()
        ]
        if self.removal_by_closure:
            texts.append(("removal_joiner", self.removal_joiner))
        for name, text in texts:
            if set(text) != langs:
                raise ValueError(f"scheduled_after {name}: give exactly en and ja")
        has_slot = "{removal}" in "".join(self.visit_reason.values())
        if bool(self.removal_by_closure) != has_slot:
            raise ValueError("scheduled_after: visit_reason has {removal} exactly when removal_by_closure is given")
        return self


class ScreeningLab(BaseModel):
    """A test the visit adds for the persons it is recommended for: age in
    ``age``, of ``sex``, with a BMI of at least ``min_bmi`` when given, in
    ``countries`` when given."""

    model_config = ConfigDict(extra="forbid")

    test: str = Field(min_length=1)
    age: str
    sex: _Sex = "any"
    min_bmi: float | None = None
    countries: list[SupportedCountry] = []

    @field_validator("age")
    @classmethod
    def _band(cls, value: str) -> str:
        return _closed_band(value)

    @field_validator("test")
    @classmethod
    def _known_test(cls, value: str) -> str:
        """A panel (ordered as its components) or a lab with a US code."""
        from clinosim.locale.loader import load_code_mapping
        from clinosim.modules.observation.engine import canonical_lab_name, lab_panel_components

        if not lab_panel_components(value) and canonical_lab_name(value) not in load_code_mapping("lab", "US"):
            raise ValueError(f"screening_labs: {value!r} is neither a lab panel nor a coded lab")
        return value


class _InstructionText(BaseModel):
    """One patient instruction in English and Japanese."""

    model_config = ConfigDict(extra="forbid")

    en: str = Field(min_length=1)
    ja: str = Field(min_length=1)


class _DischargeInstruction(_InstructionText):
    """An ED discharge instruction (Issue #2871). With ``min_age_months`` a
    patient younger than that gets ``younger`` instead (Issue #2980: no honey
    for cough under 12 months). With ``when_ordered`` (names of the protocol's
    ``treatment``) the instruction states a treatment and is printed only for a
    visit that ordered one of them (Issue #3879)."""

    min_age_months: int | None = Field(default=None, gt=0)
    younger: _InstructionText | None = None
    when_ordered: list[str] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _gate_has_a_younger_variant(self) -> _DischargeInstruction:
        if (self.min_age_months is None) != (self.younger is None):
            raise ValueError(f"discharge instruction {self.en!r}: min_age_months and younger go together")
        return self


class VisitProcedure(BaseModel):
    """A procedure performed at every visit of the protocol: CPT, SNOMED CT
    and, when one is registered, the JP 診療行為 code."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    jp_code: str = ""
    snomed: str = Field(min_length=1)
    # The id of the procedure in the procedure catalog, which gives its name in each language.
    type: str = Field(min_length=1)
    duration_minutes: int = Field(ge=1)

    @model_validator(mode="after")
    def _registered(self) -> VisitProcedure:
        from clinosim.codes import code_exists
        from clinosim.codes.procedures import catalog_procedure_types

        if self.type not in catalog_procedure_types():
            raise ValueError(
                f"procedures: type {self.type!r} is not an id of the procedure catalog "
                "(codes/data/clinosim-procedure-catalog.yaml); add it there with its names"
            )

        if not code_exists("cpt", self.code, exact=True):
            raise ValueError(f"procedures: CPT {self.code!r} not in codes/data/cpt.yaml")
        if self.jp_code and not code_exists("k-codes", self.jp_code, exact=True):
            raise ValueError(f"procedures: JP code {self.jp_code!r} not in codes/data/k-codes.yaml")
        if not code_exists("snomed-ct", self.snomed, exact=True):
            raise ValueError(f"procedures: SNOMED {self.snomed!r} not in codes/data/snomed-ct.yaml")
        return self


# ---------------------------------------------------------------------------
# Protocol model
# ---------------------------------------------------------------------------


AgeDistribution = Literal[
    "all", "all_ages", "adults", "adults_all", "adults_40plus", "adults_50plus", "elderly", "women_40plus"
]

AGE_DISTRIBUTION_MIN_AGE: dict[str, int] = {
    "adults": 18,
    "adults_all": 18,
    "adults_40plus": 40,
    "adults_50plus": 50,
    "elderly": 65,
    "women_40plus": 40,
}
"""Youngest age a protocol's ``age_distribution`` admits (no entry = any age).
Adult = 18 (age of majority used for the adult ED protocols)."""


def protocol_min_age(spec: Mapping[str, Any]) -> int | None:
    """The youngest age an encounter protocol is drawn for: its explicit
    ``min_age``, else the floor of its ``age_distribution`` (Issue #2874)."""
    if spec.get("min_age") is not None:
        return int(spec["min_age"])
    return AGE_DISTRIBUTION_MIN_AGE.get(str(spec.get("age_distribution") or ""))


class EncounterConditionProtocol(BaseModel):
    """Loaded encounter (ED/outpatient) condition protocol from YAML.

    Validated by Pydantic (AD-18), mirroring DiseaseProtocol's in-module
    placement. Every key a condition YAML may carry is declared, and an
    unknown (e.g. misspelled) key is rejected (Issue #2845). Callers read the
    validated raw dict, not this model.
    """

    model_config = ConfigDict(extra="forbid")

    condition_id: str
    # The visit's diagnosis code, or ``diagnosis_variants`` when the code
    # varies per visit (Issue #3279); a protocol has exactly one of them.
    icd_code: str | None = None
    diagnosis_variants: list[_DiagnosisVariant] = []
    # Issue #5086: the secondary external-cause code of an injury visit, per
    # country slot (``us`` / ``jp``). The visit's principal diagnosis is the
    # injury (``icd_code`` / ``diagnosis_variants``); a chapter XX code is
    # never the first-listed diagnosis.
    external_cause: dict[str, list[_ExternalCause]] = {}
    chief_complaint: str | dict[str, str]  # str or {en: "...", ja: "..."}
    encounter_type: str
    department: str

    # Chronic-code prefixes a resident must carry for this condition to be
    # drawn (exacerbations of a chronic disease, e.g. ["J45"] for asthma).
    requires_chronic_prefix: list[str] = []

    # Who presents with this condition (Issue #2874): bounds the ages it is
    # drawn for, see :data:`AGE_DISTRIBUTION_MIN_AGE`.
    age_distribution: AgeDistribution | None = None

    # Per-severity disposition (``discharge_home`` / ``transfer_psychiatric`` /
    # ``transfer_pediatric``) and per-chronic-prefix diagnosis code overrides
    # (Issue #2124, #3063).
    disposition: str | None = None
    disposition_by_severity: dict[str, Literal["discharge_home", "transfer_psychiatric", "transfer_pediatric"]] = {}
    by_chronic_prefix: dict[str, str] = {}
    # Severities a hospital with an inpatient unit of ``department`` admits
    # instead of treating in the ED (Issue #2132): {department, severities}.
    admitted_with_inpatient_unit: _AdmittedWithInpatientUnit | None = None
    # Most / least urgent triage level the condition allows before the vitals
    # floor (ESI / JTAS 1-5).
    min_triage_level: int | None = Field(default=None, ge=1, le=5)
    max_triage_level: int | None = Field(default=None, ge=1, le=5)

    # ED draw: base weight, age gate and month multipliers (phases/_ed_slot.py).
    probability: float = Field(default=0.05, ge=0.0)
    min_age: int | None = None
    max_age: int | None = None
    # Issue #3063: a neonatal condition is drawn per birth, not from the ED
    # visit mix — at ``incidence_per_1000_births`` (by upper-case country
    # code; a country without a rate gets none), on a day of life in
    # ``min_age_days``-``max_age_days``. An infant of at most the largest
    # such ``max_age_days`` gets no other ED condition.
    min_age_days: int | None = Field(default=None, ge=0)
    max_age_days: int | None = Field(default=None, ge=0)
    incidence_per_1000_births: dict[str, float] = {}
    procedures_by_age_days: list[_AgeGatedProcedure] = []
    # Severity -> [low, high] triage temperature (°C) for a presentation
    # defined by a fever (Issue #3063), instead of the inflammation-derived one.
    triage_temperature_c: dict[str, tuple[float, float]] = {}

    @field_validator("triage_temperature_c")
    @classmethod
    def _ordered_bands(cls, value: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]:
        for severity, (low, high) in value.items():
            if not low <= high:
                raise ValueError(f"triage_temperature_c.{severity}: low {low} above high {high}")
        return value

    seasonal: dict[int, float] = {}
    severity_distribution: dict[str, float] = {}
    # Visit content (simulator/emergency.py).
    ed_stay_hours: dict[str, _MeanSd] = {}
    initial_state_impact: dict[str, dict[str, float]] = {}
    acid_base_type: str | None = None
    workup: _Workup | None = None
    treatment: list[_Treatment] = []
    discharge_prescriptions: list[_Prescription] = []
    # Outpatient renewal visits re-issue the current medications.
    prescriptions_renewed: bool = False

    # Healthcare-calendar visits (Issue #2870): the screening's schedule, the
    # tests added by age / sex / BMI, and the procedures every visit performs.
    screening_schedule: ScreeningSchedule | None = None
    screening_labs: list[ScreeningLab] = []
    procedures: list[VisitProcedure] = []
    # Issue #4645: a standing treatment's weekly visit schedule.
    recurring_schedule: RecurringSchedule | None = None
    # Issue #4679: a yearly visit of a person with a fixed attribute.
    condition_schedule: ConditionSchedule | None = None
    # Issue #4681: the visit before an elective admission.
    preadmission_schedule: PreadmissionSchedule | None = None
    # Issue #4682: the planned return after an emergency visit.
    scheduled_after: ScheduledAfter | None = None

    # Narrative spec (Tier 1 #3 α-min-2 Task 6): per-encounter-type narrative
    # templates.  Optional default = None so existing encounter YAMLs without a
    # narrative: block continue to validate without error.
    narrative: EncounterNarrativeSpec | None = None

    # Patient instructions and follow-up given on discharge from the ED
    # (Issue #2871). An emergency protocol writes each as a language map
    # ({en, ja}); the ED note's disposition lists them for a patient sent home.
    discharge_instructions: list[_DischargeInstruction | str] = []
    follow_up: dict[str, str] = {}
    # Issue #4697: the advised return of ``follow_up`` as inclusive ``[first, last]``
    # days, for a protocol whose advice does not depend on a closure.
    follow_up_return_days: list[int] = Field(default_factory=list, max_length=2)
    # Issue #3681: follow-up that depends on the closure ordered; ``follow_up``
    # is then the advice for a visit with none of those closures.
    follow_up_by_closure: list[_FollowUpByClosure] = []
    # Issue #4482: authored data for behavior that is intended but not yet
    # modelled, at the path it will have once modelled (configuration spec §2).
    # Accepted and reported (``clinosim.datafiles.planned_keys``); the loaders
    # return the protocol without it, so generation never reads it.
    planned: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @field_validator("follow_up_return_days")
    @classmethod
    def _return_range(cls, value: list[int]) -> list[int]:
        if value and (len(value) != 2 or value[0] < 1 or value[0] > value[1]):
            raise ValueError(f"follow_up_return_days {value}: give [first, last] with 1 <= first <= last")
        return value

    @model_validator(mode="after")
    def _follow_up_closures_exist(self) -> EncounterConditionProtocol:
        ordered = {t.name for t in self.treatment}
        sites = {v.site for v in self.diagnosis_variants if v.site}
        for entry in self.follow_up_by_closure:
            unknown = sorted(set(entry.treatments) - ordered)
            if unknown:
                raise ValueError(f"{self.condition_id}: follow_up_by_closure names treatments {unknown} not ordered")
            bad_sites = sorted(set(entry.sites) - sites)
            if bad_sites:
                raise ValueError(f"{self.condition_id}: follow_up_by_closure names unknown sites {bad_sites}")
        return self

    @model_validator(mode="after")
    def _discharge_instruction_treatments_exist(self) -> EncounterConditionProtocol:
        ordered = {t.name for t in self.treatment}
        for item in self.discharge_instructions:
            unknown = sorted(set(getattr(item, "when_ordered", None) or []) - ordered)
            if unknown:
                raise ValueError(
                    f"{self.condition_id}: discharge_instructions when_ordered names treatments {unknown} not ordered"
                )
        return self

    @field_validator("external_cause")
    @classmethod
    def _external_cause_country_slots(cls, value: dict[str, list[_ExternalCause]]) -> dict[str, list[_ExternalCause]]:
        known = {c.lower() for c in supported_countries()}
        unknown = sorted(set(value) - known)
        if unknown:
            raise ValueError(f"external_cause: unknown country slot(s) {unknown}; expected {sorted(known)}")
        return value

    @model_validator(mode="after")
    def _principal_is_not_external_cause(self) -> EncounterConditionProtocol:
        """A chapter XX (V, W, X, Y) code is never the visit's principal
        diagnosis (ICD-10-CM Official Guidelines I.C.20; WHO ICD-10 chapter XX
        note): it is listed under ``external_cause`` beside an injury code."""
        principal = [self.icd_code or ""] + [c for v in self.diagnosis_variants for c in v.codes.values()]
        bad = sorted({c for c in principal if c[:1].upper() in {"V", "W", "X", "Y"}})
        if bad:
            raise ValueError(f"{self.condition_id}: external-cause code(s) {bad} cannot be the principal diagnosis")
        return self

    @model_validator(mode="after")
    def _one_diagnosis_source(self) -> EncounterConditionProtocol:
        if bool(self.icd_code) == bool(self.diagnosis_variants):
            raise ValueError(f"{self.condition_id}: give exactly one of icd_code and diagnosis_variants")
        return self

    @model_validator(mode="after")
    def _variants_keyed_to_diagnosis(self) -> EncounterConditionProtocol:
        tmpl = self.narrative.ed_note_template if self.narrative else None
        groups = tmpl.variants_by_diagnosis if tmpl else []
        if not groups:
            return self
        if not self.diagnosis_variants:
            raise ValueError(f"{self.condition_id}: variants_by_diagnosis needs diagnosis_variants")
        assert tmpl is not None
        for group in groups:
            names = [n for n in tmpl.variants if n.split("__")[0] == group]
            if not names:
                raise ValueError(f"{self.condition_id}: variants_by_diagnosis group {group!r} has no variants")
            for name in names:
                size = len(tmpl.variants[name]["en"])
                if size != len(self.diagnosis_variants):
                    raise ValueError(
                        f"{self.condition_id}: variants.{name} has {size} entries, "
                        f"diagnosis_variants has {len(self.diagnosis_variants)}"
                    )
        return self

    @model_validator(mode="after")
    def _emergency_instructions_are_language_maps(self) -> EncounterConditionProtocol:
        if self.encounter_type != "emergency":
            return self
        for item in self.discharge_instructions:
            if isinstance(item, str):
                raise ValueError(f"{self.condition_id}: discharge instruction {item!r} needs en and ja text")
        if self.discharge_instructions and not {"en", "ja"} <= self.follow_up.keys():
            raise ValueError(f"{self.condition_id}: follow_up needs en and ja text")
        return self

    @model_validator(mode="after")
    def _discharge_prescriptions_carry_a_dose(self) -> EncounterConditionProtocol:
        # Issue #3594: every take-home prescription states the amount per
        # administration in every country it can be written for.
        for rx in self.discharge_prescriptions:
            spec = rx.model_dump()
            for key in [None, *spec["locale_name"], *spec["locale_dose"]]:
                name = spec["locale_name"].get(key or "") or spec["drug_name"]
                if not prescription_dose(spec, name, key):
                    where = f" ({key})" if key else ""
                    raise ValueError(f"{self.condition_id}: discharge prescription {name!r}{where} has no dose or sig")
        return self

    @model_validator(mode="after")
    def _high_risk_orders_are_treatments(self) -> EncounterConditionProtocol:
        triage = self.narrative.ed_triage_template if self.narrative else None
        if not triage or not triage.high_risk_orders:
            return self
        names: set[str] = set()
        for tx in self.treatment:
            names.add(tx.name)
            names.update(tx.locale_name.values())
        unknown = sorted(set(triage.high_risk_orders) - names)
        if unknown:
            raise ValueError(f"{self.condition_id}: high_risk_orders {unknown} are not treatment names")
        return self


def _validate_encounter_route_vocabulary(condition_id: str, data: Any) -> None:
    """Issue #458: import-time route vocabulary check for encounter YAMLs.

    Sibling of `disease.protocol._validate_drug_route_vocabulary`. Delegates
    to `validate_yaml_route_value` so the recognized set stays single-sourced.
    """
    from clinosim.codes.route import iter_route_values, validate_yaml_route_value

    for raw in iter_route_values(data):
        validate_yaml_route_value(raw, source=f"encounter {condition_id!r}")
    from clinosim.codes.frequency import iter_frequency_values, validate_yaml_frequency_label

    for raw in iter_frequency_values(data):
        validate_yaml_frequency_label(raw, source=f"encounter {condition_id!r}")


_ED_TREATMENT_ORDER_ID = re.compile(r"-ED-T(\d+)$")


def ordered_treatment_names(protocol: Any, orders: Iterable[Any], encounter_id: str = "") -> set[str]:
    """Case-folded names of the protocol ``treatment`` entries a visit ordered
    (Issues #3681, #3879): the entry an ED treatment order id (``...-ED-T<i>``)
    indexes, which survives a locale rename or a dose rewrite of the order's
    display name, plus the display names themselves. ``orders`` are the
    encounter's orders (those of another encounter are skipped when
    ``encounter_id`` is given)."""
    treatments = get_attr_or_key(protocol, "treatment") or []
    names: set[str] = set()
    for order in orders:
        if encounter_id and (get_attr_or_key(order, "encounter_id") or encounter_id) != encounter_id:
            continue
        shown = str(get_attr_or_key(order, "display_name") or "")
        if shown:
            names.add(shown.casefold())
        match = _ED_TREATMENT_ORDER_ID.search(str(get_attr_or_key(order, "order_id") or ""))
        if match and int(match.group(1)) < len(treatments):
            names.add(str(get_attr_or_key(treatments[int(match.group(1))], "name") or "").casefold())
    return names


def discharge_instructions_for_age(
    protocol: Any, age_months: int | None, ordered: Collection[str] | None = None
) -> list[Any]:
    """The protocol's discharge instructions for a patient ``age_months`` old
    (Issue #2980): an instruction with ``min_age_months`` is replaced by its
    ``younger`` variant below that age. Each item is an ``{en, ja}`` map (or
    a plain string). An unknown age keeps the general instruction. An
    instruction with ``when_ordered`` is kept only when ``ordered`` (case-folded
    treatment names the visit ordered, see :func:`ordered_treatment_names`)
    holds one of them (Issue #3879)."""
    out: list[Any] = []
    raw = get_attr_or_key(protocol, "discharge_instructions")
    for item in raw or []:
        if not isinstance(item, Mapping):
            out.append(item)
            continue
        needed = item.get("when_ordered")
        if needed and not {str(n).casefold() for n in needed} & set(ordered or ()):
            continue
        gate = item.get("min_age_months")
        if gate is not None and age_months is not None and age_months < int(gate):
            out.append(dict(item["younger"]))
        else:
            out.append({k: v for k, v in item.items() if k not in ("min_age_months", "younger", "when_ordered")})
    return out


@lru_cache(maxsize=64)
def load_encounter_condition(condition_id: str) -> dict[str, Any]:
    """Load and validate a single encounter condition YAML.

    Returns the raw dict (callers expect a dict); validation guards against
    malformed YAML by raising a clear Pydantic error. Cached (maxsize=64 covers
    the 47 conditions with margin); the returned dict is a SHARED read-only
    instance — no call site mutates it (verified by grep during the
    loader-commonization refactor).
    """
    path = _REF_DIR / f"{condition_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(f"encounter condition not found: {path}")
    data = load_data_yaml(path)
    EncounterConditionProtocol.model_validate(data)
    _validate_encounter_route_vocabulary(condition_id, data)
    return without_planned(data)


@cache
def load_all_encounter_conditions() -> dict[str, dict[str, Any]]:
    """Auto-discover, validate, and load all encounter condition YAMLs. Cached."""
    conditions: dict[str, dict[str, Any]] = {}
    for yaml_file in sorted(_REF_DIR.glob("*.yaml")):
        data = load_data_yaml(yaml_file)
        try:
            EncounterConditionProtocol.model_validate(data)
        except Exception as exc:  # narrow re-raise with offending filename
            raise ValueError(f"invalid encounter condition YAML: {yaml_file.name}") from exc
        cid = data.get("condition_id", yaml_file.stem)
        _validate_encounter_route_vocabulary(cid, data)
        conditions[cid] = without_planned(data)
    return conditions


@lru_cache(maxsize=8)
def screening_schedule(condition_id: str) -> ScreeningSchedule:
    """The calendar schedule of a screening protocol (Issue #2870); raises
    ``ValueError`` when the protocol has none."""
    schedule = EncounterConditionProtocol.model_validate(load_encounter_condition(condition_id)).screening_schedule
    if schedule is None:
        raise ValueError(f"encounter protocol {condition_id!r} has no screening_schedule")
    return schedule


@lru_cache(maxsize=8)
def recurring_schedule(condition_id: str) -> RecurringSchedule:
    """The weekly schedule of a recurring protocol (Issue #4645); raises
    ``ValueError`` when the protocol has none."""
    schedule = EncounterConditionProtocol.model_validate(load_encounter_condition(condition_id)).recurring_schedule
    if schedule is None:
        raise ValueError(f"encounter protocol {condition_id!r} has no recurring_schedule")
    return schedule


@lru_cache(maxsize=8)
def condition_schedule(condition_id: str) -> ConditionSchedule:
    """The attribute-triggered calendar schedule of a protocol (Issue #4679);
    raises ``ValueError`` when the protocol has none."""
    schedule = EncounterConditionProtocol.model_validate(load_encounter_condition(condition_id)).condition_schedule
    if schedule is None:
        raise ValueError(f"encounter protocol {condition_id!r} has no condition_schedule")
    return schedule


@lru_cache(maxsize=8)
def preadmission_schedule(condition_id: str) -> PreadmissionSchedule:
    """The lead time and attendance of the visit before an elective admission
    (Issue #4681); raises ``ValueError`` when the protocol has none."""
    schedule = EncounterConditionProtocol.model_validate(load_encounter_condition(condition_id)).preadmission_schedule
    if schedule is None:
        raise ValueError(f"encounter protocol {condition_id!r} has no preadmission_schedule")
    return schedule


@lru_cache(maxsize=8)
def scheduled_after(condition_id: str) -> ScheduledAfter:
    """The planned return of a protocol reached after an emergency visit
    (Issue #4682); raises ``ValueError`` when the protocol has none."""
    block = EncounterConditionProtocol.model_validate(load_encounter_condition(condition_id)).scheduled_after
    if block is None:
        raise ValueError(f"encounter protocol {condition_id!r} has no scheduled_after")
    return block
