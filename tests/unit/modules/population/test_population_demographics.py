"""Unit tests for externalized population demographics."""

from datetime import date

import numpy as np
import pytest

from clinosim.modules.population.engine import (
    PersonRecord,
    PopulationRegistry,
    _parse_chronic_prevalence,
    generate_monthly_events,
    generate_population,
)
from clinosim.types.patient import PatientProfile


def test_person_record_has_lifestyle_fields():
    """PersonRecord must carry bmi, smoking_status, alcohol_use for Layer-1 risk use."""
    p = PersonRecord(person_id="POP-001", household_id="HH-001", age=45, sex="M", date_of_birth=date(1979, 1, 1))
    assert hasattr(p, "bmi"), "bmi field missing from PersonRecord"
    assert hasattr(p, "smoking_status"), "smoking_status field missing"
    assert hasattr(p, "alcohol_use"), "alcohol_use field missing"
    assert isinstance(p.bmi, float)
    assert p.smoking_status in ("never", "former", "current")
    assert p.alcohol_use in ("none", "social", "heavy")


def test_patient_profile_has_race_ethnicity_fields():
    """PatientProfile must have race and ethnicity fields (empty string default)."""
    p = PatientProfile()
    assert hasattr(p, "race"), "race field missing from PatientProfile"
    assert hasattr(p, "ethnicity"), "ethnicity field missing from PatientProfile"
    assert p.race == ""
    assert p.ethnicity == ""


def _us_demo_minimal() -> dict:
    """Minimal demo dict with new sections for testing."""
    return {
        "average_household_size": 1.0,
        "age_distribution": {"0-99": 1.0},
        "blood_type": {"O": 1.0},
        "chronic_prevalence": {},
        "disease_incidence": {},
        "seasonal_modifiers": {},
        "disease_risk_multipliers": {},
        "unknown_conditions": {"min_age": 100, "base_rate": 0.0, "age_factor": 0.0, "patterns": []},
        "mixed_conditions": {"min_age": 100, "min_chronic_conditions": 99, "probability": 0.0},
        "ed_visit_not_admitted": {"rate_per_1000_person_years": 0.0},
        "occupation_distribution": {
            "age_thresholds": {
                "student_max_age": 14,
                "young_adult_max_age": 21,
                "young_adult_student_probability": 0.70,
                "retirement_min_age": 65,
            },
            "working_age": {"office": 1.0},
        },
        "occupation_risk_multipliers": {},
        "sex_ratio": {"male": 0.50},
        "physiology": {
            "bmi": {
                "male": {"mean": 29.0, "std": 0.001},
                "female": {"mean": 29.5, "std": 0.001},
                "clamp": [15.0, 45.0],
            },  # noqa: E501
            "height_cm": {
                "male": {"mean": 175.5, "std": 0.001},
                "female": {"mean": 162.0, "std": 0.001},
                "shrinkage_per_decade_after_60": 0.5,
            },  # noqa: E501
        },
        "lifestyle_distribution": {
            "smoking": {
                "male": {"never": 0.0, "former": 0.0, "current": 1.0},
                "female": {"never": 1.0, "former": 0.0, "current": 0.0},
            },
            "alcohol": {
                "male": {"none": 1.0, "social": 0.0, "heavy": 0.0},
                "female": {"none": 1.0, "social": 0.0, "heavy": 0.0},
            },
        },
        "lifestyle_risk_multipliers": {},
        "comorbidity_correlations": {},
        "insurance_distribution": [],
        "race_distribution": {},
        "ethnicity_distribution": {},
    }


def test_bmi_generated_from_physiology_yaml():
    """BMI must come from physiology section, not hardcoded values."""
    rng = np.random.default_rng(42)
    demo = _us_demo_minimal()
    # Force std≈0 so BMI is deterministic
    registry = generate_population(size=10, country="US", rng=rng, demo=demo)
    for p in registry.persons.values():
        if p.age < 20:  # children take the growth-chart BMI, not the adult physiology section
            continue
        if p.sex == "M":
            assert abs(p.bmi - 29.0) < 0.5, f"Male BMI {p.bmi} not near 29.0"
        else:
            assert abs(p.bmi - 29.5) < 0.5, f"Female BMI {p.bmi} not near 29.5"


