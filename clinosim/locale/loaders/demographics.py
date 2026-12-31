"""Demographics / names / addresses / formatting / terminology /
code-mapping locale loaders, plus the trio of yaml validators that
guard those files.

Extracted from the historical god-file ``clinosim/locale/loader.py`` as
step C2c of the full-review Phase C locale split, continuing B1 /
C2a (clinical) / C2b (medical display).

The three ``_validate_*`` helpers are kept with the loaders they guard
(same source of truth: a validator and its yaml belong together).
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.countries import country_code
from clinosim.country_profile import supported_countries
from clinosim.locale._io import (
    _FALLBACK_DEMOGRAPHICS,
    _FALLBACK_FORMATTING,
    _FALLBACK_NAMES,
    _LOCALE_DIR,
    _country_dir,
    _load_yaml,
)

_TABLES_BY_SEX = (
    ("sex_ratio",),
    ("physiology", "bmi"),
    ("physiology", "height_cm"),
    ("lifestyle_distribution", "smoking"),
    ("lifestyle_distribution", "alcohol"),
)


def _reject_sex_word_keys(data: dict) -> None:
    """A table by sex is keyed ``M`` / ``F`` (naming specification). A ``male`` / ``female`` key would be read as
    absent and the built-in default used in its place, so it is an error here."""
    for path in _TABLES_BY_SEX:
        table: Any = data
        for key in path:
            table = table.get(key) if isinstance(table, dict) else None
        words = sorted({"male", "female"} & set(table)) if isinstance(table, dict) else []
        if words:
            raise ValueError(f"demographics.yaml: {'.'.join(path)} is keyed {words}; a table by sex is keyed M / F")


def _validate_demographics(data: dict) -> None:
    """Validate demographics.yaml at load time — fail loud on weight violations.

    Checks the OPTIONAL lifestyle_distribution block (smoking + alcohol per
    sex_key). The fallback ``_FALLBACK_DEMOGRAPHICS`` has no lifestyle block,
    so a missing block is a valid state (skip). When the block IS present,
    validate that each distribution has only non-negative weights with sum > 0 —
    these are the preconditions for
    ``normalize_probabilities(..., fallback="raise")`` at the
    ``population/engine.py`` callsites (smoking_dist :170, alcohol_dist :180).
    """
    if not isinstance(data, dict):
        raise ValueError(f"demographics.yaml: top-level must be a dict, got {type(data).__name__}")
    _reject_sex_word_keys(data)
    lifestyle = data.get("lifestyle_distribution")
    if lifestyle is None:
        return  # OK: optional block absent
    if not isinstance(lifestyle, dict):
        raise ValueError(f"demographics.yaml: lifestyle_distribution must be a dict, got {type(lifestyle).__name__}")
    for behavior in ("smoking", "alcohol"):
        per_sex = lifestyle.get(behavior)
        if per_sex is None:
            continue  # OK: behavior absent
        if not isinstance(per_sex, dict):
            raise ValueError(
                f"demographics.yaml: lifestyle_distribution.{behavior} must be a dict, got {type(per_sex).__name__}"
            )
        for sex_key, dist in per_sex.items():
            if not isinstance(dist, dict):
                raise ValueError(
                    f"demographics.yaml: lifestyle_distribution.{behavior}."
                    f"{sex_key!r} must be a dict, got {type(dist).__name__}"
                )
            weights: list[float] = []
            for level, w in dist.items():
                try:
                    w_f = float(w)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"demographics.yaml: lifestyle_distribution.{behavior}."
                        f"{sex_key!r}.{level!r} weight non-numeric: {w!r}"
                    ) from exc
                if w_f < 0:
                    raise ValueError(
                        f"demographics.yaml: lifestyle_distribution.{behavior}."
                        f"{sex_key!r}.{level!r} has negative weight {w_f}"
                    )
                weights.append(w_f)
            if weights and sum(weights) <= 0:
                raise ValueError(
                    f"demographics.yaml: lifestyle_distribution.{behavior}.{sex_key!r} has zero-sum weights {weights}"
                )


def _validate_names(data: dict) -> None:
    """Validate names.yaml — surnames + given_names lists with non-negative weights.

    Tolerates the ``_FALLBACK_NAMES`` dict (which has small but valid weights).
    For each list present (``surnames`` / ``given_names_male`` /
    ``given_names_female``), requires each weight to be non-negative and the sum
    to be > 0 (precondition for ``normalize_probabilities(..., fallback="raise")``
    in population/engine.py callsites :485 and :517). An absent list is OK
    (validator does not require all three).
    """
    if not isinstance(data, dict):
        raise ValueError(f"names.yaml: top-level must be a dict, got {type(data).__name__}")
    for key in ("surnames", "given_names_male", "given_names_female"):
        items = data.get(key)
        if items is None:
            continue  # OK: optional list absent
        if not isinstance(items, list):
            raise ValueError(f"names.yaml: {key!r} must be a list, got {type(items).__name__}")
        if not items:
            continue  # OK: empty list (upstream normalize_probabilities raises on empty)
        weights: list[float] = []
        for entry in items:
            if not isinstance(entry, dict):
                raise ValueError(f"names.yaml: {key!r} entry must be a dict, got {entry!r}")
            try:
                w = float(entry.get("weight", 0))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"names.yaml: {key!r}.{entry.get('name')!r} weight non-numeric: {entry.get('weight')!r}"
                ) from exc
            if w < 0:
                raise ValueError(f"names.yaml: {key!r}.{entry.get('name')!r} has negative weight {w}")
            weights.append(w)
        if weights and sum(weights) <= 0:
            raise ValueError(f"names.yaml: {key!r} has zero-sum weights")


def _validate_addresses(data: dict) -> None:
    """Validate addresses.yaml — cities list with non-negative weights.

    Tolerates missing / empty cities (upstream ``_generate_household_address``
    has a ``if not cities: return`` guard). When cities are present, requires
    non-negative weights with sum > 0 (precondition for
    ``normalize_probabilities(..., fallback="raise")`` at
    population/engine.py:664).
    """
    if not isinstance(data, dict):
        raise ValueError(f"addresses.yaml: top-level must be a dict, got {type(data).__name__}")
    cities = data.get("cities")
    if cities is None:
        return  # OK: empty fallback ({}) takes this path
    if not isinstance(cities, list):
        raise ValueError(f"addresses.yaml: 'cities' must be a list, got {type(cities).__name__}")
    if not cities:
        return  # OK: empty list (upstream guards against use)
    weights: list[float] = []
    for entry in cities:
        if not isinstance(entry, dict):
            raise ValueError(f"addresses.yaml: cities entry must be a dict, got {entry!r}")
        try:
            w = float(entry.get("weight", 1))
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"addresses.yaml: cities entry {entry.get('city')!r} weight non-numeric: {entry.get('weight')!r}"
            ) from exc
        if w < 0:
            raise ValueError(f"addresses.yaml: cities entry {entry.get('city')!r} has negative weight {w}")
        weights.append(w)
    if sum(weights) <= 0:
        raise ValueError("addresses.yaml: cities has zero-sum weights")


@lru_cache(maxsize=16)
def load_names(country: str) -> dict[str, Any]:
    """Load person name data for a country."""
    data = _load_yaml(_country_dir(country) / "names.yaml", fallback=_FALLBACK_NAMES)
    _validate_names(data)
    return data


@lru_cache(maxsize=16)
def load_naming_rules(country: str) -> dict[str, Any]:
    """Load naming rules for a country from shared/naming_rules.yaml."""
    all_rules = _load_yaml(_LOCALE_DIR / "shared" / "naming_rules.yaml", fallback={})
    # Issue #3143: the country's own rules; a country without an entry
    # raises instead of reading the US rules.
    return all_rules[country_code(country).lower()]


@lru_cache(maxsize=32)
@lru_cache(maxsize=32)
def load_code_mapping(domain: str, country: str) -> dict[str, str]:
    """Load code mapping for a domain.

    Example: load_code_mapping("lab", "JP") -> {"CRP": "5C070", ...}

    META #1804 Phase 2.e (#1765 close): for ``domain == "drug"``, the
    returned mapping is now UNIONed with the Phase 1b drug-identity
    catalog (``clinosim/codes/data/drugs.yaml``). The legacy
    ``code_mapping_drug.yaml`` entries win on key collision for
    backwards compat; catalog entries fill the gap for drug names the
    legacy yaml never registered. Pre-Phase 2.e the US cohort emit path
    missed RxNorm coding on ~26 % of MedicationRequests because 78 of
    the catalog's 147 drug_ids had no matching legacy name entry.
    """
    legacy = _load_yaml(_country_dir(country) / f"code_mapping_{domain}.yaml", fallback={})
    if domain != "drug":
        return legacy
    # Union with catalog (legacy wins on conflict).
    # The country's drug code system (country profile, Issue #3143).
    from clinosim.codes import system_key_for

    code_field = system_key_for("drug", country)
    merged: dict[str, str] = {}
    try:
        from clinosim.codes.drugs import all_drug_ids, resolve_drug

        drug_ids = all_drug_ids()
    except Exception:
        return legacy
    for drug_id in drug_ids:
        try:
            rec = resolve_drug(drug_id)
        except Exception:
            continue
        en = (rec.names.get("en") or "").strip()
        code = (rec.codes.get(code_field) or "").strip()
        if en and code and en not in legacy:
            merged[en] = code
    merged.update(legacy)
    return merged


def drug_code(drug_ref: str, country: str) -> tuple[str, str] | None:
    """``(system_key, code)`` emitted for a drug (catalog id, English name or
    alias) in ``country``: the drug code mapping, which unions the catalog with
    the legacy ``code_mapping_drug.yaml``; ``None`` when the drug has no code
    there (Issue #2262)."""
    from clinosim.codes.drugs import drug_system_key, find_drug

    rec = find_drug(drug_ref)
    name = rec.names.get("en", "") if rec else drug_ref
    code = load_code_mapping("drug", country).get(name, "")
    return (drug_system_key(code, country), code) if code else None


class _CkdMarkers(BaseModel):
    """How the kidney disease is recognised in a problem list."""

    model_config = ConfigDict(extra="forbid")

    prefix: str
    end_stage_markers: list[str]


class _PrefixRule(BaseModel):
    """A problem-list entry recognised by the start of its code."""

    model_config = ConfigDict(extra="forbid")

    prefix: str


class _CombinationTargets(BaseModel):
    """The emitted code by stage group."""

    model_config = ConfigDict(extra="forbid")

    stage_1_to_4: str
    end_stage: str


class _HypertensiveCkdRule(BaseModel):
    """``hypertensive_ckd`` of ``diagnosis_combinations.yaml``."""

    model_config = ConfigDict(extra="forbid")

    hypertension_code: str
    ckd: _CkdMarkers
    heart_failure: _PrefixRule
    targets: dict[str, _CombinationTargets]
    heart_failure_without_ckd: str


class _DiagnosisCombinations(BaseModel):
    """``locale/<cc>/diagnosis_combinations.yaml``."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, str] = Field(default_factory=dict)
    hypertensive_ckd: _HypertensiveCkdRule | None = None


@lru_cache(maxsize=8)
def load_diagnosis_combinations(country: str) -> _DiagnosisCombinations:
    """``locale/<cc>/diagnosis_combinations.yaml``: the combination-coding rules of a
    country (no rule for a country without the file, e.g. JP; Issue #5089)."""
    data = _load_yaml(_country_dir(country) / "diagnosis_combinations.yaml", fallback={}) or {}
    return _DiagnosisCombinations.model_validate(data)


def combined_diagnosis_code(code: str, country: str, chronic_codes: Sequence[str]) -> str:
    """The combination code that replaces ``code`` for a patient whose list is ``chronic_codes``, else ``""``.

    US ICD-10-CM presumes hypertension with chronic kidney disease to be hypertensive kidney disease
    (I12.-, with heart failure I13.-; Guidelines I.C.9.a.2) and hypertension with heart failure to be
    hypertensive heart disease (I11.0; Guidelines I.C.9.a.1), so the simulator's ``I10`` is emitted as
    that code beside the ``N18.-`` stage code. Only the emitted code changes: the record keeps ``I10``.
    The rule is ``diagnosis_combinations.yaml`` (``hypertensive_ckd``); a country without the file, or a
    list with neither the kidney disease nor heart failure, gets ``""``.
    """
    rule = load_diagnosis_combinations(country_code(country)).hypertensive_ckd
    if rule is None or code != rule.hypertension_code:
        return ""
    codes = [c for c in chronic_codes if c]
    heart_failure = any(c.startswith(rule.heart_failure.prefix) for c in codes)
    if not any(c.startswith(rule.ckd.prefix) for c in codes):
        return rule.heart_failure_without_ckd if heart_failure else ""
    end_stage = any(c in rule.ckd.end_stage_markers for c in codes)
    targets = rule.targets["with_heart_failure" if heart_failure else "without_heart_failure"]
    return targets.end_stage if end_stage else targets.stage_1_to_4


def changes_combined_code(code: str, country: str) -> bool:
    """Whether ``code`` on a patient's list can change what :func:`combined_diagnosis_code` returns for another code."""
    rule = load_diagnosis_combinations(country_code(country)).hypertensive_ckd
    if rule is None:
        return False
    return code.startswith((rule.ckd.prefix, rule.heart_failure.prefix)) or code in rule.ckd.end_stage_markers


def map_diagnosis_code(code: str, country: str, sex: str = "", chronic_codes: Sequence[str] | None = None) -> str:
    """Translate an internal chronic/history diagnosis base code to its locale code.

    US maps internal category/WHO codes (I50, E78, I21, ...) to billable ICD-10-CM
    leaves; JP maps identity (WHO ICD-10 category codes are valid as-is). Codes absent
    from the locale map pass through unchanged — disease primary diagnoses are already
    specific (e.g. I21.9, A41.9) and stay untouched. See locale/<c>/code_mapping_diagnosis.

    Sex-conditional targets (Issue #957): a mapping value may be a dict of the
    form ``{default: "<code>", by_sex: {F: "<code>", M: "<code>"}}`` when the
    ICD-10-CM leaf splits by patient sex (currently only C50 breast cancer,
    which resolves to ``C50.919`` for female patients and ``C50.929`` for
    male patients). Pass ``sex`` at every per-person call site; callers that
    omit it get the ``default`` target (which for C50 is the female leaf,
    the ~99 %-of-cases pick).

    Dedup is intentionally done on the *internal* base code by the caller, not on the
    mapped code, so a current acute MI (primary I21.9) still suppresses a duplicate
    "old MI" chronic entry rather than emitting both.

    Combination coding (Issue #5089): pass the patient's chronic codes as ``chronic_codes`` and a code that
    ICD-10-CM combines with another of them is returned as the combination code (US ``I10`` with CKD is
    ``I12.9`` / ``I12.0``, see :func:`combined_diagnosis_code`). Without ``chronic_codes`` the code maps alone.
    """
    if not code:
        return code
    if chronic_codes:
        combined = combined_diagnosis_code(code, country, chronic_codes)
        if combined:
            return combined
    target = load_code_mapping("diagnosis", country_code(country)).get(code, code)
    if isinstance(target, dict):
        by_sex = target.get("by_sex") or {}
        sex_norm = (sex or "").upper()[:1]  # "F"/"M"/"" — first char, case-fold
        if sex_norm in ("F", "M") and sex_norm in by_sex:
            return str(by_sex[sex_norm])
        return str(target.get("default", code))
    return target


def map_family_history_code(code: str, country: str) -> str:
    """Locale code of a relative's condition in family history: the
    :func:`map_diagnosis_code` target, except a personal-history Z-code
    target (Z86.*, Z87.*, Z82.*: "the patient's own past"), which does not
    fit a relative — then the code passes through. FHIR
    ``FamilyMemberHistory`` and the narrative family history read the same
    code (Issue #2994)."""
    mapped = map_diagnosis_code(code, country)
    if mapped.startswith("Z"):
        return code
    return mapped


def lab_code(lab_name: str, country: str) -> tuple[str, str] | None:
    """``(system_key, code)`` of a lab result for ``country``: LOINC for the
    US, JLAC10 for JP, from ``code_mapping_lab.yaml``; ``None`` when the
    analyte is unmapped (Issue #2261)."""
    from clinosim.codes import system_key_for

    code = load_code_mapping("lab", country).get(lab_name, "")
    return (system_key_for("lab", country), code) if code else None


def lab_codes(lab_name: str) -> tuple[str, ...]:
    """Every code a lab result carries across the supported locales (US LOINC,
    JP JLAC10), read from ``code_mapping_lab.yaml`` (Issue #2301).

    For checks that read a mixed or unknown-locale cohort and must recognise an
    analyte by code without restating the codes.
    """
    codes = (load_code_mapping("lab", country).get(lab_name, "") for country in supported_countries())
    return tuple(dict.fromkeys(c for c in codes if c))


@lru_cache(maxsize=8)
def load_formatting(country: str) -> dict[str, Any]:
    """Load formatting rules for a country (date, time, units)."""
    return _load_yaml(_country_dir(country) / "formatting.yaml", fallback=_FALLBACK_FORMATTING)


@lru_cache(maxsize=8)
def _load_demographics_cached(country: str) -> dict[str, Any]:
    """Internal cached loader for raw demographics YAML (no mutation)."""
    data = _load_yaml(_country_dir(country) / "demographics.yaml", fallback=_FALLBACK_DEMOGRAPHICS)
    _validate_demographics(data)
    return data


def load_demographics(country: str) -> dict[str, Any]:
    """Load demographic data for population generation.

    Injects ``_country`` into the returned dict so downstream consumers
    (e.g. activate_patient) can determine locale without an extra argument.
    The underlying YAML is cached; this function returns a fresh shallow copy
    each call so callers may safely mutate the top-level dict.
    """
    result = dict(_load_demographics_cached(country))
    result["_country"] = country
    return result


@lru_cache(maxsize=8)
def load_marital_status(country: str) -> dict[str, Any]:
    """Marital status by sex and age band, and the emergency-contact
    relationship conditional on it (``marital_status.yaml``, Issue #3189).

    Returns ``{}`` for a country without the file (no fallback to another
    country's data). Raises ``ValueError`` when a present file lacks a
    section the activator reads.
    """
    data = _load_yaml(_country_dir(country) / "marital_status.yaml", fallback={}) or {}
    if not data:
        return {}
    sections = {"adult_min_age", "minor_code", "distribution", "emergency_contact"}
    if set(data) != sections:
        raise ValueError(f"marital_status.yaml ({country}): sections {sorted(data)} != {sorted(sections)}")
    contact = data["emergency_contact"]
    minor = contact.get("minor_relationships")
    if not isinstance(minor, dict) or not minor or any(float(w) <= 0 for w in minor.values()):
        raise ValueError(f"marital_status.yaml ({country}): minor_relationships must be non-empty positive weights")
    return data


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _CodeRef(_Strict):
    system: str
    code: str


class _AgeShare(_Strict):
    max_age: int = Field(ge=0)
    share: float = Field(ge=0, le=1)


def _ascending(bands: list[_AgeShare]) -> list[_AgeShare]:
    if not bands or [b.max_age for b in bands] != sorted({b.max_age for b in bands}):
        raise ValueError("age bands must be non-empty with strictly ascending max_age")
    return bands


class _SexualOrientation(_Strict):
    codes: dict[str, _CodeRef]
    min_age: int = Field(ge=0)
    recorded_share: float = Field(ge=0, le=1)
    declined_share: float = Field(ge=0, le=1)
    non_straight_share_by_age: list[_AgeShare]
    non_straight_split: dict[str, float]


class _GenderIdentity(_Strict):
    codes: dict[str, _CodeRef]
    min_age: int = Field(ge=0)
    recorded_share: float = Field(ge=0, le=1)
    declined_share: float = Field(ge=0, le=1)
    transgender_share: float = Field(ge=0, le=1)
    overall_non_straight_share: float = Field(gt=0, le=1)
    nonbinary_share_of_transgender: float = Field(ge=0, le=1)


class _Language(_Strict):
    interpreter_codes: dict[str, _CodeRef]
    interpreter_needed_share_by_age: list[_AgeShare]
    home_language_weights: dict[str, float]


class _Email(_Strict):
    min_age: int = Field(ge=0)
    on_file_share_by_age: list[_AgeShare]
    domains: list[str] = Field(min_length=1)


class _MiddleName(_Strict):
    share: float = Field(ge=0, le=1)


class _TribalEntity(_Strict):
    code: str
    weight: float = Field(gt=0)


class _TribalAffiliation(_Strict):
    race_slug: str
    recorded_share: float = Field(ge=0, le=1)
    enrolled_share: float = Field(ge=0, le=1)
    entities: list[_TribalEntity] = Field(min_length=1)


class _IndividualSex(_Strict):
    codes: dict[str, _CodeRef]


class UsCoreDemographics(_Strict):
    """``locale/<cc>/sogi_demographics.yaml`` (Issue #4829)."""

    individual_sex: _IndividualSex
    sexual_orientation: _SexualOrientation
    gender_identity: _GenderIdentity
    language: _Language
    email: _Email
    middle_name: _MiddleName
    tribal_affiliation: _TribalAffiliation


@lru_cache(maxsize=8)
def load_us_core_demographics(country: str) -> dict[str, Any]:
    """Shares behind the US Core patient demographic elements (individual sex,
    gender identity, sexual orientation, tribal affiliation, interpreter needed,
    middle name, email) from ``sogi_demographics.yaml``.

    Returns ``{}`` for a country without the file (no fallback to another
    country's data). Raises ``ValueError`` when a present file does not match
    ``UsCoreDemographics`` (a missing block, a share outside 0 to 1, age bands
    that do not ascend).
    """
    data = _load_yaml(_country_dir(country) / "sogi_demographics.yaml", fallback={}) or {}
    if not data:
        return {}
    model = UsCoreDemographics.model_validate(data)
    for bands in (
        model.sexual_orientation.non_straight_share_by_age,
        model.language.interpreter_needed_share_by_age,
        model.email.on_file_share_by_age,
    ):
        _ascending(bands)
    return data


@lru_cache(maxsize=8)
def load_addresses(country: str) -> dict[str, Any]:
    """Load address/phone data for a country."""
    data = _load_yaml(_country_dir(country) / "addresses.yaml", fallback={})
    _validate_addresses(data)
    return data
