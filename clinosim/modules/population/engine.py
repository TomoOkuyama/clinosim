"""Population engine — v0.1-beta: catchment area generation + life events.

Generates a lightweight population registry (Layer 1), runs monthly life events,
and produces care-seeking decisions that trigger hospital encounters.
"""

from __future__ import annotations

import calendar
import dataclasses
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from clinosim import determinism
from clinosim.age_bands import parse_closed_age_band, pediatric_upper_age_years
from clinosim.fired_counters import count
from clinosim.modules._shared import random_day_of_month
from clinosim.modules.clinical_course.person_attributes import CATEGORY, derived_icd_code, load_person_attributes
from clinosim.modules.clinical_course.risk_factors import RiskFactors, compile_risk_factors
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.severity import sample_severity
from clinosim.modules.immunization.engine import is_flu_vaccine_licensed_on, seasonal_flu_coverage
from clinosim.modules.population._chemo import (
    _chemo_cycle_events as _chemo_cycle_events,
)
from clinosim.modules.population._chemo import (
    sample_active_chemo_regimen as sample_active_chemo_regimen,
)
from clinosim.modules.population._chronic import (
    ChronicConditionSpec as ChronicConditionSpec,
)
from clinosim.modules.population._chronic import (
    _bmi_category_probabilities as _bmi_category_probabilities,
)
from clinosim.modules.population._chronic import (
    _expected_comorbidity_multiplier as _expected_comorbidity_multiplier,
)
from clinosim.modules.population._chronic import (
    _expected_lifestyle_multiplier as _expected_lifestyle_multiplier,
)
from clinosim.modules.population._chronic import (
    _parse_chronic_prevalence as _parse_chronic_prevalence,
)
from clinosim.modules.population._chronic import (
    _smoking_status_probabilities as _smoking_status_probabilities,
)
from clinosim.modules.population._chronic import (
    _target_prev_at_age_legacy as _target_prev_at_age_legacy,
)
from clinosim.modules.population._condition_visits import condition_visit_events
from clinosim.modules.population._demographics import (
    _care_seeking_threshold_mean as _care_seeking_threshold_mean,
)
from clinosim.modules.population._demographics import (
    _derive_rh_factor as _derive_rh_factor,
)
from clinosim.modules.population._demographics import (
    _disease_monthly_rate_from_locale as _disease_monthly_rate_from_locale,
)
from clinosim.modules.population._demographics import (
    _load_demographics as _load_demographics,
)
from clinosim.modules.population._demographics import (
    _parse_age_distribution as _parse_age_distribution,
)
from clinosim.modules.population._demographics import (
    _sample_age_band as _sample_age_band,
)
from clinosim.modules.population._demographics import (
    _sample_blood_type as _sample_blood_type,
)
from clinosim.modules.population._demographics import (
    _sample_ethnicity as _sample_ethnicity,
)
from clinosim.modules.population._demographics import (
    _sample_race as _sample_race,
)
from clinosim.modules.population._demographics import (
    _sex_ratio_male_probability as _sex_ratio_male_probability,
)
from clinosim.modules.population._household_thresholds import (
    AVG_HOUSEHOLD_SIZE_DEFAULT,
    HOUSEHOLD_LANDLINE_PROBABILITY_DEFAULT,
    HOUSEHOLD_SIZE_WEIGHTED_CHOICES,
    WIFE_KEEPS_MAIDEN_PROBABILITY_DEFAULT,
)
from clinosim.modules.population._population_thresholds import (
    BMI_CLAMP_DEFAULT,
    BMI_MEAN_FEMALE_DEFAULT,
    BMI_MEAN_MALE_DEFAULT,
    BMI_OBESE_THRESHOLD,
    BMI_OVERWEIGHT_THRESHOLD,
    BMI_STD_DEFAULT,
    CARE_SEEKING_THRESHOLD_SD_DEFAULT,
    MAX_CARE_SEEKING_CLAMP,
    MIN_CARE_SEEKING_CLAMP,
    MOBILE_PHONE_MIN_AGE,
)
from clinosim.modules.population._population_workflow_thresholds import (
    CHRONIC_VISIT_INITIAL_MONTH_CAP_EXCLUSIVE,
    CHRONIC_VISITS_MAX_PER_YEAR,
    DIABETIC_RETINOPATHY_ICD10_CODE,
    DIABETIC_RETINOPATHY_PROBABILITY,
    EVENT_MID_OF_MONTH_DAY,
    FLU_VAX_MONTHS,
    FLU_VAX_PROBABILITY,
    HEALTH_SCREENING_MAX_AGE,
    HEALTH_SCREENING_MIN_AGE,
    HEALTH_SCREENING_MONTH_END_EXCLUSIVE,
    HEALTH_SCREENING_MONTH_START,
    MIN_RANDOM_MONTH,
    MIXED_CONDITIONS_MIN_AGE_DEFAULT,
    MIXED_CONDITIONS_MIN_CHRONIC_DEFAULT,
    MIXED_CONDITIONS_PROBABILITY_DEFAULT,
    PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER,
    RANDOM_MONTH_MAX_EXCLUSIVE,
    UNKNOWN_CONDITION_AGE_FACTOR_DEFAULT,
    UNKNOWN_CONDITION_BASE_RATE_DEFAULT,
    UNKNOWN_CONDITION_MIN_AGE_DEFAULT,
    UNKNOWN_CONDITION_PATTERNS_FALLBACK,
    UNKNOWN_CONDITION_SEVERITY_BETA_ALPHA,
    UNKNOWN_CONDITION_SEVERITY_BETA_BETA,
    is_flu_vaccination_candidate,
)
from clinosim.modules.population._pregnancy import (
    _PERINATAL_STAGE_COUNTERS as _PERINATAL_STAGE_COUNTERS,
)
from clinosim.modules.population._pregnancy import (
    _PREGNANCY_ELIGIBLE_MAX_AGE as _PREGNANCY_ELIGIBLE_MAX_AGE,
)
from clinosim.modules.population._pregnancy import (
    _PREGNANCY_ELIGIBLE_MIN_AGE as _PREGNANCY_ELIGIBLE_MIN_AGE,
)
from clinosim.modules.population._pregnancy import (
    _annual_conception_rate as _annual_conception_rate,
)
from clinosim.modules.population._pregnancy import (
    _perinatal_stage_incr as _perinatal_stage_incr,
)
from clinosim.modules.population._pregnancy import (
    _pregnancy_lifecycle_events as _pregnancy_lifecycle_events,
)
from clinosim.modules.population.attributes import sample_category
from clinosim.modules.population.pediatric_anthropometry import (
    pediatric_bmi_params as _peds_bmi_params,
)
from clinosim.modules.population.person_identity import (
    _generate_household_address as _generate_household_address,
)
from clinosim.modules.population.person_identity import (
    _sample_occupation as _sample_occupation,
)
from clinosim.modules.population.person_identity import (
    _sample_surname as _sample_surname,
)
from clinosim.modules.population.person_identity import (
    generate_phone,
    load_name_data,
    sample_given_name,
)
from clinosim.seeding import PHASE_ELECTIVE_BOOKING, derive_phase_rng
from clinosim.types.population import (
    HospitalizationSummary,
    LifeEvent,
    PersonRecord,
)

__all__ = [
    "MAX_CARE_SEEKING_CLAMP",
    "MIN_CARE_SEEKING_CLAMP",
    "CARE_SEEKING_THRESHOLD_SD_DEFAULT",
    "HospitalizationSummary",
    "LifeEvent",
    "PersonRecord",
]