def test_smoking_status_sex_differentiated():
    """Smoking status must use sex-specific distribution from YAML for adults.

    Minors (age < LEGAL_ADULT_AGE) are unconditionally overridden to
    "never" — see :mod:`clinosim.modules.population.engine` and its
    partner test :mod:`test_population_minor_smoking_alcohol_gate` — so
    the sex-differentiated assertion applies only to adults."""
    from clinosim.modules.population._population_workflow_thresholds import LEGAL_ADULT_AGE

    rng = np.random.default_rng(42)
    demo = _us_demo_minimal()
    # males forced to current, females forced to never (adults only)
    registry = generate_population(size=100, country="US", rng=rng, demo=demo)
    for p in registry.persons.values():
        if p.age < LEGAL_ADULT_AGE:
            assert p.smoking_status == "never", (
                f"minor age={p.age} must be 'never' (age gate), got {p.smoking_status!r}"
            )
            continue
        if p.sex == "M":
            assert p.smoking_status == "current", "Male adult should be current smoker per demo"
        else:
            assert p.smoking_status == "never", "Female adult should be never-smoker per demo"


def test_comorbidity_correlation_shapes_within_cohort():
    """B-3 marginal-preserving semantic: a comorbidity multiplier SHAPES which
    patients get the condition (I10-comorbid patients much more likely than
    non-comorbid), while the OVERALL marginal stays near the yaml target.
    Uses partial I10 prevalence (not 100%) so the two sub-cohorts exist."""
    demo = _us_demo_minimal()
    demo["chronic_prevalence"] = {
        "I10": {"40-99": 0.40},  # 40% of adults have hypertension
        "E11.9": {"40-99": 0.05},  # 5% target marginal for T2DM
    }
    demo["comorbidity_correlations"] = {"I10": {"E11.9": 6.0}}  # HTN 6x boosts DM within-patient
    rng = np.random.default_rng(42)
    registry = generate_population(size=3000, country="US", rng=rng, demo=demo)
    adults = [p for p in registry.persons.values() if 40 <= p.age <= 99]
    assert len(adults) >= 1000
    with_i10 = [p for p in adults if "I10" in p.chronic_conditions]
    without_i10 = [p for p in adults if "I10" not in p.chronic_conditions]
    assert len(with_i10) >= 200 and len(without_i10) >= 200
    # Marginal preserved near target.
    marginal_e11 = sum(1 for p in adults if "E11.9" in p.chronic_conditions) / len(adults)
    assert abs(marginal_e11 - 0.05) < 0.03, f"E11.9 marginal {marginal_e11:.3f} vs target 0.05"
    # Correlation shape: I10-comorbid rate >> non-comorbid rate.
    p_e11_i10 = sum(1 for p in with_i10 if "E11.9" in p.chronic_conditions) / len(with_i10)
    p_e11_no_i10 = sum(1 for p in without_i10 if "E11.9" in p.chronic_conditions) / len(without_i10)
    assert p_e11_i10 > 3 * p_e11_no_i10, (
        f"E11.9 given I10 ({p_e11_i10:.3f}) should be >3x given no I10 ({p_e11_no_i10:.3f})"
    )


