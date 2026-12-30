"""Which patients have an advance directive, a portable medical order or a care preference.

In plain terms: some patients arrive with a living will or a health care power of
attorney, some have a signed portable medical order (a POLST form) or a do-not-resuscitate
order, and some have written down what makes their care bearable. This module decides,
for one patient, which of these exist, when they were written and what they say. The US
FHIR builders (``advance_directive_resources.py``) turn the decision into resources.

The decision agrees with the resuscitation status of the stay (``clinosim.modules.code_status``):
a patient whose code status is "not for resuscitation" always has an order document that
says the same, and no document of a patient states a resuscitation wish that a stay of the
patient contradicts. It draws no random number from a simulation stream: every chance is
decided from a SHA-256 hash of the patient identity (``clinosim.determinism.sha_*``), so a
patient gets the same documents whatever else is generated. The rates are data
(``reference_data/advance_directives.yaml``, read through the typed models below); each
sourced number names its source in that file.

Public API: :func:`load_advance_directives`, :class:`DirectiveFacts`,
:func:`directive_facts_by_patient`, :func:`plan_for_patient`, :class:`DirectivePlan`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.age_bands import age_in_years, lookup_age_band, parse_closed_age_band
from clinosim.codes import code_exists
from clinosim.datafiles import load_validated_yaml
from clinosim.determinism import select_sha_bernoulli, sha_index, sha_quantile
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.code_status.engine import load_reference as _load_code_status_reference
from clinosim.modules.output.fhir_r4.conditions.conditions import record_first_start

__all__ = [
    "STANCES",
    "AdvanceDirectiveTable",
    "DirectiveFacts",
    "DirectivePlan",
    "GeneralDirective",
    "OrderDirective",
    "directive_facts_by_patient",
    "adi_document_type_codes",
    "load_advance_directives",
    "plan_for_patient",
    "record_stance_class",
]

_DATA_FILE = Path(__file__).resolve().parents[1] / "reference_data" / "advance_directives.yaml"

# The resuscitation stances of a patient with an order document (YAML ``stances``).
STANCES = ("full_code", "dnr", "dnr_dni")
# The keys of the CodeSystem-less ``texts.treatment_preference`` table.
_PREFERENCE_KEYS = (*STANCES, "living_will")
# The tier key of code_status.yaml that means "for resuscitation".
_FULL_CODE_TIER = "full_code"


def _check_bands(table: Mapping[str, float], what: str) -> None:
    """The bands are closed, contiguous and ascending; every value is a probability."""
    previous_hi: int | None = None
    for band, value in table.items():
        lo, hi = parse_closed_age_band(band)
        if previous_hi is not None and lo != previous_hi + 1:
            raise ValueError(f"advance_directives.yaml: {what} bands must be contiguous, got {band!r}")
        previous_hi = hi
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"advance_directives.yaml: {what}[{band!r}] = {value} is not a probability")
    if not table:
        raise ValueError(f"advance_directives.yaml: {what} is empty")


class _GeneralModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    adult_min_age: int = Field(ge=0)
    completion_by_age: dict[str, float]
    illness_multiplier: dict[Literal["ill", "healthy"], float]
    living_will_share: float = Field(ge=0.0, le=1.0)
    hcpoa_share: float = Field(ge=0.0, le=1.0)
    lookback_days: tuple[int, int]

    @model_validator(mode="after")
    def _valid(self) -> _GeneralModel:
        _check_bands(self.completion_by_age, "general_directive.completion_by_age")
        if set(self.illness_multiplier) != {"ill", "healthy"} or min(self.illness_multiplier.values()) <= 0:
            raise ValueError("advance_directives.yaml: illness_multiplier needs positive ill and healthy values")
        lo, hi = self.lookback_days
        if not 0 < lo <= hi:
            raise ValueError("advance_directives.yaml: lookback_days must be [low, high] with 0 < low <= high")
        return self


class _OrderModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    polst_share_of_not_for_resuscitation: float = Field(ge=0.0, le=1.0)
    attempt_cpr_share_of_polst: float = Field(ge=0.0, le=1.0)
    decedent_polst_by_age: dict[str, float]

    @model_validator(mode="after")
    def _valid(self) -> _OrderModel:
        _check_bands(self.decedent_polst_by_age, "portable_order.decedent_polst_by_age")
        return self


class _CareExperienceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    share_with_directive: float = Field(ge=0.0, le=1.0)
    share_not_for_resuscitation: float = Field(ge=0.0, le=1.0)
    phrases: list[str] = Field(min_length=1)


class _TextsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    living_will: str = Field(min_length=1)
    hcpoa: str = Field(min_length=1)
    general: str = Field(min_length=1)
    polst: dict[str, str]
    dnr_order: dict[str, str]
    treatment_preference: dict[str, str]

    @model_validator(mode="after")
    def _complete(self) -> _TextsModel:
        if set(self.polst) != set(STANCES):
            raise ValueError(f"advance_directives.yaml: texts.polst needs exactly the stances {STANCES}")
        if set(self.dnr_order) != {"dnr", "dnr_dni"}:
            raise ValueError("advance_directives.yaml: texts.dnr_order needs exactly dnr and dnr_dni")
        if set(self.treatment_preference) != set(_PREFERENCE_KEYS):
            raise ValueError(f"advance_directives.yaml: texts.treatment_preference needs exactly {_PREFERENCE_KEYS}")
        return self


class _StanceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cpr_order_loinc_answer: str

    @field_validator("cpr_order_loinc_answer")
    @classmethod
    def _registered(cls, code: str) -> str:
        if not code_exists("loinc", code, exact=True):
            raise ValueError(f"advance_directives.yaml: LOINC code {code!r} is not registered in codes/data/")
        return code


class AdvanceDirectiveTable(BaseModel):
    """Typed content of ``reference_data/advance_directives.yaml``."""

    model_config = ConfigDict(extra="forbid")

    general_directive: _GeneralModel
    portable_order: _OrderModel
    care_experience: _CareExperienceModel
    texts: _TextsModel
    stances: dict[str, _StanceModel]

    @model_validator(mode="after")
    def _stances(self) -> AdvanceDirectiveTable:
        if set(self.stances) != set(STANCES):
            raise ValueError(f"advance_directives.yaml: stances needs exactly {STANCES}")
        return self


@cache
def load_advance_directives() -> AdvanceDirectiveTable:
    """The advance-directive table, read and checked once."""
    return AdvanceDirectiveTable.model_validate(load_validated_yaml(_DATA_FILE, AdvanceDirectiveTable))


@cache
def _not_full_snomed() -> frozenset[str]:
    """SNOMED codes of the code-status tiers that are not "for resuscitation"."""
    tiers = _load_code_status_reference()["tiers"]
    return frozenset(t["snomed"] for t in tiers if t["key"] != _FULL_CODE_TIER) - {
        t["snomed"] for t in tiers if t["key"] == _FULL_CODE_TIER
    }


@cache
def _full_snomed() -> str:
    tiers = _load_code_status_reference()["tiers"]
    return next(t["snomed"] for t in tiers if t["key"] == _FULL_CODE_TIER)


def record_stance_class(code_status: str) -> str:
    """``"full_code"`` for the "for resuscitation" code status, ``"not_full"`` for any tier
    that is not, ``""`` when the record has no code status."""
    if not code_status:
        return ""
    if code_status == _full_snomed():
        return "full_code"
    return "not_full" if code_status in _not_full_snomed() else ""


@dataclass
class _Stay:
    """The first stay of a patient with a code status of one class."""

    encounter_id: str
    admission: str
    attending: str
    airway_declined: bool


@dataclass
class DirectiveFacts:
    """What the plan of one patient is decided from, gathered over all the patient's records.

    ``add_record`` is called once per CIF record; the plan only reads the totals, so it
    does not depend on which record a bundle is built from."""

    patient_id: str = ""
    name: str = ""
    agent: str = ""
    date_of_birth: str = ""
    age: int | None = None
    first_contact: str = ""
    first_attending: str = ""
    chronic: bool = False
    inpatient: bool = False
    not_full: _Stay | None = None
    full_decedent: _Stay | None = None
    records: int = field(default=0, repr=False)

    def add_record(self, record: Mapping[str, Any]) -> None:
        """Fold one CIF record of the patient into the facts: name, birth date, the first
        contact, whether the patient has a chronic condition or an inpatient stay, and the
        earliest stay with a "not for resuscitation" code status (or, failing that, the
        earliest stay of a patient who died with a "for resuscitation" code status)."""
        patient = _o(record, "patient", {}) or {}
        self.records += 1
        self.patient_id = self.patient_id or str(_o(patient, "patient_id", "") or "")
        name = _o(patient, "name", {}) or {}
        self.name = self.name or str(_o(name, "display_name", "") or "")
        contact = _o(patient, "contact", {}) or {}
        self.agent = self.agent or str(_o(contact, "emergency_contact_name", "") or "")
        self.date_of_birth = self.date_of_birth or str(_o(patient, "date_of_birth", "") or "")
        age = _o(patient, "age", None)
        if self.age is None and isinstance(age, (int, float)):
            self.age = int(age)
        self.chronic = self.chronic or bool(_o(patient, "chronic_conditions", []) or [])
        encounters = _o(record, "encounters", []) or []
        self.inpatient = self.inpatient or any(_o(e, "encounter_type", "") == "inpatient" for e in encounters)
        start = record_first_start(record)  # type: ignore[arg-type]
        if start and (not self.first_contact or _naive(start) < _naive(self.first_contact)):
            self.first_contact = start
            self.first_attending = str(_o(encounters[0], "attending_physician_id", "") or "") if encounters else ""
        klass = record_stance_class(str(_o(record, "code_status", "") or ""))
        if not klass or not encounters:
            return
        admission = str(_o(encounters[0], "admission_datetime", "") or "")
        if not admission:
            return
        stay = _Stay(
            encounter_id=str(_o(encounters[0], "encounter_id", "") or ""),
            admission=admission,
            attending=str(_o(encounters[0], "attending_physician_id", "") or ""),
            airway_declined=bool(_o(record, "airway_declined", False)),
        )
        if klass == "not_full":
            if self.not_full is None or _naive(admission) < _naive(self.not_full.admission):
                self.not_full = stay
        elif _o(record, "deceased", False) and (
            self.full_decedent is None or _naive(admission) < _naive(self.full_decedent.admission)
        ):
            self.full_decedent = stay


def directive_facts_by_patient(records: Iterable[Mapping[str, Any]]) -> dict[str, DirectiveFacts]:
    """The facts of every patient of ``records`` (one pass; a patient has one entry)."""
    out: dict[str, DirectiveFacts] = {}
    for record in records:
        pid = str((_o(record, "patient", {}) or {}).get("patient_id", "") or "")
        if pid:
            out.setdefault(pid, DirectiveFacts()).add_record(record)
    return out


def _naive(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.replace(tzinfo=None)


@dataclass(frozen=True)
class GeneralDirective:
    """A living will, a health care power of attorney or both, written by the patient."""

    kind: Literal["living_will", "hcpoa", "living_will_and_hcpoa", "general"]
    loinc: str
    text_key: Literal["living_will", "hcpoa", "general"]
    date: str


@dataclass(frozen=True)
class OrderDirective:
    """A POLST form or a do-not-resuscitate order, written by the attending in a stay."""

    kind: Literal["polst", "dnr_order"]
    loinc: str
    stance: str
    encounter_id: str
    attending: str
    date: str


@dataclass(frozen=True)
class DirectivePlan:
    """Everything one patient has of the advance-directive resources."""

    patient_id: str
    name: str
    agent: str
    adult: bool
    first_contact: str
    first_attending: str
    general: GeneralDirective | None
    order: OrderDirective | None
    preference_key: str | None
    preference_date: str
    care_experience: str | None
    adi_answer: Literal["yes", "no"] | None
    adi_date: str


# LOINC document type of each kind (members of the US Core ADI document type value set).
_GENERAL_LOINC = {
    "living_will": "86533-7",
    "hcpoa": "64298-3",
    "living_will_and_hcpoa": "92664-2",
    "general": "42348-3",
}
_POLST_LOINC = "93037-0"
_DNR_ORDER_LOINC = "84095-9"


def adi_document_type_codes() -> list[str]:
    """Return every LOINC document type an advance-directive DocumentReference can carry (US only)."""
    return [*_GENERAL_LOINC.values(), _POLST_LOINC, _DNR_ORDER_LOINC]


def _adult_birthday(date_of_birth: str, minimum_age: int) -> date | None:
    try:
        born = date.fromisoformat(date_of_birth[:10])
    except ValueError:
        return None
    try:
        return born.replace(year=born.year + minimum_age)
    except ValueError:  # born on 29 February
        return born.replace(year=born.year + minimum_age, day=28)


def _general_directive(facts: DirectiveFacts, age: int, contact: datetime) -> GeneralDirective | None:
    table = load_advance_directives().general_directive
    if age < table.adult_min_age:
        return None
    multiplier = table.illness_multiplier["ill" if facts.chronic else "healthy"]
    probability = lookup_age_band(table.completion_by_age, age, 0.0) * multiplier
    if not select_sha_bernoulli(f"advdir|general|{facts.patient_id}", probability):
        return None
    living_will = select_sha_bernoulli(f"advdir|living_will|{facts.patient_id}", table.living_will_share)
    hcpoa = select_sha_bernoulli(f"advdir|hcpoa|{facts.patient_id}", table.hcpoa_share)
    kind: Literal["living_will", "hcpoa", "living_will_and_hcpoa", "general"]
    text_key: Literal["living_will", "hcpoa", "general"]
    if living_will and hcpoa:
        kind, text_key = "living_will_and_hcpoa", "general"
    elif living_will:
        kind, text_key = "living_will", "living_will"
    elif hcpoa:
        kind, text_key = "hcpoa", "hcpoa"
    else:
        kind, text_key = "general", "general"
    low, high = table.lookback_days
    days = low + int(sha_quantile(f"advdir|lookback|{facts.patient_id}") * (high - low + 1))
    written = contact - timedelta(days=days)
    earliest = _adult_birthday(facts.date_of_birth, table.adult_min_age)
    if earliest is not None and written.date() < earliest:
        written = datetime.combine(earliest, time(9, 0))
    if written >= contact:
        written = contact - timedelta(hours=1)
    return GeneralDirective(kind, _GENERAL_LOINC[kind], text_key, written.isoformat(timespec="seconds"))


def _order_directive(facts: DirectiveFacts, age: int) -> OrderDirective | None:
    table = load_advance_directives().portable_order
    stay = facts.not_full
    stance = "full_code"
    if stay is not None:
        stance = "dnr_dni" if stay.airway_declined else "dnr"
        polst = select_sha_bernoulli(f"advdir|polst|{facts.patient_id}", table.polst_share_of_not_for_resuscitation)
    else:
        stay = facts.full_decedent
        if stay is None:
            return None
        probability = lookup_age_band(table.decedent_polst_by_age, age, 0.0) * table.attempt_cpr_share_of_polst
        if not select_sha_bernoulli(f"advdir|polst|{facts.patient_id}", probability):
            return None
        polst = True
    kind: Literal["polst", "dnr_order"] = "polst" if polst else "dnr_order"
    return OrderDirective(
        kind=kind,
        loinc=_POLST_LOINC if polst else _DNR_ORDER_LOINC,
        stance=stance,
        encounter_id=stay.encounter_id,
        attending=stay.attending,
        date=stay.admission,
    )


def plan_for_patient(facts: DirectiveFacts) -> DirectivePlan | None:
    """The plan of the patient ``facts`` describe, or ``None`` when the patient has no
    first contact (nothing to date a document against)."""
    if not facts.patient_id or not facts.first_contact:
        return None
    contact = _naive(facts.first_contact)
    age = age_in_years(facts.date_of_birth, contact.date()) if facts.date_of_birth else None
    if age is None:
        age = facts.age if facts.age is not None else 0
    general_table = load_advance_directives().general_directive
    adult = age >= general_table.adult_min_age
    general = _general_directive(facts, age, contact)
    order = _order_directive(facts, age)

    preference_key: str | None = None
    preference_date = ""
    if order is not None:
        preference_key, preference_date = order.stance, order.date
    elif general is not None and general.text_key != "hcpoa":
        preference_key, preference_date = "living_will", general.date

    care = load_advance_directives().care_experience
    probability = (
        care.share_not_for_resuscitation
        if facts.not_full is not None
        else care.share_with_directive
        if (general is not None or order is not None)
        else 0.0
    )
    phrase = (
        care.phrases[sha_index(f"advdir|care_phrase|{facts.patient_id}", len(care.phrases))]
        if select_sha_bernoulli(f"advdir|care|{facts.patient_id}", probability)
        else None
    )

    documents = [d.date for d in (general, order) if d is not None]
    adi_answer: Literal["yes", "no"] | None = None
    adi_date = facts.first_contact
    if documents:
        adi_answer = "yes"
        latest = max([contact, *(_naive(d) for d in documents)])
        adi_date = facts.first_contact if latest == contact else latest.isoformat(timespec="seconds")
    elif adult and facts.inpatient:
        adi_answer = "no"
    return DirectivePlan(
        patient_id=facts.patient_id,
        name=facts.name,
        agent=facts.agent,
        adult=adult,
        first_contact=facts.first_contact,
        first_attending=facts.first_attending,
        general=general,
        order=order,
        preference_key=preference_key,
        preference_date=preference_date,
        care_experience=phrase,
        adi_answer=adi_answer,
        adi_date=adi_date,
    )