# Issue #957: ICD codes that may appear in demographics ``chronic_prevalence``
# yaml but represent time-boxed states rather than truly chronic diseases.
# The chronic sampling loop skips them: they are never appended to
# ``PersonRecord.chronic_conditions``.
#
# - Z34 (encounter for supervision of normal pregnancy): tracked as an
#   OPEN ``TemporalStatePeriod`` on ``person.state_periods`` while the
#   pregnancy is active; the pregnancy-lifecycle generator handles it.
# - Z37 (outcome of delivery): derived by the FHIR emit adapter from
#   ``state_history("pregnancy")`` entries with ``outcome="delivered"``.
#   This replaces an earlier "chronic proxy" past-birth
#   marker, upgrading it from an independently-sampled Bernoulli to a
#   biology-consistent record of the woman's actual delivered
#   pregnancies (one Z37 problem-list-item per delivered period).
_STATE_PERIOD_CHRONIC_CODES = frozenset({"Z34", "Z37"})


@dataclass
class Household:
    """A household of the generated population: its id, members, region and the latent value that
    correlates the insurance-card holding of its members.
    """

    household_id: str
    member_ids: list[str] = field(default_factory=list)  # ``PopulationRegistry.persons`` holds the persons
    region: str = "urban"
    # Issue #1581 — intra-household latent for identity-timeline sampling.
    # `assign_identities` stamps this on each household from a shared
    # `rng.standard_normal()` draw so later per-person entry points (e.g.
    # when a newborn joins the household mid-sim) can re-use the SAME
    # latent and preserve the intra-household card-holding correlation
    # the batch pass established. ``None`` means ``assign_identities``
    # has not run yet for this household (e.g. test fixture that bypasses
    # the enricher) — the per-person entry falls back to a 0.0 latent
    # (no correlation).
    identity_latent: float | None = None


@dataclass
class PopulationRegistry:
    """All households and persons of the generated population, and the ids present at the end of
    initial generation, so that persons added later (such as newborns) can be told apart.
    """

    households: list[Household] = field(default_factory=list)
    persons: dict[str, PersonRecord] = field(default_factory=dict)
    # Snapshot of person_ids present at the end of initial population
    # generation. Any pid in `.persons` that is not
    # in this set was added mid-simulation (e.g. a newborn registered by
    # `clinosim.modules.population.newborn.register_newborn`). Downstream
    # code uses this to tell the initial persons from the ones added later.
    initial_person_ids: set[str] = field(default_factory=set)

    def get_person(self, person_id: str) -> PersonRecord | None:
        return self.persons.get(person_id)

    def members_of(self, household: Household) -> list[PersonRecord]:
        """The persons living in ``household``, in the order they joined it."""
        return [self.persons[person_id] for person_id in household.member_ids]

    @property
    def total_persons(self) -> int:
        return len(self.persons)


@dataclass
class _PopulationSources:
    """The locale reference data a population is generated from."""

    country: str
    start_date: date
    demo: dict
    chronic_data: dict[str, ChronicConditionSpec]
    name_data: dict
    naming_rules: dict
    addr_data: dict


@dataclass
class _HouseholdDraw:
    """What every member of one household shares."""

    household: Household
    address: dict
    phone_home: str
    has_landline: bool
    surname: dict
    size: int


def _open_household(h_idx: int, src: _PopulationSources, rng: np.random.Generator) -> _HouseholdDraw:
    hh = Household(household_id=f"HH-{h_idx + 1:06d}")

    # Generate household address (shared by all members)
    hh_addr = _generate_household_address(src.addr_data, rng)
    hh_phone_home = generate_phone(src.addr_data, "landline", rng)
    has_landline = rng.random() < src.addr_data.get("contact_rules", {}).get(
        "household_has_landline_probability", HOUSEHOLD_LANDLINE_PROBABILITY_DEFAULT
    )

    # Household family name — rule depends on country
    # "shared": all members share one surname (JP, CN traditional)
    # "mostly_shared": most share, but wife may keep maiden (~20% US)
    # "not_shared": each person has own surname (KR, ES)
    household_surname = _sample_surname(src.name_data, rng)

    # Household size: 1-4 (weighted)
    hh_size = int(rng.choice(HOUSEHOLD_SIZE_WEIGHTED_CHOICES))
    return _HouseholdDraw(hh, hh_addr, hh_phone_home, has_landline, household_surname, hh_size)


def _birthday_year(start: date, age: int, month: int, day: int) -> int:
    """Year of the birthday that makes a person ``age`` years old on ``start``."""
    return start.year - age if (month, day) <= (start.month, start.day) else start.year - age - 1


def _sample_age_sex_dob(src: _PopulationSources, rng: np.random.Generator) -> tuple[int, str, date]:
    demo, start = src.demo, src.start_date
    # Age from distribution
    age_band = _sample_age_band(demo, rng)
    age = int(rng.integers(age_band[0], age_band[1] + 1))

    # Sex ratio from YAML — supports optional age-conditional band
    # lookup so cohorts can reproduce the elderly-female skew produced
    # by female longevity (Issue #741). When the demographics YAML
    # omits `sex_ratio.age_conditional`, this collapses to the
    # existing single-probability behaviour (RNG-shape neutral).
    male_prob = _sex_ratio_male_probability(demo, age)
    sex = "M" if rng.random() < male_prob else "F"
    # The date of birth is placed so the person's age on the simulation start
    # date (``start``) is exactly the age drawn above: the birthday falls in
    # the year ``start.year - age`` when it has already passed on the start
    # month and day, otherwise one year earlier. The draws are unchanged (a
    # month, then a day of that month). An age-0 person is born in the twelve
    # months before the start, so is already born when the simulation begins
    # (Issue #1774), and a 29 February birthday in a year without one is
    # 28 February.
    dob_month = int(rng.integers(MIN_RANDOM_MONTH, RANDOM_MONTH_MAX_EXCLUSIVE))
    dob_day = random_day_of_month(rng, start.year - age, dob_month)
    dob_year = _birthday_year(start, age, dob_month, dob_day)
    if dob_day > calendar.monthrange(dob_year, dob_month)[1]:
        dob_day = calendar.monthrange(dob_year, dob_month)[1]
        dob_year = _birthday_year(start, age, dob_month, dob_day)
    dob = date(dob_year, dob_month, dob_day)
    return age, sex, dob


def _sample_bmi(src: _PopulationSources, age: int, sex: str, rng: np.random.Generator) -> float:
    """BMI from the physiology section (height is not stored on the person)."""
    phys = src.demo.get("physiology") or {}
    bmi_cfg = phys.get("bmi") or {}
    sex_key = "M" if sex == "M" else "F"

    # Pediatric branch (age below the pediatric cut-off): sample
    # BMI from the growth-chart median at this age / sex instead
    # of the adult-only distribution. Pre-fix a 4-year-old would
    # inherit the adult mean (~26) and the activator then paired
    # it with an adult height, giving a stored weight ~75 kg —
    # physically impossible.
    peds_bmi = _peds_bmi_params(src.country, sex, age) if age < pediatric_upper_age_years() else None
    if peds_bmi is not None:
        count("anthropometry.pediatric.bmi_params")
        bmi_mean = peds_bmi["mean"]
        bmi_std = peds_bmi["std"]
        bmi_clamp = bmi_cfg.get("clamp", BMI_CLAMP_DEFAULT)
    else:
        bmi_mean = (bmi_cfg.get(sex_key) or {}).get(
            "mean", BMI_MEAN_MALE_DEFAULT if sex == "M" else BMI_MEAN_FEMALE_DEFAULT
        )
        bmi_std = (bmi_cfg.get(sex_key) or {}).get("std", BMI_STD_DEFAULT)
        bmi_clamp = bmi_cfg.get("clamp", BMI_CLAMP_DEFAULT)
    bmi = float(np.clip(rng.normal(bmi_mean, bmi_std), bmi_clamp[0], bmi_clamp[1]))

    return bmi