def test_lifestyle_risk_multiplier_shapes_within_cohort():
    """B-3 marginal-preserving semantic: a lifestyle multiplier SHAPES which
    patients within a mixed BMI cohort get the condition (obese patients much
    more likely than normal-BMI ones), while the OVERALL marginal stays near
    the yaml target. Uses a wide BMI distribution so both sub-cohorts exist."""
    demo = _us_demo_minimal()
    demo["chronic_prevalence"] = {"E11.9": {"0-99": 0.10}}
    demo["lifestyle_risk_multipliers"] = {
        "bmi": {
            "thresholds": {"overweight": 25.0, "obese": 30.0},
            "obese": {"E11.9": 5.0},
            "overweight": {},
        },
        "smoking": {},
    }
    # Wide BMI distribution — roughly a third obese, a third normal, a third overweight.
    demo["physiology"]["bmi"]["male"] = {"mean": 28.0, "std": 6.0}
    demo["physiology"]["bmi"]["female"] = {"mean": 28.0, "std": 6.0}
    demo["physiology"]["bmi"]["clamp"] = [15.0, 50.0]

    rng = np.random.default_rng(42)
    registry = generate_population(size=3000, country="US", rng=rng, demo=demo)
    persons = list(registry.persons.values())
    assert len(persons) >= 1500

    obese = [p for p in persons if p.bmi >= 30.0]
    normal = [p for p in persons if p.bmi < 25.0]
    assert len(obese) >= 200 and len(normal) >= 200
    marginal = sum(1 for p in persons if "E11.9" in p.chronic_conditions) / len(persons)
    assert abs(marginal - 0.10) < 0.05, f"E11.9 marginal {marginal:.3f} vs target 0.10"
    obese_rate = sum(1 for p in obese if "E11.9" in p.chronic_conditions) / len(obese)
    normal_rate = sum(1 for p in normal if "E11.9" in p.chronic_conditions) / len(normal)
    assert obese_rate > 2 * normal_rate, (
        f"Obese E11.9 rate {obese_rate:.3f} should be >2x normal-BMI rate {normal_rate:.3f}"
    )


def _make_registry_with_person(age: int, sex: str, smoking: str, bmi: float) -> PopulationRegistry:
    r = PopulationRegistry()
    p = PersonRecord(
        person_id="POP-000001",
        household_id="HH-001",
        age=age,
        sex=sex,
        date_of_birth=date(2024 - age, 1, 1),
        smoking_status=smoking,
        bmi=bmi,
        chronic_conditions=[],
    )
    r.persons["POP-000001"] = p
    return r


def test_lifestyle_risk_multiplier_increases_monthly_event_rate():
    """Current smoker should have higher acute_mi event rate than never-smoker."""
    demo = _us_demo_minimal()
    demo["disease_incidence"] = {
        "acute_mi": {
            "age_rates": {0: 0, 45: 500000},  # very high base rate so events appear in small sample
            "sex_ratio_female": 0.55,
            "event_type": "acute_disease_onset",
            "severity_beta": [3, 3],
            "severity_minimum": 0.3,
            "always_hospitalize": True,
        }
    }
    demo["lifestyle_risk_multipliers"] = {
        "smoking": {"current": {"acute_mi": 10.0}, "former": {}},
        "bmi": {"thresholds": {"overweight": 25.0, "obese": 30.0}, "overweight": {}, "obese": {}},
    }

    smoker_events = 0
    nonsmoker_events = 0
    trials = 50

    for seed in range(trials):
        reg_s = _make_registry_with_person(55, "M", "current", 24.0)
        events_s = generate_monthly_events(reg_s, 2024, 1, np.random.default_rng(seed), demo=demo, country="US")
        smoker_events += len(events_s)

        reg_n = _make_registry_with_person(55, "M", "never", 24.0)
        events_n = generate_monthly_events(reg_n, 2024, 1, np.random.default_rng(seed), demo=demo, country="US")
        nonsmoker_events += len(events_n)

    assert smoker_events > nonsmoker_events, (
        f"Smoker events {smoker_events} should exceed non-smoker {nonsmoker_events}"
    )


def test_occupation_age_thresholds_from_yaml():
    """Occupation thresholds must be read from occupation_distribution.age_thresholds."""
    rng = np.random.default_rng(42)
    demo = _us_demo_minimal()
    # Set retirement at 60 instead of default 65
    demo["occupation_distribution"]["age_thresholds"]["retirement_min_age"] = 60
    registry = generate_population(size=200, country="US", rng=rng, demo=demo)
    for p in registry.persons.values():
        if p.age >= 60:
            assert p.occupation == "retired", f"Age {p.age} should be retired (threshold=60)"


# ---------------------------------------------------------------------------
# Task 7: activate_patient() tests
# ---------------------------------------------------------------------------

from clinosim.modules.patient.activator import activate_patient


def _make_person(
    age: int = 45, sex: str = "M", bmi: float = 28.0, smoking: str = "never", alcohol: str = "none"
) -> PersonRecord:
    return PersonRecord(
        person_id="POP-TEST",
        household_id="HH-TEST",
        age=age,
        sex=sex,
        date_of_birth=date(2024 - age, 1, 1),
        bmi=bmi,
        smoking_status=smoking,
        alcohol_use=alcohol,
    )


def _minimal_demo_for_activate(country_hint: str = "US") -> dict:
    return {
        "_country": country_hint,
        "physiology": {
            "bmi": {"male": {"mean": 29.0, "std": 6.0}, "female": {"mean": 29.5, "std": 6.0}, "clamp": [15.0, 45.0]},
            "height_cm": {
                "male": {"mean": 175.5, "std": 7.0},
                "female": {"mean": 162.0, "std": 7.0},
                "shrinkage_per_decade_after_60": 0.5,
            },  # noqa: E501
        },
        "insurance_distribution": [
            {"age_range": "0-64", "weights": {"private": 1.0}},
            {"age_range": "65-99", "weights": {"medicare": 1.0}},
        ],
        "race_distribution": {"white": 0.6, "black": 0.4},
        "ethnicity_distribution": {"hispanic": 0.2, "not_hispanic": 0.8},
    }


def test_activate_patient_uses_person_bmi_not_regenerate():
    """BMI in PatientProfile must equal person.bmi, not be regenerated."""
    person = _make_person(bmi=33.7)
    rng = np.random.default_rng(0)
    demo = _minimal_demo_for_activate()
    profile = activate_patient(person, rng, demo)
    assert abs(profile.bmi - 33.7) < 0.01, f"PatientProfile.bmi {profile.bmi} should match PersonRecord.bmi 33.7"


def test_activate_patient_uses_person_smoking():
    """smoking_status in PatientProfile must come from PersonRecord."""
    person = _make_person(smoking="current")
    rng = np.random.default_rng(0)
    demo = _minimal_demo_for_activate()
    profile = activate_patient(person, rng, demo)
    assert profile.smoking_status == "current"


def test_activate_patient_insurance_from_yaml():
    """Insurance type should come from insurance_distribution in demo."""
    person_young = _make_person(age=30)
    person_old = _make_person(age=70)
    rng = np.random.default_rng(0)
    demo = _minimal_demo_for_activate()
    profile_young = activate_patient(person_young, rng, demo)
    profile_old = activate_patient(person_old, rng, demo)
    assert profile_young.insurance_type == "private"
    assert profile_old.insurance_type == "medicare"


def test_activate_patient_race_from_yaml():
    """race and ethnicity must be sampled from demo when race_distribution present."""
    person = _make_person()
    rng = np.random.default_rng(0)
    demo = _minimal_demo_for_activate()
    profile = activate_patient(person, rng, demo)
    assert profile.race in ("white", "black"), f"Unexpected race: {profile.race}"
    assert profile.ethnicity in ("hispanic", "not_hispanic")


def test_activate_patient_no_race_when_missing_from_demo():
    """race and ethnicity should be empty string when race_distribution absent (JP)."""
    person = _make_person()
    rng = np.random.default_rng(0)
    demo = {}  # no race_distribution
    profile = activate_patient(person, rng, demo)
    assert profile.race == ""
    assert profile.ethnicity == ""


# ---------------------------------------------------------------------------
# Task 9: integration smoke test using real us/demographics.yaml
# ---------------------------------------------------------------------------

from clinosim.locale.loader import load_demographics as _load_demo


def test_us_population_bmi_distribution_matches_yaml():
    """End-to-end: generated US population BMI must be within 2 std of YAML mean."""
    demo = _load_demo("US")
    rng = np.random.default_rng(42)
    registry = generate_population(size=500, country="US", rng=rng, demo=demo)
    males = [p.bmi for p in registry.persons.values() if p.sex == "M"]
    females = [p.bmi for p in registry.persons.values() if p.sex == "F"]
    assert males, "No male persons generated"
    assert females, "No female persons generated"
    m_cfg = demo["physiology"]["bmi"]["male"]
    f_cfg = demo["physiology"]["bmi"]["female"]
    assert abs(np.mean(males) - m_cfg["mean"]) < m_cfg["std"] * 2, (
        f"Male BMI mean {np.mean(males):.1f} not within 2 std of {m_cfg['mean']}"
    )
    assert abs(np.mean(females) - f_cfg["mean"]) < f_cfg["std"] * 2, (
        f"Female BMI mean {np.mean(females):.1f} not within 2 std of {f_cfg['mean']}"
    )