def _sample_lifestyle(src: _PopulationSources, age: int, sex: str, rng: np.random.Generator) -> tuple[str, str]:
    """Smoking and alcohol (sex-specific distributions).

    Minors (age < LEGAL_ADULT_AGE) are never smokers and never drink, so
    nothing is drawn for them. The population module treats 20 as the adult
    threshold for both locales (JP legal age; the US figure is 21).
    """
    smoking_status = sample_category("smoking_status", src.demo, sex, age, rng)
    alcohol_use = sample_category("alcohol_use", src.demo, sex, age, rng)
    return smoking_status, alcohol_use


def _member_surname(
    src: _PopulationSources, household_surname: dict, m_idx: int, sex: str, rng: np.random.Generator
) -> dict:
    """Family name under the locale's household surname rule."""
    surname_rule = src.naming_rules.get("household_surname_rule", "shared")
    if surname_rule == "shared":
        # All members share household surname (JP)
        return household_surname
    if surname_rule == "mostly_shared":
        # First member sets surname; spouse may keep maiden with some probability
        maiden_prob = src.naming_rules.get("wife_keeps_maiden_probability", WIFE_KEEPS_MAIDEN_PROBABILITY_DEFAULT)
        if m_idx == 0:
            return household_surname
        if m_idx == 1 and sex == "F" and rng.random() < maiden_prob:
            # Spouse keeps maiden name
            return _sample_surname(src.name_data, rng)
        return household_surname
    if surname_rule == "not_shared":
        # Each person has own surname (KR, ES)
        if m_idx == 0:
            return household_surname
        return _sample_surname(src.name_data, rng)
    return household_surname


def _sample_chronic_conditions(
    src: _PopulationSources,
    age: int,
    sex: str,
    bmi: float,
    smoking_status: str,
    alcohol_use: str,
    rng: np.random.Generator,
) -> list[str]:
    """The prevalence-sampled chronic conditions, with accumulated multipliers
    from comorbidity correlations and lifestyle."""
    demo, chronic_data = src.demo, src.chronic_data
    comorbidity_cfg = demo.get("comorbidity_correlations") or {}
    lifestyle_mults = demo.get("lifestyle_risk_multipliers") or {}
    bmi_cfg_lm = lifestyle_mults.get("bmi") or {}
    bmi_thresholds = bmi_cfg_lm.get("thresholds") or {
        "overweight": BMI_OVERWEIGHT_THRESHOLD,
        "obese": BMI_OBESE_THRESHOLD,
    }
    smoking_cfg_lm = lifestyle_mults.get("smoking") or {}
    alcohol_cfg_lm = lifestyle_mults.get("alcohol") or {}
    sex_key = "M" if sex == "M" else "F"

    bmi_cat: str | None = None
    if bmi >= bmi_thresholds.get("obese", BMI_OBESE_THRESHOLD):
        bmi_cat = "obese"
    elif bmi >= bmi_thresholds.get("overweight", BMI_OVERWEIGHT_THRESHOLD):
        bmi_cat = "overweight"

    def _scaled_probability(code: str, base_prev: float, conditions: list[str]) -> float:
        # Comorbidity correlation multiplier (from already-sampled conditions)
        corr_mult = 1.0
        for existing_code in conditions:
            corr_mult *= (comorbidity_cfg.get(existing_code) or {}).get(code, 1.0)
        # Lifestyle multipliers (per-patient realized values)
        life_mult = 1.0
        if bmi_cat:
            life_mult *= (bmi_cfg_lm.get(bmi_cat) or {}).get(code, 1.0)
        life_mult *= (smoking_cfg_lm.get(smoking_status) or {}).get(code, 1.0)
        life_mult *= (alcohol_cfg_lm.get(alcohol_use) or {}).get(code, 1.0)
        # Population-expected compound multiplier over (age, sex)
        e_corr = _expected_comorbidity_multiplier(chronic_data, code, age, sex, comorbidity_cfg)
        e_life = _expected_lifestyle_multiplier(demo, code, sex_key, age)
        e_compound = e_corr * e_life
        # Rescale base so E[per-patient prob] ≈ base_prev (the target
        # marginal). Guard against pathological zero.
        scaled_base = base_prev / e_compound if e_compound > 0.0 else base_prev
        return min(1.0, scaled_base * corr_mult * life_mult)

    # base_prev in yaml is the TARGET MARGINAL prevalence in the sampled
    # population (B-3). Rescale by the population-expected compound
    # multiplier so per-patient sampling preserves that marginal while
    # comorbidity + lifestyle multipliers still shape WHICH patients
    # get the condition. See population/README.md
    # "Marginal-preserving prevalence".
    conditions: list[str] = []
    for code, spec in chronic_data.items():
        if spec.sex and spec.sex != sex:
            continue  # e.g., BPH (N40) is male-only
        # Z34 (encounter for supervision of normal pregnancy) and Z37
        # (outcome of delivery) are temporal-state markers, not chronic
        # conditions: pregnancy state lives in ``person.state_periods`` via the
        # pregnancy-lifecycle generator and the Z37 past-birth marker is derived
        # from state_history in the FHIR emit adapter, so no problem-list
        # item is drawn for them here.
        if code in _STATE_PERIOD_CHRONIC_CODES:
            continue
        for (lo, hi), base_prev in spec.age_ranges.items():
            if not (lo <= age <= hi):
                continue
            final_prev = _scaled_probability(code, base_prev, conditions)
            if rng.random() < final_prev:
                conditions.append(code)

    # Issue #957 augment_sex_bands: opposite-sex activation for a
    # previously-single-sex code (currently only C50 male ~1 % of
    # total). Drawn from the same ``rng`` as the primary path.
    for code, spec in chronic_data.items():
        aug_base = spec.augment_prevalence_at(age, sex)
        if aug_base <= 0.0:
            continue
        if code in conditions:
            continue  # already assigned via primary path (defensive)
        # Lifestyle + comorbidity multipliers use the same math as the
        # primary path.
        if code in _STATE_PERIOD_CHRONIC_CODES:
            continue  # temporal-state markers — see primary loop
        final_prev = _scaled_probability(code, aug_base, conditions)
        if rng.random() < final_prev:
            conditions.append(code)
    return conditions


def _add_derived_conditions(conditions: list[str], smoking_status: str, alcohol_use: str) -> None:
    """Conditions that follow from already-sampled attributes (no draw)."""
    # Clinical-coherence mutex: F33 (recurrent depressive disorder)
    # subsumes F32 (depressive episode, single) per ICD-10-CM
    # §F30-F39. Both are drawn independently in the prevalence
    # loop above (``F32`` ~10-13 %, ``F33`` ~3-4 % in US) so a
    # non-trivial fraction of adults land with both. The mutex is
    # applied AFTER both Bernoulli draws: it filters the resulting
    # ``conditions`` list and draws nothing.
    # See ``clinosim/modules/population/condition_mutex.py``.
    from clinosim.modules.population.condition_mutex import (
        apply_depression_mutex,
    )

    apply_depression_mutex(conditions)

    # The E66 (overweight / obesity) Condition is not coded here (Issue #4776):
    # the BMI is measured for everyone, and the metabolic ``e66_bmi`` enricher
    # (POST_POPULATION) records E66 at the documented coding rate of the BMI
    # class, adults only. Coding every adult by BMI tier (Issues #1126, #1272,
    # #1284) gave 30 % of US adults an E66.3 and made that gate dead code.

    # Issue #1134 (Substance Use): SDOH-derived Condition insertion.
    # Rationale: ``smoking_status`` / ``alcohol_use`` are already
    # sampled attributes on PersonRecord (SDOH social-history
    # Observation codes). Cross-resource consistency requires that
    # patients labeled ``current`` smoker or ``heavy`` drinker also
    # carry an ICD chronic Condition (F17.210 nicotine dependence /
    # F10.20 alcohol dependence uncomplicated). Analytics that
    # filter Conditions for smoking-related risk were previously
    # blind to the SDOH-encoded classification.
    # Deterministic (derives from already-sampled attributes), no
    # rng draw. Same insertion phase as E66 (after
    # chronic loops, before care-seeking threshold).
    # See Issue #1137 for the design.
    # The codes are in the declarations of the two attributes (``derived_conditions``): F17.210 nicotine
    # dependence for a current smoker, F10.20 alcohol dependence for a heavy drinker.
    for attribute_id, level in (("smoking_status", smoking_status), ("alcohol_use", alcohol_use)):
        code = derived_icd_code(attribute_id, level)
        if code:
            conditions.append(code)


def _sample_care_seeking_threshold(src: _PopulationSources, age: int, rng: np.random.Generator) -> float:
    """Care seeking threshold (JP: lower = more willing).

    care-seeking threshold from locale (JP: 20% reflects 健診
    culture; US: 30% baseline). Issue #922: the mean is now
    age-conditional so the flat threshold is not artificially over-passing
    pediatric well-child + immunization visits into the emitted cohort.
    RNG-shape neutral — one `rng.normal(mean, sd)` call per person
    regardless of which band matches.
    """
    cs = src.demo.get("care_seeking") or {}
    cs_mean = _care_seeking_threshold_mean(src.demo, age)
    cs_sd = float(cs.get("threshold_sd", CARE_SEEKING_THRESHOLD_SD_DEFAULT))
    threshold = float(rng.normal(cs_mean, cs_sd))
    return max(MIN_CARE_SEEKING_CLAMP, min(MAX_CARE_SEEKING_CLAMP, threshold))


def _seed_person_extras(person: PersonRecord, country: str, start_year: int, rng: np.random.Generator) -> None:
    """Additions after the person is built: single-gene
    carriers, CKD below 60 and the sim-start longitudinal snapshot."""
    # Issue #1581: sample single-gene carrier status for every
    # catalogued disease. Affected persons get the ICD code appended to
    # chronic_conditions.
    from clinosim.locale.loader import load_single_gene_diseases
    from clinosim.modules.population.single_gene_inheritance import (
        apply_initial_carrier_sampling,
    )

    sgd_catalog = (load_single_gene_diseases() or {}).get("single_gene_diseases") or {}
    if sgd_catalog:
        for affected_code in apply_initial_carrier_sampling(person, sgd_catalog, rng):
            if affected_code not in person.chronic_conditions:
                person.chronic_conditions.append(affected_code)
    # CKD below 60 (Issue #2023): a Bernoulli draw per the
    # locale's ckd_under60_prevalence.yaml, applied before the
    # longitudinal snapshot so the stage ladder sees the code.
    from clinosim.modules.population._ckd_under60 import assign_ckd_under60

    assign_ckd_under60(person, country, rng)
    # Longitudinal subsystem (Issue #1695) — seed each
    # person's longitudinal_history at the sim-start year so
    # per-encounter emit (physiology / activator) can read via
    # ``state_at`` from year 1 onward. Non-DM persons get an
    # empty snapshot (scope gate drops the HbA1c attribute);
    # further attributes populate additional continuous
    # latents / stages / events here when they are added.
    from clinosim.modules.longitudinal.engine import initial_snapshot

    initial_snapshot(person, year=start_year, init_rng=rng, country=country)
    # Longitudinal (Issue #1705): seed the per-person
    # BMI drift chain from the just-generated Layer-1 bmi value
    # so the sim-start snapshot's continuous["bmi"] matches
    # person.bmi exactly, instead of resampling from the yaml's
    # dummy initial distribution. Only adults participate in
    # BMI drift (yaml's requires_age_band: [18, 120]).
    if person.longitudinal_history and person.age >= 18:
        person.longitudinal_history[-1].continuous["bmi"] = float(person.bmi)


def _generate_person(
    src: _PopulationSources,
    draw: _HouseholdDraw,
    pid: str,
    m_idx: int,
    rng: np.random.Generator,
) -> PersonRecord:
    """One household member, drawing from ``rng`` in a fixed order: age, sex,
    date of birth, blood type, BMI, lifestyle, given name, surname, chronic
    conditions, care-seeking threshold, mobile phone, occupation, race and
    ethnicity, then the single-gene, CKD and longitudinal initialisation."""
    demo, country = src.demo, src.country
    age, sex, dob = _sample_age_sex_dob(src, rng)
    blood_type = _sample_blood_type(demo, rng)
    bmi = _sample_bmi(src, age, sex, rng)
    smoking_status, alcohol_use = _sample_lifestyle(src, age, sex, rng)
    # Given name (sex-appropriate)
    given = sample_given_name(src.name_data, sex, rng)
    member_surname = _member_surname(src, draw.surname, m_idx, sex, rng)
    conditions = _sample_chronic_conditions(src, age, sex, bmi, smoking_status, alcohol_use, rng)
    _add_derived_conditions(conditions, smoking_status, alcohol_use)
    threshold = _sample_care_seeking_threshold(src, age, rng)
    # Phone: generate mobile for adults
    mobile = generate_phone(src.addr_data, "mobile", rng) if age >= MOBILE_PHONE_MIN_AGE else ""

    hh_addr = draw.address
    person = PersonRecord(
        person_id=pid,
        household_id=draw.household.household_id,
        age=age,
        sex=sex,
        date_of_birth=dob,
        family_name=member_surname.get("kanji", member_surname.get("name", "")),
        given_name=given.get("kanji", given.get("name", "")),
        phonetic=f"{member_surname.get('kana', '')} {given.get('kana', '')}".strip() or None,
        blood_type=blood_type,
        rh_factor=_derive_rh_factor(pid, country),
        postal_code=hh_addr.get("postal_code", ""),
        state=hh_addr.get("state", ""),
        city=hh_addr.get("city", ""),
        address_line=hh_addr.get("line", ""),
        phone_home=draw.phone_home if draw.has_landline else "",
        phone_mobile=mobile if age >= MOBILE_PHONE_MIN_AGE else "",
        chronic_conditions=conditions,
        occupation=_sample_occupation(demo, age, sex, rng),
        bmi=bmi,
        smoking_status=smoking_status,
        alcohol_use=alcohol_use,
        care_seeking_threshold=threshold,
        # Issue #1581 — race / ethnicity are drawn once here and stored on
        # the person. The activator still falls back to its own per-call
        # sampling for test fixtures that bypass the initial cohort generator.
        race=_sample_race(demo, rng),
        ethnicity=_sample_ethnicity(demo, rng),
    )
    _seed_person_extras(person, country, src.start_date.year, rng)
    return person


def generate_population(
    size: int,
    country: str,
    rng: np.random.Generator,
    start_date: date | None = None,
    demo: dict | None = None,
) -> PopulationRegistry:
    """Generate a catchment area population with households.

    ``start_date`` is the first day of the simulation window (Issue #5044):
    every person's stored age is their age on that day, their date of birth
    is placed to match, and the longitudinal history starts in its year.
    ``None`` takes the start of the default window of ``SimulatorConfig``.
    """
    if start_date is None:
        from clinosim.types.config import SimulatorConfig

        start_date = date.fromisoformat(SimulatorConfig.model_fields["time_range"].default[0])
    registry = PopulationRegistry()
    if demo is None:
        demo = _load_demographics(country)
    incidence_risk_factors(demo)  # a wrong risk factor stops the run before the population is drawn
    avg_household_size = demo.get("average_household_size", AVG_HOUSEHOLD_SIZE_DEFAULT)
    n_households = int(size / avg_household_size)

    # Load name data and naming rules
    from clinosim.locale.loader import load_addresses, load_naming_rules

    src = _PopulationSources(
        country=country,
        start_date=start_date,
        demo=demo,
        chronic_data=_parse_chronic_prevalence(demo),
        name_data=load_name_data(country),
        naming_rules=load_naming_rules(country),
        addr_data=load_addresses(country),
    )

    person_count = 0
    # ``n_households`` is only an estimate (size / mean household size); the
    # drawn households can sum to fewer than ``size`` people, so keep opening
    # households until the requested head count is reached.
    h_idx = -1
    while h_idx + 1 < n_households or person_count < size:
        h_idx += 1
        draw = _open_household(h_idx, src, rng)
        for m_idx in range(draw.size):
            if person_count >= size:
                break
            person_count += 1
            pid = f"POP-{person_count:06d}"
            person = _generate_person(src, draw, pid, m_idx, rng)
            draw.household.member_ids.append(pid)
            registry.persons[pid] = person

        registry.households.append(draw.household)

    # Issue #1564: snapshot the initial person set so persons
    # added mid-simulation (e.g. newborns from `register_newborn`) can be
    # distinguished from the initial cohort. Deterministic — same pids as
    # we just inserted into `registry.persons`.
    registry.initial_person_ids = set(registry.persons.keys())

    return registry