# ---------------------------------------------------------------------------
# Glycemic control axis (DET-6): E11 stage HbA1c must match glycemic_control,
# and sampling must be deterministic + stream-preserving.
# ---------------------------------------------------------------------------


def _make_diabetic_person(age: int = 60) -> PersonRecord:
    p = _make_person(age=age)
    p.chronic_conditions = ["E11.9"]
    return p


def test_e11_stage_hba1c_matches_longitudinal_latent():
    """Phase 1 longitudinal migration (Issue #1695): the stage
    string is reconstructed from PersonRecord.longitudinal_history
    via state_at, not from the retired ChronicCondition.glycemic_control.
    """
    from clinosim.modules.longitudinal.engine import initial_snapshot

    person = _make_diabetic_person()
    initial_snapshot(person, year=2024, init_rng=np.random.default_rng(7), country="US")
    person.longitudinal_history[0].continuous["hba1c"] = 8.4

    profile = activate_patient(person, np.random.default_rng(7), _minimal_demo_for_activate())
    dm = next(c for c in profile.chronic_conditions if c.code.startswith("E11"))
    # ChronicCondition.glycemic_control is retired as a per-encounter
    # write — the activator no longer populates it.
    assert dm.glycemic_control is None
    assert dm.stage == "HbA1c 8.4%"


def test_e11_hba1c_deterministic_same_seed():
    """The longitudinal engine's initial draw is deterministic under
    the same seed."""
    from clinosim.modules.longitudinal.engine import initial_snapshot

    person1 = _make_diabetic_person()
    person2 = _make_diabetic_person()
    initial_snapshot(person1, year=2024, init_rng=np.random.default_rng(123), country="US")
    initial_snapshot(person2, year=2024, init_rng=np.random.default_rng(123), country="US")
    h1 = person1.longitudinal_history[0].continuous["hba1c"]
    h2 = person2.longitudinal_history[0].continuous["hba1c"]
    assert h1 == h2


def test_nondiabetic_condition_has_no_glycemic_control():
    person = _make_person(age=60)
    person.chronic_conditions = ["I10"]
    profile = activate_patient(person, np.random.default_rng(7), _minimal_demo_for_activate())
    ht = next(c for c in profile.chronic_conditions if c.code.startswith("I10"))
    assert ht.glycemic_control is None


# ---------------------------------------------------------------------------
# gi_bleeding always_hospitalize: the gi_bleeding disease protocol assumes
# universal admission (NPO + endoscopy workup), so its incidence config must
# gate every incident case into the hospitalized cohort like the other acute
# disease-onset conditions (acute_mi, cerebral_infarction, sepsis, ...).
# Without this flag, population/engine.py:373 only hospitalizes cases whose
# sampled severity exceeds the person's care-seeking threshold — silently
# dropping ~35% of incident GI bleeds from the generated catchment.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("country", ["US", "JP"])
def test_gi_bleeding_always_hospitalizes(country):
    demo = _load_demo(country)
    assert demo["disease_incidence"]["gi_bleeding"].get("always_hospitalize") is True, (
        f"{country} gi_bleeding incidence config missing always_hospitalize: true"
    )


# influenza.yaml and asthma_exacerbation.yaml both state their incidence rates
# are "Hospitalized [cases] only" (not all infections/exacerbations) — the
# same disconnect class as gi_bleeding: the rate is pre-filtered to the
# hospitalized population, but the config lacked the flag that actually
# routes every sampled event into the hospitalized cohort.
@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease", ["influenza", "asthma_exacerbation"])
def test_hospitalized_only_diseases_always_hospitalize(country, disease):
    demo = _load_demo(country)
    assert demo["disease_incidence"][disease].get("always_hospitalize") is True, (
        f"{country} {disease} incidence config missing always_hospitalize: true"
    )