def _random_date_in_year(rng: np.random.Generator, year: int) -> date:
    """A uniform month, then a uniform day of that month (two draws)."""
    month = int(rng.integers(MIN_RANDOM_MONTH, RANDOM_MONTH_MAX_EXCLUSIVE))
    return date(year, month, random_day_of_month(rng, year, month))


ELECTIVE_ADMISSION_EVENT = "elective_admission"
"""The ``event_type`` of a scheduled admission in ``disease_incidence``."""


ACUTE_INCIDENCE = "acute_incidence"
"""The decision point of a monthly onset (``clinical_course.decision_points``)."""

_OCCUPATIONS_BY_AGE: frozenset[str] = frozenset(
    {
        "infant",
        "preschool",
        "elementary_student",
        "middle_school_student",
        "high_school_student",
        "student",
        "retired",
        "other",
    }
)
"""The occupations ``person_identity._sample_occupation`` gives by age, next to the working-age table of the locale."""


def _risk_factor_levels(demo: dict) -> dict[str, frozenset[str]]:
    """The levels a ``by`` table of the locale may list: the declared levels of each person attribute, narrowed
    to the levels the locale draws where it has the table."""
    levels: dict[str, frozenset[str]] = {
        attribute.id: frozenset(attribute.levels)
        for attribute in load_person_attributes().values()
        if attribute.value_type == CATEGORY
    }
    working = (demo.get("occupation_distribution") or {}).get("working_age") or {}
    if working:
        levels["occupation"] = frozenset(working) | _OCCUPATIONS_BY_AGE
    smoking = (demo.get("lifestyle_distribution") or {}).get("smoking") or {}
    statuses = frozenset(status for by_sex in smoking.values() for status in (by_sex or {}))
    if statuses:
        levels["smoking_status"] = statuses
    return levels


def incidence_risk_factors(demo: dict) -> dict[str, RiskFactors]:
    """The checked ``risk_factors`` list of every ``disease_incidence`` entry that has one.

    An unknown condition, a condition that is not evaluated yet, or a level the locale does not have stops the
    run with the file and the key path.
    """
    levels = _risk_factor_levels(demo)
    country = demo.get("_country", "?")
    if demo.get("disease_risk_multipliers"):
        raise ValueError(
            f"demographics.yaml ({country}): disease_risk_multipliers is no longer read; write each row as a line of "
            "disease_incidence.<disease>.risk_factors (docs/design-guides/decision-points-spec.md section 4)"
        )
    compiled: dict[str, RiskFactors] = {}
    for disease_id, spec in (demo.get("disease_incidence") or {}).items():
        where = f"demographics.yaml ({country}): disease_incidence.{disease_id}.risk_factors"
        factors = compile_risk_factors(ACUTE_INCIDENCE, spec.get("risk_factors"), where, levels=levels)
        if factors:
            compiled[disease_id] = factors
    return compiled


def _sorted_age_rates(incidence: dict) -> dict[str, list[tuple[int, float]]]:
    """Each disease's age-band rates as ``(band lower age, rate)`` pairs in age order.

    Sorted once per call of the generator: sorting inside the per-person loop cost 12 s on a p=2000 five-year run
    (2026-10-18)."""
    tables: dict[str, list[tuple[int, float]]] = {}
    for disease_id, spec in incidence.items():
        age_rates = spec.get("age_rates", spec.get("age_rates_among_hf", {}))
        if age_rates:
            tables[disease_id] = sorted(((int(k), float(v)) for k, v in age_rates.items()), key=lambda x: x[0])
    return tables


def _calibrated_monthly_rate(
    person: PersonRecord,
    disease_id: str,
    disease_spec: dict,
    sorted_age_rates: list[tuple[int, float]] | None,
    demo: dict,
    month: int,
    inpatient_departments: frozenset[str] | None,
) -> float | None:
    """The monthly rate of one ``disease_incidence`` entry for a person before any risk factor: the rate of
    the person's age band, sex and month. None when the person cannot have the event (the hospital has no
    ward for it, or the person lacks the condition the entry requires)."""
    if not sorted_age_rates:
        return None

    required_ward = disease_spec.get("requires_inpatient_ward")
    if required_ward and required_ward not in (inpatient_departments or ()):
        return None

    # Prerequisite check (e.g., HF exacerbation requires I50)
    prereq = disease_spec.get("prerequisite_condition")
    if prereq:
        prereqs = [prereq] if isinstance(prereq, str) else list(prereq)
        if not any(p in person.chronic_conditions for p in prereqs):
            return None

    sex_ratio = disease_spec.get("sex_ratio_female", 1.0)
    disease_seasonal = demo.get("seasonal_modifiers", {}).get(disease_id, {})
    return _disease_monthly_rate_from_locale(person, month, sorted_age_rates, sex_ratio, disease_seasonal)


def _age_band_start(sorted_age_rates: list[tuple[int, float]], age: int) -> int:
    """The lower age of the ``age_rates`` band ``age`` falls in (the first band for a younger age)."""
    start = sorted_age_rates[0][0] if sorted_age_rates else 0
    for min_age, _rate in sorted_age_rates:
        if age >= min_age:
            start = min_age
    return start


def _rescaling_means(
    registry: PopulationRegistry,
    incidence: dict,
    sorted_age_rates_by_disease: dict[str, list[tuple[int, float]]],
    risk_factors_by_disease: dict[str, RiskFactors],
    demo: dict,
    month: int,
    event_date: date,
    inpatient_departments: frozenset[str] | None,
) -> dict[str, dict[tuple[int, str], float]]:
    """Per entry with a risk factor that keeps the overall rate (``keeps_overall_rate: true``): the mean
    product of those lines over the people of each age band and sex who can have the event this month,
    each person weighted by the person's rate without those lines (the monthly rate times the other lines).

    Dividing a person's rate by the mean of the person's band and sex leaves the sum of the rates of the
    band where it is without those lines: the line moves the events between the people of the band. The
    weight matters when the people a kept line holds for also carry another line more often (a smoker has
    coronary disease more often, and coronary disease multiplies the heart attack rate): a plain mean
    would then leave the sum higher. Nothing is drawn. An entry without such a line is absent from the
    result.
    """
    means: dict[str, dict[tuple[int, str], float]] = {}
    # What each condition evaluated to for a person, shared by the entries (as in the draw).
    holds_by_person: dict[str, dict[str, bool]] = {}
    for disease_id, factors in risk_factors_by_disease.items():
        spec = incidence.get(disease_id)
        if spec is None or not factors.has_rescaled_entries:
            continue
        age_rates = sorted_age_rates_by_disease.get(disease_id) or []
        sums: dict[tuple[int, str], float] = {}
        weights: dict[tuple[int, str], float] = {}
        for person in registry.persons.values():
            if not person.is_in_population_at(event_date):
                continue
            base = _calibrated_monthly_rate(person, disease_id, spec, age_rates, demo, month, inpatient_departments)
            if not base:
                continue
            cell = (_age_band_start(age_rates, person.age), person.sex)
            holds = holds_by_person.setdefault(person.person_id, {})
            weight = base * factors.unrescaled_product(person, holds)
            sums[cell] = sums.get(cell, 0.0) + weight * factors.rescaled_product(person, holds)
            weights[cell] = weights.get(cell, 0.0) + weight
        # A band where every product is 0 has no rate to share out: it is left as it is.
        means[disease_id] = {cell: total / weights[cell] for cell, total in sums.items() if total > 0.0}
    return means


def _disease_event(
    person: PersonRecord,
    disease_id: str,
    disease_spec: dict,
    sorted_age_rates: list[tuple[int, float]] | None,
    risk_factors: RiskFactors | None,
    holds: dict[str, bool],
    demo: dict,
    year: int,
    month: int,
    rng: np.random.Generator,
    inpatient_departments: frozenset[str] | None,
    rescaling: dict[tuple[int, str], float] | None = None,
) -> LifeEvent | None:
    """One person's draw for one ``disease_incidence`` entry in one month: the event, or ``None``.

    ``risk_factors`` is the entry's compiled list (:func:`incidence_risk_factors`); ``holds`` is the person's
    condition results of this month, shared by the entries. ``rescaling`` is the entry's weighted mean product of the
    lines that keep the overall rate, by age band and sex (:func:`_rescaling_means`); the rate is divided by it.
    """
    base = _calibrated_monthly_rate(
        person, disease_id, disease_spec, sorted_age_rates, demo, month, inpatient_departments
    )
    if base is None:
        return None
    rate = base
    if risk_factors is not None:
        rate = risk_factors.apply(rate, person, holds)
        if rescaling:
            rate /= rescaling.get((_age_band_start(sorted_age_rates or [], person.age), person.sex), 1.0)

    # Prior hospitalization for the same disease increases recurrence risk
    if hasattr(person, "hospitalization_history"):
        prior_same = [h for h in person.hospitalization_history if h.disease_id == disease_id]
        if prior_same:
            rate *= PRIOR_HOSPITALIZATION_RECURRENCE_MULTIPLIER

    if rng.random() >= rate:
        return None

    # Severity from the disease-YAML distribution × comorbidity modifiers
    # (FP-SEV-MODEL, c2). The continuous score feeds the hospitalization gate
    # below and re-derives the same category via category_from_score.
    _category, severity = sample_severity(load_disease_protocol(disease_id), person, rng)

    # Hospitalization decision
    event_type = disease_spec.get("event_type", "acute_disease_onset")
    if disease_spec.get("always_hospitalize"):
        requires_hospital = True
    else:
        threshold = person.care_seeking_threshold
        # Age-based threshold modifier
        age_mods = disease_spec.get("hospitalization_threshold_modifier_by_age", {})
        if age_mods:
            for age_str in sorted(age_mods.keys(), key=int, reverse=True):
                if person.age >= int(age_str):
                    threshold *= float(age_mods[age_str])
                    break
        # Flat modifier
        flat_mod = disease_spec.get("hospitalization_threshold_modifier")
        if flat_mod is not None:
            threshold *= float(flat_mod)
        requires_hospital = severity > threshold
    return LifeEvent(
        person_id=person.person_id,
        event_type=event_type,
        event_date=date(year, month, random_day_of_month(rng, year, month)),
        severity=severity,
        disease_id=disease_id,
        requires_hospital=requires_hospital,
        condition_type="known_disease",
    )


def generate_monthly_events(
    registry: PopulationRegistry,
    year: int,
    month: int,
    rng: np.random.Generator,
    country: str,
    demo: dict | None = None,
    inpatient_departments: frozenset[str] | None = None,
) -> list[LifeEvent]:
    """Generate life events for one month across the population.

    ``disease_incidence`` entries with ``requires_inpatient_ward: <dept>``
    (admissions only a unit of that department takes, e.g. psychiatry,
    Issue #2132) fire only when ``inpatient_departments`` contains it.
    ``prerequisite_condition`` may list several codes (any one qualifies).

    Iterates every person in the registry. Newborns registered mid-sim
    (perinatal delivery handler → ``register_newborn``) are picked up
    on the NEXT month's call automatically once Issue #1596 Step 2
    collapsed generation + dispatch into the same per-month loop — no
    ``person_filter`` kwarg is required (Step 4 removed it).
    """
    events: list[LifeEvent] = []
    event_date = date(year, month, EVENT_MID_OF_MONTH_DAY)

    # Load country-specific epidemiology from locale
    if demo is None:
        demo = _load_demographics(country)
    incidence = demo.get("disease_incidence", {})

    sorted_age_rates_by_disease = _sorted_age_rates(incidence)
    risk_factors_by_disease = incidence_risk_factors(demo)
    monthly_incidence = {d: spec for d, spec in incidence.items() if spec.get("event_type") != ELECTIVE_ADMISSION_EVENT}
    rescaling_by_disease = _rescaling_means(
        registry,
        monthly_incidence,
        sorted_age_rates_by_disease,
        risk_factors_by_disease,
        demo,
        month,
        event_date,
        inpatient_departments,
    )

    for person in registry.persons.values():
        # Only persons in the population on this month's event date
        # (born and enrolled, not yet dead) fire events (Issues #2166 /
        # #2168). A death later in the month does not suppress the event.
        if not person.is_in_population_at(event_date):
            continue

        holds: dict[str, bool] = {}
        for disease_id, disease_spec in incidence.items():
            # A scheduled admission is booked ahead on its own stream (generate_elective_bookings).
            if disease_spec.get("event_type") == ELECTIVE_ADMISSION_EVENT:
                continue
            event = _disease_event(
                person,
                disease_id,
                disease_spec,
                sorted_age_rates_by_disease.get(disease_id),
                risk_factors_by_disease.get(disease_id),
                holds,
                demo,
                year,
                month,
                rng,
                inpatient_departments,
                rescaling_by_disease.get(disease_id),
            )
            if event is not None:
                events.append(event)

        # --- Unknown-cause conditions ---
        unknown_cfg = demo.get("unknown_conditions", {})
        unknown_min_age = unknown_cfg.get("min_age", UNKNOWN_CONDITION_MIN_AGE_DEFAULT)
        unknown_base_rate = unknown_cfg.get("base_rate", UNKNOWN_CONDITION_BASE_RATE_DEFAULT)
        unknown_age_factor = unknown_cfg.get("age_factor", UNKNOWN_CONDITION_AGE_FACTOR_DEFAULT)
        unknown_patterns = unknown_cfg.get("patterns", UNKNOWN_CONDITION_PATTERNS_FALLBACK)
        if person.age >= unknown_min_age:
            unknown_rate = unknown_base_rate * (1.0 + (person.age - unknown_min_age) * unknown_age_factor)
            if rng.random() < unknown_rate:
                pattern = str(rng.choice(unknown_patterns))
                unk_severity = float(
                    rng.beta(UNKNOWN_CONDITION_SEVERITY_BETA_ALPHA, UNKNOWN_CONDITION_SEVERITY_BETA_BETA)
                )
                events.append(
                    LifeEvent(
                        person_id=person.person_id,
                        event_type="unknown_condition",
                        event_date=date(year, month, random_day_of_month(rng, year, month)),
                        severity=unk_severity,
                        disease_id=f"unknown_{pattern}",
                        requires_hospital=unk_severity > person.care_seeking_threshold,
                        condition_type="unknown",
                    )
                )

    return [_upgraded_to_mixed(event, registry, demo, rng) for event in events]