# atrial_fibrillation_rvr.yaml documents a severity distribution of
# mild 0.35 / moderate 0.50 / severe 0.15 (rate>150 + hemodynamic instability)
# and defines an inpatient target_los for every tier, i.e. the disease is
# authored assuming most incident cases (moderate/severe = 65%) are admitted
# for rate/rhythm control. But the incidence config has neither
# always_hospitalize nor a hospitalization_threshold_modifier, so it falls
# through to the generic care_seeking_threshold path in
# population/engine.py:373 exactly like a routine outpatient complaint —
# same disconnect class as the heart_failure_exacerbation / copd_exacerbation
# entries, which both carry a modifier for this reason.
@pytest.mark.parametrize("country", ["US", "JP"])
def test_atrial_fibrillation_rvr_has_hospitalization_modifier(country):
    demo = _load_demo(country)
    spec = demo["disease_incidence"]["atrial_fibrillation_rvr"]
    modifier = spec.get("hospitalization_threshold_modifier")
    assert modifier is not None, (
        f"{country} atrial_fibrillation_rvr incidence config missing "
        "hospitalization_threshold_modifier (or always_hospitalize)"
    )
    assert modifier < 1.0, "modifier must lower the threshold to ease admission"


# ---------------------------------------------------------------------------
# Graded-stage chronic conditions (CKD G1-G5, heart failure NYHA I-IV, COPD
# GOLD 1-4, asthma's 4 severity levels, ischemic heart disease CCS I-III)
# must have severity_score track the sampled stage (same "reuse the existing
# draw, reinterpret" pattern as the diabetes glycemic_control axis above),
# not the flat uniform(0.1, 0.4) draw shared by conditions without a graded
# stage. Otherwise physiology/engine.py's stage-gated branches (CKD's
# severity>0.5 anemia/acidosis, heart failure's severity>0.3 volume overload)
# are dead/near-dead code and the sampled stage has no clinical consequence
# (2026-06-20 realism audit finding, CKD; extended this session to the other
# graded-stage conditions sharing the same disconnect).
# ---------------------------------------------------------------------------

from clinosim.modules.patient.activator import STAGE_SEVERITY


def _make_condition_person(code: str, age: int = 65) -> PersonRecord:
    p = _make_person(age=age)
    p.chronic_conditions = [code]
    return p


@pytest.mark.parametrize(
    "code,severe_stages",
    [
        ("N18.3", ("CKD G4", "CKD G5")),
        ("I50.9", ("NYHA III", "NYHA IV")),
        ("J44.9", ("GOLD 3", "GOLD 4")),
        ("J45.9", ("Moderate persistent", "Severe persistent")),
        ("I25.9", ("CCS III",)),
    ],
)
def test_graded_stage_severity_score_tracks_sampled_stage(code, severe_stages):
    demo = _minimal_demo_for_activate()
    code_base = code.split(".")[0]
    stage_severity = STAGE_SEVERITY[code_base]
    seen_severe = False
    for seed in range(100):
        person = _make_condition_person(code)
        profile = activate_patient(person, np.random.default_rng(seed), demo)
        cond = next(c for c in profile.chronic_conditions if c.code.startswith(code_base))
        # STAGE_SEVERITY is keyed by the stored stage label (Issue #2289).
        assert cond.stage in stage_severity, f"unexpected {code_base} stage text: {cond.stage!r}"
        assert cond.severity_score == stage_severity[cond.stage]
        if cond.stage in severe_stages:
            seen_severe = True
    assert seen_severe, f"no severe-stage {code_base} patient sampled in 100 seeds"


@pytest.mark.parametrize("code", ["N18.3", "I50.9", "J44.9", "J45.9", "I25.9"])
def test_graded_stage_severity_score_deterministic_same_seed(code):
    demo = _minimal_demo_for_activate()
    code_base = code.split(".")[0]
    p1 = activate_patient(_make_condition_person(code), np.random.default_rng(55), demo)
    p2 = activate_patient(_make_condition_person(code), np.random.default_rng(55), demo)
    s1 = next(c for c in p1.chronic_conditions if c.code.startswith(code_base)).severity_score
    s2 = next(c for c in p2.chronic_conditions if c.code.startswith(code_base)).severity_score
    assert s1 == s2