def _upgraded_to_mixed(
    event: LifeEvent, registry: PopulationRegistry, demo: dict, rng: np.random.Generator
) -> LifeEvent:
    """``event``; a hospitalised known-disease event of an older, multimorbid person becomes a mixed one by chance."""
    mixed_cfg = demo.get("mixed_conditions", {})
    if event.condition_type != "known_disease" or not event.requires_hospital:
        return event
    person = registry.persons.get(event.person_id)
    if (
        person
        and person.age >= mixed_cfg.get("min_age", MIXED_CONDITIONS_MIN_AGE_DEFAULT)
        and len(person.chronic_conditions)
        >= mixed_cfg.get("min_chronic_conditions", MIXED_CONDITIONS_MIN_CHRONIC_DEFAULT)
        and rng.random() < mixed_cfg.get("probability", MIXED_CONDITIONS_PROBABILITY_DEFAULT)
    ):
        return dataclasses.replace(event, condition_type="mixed")
    return event


def generate_elective_bookings(
    registry: PopulationRegistry,
    year: int,
    month: int,
    master_seed: int,
    country: str,
    demo: dict | None = None,
    inpatient_departments: frozenset[str] | None = None,
) -> list[LifeEvent]:
    """The scheduled admissions (``event_type: elective_admission``) of one month, booked before the month comes.

    A scheduled admission has a visit up to six weeks before it, so it has to be known by then (Issue #5211). Each
    person's draw for a disease and month has a stream of its own, so it does not depend on when it is made relative
    to the other events. The person is taken as known at the booking; whether the admission then happens is decided
    on its day.
    """
    if demo is None:
        demo = _load_demographics(country)
    incidence = {
        disease_id: spec
        for disease_id, spec in demo.get("disease_incidence", {}).items()
        if spec.get("event_type") == ELECTIVE_ADMISSION_EVENT
    }
    rates = _sorted_age_rates(incidence)
    risk_factors_by_disease = incidence_risk_factors(demo)
    event_date = date(year, month, EVENT_MID_OF_MONTH_DAY)
    rescaling_by_disease = _rescaling_means(
        registry, incidence, rates, risk_factors_by_disease, demo, month, event_date, inpatient_departments
    )
    events: list[LifeEvent] = []
    for person in registry.persons.values():
        if not person.is_in_population_at(event_date):
            continue
        holds: dict[str, bool] = {}
        for disease_id, spec in incidence.items():
            key = f"{person.person_id}|{disease_id}|{year:04d}-{month:02d}"
            rng = derive_phase_rng(master_seed, PHASE_ELECTIVE_BOOKING, key)
            event = _disease_event(
                person,
                disease_id,
                spec,
                rates.get(disease_id),
                risk_factors_by_disease.get(disease_id),
                holds,
                demo,
                year,
                month,
                rng,
                inpatient_departments,
                rescaling_by_disease.get(disease_id),
            )
            if event is not None:
                events.append(_upgraded_to_mixed(event, registry, demo, rng))
    return events


_CALENDAR_SCREENINGS: tuple[str, ...] = ("colonoscopy_screening", "mammography_screening")
"""Cancer screenings the healthcare calendar schedules, in draw order."""


def _is_calendar_screening_offered(
    condition_id: str, person: PersonRecord, age: int, year: int, prng: np.random.Generator
) -> bool:
    """Whether ``person`` attends the screening ``condition_id`` in ``year``
    (Issue #2870), per the protocol's ``screening_schedule``.

    Draws one uptake roll for every person of the screening's sex at or above
    its age band (no roll above the band). The screening is due once every
    ``interval_years``: each person's cycle phase is a stream-free hash, so a
    10-yearly colonoscopy falls in the same decade slot every cycle and two
    colonoscopies are never closer than the interval.
    """
    from clinosim.modules.encounter.protocol import screening_schedule

    schedule = screening_schedule(condition_id)
    lo, hi = parse_closed_age_band(schedule.eligible_age)
    if schedule.sex != "any" and person.sex != schedule.sex:
        return False
    if age < lo:
        return False
    if age > hi or prng.random() >= schedule.annual_uptake:
        return False
    interval = schedule.interval_years
    if interval == 1:
        return True
    phase = determinism.sha_index(f"clinosim:screening-cycle:v1|{condition_id}|{person.person_id}", interval)
    return (year + phase) % interval == 0