# ---------------------------------------------------------------------------
# _parse_chronic_prevalence fail-loud: a malformed age-range key (e.g. a
# typo'd "65+" instead of "65-120") was silently dropped via a bare
# try/except ValueError/TypeError: continue, inconsistent with the sibling
# _parse_age_distribution (no such guard, raises naturally) and with this
# project's fail-loud-validation convention for YAML-sourced data.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Marginal-prevalence-preserving comorbidity/lifestyle composition
# ---------------------------------------------------------------------------
# From B-3 (post-Issue-#854 p=1000 audit): `chronic_prevalence[code][band]` in
# the yaml is now semantically the TARGET MARGINAL prevalence in the emitted
# cohort. The engine internally rescales the per-patient sampling probability
# so that comorbidity/lifestyle multipliers shape WHICH patients get the
# condition, without shifting the overall marginal above the target. See
# clinosim/modules/population/README.md "Marginal-preserving prevalence".


def test_marginal_prevalence_preserved_under_comorbidity_multiplier():
    """base_prev is a marginal target: even with a huge comorbidity multiplier,
    the emitted marginal in the whole cohort must stay near base_prev."""
    demo = _us_demo_minimal()
    demo["chronic_prevalence"] = {
        "I10": {"40-99": 0.50},  # 50% marginal target
        "E11.9": {"40-99": 0.10},  # 10% marginal target
    }
    demo["comorbidity_correlations"] = {"I10": {"E11.9": 5.0}}  # I10 patients 5x more likely
    rng = np.random.default_rng(42)
    registry = generate_population(size=3000, country="US", rng=rng, demo=demo)
    adults = [p for p in registry.persons.values() if 40 <= p.age <= 99]
    assert len(adults) >= 1000
    i10_rate = sum(1 for p in adults if "I10" in p.chronic_conditions) / len(adults)
    e11_rate = sum(1 for p in adults if "E11.9" in p.chronic_conditions) / len(adults)
    # Both marginals should be within ~5% of target (finite-sample stochastic tolerance).
    assert abs(i10_rate - 0.50) < 0.05, f"I10 marginal {i10_rate:.3f} vs target 0.50"
    assert abs(e11_rate - 0.10) < 0.05, f"E11.9 marginal {e11_rate:.3f} vs target 0.10 (expected preserved)"


def test_correlation_shape_preserved_under_marginal_rescale():
    """With a comorbidity multiplier the CONDITIONAL P(C|comorbid) should still
    exceed P(C|not comorbid) even though the marginal is preserved."""
    demo = _us_demo_minimal()
    demo["chronic_prevalence"] = {
        "I10": {"40-99": 0.50},
        "E11.9": {"40-99": 0.10},
    }
    demo["comorbidity_correlations"] = {"I10": {"E11.9": 5.0}}
    rng = np.random.default_rng(42)
    registry = generate_population(size=3000, country="US", rng=rng, demo=demo)
    adults = [p for p in registry.persons.values() if 40 <= p.age <= 99]
    with_i10 = [p for p in adults if "I10" in p.chronic_conditions]
    without_i10 = [p for p in adults if "I10" not in p.chronic_conditions]
    assert len(with_i10) >= 200 and len(without_i10) >= 200
    p_e11_given_i10 = sum(1 for p in with_i10 if "E11.9" in p.chronic_conditions) / len(with_i10)
    p_e11_given_no_i10 = sum(1 for p in without_i10 if "E11.9" in p.chronic_conditions) / len(without_i10)
    # Correlation shape: I10 patients should have >2x the E11.9 rate of non-I10
    # (multiplier is 5x, actual ratio dilutes toward 5 as target shrinks).
    assert p_e11_given_i10 > 2 * p_e11_given_no_i10, (
        f"E11.9 given I10 ({p_e11_given_i10:.3f}) should be >2x given no I10 "
        f"({p_e11_given_no_i10:.3f}) — correlation shape lost."
    )