def generate_healthcare_calendar(
    registry: PopulationRegistry,
    year: int,
    country: str,
    rng: np.random.Generator,
) -> list[LifeEvent]:
    """Generate a year's healthcare calendar for ALL population members.

    Covers every person in the population during ``year``:
    - Pediatric encounters (``modules.pediatric.calendar``)
    - Pregnancy lifecycle events
    - Chronic follow-up visits, for persons with a condition that has a
      ``chronic_followup`` schedule (shortest interval, capped per year)
    - Annual health screening (age 40-89), gated by the locale's
      ``preventive_care.annual_screening_participation``
    - Flu vaccination (age 65+ or 2+ chronic conditions, Oct-Dec), at the
      immunization schedule's per-season coverage for the person's age / sex
      (``immunization.engine.seasonal_flu_coverage``), else the locale's
      ``preventive_care.flu_vaccination_probability``; none before the
      person may have a flu vaccine (6 months, Issue #2979)
    - Colonoscopy screening (age 45-75, every 10 years) and mammography
      screening (women 40-74), per their protocols' ``screening_schedule``
    - Diabetic retinopathy screening (persons with E11.9)
    - Chemotherapy cycle visits for cancer patients on a cycle-based regimen

    Acute disease events are generated separately by generate_monthly_events();
    non-admitted ED visits are drawn by the simulator's ED-slot phase
    (``clinosim/simulator/phases/_ed_slot.py``).
    """
    events: list[LifeEvent] = []

    # Load follow-up schedules
    from clinosim.locale.loader import (
        chronic_followup_interval_months,
        chronic_visits_max_per_year,
        load_chronic_followup,
    )

    followup_data = load_chronic_followup()

    # F1: spawn one independent child generator per person instead
    # of consuming a single shared stream sequentially across the whole
    # population. Each person's own draw *count* varies with their own
    # age/sex/chronic_conditions (e.g. whether the flu-vaccination /
    # colonoscopy / mammography branches below draw at all), so with a single
    # shared stream, any change to ONE person's state shifts every
    # later-iterated person's stream position — cascading a change for one
    # patient into completely unrelated patients' calendar schedules. This
    # is the same AD-16 defect class the F1 phase-rng work fixes in
    # engine.py's own phases, just living one level deeper inside this
    # function. `Generator.spawn(n)` allocates independent, position-keyed
    # child streams up front (verified independent of how many draws the
    # parent made before spawning), so each person's calendar is stable
    # regardless of what happens to anyone else. Iteration order over
    # `registry.persons` is itself already stable and cursor-independent
    # (population generation doesn't depend on snapshot_date), so per-
    # position spawning is sufficient for cross-cursor determinism.
    persons = list(registry.persons.values())
    person_rngs = rng.spawn(len(persons)) if persons else []

    # Issue #2245: locale participation rates (demographics.yaml
    # ``preventive_care``). Screening participation defaults to 1.0 (no
    # extra draw, the former behaviour) where the locale gives none.
    _preventive = _load_demographics(country).get("preventive_care") or {}
    screening_participation = float(_preventive.get("annual_screening_participation", 1.0))
    flu_vax_probability = float(_preventive.get("flu_vaccination_probability", FLU_VAX_PROBABILITY))

    for person, prng in zip(persons, person_rngs):
        # Issue #2168: anyone in the population at some point of the year;
        # each event is gated on its own date by the calendar phase.
        if not person.is_in_population_during(date(year, 1, 1), date(year, 12, 31)):
            continue

        # Issue #1189 F3 follow-up (S104 verify): age caps use age-at-year,
        # not the static sim-start `person.age`. Without this, a person aging
        # past the cap during a multi-year sim still received one boundary-
        # year screening (age 75 mammography, age 90 annual physical). Falls
        # back to static age when `date_of_birth` is missing.
        _dob = getattr(person, "date_of_birth", None)
        _age_at_year = (int(year) - int(_dob.year)) if _dob is not None and hasattr(_dob, "year") else int(person.age)

        # --- Pediatric encounters (Issue #760) ---
        # Runs for everyone: pediatric patients typically carry no chronic
        # conditions in `followup_data`. Byte-diff neutral when the schedule
        # is empty (foundation pass 1 invariant, still exercised by
        # test_empty_schedule_returns_no_events_and_does_not_consume_rng).
        from clinosim.modules.pediatric.calendar import generate_pediatric_events

        events.extend(generate_pediatric_events(person, year, prng, country=country))

        # --- Pregnancy lifecycle ---
        # Runs for everyone, for the same reason as pediatric encounters
        # above: healthy childbearing-age women typically have no chronic
        # conditions in ``followup_data`` (Z34 is no longer in
        # ``chronic_conditions`` after the Incr-1 refactor), so gating on
        # ``conditions_with_spec`` would silently skip every non-comorbid
        # pregnancy. The generator draws from the person's own
        # calendar stream.
        events.extend(_pregnancy_lifecycle_events(person, year, country, prng))

        # --- Chronic disease visits ---
        # Group conditions into combined visits (real patients see one doctor
        # for multiple conditions in a single visit)
        conditions_with_spec: list[tuple[str, dict]] = [
            (code, spec_) for code in person.chronic_conditions if (spec_ := followup_data.get(code)) is not None
        ]
        # Issue #2195: only the chronic visits need a followed-up condition;
        # the screening, vaccination and chemo blocks below have their own
        # age / sex / condition criteria. Each person has their own stream,
        # so people with a followed-up condition keep their calendar.
        if conditions_with_spec:
            # Use shortest interval as visit frequency (covers all conditions)
            shortest_interval = chronic_followup_interval_months(person.chronic_conditions, country) or 3
            # Cap: max 6 visits/year for chronic management (a country may set its own, Japan 12)
            max_visits = min(12 // shortest_interval, chronic_visits_max_per_year(country, CHRONIC_VISITS_MAX_PER_YEAR))
            primary_code = conditions_with_spec[0][0]  # main condition for the visit

            month = int(prng.integers(1, min(shortest_interval + 1, CHRONIC_VISIT_INITIAL_MONTH_CAP_EXCLUSIVE)))
            visit_count = 0
            while month <= 12 and visit_count < max_visits:
                visit_date = date(year, month, random_day_of_month(prng, year, month))
                events.append(
                    LifeEvent(
                        person_id=person.person_id,
                        event_type="chronic_visit",
                        event_date=visit_date,
                        severity=0.0,
                        condition_type="chronic_followup",
                        disease_id=primary_code,
                        encounter_type="outpatient",
                        protocol_source=f"chronic_followup:{primary_code}",
                    )
                )
                month += shortest_interval
                visit_count += 1

        # --- Annual health screening (age 40-89, S14 upper cap) ---
        # Above ~90, ADL dependency + comorbidity load make routine
        # asymptomatic screening low-yield (Issue #1189 F3 sibling).
        if HEALTH_SCREENING_MIN_AGE <= _age_at_year <= HEALTH_SCREENING_MAX_AGE:
            screening_month = int(prng.integers(HEALTH_SCREENING_MONTH_START, HEALTH_SCREENING_MONTH_END_EXCLUSIVE))
            screening_day = random_day_of_month(prng, year, screening_month)
            participates = screening_participation >= 1.0 or prng.random() < screening_participation
            if participates:
                screening_date = date(year, screening_month, screening_day)
                events.append(
                    LifeEvent(
                        person_id=person.person_id,
                        event_type="health_screening",
                        event_date=screening_date,
                        severity=0.0,
                        condition_type="screening",
                        disease_id="annual_health_screening",
                        encounter_type="outpatient",
                        protocol_source="screening:annual",
                    )
                )

        # --- Flu vaccination (age 65+ or chronic conditions, Oct-Dec) ---
        if is_flu_vaccination_candidate(person.age, len(person.chronic_conditions)):
            # Issue #2868: the visit is the season's vaccination for this
            # person (the immunization enricher keeps no off-visit dose), so
            # it fires at the schedule's calibrated per-season rate for the
            # person's age / sex; the locale value covers ages the schedule
            # does not model. Same single draw.
            _flu_rate = seasonal_flu_coverage(country, _age_at_year, getattr(person, "sex", "M") or "M")
            if prng.random() < (flu_vax_probability if _flu_rate is None else _flu_rate):
                vax_month = int(prng.choice(FLU_VAX_MONTHS))
                vax_day = date(year, vax_month, random_day_of_month(prng, year, vax_month))
                # Issue #2979: no flu vaccination visit before the person may
                # have a flu vaccine (6 months); the draws are already made.
                if is_flu_vaccine_licensed_on(country, _dob if isinstance(_dob, date) else None, vax_day):
                    events.append(
                        LifeEvent(
                            person_id=person.person_id,
                            event_type="chronic_visit",
                            event_date=vax_day,
                            severity=0.0,
                            condition_type="screening",
                            disease_id="flu_vaccination",
                            encounter_type="outpatient",
                            protocol_source="encounter:flu_vaccination",
                        )
                    )

        # --- Cancer screening (Issue #2870): colonoscopy, then mammography ---
        # Each screening's age band, sex, interval and uptake come from its
        # protocol's ``screening_schedule``; ``_CALENDAR_SCREENINGS`` fixes the
        # order of their draws on the person's stream.
        for _screening_id in _CALENDAR_SCREENINGS:
            if _is_calendar_screening_offered(_screening_id, person, _age_at_year, year, prng):
                events.append(
                    LifeEvent(
                        person_id=person.person_id,
                        event_type="health_screening",
                        event_date=_random_date_in_year(prng, year),
                        severity=0.0,
                        condition_type="screening",
                        disease_id=_screening_id,
                        encounter_type="outpatient",
                        protocol_source=f"encounter:{_screening_id}",
                    )
                )

        # --- Diabetic retinopathy screening (DM patients, annual) ---
        if (
            DIABETIC_RETINOPATHY_ICD10_CODE in person.chronic_conditions
            and prng.random() < DIABETIC_RETINOPATHY_PROBABILITY
        ):
            events.append(
                LifeEvent(
                    person_id=person.person_id,
                    event_type="chronic_visit",
                    event_date=_random_date_in_year(prng, year),
                    severity=0.0,
                    condition_type="screening",
                    disease_id="diabetic_retinopathy_screening",
                    encounter_type="outpatient",
                    protocol_source="encounter:diabetic_retinopathy_screening",
                )
            )

        # --- Smoking-cessation and knee-injection visits (Issue #4679) ---
        # smoking_cessation: current smokers; orthopedic_injection: persons
        # with M17. Hash draws of the person, the protocol and the year.
        events.extend(condition_visit_events(person, year, _age_at_year, country))

        # --- Pregnancy lifecycle handled above ---

        # --- Chemotherapy cycle visits (Issue #957 Tier-3-A) ---
        # For chronic-carrier patients of cancer codes with an assigned
        # cycle-based regimen (FOLFOX q14d, CarboPem q21d, Trastuzumab q3w,
        # LHRH q28d), emit chemo_visit events at the regimen's cycle
        # cadence. The regimen and cycle offset are a per-patient value
        # keyed off patient_id + cancer code (``chemotherapy_regimen_seed``):
        # the activator derives the same regimen again.
        events.extend(_chemo_cycle_events(person, year))

    # Issue #1116: flush per-year perinatal stage counters so a `grep
    # perinatal_yearly_stage_counts` over simulator.log surfaces where
    # the delivery-rate gap opens (conception_bernoulli_attempted vs
    # delivery_emitted_this_year across the sim window).
    if _PERINATAL_STAGE_COUNTERS:
        from clinosim import log as sim_log

        sim_log.info("perinatal", "yearly_stage_counts", year=year, country=country, **_PERINATAL_STAGE_COUNTERS)
        _PERINATAL_STAGE_COUNTERS.clear()

    return events