def test_marginal_prevalence_preserved_with_lifestyle_multiplier():
    """Same invariant for lifestyle multipliers: overall marginal stays near target
    even when a lifestyle risk factor (e.g. obesity) has a large multiplier."""
    demo = _us_demo_minimal()
    demo["chronic_prevalence"] = {"E11.9": {"0-99": 0.10}}
    demo["lifestyle_risk_multipliers"] = {
        "bmi": {
            "thresholds": {"overweight": 25.0, "obese": 30.0},
            "obese": {"E11.9": 5.0},
            "overweight": {"E11.9": 2.0},
        },
        "smoking": {},
    }
    # Half obese, half thin (interpolate BMI mean per sex)
    demo["physiology"]["bmi"]["male"] = {"mean": 32.0, "std": 4.0}
    demo["physiology"]["bmi"]["female"] = {"mean": 32.0, "std": 4.0}
    demo["physiology"]["bmi"]["clamp"] = [15.0, 50.0]
    rng = np.random.default_rng(42)
    registry = generate_population(size=2000, country="US", rng=rng, demo=demo)
    persons = list(registry.persons.values())
    marginal = sum(1 for p in persons if "E11.9" in p.chronic_conditions) / len(persons)
    assert abs(marginal - 0.10) < 0.05, (
        f"E11.9 marginal {marginal:.3f} vs target 0.10 — lifestyle multiplier over-amplified."
    )


def test_parse_chronic_prevalence_raises_on_malformed_age_range_key():
    demo = {"chronic_prevalence": {"N10": {"65+": 0.1}}}
    with pytest.raises(ValueError):
        _parse_chronic_prevalence(demo)


def test_parse_chronic_prevalence_accepts_well_formed_ranges():
    demo = {"chronic_prevalence": {"N10": {"sex": "F", "0-64": 0.05, "65-120": 0.2}}}
    result = _parse_chronic_prevalence(demo)
    assert result["N10"].sex == "F"
    assert result["N10"].age_ranges == {(0, 64): 0.05, (65, 120): 0.2}


def test_parse_chronic_prevalence_accepts_by_sex_schema():
    """Issue #957 male-C50: chronic_prevalence entry may declare per-sex
    age bands via a nested ``by_sex`` block when the same code emits at
    different rates for males vs females (e.g. C50 breast cancer, where
    the female peak is 40-60 and the male peak is 60-70 at ~1% of the
    female rate). The parser folds the FIRST sex key into the flat-form
    primary (``sex`` / ``age_ranges``) — sampled from the master RNG,
    byte-identical to the pre-#957 path — and every remaining sex key
    into ``augment_sex_bands`` — sampled from a per-patient sub-RNG so
    activating opposite-sex bands does NOT cascade the master stream.
    Legacy ``sex: F`` + flat bands remains supported for strict
    single-sex codes (N40 BPH, N70 salpingitis, etc.)."""
    demo = {
        "chronic_prevalence": {
            "C50": {
                "by_sex": {
                    "F": {"40-59": 0.015, "60-99": 0.030},
                    "M": {"60-99": 0.0002},
                },
            },
        },
    }
    result = _parse_chronic_prevalence(demo)
    spec = result["C50"]
    # Primary (F, sampled from master RNG) — folded into the flat-form
    # sex + age_ranges fields, byte-identical to a pre-#957 ``sex: F``
    # entry so the master-RNG sampling path is unchanged.
    assert spec.sex == "F"
    assert spec.age_ranges == {(40, 59): 0.015, (60, 99): 0.030}
    # Augment (M, sampled from per-patient sub-RNG) — augment_prevalence_at
    # returns the male marginal at the configured band.
    assert spec.augment_prevalence_at(age=70, sex="M") == 0.0002
    assert spec.augment_prevalence_at(age=45, sex="M") == 0.0
    # No augment for F (only M was declared as augment).
    assert spec.augment_prevalence_at(age=70, sex="F") == 0.0


def test_prevalence_at_preserves_legacy_sex_filter():
    """Legacy ``sex: F`` + flat bands (existing N40 / N70 / etc entries):
    parser populates ``sex`` + ``age_ranges`` unchanged, ``augment_sex_bands``
    stays empty (no opposite-sex activation)."""
    demo = {"chronic_prevalence": {"N40": {"sex": "M", "60-99": 0.20}}}
    spec = _parse_chronic_prevalence(demo)["N40"]
    assert spec.sex == "M"
    assert spec.age_ranges == {(60, 99): 0.20}
    assert spec.augment_sex_bands == {}
    # augment_prevalence_at returns 0.0 for any sex when no augmentation
    # is declared.
    assert spec.augment_prevalence_at(age=70, sex="M") == 0.0
    assert spec.augment_prevalence_at(age=70, sex="F") == 0.0
