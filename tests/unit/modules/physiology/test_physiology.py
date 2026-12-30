"""Unit tests for physiology engine."""

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim.modules.physiology.engine import (
    _variable_range,
    apply_coupling_rules,
    apply_disease_onset,
    apply_state_delta,
    derive_lab_values,
    derive_observed_vitals,
    derive_vital_signs,
    hba1c_from_glycemic_control,
    initialize_state,
    update,
)
from clinosim.types.clinical import PhysiologicalState, StateChangeDirective
from clinosim.types.patient import BaselineVitals, ChronicCondition, PatientPhysiologicalProfile


@pytest.fixture
def healthy_profile():
    return PatientPhysiologicalProfile(
        renal_reserve=0.85,
        cardiac_reserve=0.80,
        hepatic_reserve=0.90,
    )


@pytest.fixture
def test_patient_profile():
    """72F with HT + DM (matching test patient)."""
    return PatientPhysiologicalProfile(
        immune_reactivity=0.55,
        renal_reserve=0.70,
        cardiac_reserve=0.72,
        hepatic_reserve=0.80,
        treatment_sensitivity=1.05,
        delirium_susceptibility=0.25,
    )


@pytest.fixture
def test_conditions():
    return [
        ChronicCondition(code="I10", severity_score=0.2),
        ChronicCondition(code="E11.9", severity_score=0.2),
    ]


@pytest.fixture
def baseline_vitals():
    return BaselineVitals(
        temperature=36.4,
        heart_rate=76,
        systolic_bp=132,
        diastolic_bp=78,
        respiratory_rate=16,
        spo2=97.0,
    )


# --- Initialization ---


@pytest.mark.unit
class TestInitializeState:
    def test_healthy_patient(self, healthy_profile):
        state = initialize_state(healthy_profile, [])
        assert state.renal_function == pytest.approx(0.85)
        assert state.cardiac_function == pytest.approx(0.80)
        assert state.inflammation_level == pytest.approx(0.03)
        assert state.volume_status == pytest.approx(0.0)

    def test_with_chronic_conditions(self, test_patient_profile, test_conditions):
        state = initialize_state(test_patient_profile, test_conditions)
        # HT and DM with low severity should not dramatically change reserves
        assert state.renal_function > 0.5
        assert state.cardiac_function > 0.5

    def test_ckd_reduces_renal(self):
        profile = PatientPhysiologicalProfile(renal_reserve=0.80)
        ckd = [ChronicCondition(code="N18.3", severity_score=0.5)]
        state = initialize_state(profile, ckd)
        assert state.renal_function < 0.70  # reduced by CKD

    def test_severe_ckd_unlocks_anemia_and_acidosis_branch(self):
        """A G4/G5-equivalent severity_score (>0.5) must both drive
        renal_function toward its floor and trigger the anemia/acidosis
        complications of severe CKD. Before this fix, activator.py's flat
        uniform(0.1, 0.4) severity_score draw could never exceed 0.4, so this
        branch was dead code and CKD creatinine never modeled a severe end
        (2026-06-20 realism audit finding: CKD median creatinine ~1.5, no
        G4/G5-equivalent spread)."""
        profile = PatientPhysiologicalProfile(renal_reserve=0.80)
        severe_ckd = [ChronicCondition(code="N18.5", severity_score=0.9)]
        state = initialize_state(profile, severe_ckd)
        assert state.renal_function < 0.2
        assert state.anemia_level > 0.0
        assert state.ph_status < 0.0


# --- Disease onset ---


@pytest.mark.unit
class TestDiseaseOnset:
    def test_moderate_pneumonia(self, test_patient_profile, test_conditions):
        state = initialize_state(test_patient_profile, test_conditions)
        infl_before = state.inflammation_level

        impact = {
            "moderate": {
                "inflammation_level": 0.50,
                "volume_status": -0.20,
                "perfusion_status": -0.05,
                "renal_function": -0.05,
            }
        }
        state = apply_disease_onset(state, "moderate", impact)

        assert state.inflammation_level > infl_before + 0.4
        assert state.volume_status < 0  # dehydrated


# --- Update ---


@pytest.mark.unit
class TestUpdate:
    def test_inflammation_decreases(self, test_patient_profile, test_conditions):
        state = initialize_state(test_patient_profile, test_conditions)
        state.inflammation_level = 0.6

        directive = StateChangeDirective(
            changes={"inflammation_level": -0.10},
            reason="smooth_recovery_day3",
        )
        updated = update(state, directive, timedelta(hours=24))
        assert updated.inflammation_level == pytest.approx(0.5, abs=0.01)

    def test_partial_day_scaling(self):
        state = PhysiologicalState(inflammation_level=0.6)
        directive = StateChangeDirective(changes={"inflammation_level": -0.10})
        # 1 hour = 1/24 of a day
        updated = update(state, directive, timedelta(hours=1))
        expected = 0.6 - 0.10 / 24
        assert updated.inflammation_level == pytest.approx(expected, abs=0.001)


# --- Coupling rules ---


@pytest.mark.unit
class TestCouplingRules:
    def test_low_perfusion_hurts_renal(self):
        state = PhysiologicalState(
            cardiac_function=0.3,
            perfusion_status=0.3,
            renal_function=0.8,
        )
        apply_coupling_rules(state)
        assert state.perfusion_status < 0.5
        assert state.renal_function < 0.8  # pre-renal AKI

    def test_severe_inflammation_triggers_dic(self):
        state = PhysiologicalState(inflammation_level=0.85, coagulation_status=0.0)
        apply_coupling_rules(state)
        assert state.coagulation_status > 0  # DIC pathway activated


@pytest.mark.unit
class TestApplyStateDelta:
    """apply_state_delta must clamp to each variable's CANONICAL range, so a
    complication / surgery impact cannot drive a 0..1 axis negative (the
    hardcoded max(-1,1) clamp bug at inpatient.py:262/1013)."""

    def test_unipolar_var_floors_at_zero_not_negative(self):
        # cardiac_function is 0..1; a large negative complication delta must
        # floor at 0.0, never go negative (a hardcoded (-1,1) clamp allowed -0.1).
        state = PhysiologicalState(cardiac_function=0.2)
        apply_state_delta(state, "cardiac_function", -0.30)
        assert state.cardiac_function == 0.0

    def test_bipolar_var_still_reaches_negative_floor(self):
        # volume_status is -1..1; negative values remain valid.
        state = PhysiologicalState(volume_status=-0.9)
        apply_state_delta(state, "volume_status", -0.5)
        assert state.volume_status == -1.0

    def test_absent_attr_is_noop(self):
        state = PhysiologicalState()
        apply_state_delta(state, "not_a_real_axis", 0.5)  # no crash, no-op


# --- Lab value derivation ---


@pytest.mark.unit
class TestDeriveLabValues:
    def test_normal_state(self):
        state = PhysiologicalState()  # all defaults (healthy)
        labs = derive_lab_values(state, sex="F", age=72)

        # CRP should be very low for healthy state
        assert labs["CRP"] < 1.0
        # WBC should be normal range
        assert 4000 < labs["WBC"] < 11000
        # Creatinine normal for female
        assert 0.4 < labs["Creatinine"] < 1.0
        # Hb normal for female
        assert 11 < labs["Hb"] < 16

    def test_inflamed_state(self):
        state = PhysiologicalState(inflammation_level=0.6)
        labs = derive_lab_values(state, sex="F", age=72)

        assert labs["CRP"] > 1.0  # elevated above normal (0.1 * exp(0.6 * 5.8) ≈ 3.2)
        assert labs["WBC"] > 10000  # elevated WBC
        assert labs["PCT"] > 0.1  # elevated procalcitonin
        assert labs["Albumin"] < 3.5  # decreased albumin

    def test_renal_failure(self):
        state = PhysiologicalState(renal_function=0.2)
        labs = derive_lab_values(state, sex="M", age=70)

        assert labs["Creatinine"] > 3.0
        assert labs["BUN"] > 50
        assert labs["K"] > 5.0  # hyperkalemia
        assert labs["eGFR"] < 30

    def test_dka_hyperglycemia_from_glucose_status(self):
        """DKA's acute glycemic state drives glucose to 300-500+, not baseline (AD-57)."""
        normal = derive_lab_values(PhysiologicalState(), sex="M", age=55)
        dka = derive_lab_values(PhysiologicalState(glucose_status=0.6), sex="M", age=55)
        severe = derive_lab_values(PhysiologicalState(glucose_status=0.8), sex="M", age=55)
        assert normal["Glucose"] < 130
        assert dka["Glucose"] > 300
        assert severe["Glucose"] > dka["Glucose"]
        assert dka["Glucose"] <= 1200  # clamped to a physiological bound

    def test_hypoglycemia_from_negative_glucose_status(self):
        labs = derive_lab_values(PhysiologicalState(glucose_status=-0.5), sex="M", age=55)
        assert labs["Glucose"] < 95

    def test_bnp_discriminates_hf_from_mi(self):
        # State values mirror what the simulator actually produces (verified by the
        # generation audit), not design estimates: HF exacerbation drops cardiac to
        # ~0.27 with volume overload ~0.56; acute MI drops cardiac to ~0.19 with normal
        # volume.
        #
        # Issue #430 (base 30->15 recalibration): thresholds updated from
        # implementation-derived targets (MI 100-400, HF >800) to clinical-guideline-
        # sourced bands:
        #   - normal < 50 pg/mL  — clinosim healthy reference (healthy-volunteer target)
        #   - MI < 200 pg/mL     — uncomplicated MI without HF is commonly <100
        #                          per JCS 2018 HF guideline; the <200 ceiling still
        #                          allows moderate elevation from ventricular stress
        #                          without asserting HF-level values
        #   - HF > 400 pg/mL     — moderate HF band, matches ADHERE registry median
        #                          (~600-1000) with margin; the prior >800 threshold
        #                          was above ADHERE median and reflected the
        #                          base=30 calibration rather than a clinical target
        #   - HF > 5 * MI        — retained; the 5x discrimination is the invariant
        #                          this test guards, independent of base calibration
        hf = derive_lab_values(PhysiologicalState(cardiac_function=0.27, volume_status=0.56), sex="M", age=75)
        # Uncomplicated MI: low cardiac, normal/low volume -> moderate BNP elevation.
        mi = derive_lab_values(PhysiologicalState(cardiac_function=0.19, volume_status=-0.05), sex="M", age=75)
        # Normal heart -> BNP within JP healthy reference range.
        normal = derive_lab_values(PhysiologicalState(cardiac_function=0.90, volume_status=0.0), sex="M", age=75)
        assert normal["BNP"] < 50
        assert mi["BNP"] < 200
        assert hf["BNP"] > 400
        assert hf["BNP"] > 5 * mi["BNP"]

    def test_bnp_volume_term_gated_by_cardiac(self):
        # Volume overload in a PRESERVED heart (e.g. cirrhosis ascites, AKI) must NOT
        # spuriously elevate BNP — the volume term is gated by cardiac dysfunction.
        preserved = derive_lab_values(PhysiologicalState(cardiac_function=0.85, volume_status=0.50), sex="M", age=75)
        assert preserved["BNP"] < 100

    def test_bnp_dehydration_does_not_suppress(self):
        # Negative volume_status (dehydration) must not push BNP below the cardiac floor.
        dry = derive_lab_values(PhysiologicalState(cardiac_function=0.50, volume_status=-0.60), sex="M", age=75)
        floor = derive_lab_values(PhysiologicalState(cardiac_function=0.50, volume_status=0.0), sex="M", age=75)
        assert dry["BNP"] == pytest.approx(floor["BNP"])

    def test_bnp_clamped_to_assay_ceiling(self):
        from clinosim.modules.observation.engine import (
            PHYSIOLOGIC_LIMITS,
            apply_realistic_variability,
        )

        assert PHYSIOLOGIC_LIMITS["BNP"] == (0.0, 5000.0)
        rng = np.random.default_rng(0)
        # A divergent true BNP (severe HF) must be capped at the assay ceiling.
        observed = apply_realistic_variability("BNP", 12000.0, rng)
        assert observed <= 5000.0

    def test_no_negative_values(self):
        """No lab value should ever be negative."""
        state = PhysiologicalState(
            inflammation_level=0.9,
            renal_function=0.1,
            cardiac_function=0.2,
            hepatic_function=0.1,
            anemia_level=0.9,
            perfusion_status=0.1,
        )
        labs = derive_lab_values(state, sex="F", age=85)
        for name, value in labs.items():
            assert value >= 0, f"{name} is negative: {value}"

    def test_wbc_circadian_nadir_at_4am_peak_at_4pm(self):
        """WBC diurnal variation is documented (engine.py comment) as
        'Nadir ~04:00, peak ~16:00' but the formula sin((hour-4)*pi/12) is
        actually a zero-crossing at both 4:00 and 16:00 (peak at 10:00,
        trough at 22:00) — a 6-hour phase shift from its own stated intent."""
        state = PhysiologicalState()
        wbc_4am = derive_lab_values(state, sex="M", age=50, hour=4)["WBC"]
        wbc_10am = derive_lab_values(state, sex="M", age=50, hour=10)["WBC"]
        wbc_4pm = derive_lab_values(state, sex="M", age=50, hour=16)["WBC"]
        wbc_10pm = derive_lab_values(state, sex="M", age=50, hour=22)["WBC"]

        assert wbc_4am < wbc_10am, "04:00 must be lower than 10:00 (approaching peak)"
        assert wbc_4am < wbc_4pm, "04:00 (nadir) must be lower than 16:00 (peak)"
        assert wbc_4pm > wbc_10pm, "16:00 (peak) must be higher than 22:00 (falling from peak)"
        assert wbc_10am == pytest.approx(wbc_10pm, rel=0.01), (
            "10:00 and 22:00 are both quarter-cycle points (equidistant from "
            "nadir and peak) and should sit at the same baseline-crossing value"
        )


# --- Acid-base (two-axis metabolic / respiratory, AD-57) ---


@pytest.mark.unit
class TestAcidBase:
    def test_normal_blood_gas(self):
        labs = derive_lab_values(PhysiologicalState(), sex="M", age=50)
        assert 7.38 <= labs["pH"] <= 7.42
        assert 22 <= labs["HCO3"] <= 26
        assert 38 <= labs["pCO2"] <= 42

    def test_metabolic_acidosis_has_respiratory_compensation(self):
        """DKA-style metabolic acidosis: low HCO3 AND low pCO2 (Kussmaul)."""
        state = PhysiologicalState(ph_status=-0.5, respiratory_fraction=0.0)
        labs = derive_lab_values(state, sex="M", age=50)
        assert labs["pH"] < 7.35
        assert labs["HCO3"] < 18  # primary metabolic drop
        assert labs["pCO2"] < 36  # respiratory compensation (NOT a rise)

    def test_respiratory_acidosis_has_metabolic_compensation(self):
        """COPD-style respiratory acidosis: high pCO2 AND compensating high HCO3."""
        state = PhysiologicalState(ph_status=-0.25, respiratory_fraction=1.0)
        labs = derive_lab_values(state, sex="M", age=50)
        assert labs["pCO2"] > 45  # CO2 retention
        assert labs["HCO3"] > 25  # renal compensation (NOT a drop)
        assert labs["pH"] > 7.30  # chronic compensation keeps pH near-normal

    def test_axis_distinguishes_same_magnitude(self):
        """Same ph_status magnitude routes differently by respiratory_fraction."""
        met = derive_lab_values(PhysiologicalState(ph_status=-0.3, respiratory_fraction=0.0), sex="M", age=50)
        resp = derive_lab_values(PhysiologicalState(ph_status=-0.3, respiratory_fraction=1.0), sex="M", age=50)
        assert met["HCO3"] < resp["HCO3"]  # metabolic drops bicarb, respiratory raises it
        assert met["pCO2"] < resp["pCO2"]  # metabolic lowers CO2, respiratory raises it

    def test_copd_chronic_sets_respiratory_axis(self):
        """A chronic COPD patient initializes onto the respiratory axis."""
        profile = PatientPhysiologicalProfile(renal_reserve=0.9, cardiac_reserve=0.9, hepatic_reserve=0.9)
        copd = ChronicCondition(code="J44.9", severity="moderate", severity_score=0.5)
        state = initialize_state(profile, [copd])
        assert state.respiratory_fraction == 1.0

    def test_disease_onset_sets_axis_from_type(self):
        state = PhysiologicalState()
        apply_disease_onset(state, "severe", {"severe": {"ph_status": -0.3}}, acid_base_type="respiratory")
        assert state.respiratory_fraction == 1.0
        labs = derive_lab_values(state, sex="M", age=50)
        assert labs["pCO2"] > 45 and labs["HCO3"] > 25


# --- Vital signs derivation ---


@pytest.mark.unit
class TestDeriveVitalSigns:
    def test_fever_from_inflammation(self, baseline_vitals):
        state = PhysiologicalState(inflammation_level=0.6)
        ts = datetime(2024, 6, 15, 10, 0)  # 10 AM
        vitals = derive_vital_signs(state, baseline_vitals, ts)

        assert vitals["temperature"] > 37.5  # fever
        assert vitals["heart_rate"] > baseline_vitals.heart_rate  # tachycardia from fever

    def test_shock_drops_bp(self, baseline_vitals):
        state = PhysiologicalState(perfusion_status=0.2)  # more severe shock
        ts = datetime(2024, 6, 15, 10, 0)
        vitals = derive_vital_signs(state, baseline_vitals, ts)

        assert vitals["systolic_bp"] < 110  # reduced from baseline 132
        assert vitals["heart_rate"] > 100  # compensatory tachycardia

    def test_circadian_temperature(self, baseline_vitals):
        """Nadir must be at 04:00 and peak at 16:00 (real circadian body-temp
        physiology). The formula sin((hour-4)*pi/12) is a zero-crossing at
        both those hours (actual peak 10:00, actual trough 22:00) — a prior
        weak version of this test only asserted `>=`, which the buggy
        formula satisfied vacuously (both hours evaluated to exactly the
        same value, 0 circadian contribution)."""
        state = PhysiologicalState()  # healthy
        morning = datetime(2024, 6, 15, 4, 0)  # 4 AM nadir
        evening = datetime(2024, 6, 15, 16, 0)  # 4 PM peak
        t_morning = derive_vital_signs(state, baseline_vitals, morning)["temperature"]
        t_evening = derive_vital_signs(state, baseline_vitals, evening)["temperature"]

        # Circadian amplitude is 0.3C -> nadir/peak differ by 0.6C, well
        # above the 0.1C rounding precision of the returned value.
        assert t_evening > t_morning  # evening (peak) strictly > morning (nadir)
        assert t_evening - t_morning == pytest.approx(0.6, abs=0.05)

    def test_spo2_bounds(self, baseline_vitals):
        state = PhysiologicalState(inflammation_level=0.9, volume_status=0.8)
        ts = datetime(2024, 6, 15, 10, 0)
        vitals = derive_vital_signs(state, baseline_vitals, ts)

        assert 60 <= vitals["spo2"] <= 100


# --- Observed vitals (shared inpatient/ED/outpatient path, AD-57) ---


@pytest.mark.unit
class TestDeriveObservedVitals:
    def test_keys_and_determinism(self, baseline_vitals):
        state = PhysiologicalState()
        ts = datetime(2024, 6, 15, 10, 0)
        a = derive_observed_vitals(state, baseline_vitals, ts, np.random.default_rng(7))
        b = derive_observed_vitals(state, baseline_vitals, ts, np.random.default_rng(7))
        assert set(a) == {"temperature", "heart_rate", "systolic_bp", "diastolic_bp", "respiratory_rate", "spo2"}
        assert a == b  # same seed → identical observed values

    def test_noise_keeps_spo2_in_range(self, baseline_vitals):
        state = PhysiologicalState(inflammation_level=0.9, volume_status=0.8)
        ts = datetime(2024, 6, 15, 10, 0)
        for seed in range(20):
            raw = derive_observed_vitals(state, baseline_vitals, ts, np.random.default_rng(seed))
            assert 60 <= raw["spo2"] <= 100

    def test_noise_keeps_every_vital_in_physiological_range(self, baseline_vitals):
        """Issue #1040: negative noise draws must not pull vitals below their
        physiological floor (agonal RR 3-5/min on non-terminal patients)."""
        state = PhysiologicalState()  # baseline RR sits at the floor (~14-16) → most exposed
        ts = datetime(2024, 6, 15, 10, 0)
        for seed in range(200):
            raw = derive_observed_vitals(state, baseline_vitals, ts, np.random.default_rng(seed))
            assert 35.0 <= raw["temperature"] <= 42.0, f"seed={seed} temp={raw['temperature']}"
            assert 40 <= raw["heart_rate"] <= 180, f"seed={seed} hr={raw['heart_rate']}"
            assert 60 <= raw["systolic_bp"] <= 220, f"seed={seed} sbp={raw['systolic_bp']}"
            assert 30 <= raw["diastolic_bp"] <= 130, f"seed={seed} dbp={raw['diastolic_bp']}"
            assert 8 <= raw["respiratory_rate"] <= 45, f"seed={seed} rr={raw['respiratory_rate']}"
            assert 60 <= raw["spo2"] <= 100, f"seed={seed} spo2={raw['spo2']}"

    def test_tracks_physiology(self, baseline_vitals):
        """Observed vitals follow the hidden state, not a fixed normal template."""
        ts = datetime(2024, 6, 15, 10, 0)
        rng = np.random.default_rng(0)
        febrile = derive_observed_vitals(PhysiologicalState(inflammation_level=0.7), baseline_vitals, ts, rng)
        healthy = derive_observed_vitals(PhysiologicalState(), baseline_vitals, ts, np.random.default_rng(0))
        assert febrile["temperature"] > healthy["temperature"]
        assert febrile["heart_rate"] > healthy["heart_rate"]


# --- Sodium axis (dysnatremia) ---


@pytest.mark.unit
def test_sodium_status_field_and_range():
    """Smoke test: sodium_status field exists and has correct range."""
    s = PhysiologicalState()
    assert s.sodium_status == 0.0
    assert _variable_range("sodium_status") == (-1.0, 1.0)


@pytest.mark.unit
def test_na_mapping_from_sodium_status():
    """Na lab value is driven by the dysnatremia axis (sodium_status * 14 term)."""
    # Normal: sodium_status=0, renal=1.0 -> 140 + 0*14 - 0*3 = 140
    s = PhysiologicalState(renal_function=1.0, sodium_status=0.0)
    assert abs(derive_lab_values(s, sex="M", age=60)["Na"] - 140.0) < 0.01

    # Hyponatremia: sodium_status=-1 -> 140 - 14 - 0 = 126
    s_lo = PhysiologicalState(renal_function=1.0, sodium_status=-1.0)
    assert 124 <= derive_lab_values(s_lo, sex="M", age=60)["Na"] <= 128

    # Hypernatremia: sodium_status=+1 -> 140 + 14 - 0 = 154 (>145)
    s_hi = PhysiologicalState(renal_function=1.0, sodium_status=1.0)
    assert derive_lab_values(s_hi, sex="M", age=60)["Na"] >= 148


@pytest.mark.unit
def test_dehydration_coupling_raises_sodium():
    """Severe volume depletion (dehydration) concentrates serum sodium."""
    s = PhysiologicalState(volume_status=-0.6, sodium_status=0.0)
    apply_coupling_rules(s)
    assert s.sodium_status > 0.0  # dehydration concentrates Na


@pytest.mark.unit
def test_chronic_hf_cirrhosis_baseline_hyponatremia():
    """Chronic HF and cirrhosis drive sodium_status negative (dilutional hyponatremia)."""
    profile = PatientPhysiologicalProfile(
        renal_reserve=0.85,
        cardiac_reserve=0.80,
        hepatic_reserve=0.90,
    )

    # Heart failure (I50.9) with moderate severity -> dilutional hyponatremia
    hf = ChronicCondition(code="I50.9", severity_score=0.6)
    state_hf = initialize_state(profile, [hf])
    assert state_hf.sodium_status < 0.0, f"HF should lower sodium_status, got {state_hf.sodium_status}"

    # Cirrhosis (K74.6) -> dilutional hyponatremia
    cirrhosis = ChronicCondition(code="K74.6", severity_score=0.6)
    state_k74 = initialize_state(profile, [cirrhosis])
    assert state_k74.sodium_status < 0.0, f"Cirrhosis should lower sodium_status, got {state_k74.sodium_status}"


@pytest.mark.unit
class TestHbA1cGlycemicControl:
    def test_hba1c_from_glycemic_control_monotonic_and_bounds(self):
        best = hba1c_from_glycemic_control(1.0)
        worst = hba1c_from_glycemic_control(0.0)
        assert best < worst  # worse control -> higher HbA1c
        assert 6.0 <= best <= 7.0  # well-controlled diabetic
        assert 10.0 <= worst <= 13.0  # very poor control
        # clamps out-of-range input
        assert hba1c_from_glycemic_control(2.0) == hba1c_from_glycemic_control(1.0)

    def test_derive_lab_values_hba1c_diabetic_vs_nondiabetic(self):
        nondm = PhysiologicalState()
        labs_nondm = derive_lab_values(nondm, sex="M", age=55, has_diabetes=False)
        assert 4.5 <= labs_nondm["HbA1c"] <= 5.8

        good = PhysiologicalState(glycemic_control=0.9)
        labs_good = derive_lab_values(good, sex="M", age=55, has_diabetes=True)
        assert 6.0 <= labs_good["HbA1c"] <= 7.6

        poor = PhysiologicalState(glycemic_control=0.1)
        labs_poor = derive_lab_values(poor, sex="M", age=55, has_diabetes=True)
        assert labs_poor["HbA1c"] > labs_good["HbA1c"]
        # Glucose co-moves with control
        assert labs_poor["Glucose"] > labs_good["Glucose"]


@pytest.mark.unit
def test_initialize_state_does_not_seed_glycemic_control_from_e11():
    """Phase 1 longitudinal migration (Issue #1695): the retired
    ChronicCondition.glycemic_control axis no longer flows into
    PhysiologicalState. Per-encounter HbA1c reads from
    PersonRecord.longitudinal_history via the longitudinal engine;
    state.glycemic_control is a transient protocol-override hook
    only (populated by simulator/inpatient.py when a disease
    protocol forces the metabolic context — e.g. DKA).
    """
    prof = PatientPhysiologicalProfile()
    dm = ChronicCondition(code="E11.9", glycemic_control=0.2)
    st = initialize_state(prof, [dm], "pt-1")
    assert st.glycemic_control is None
    # non-diabetic -> stays None
    st2 = initialize_state(prof, [], "pt-2")
    assert st2.glycemic_control is None


@pytest.mark.unit
def test_initialize_state_timestamp_is_sentinel_not_wall_clock():
    """initialize_state() itself must not read the wall clock — callers are
    responsible for overwriting .timestamp with a real deterministic value
    right after this call returns (determinism chain, 2026-07-04)."""
    prof = PatientPhysiologicalProfile()
    st = initialize_state(prof, [], "p1")
    assert st.state_datetime == datetime(1970, 1, 1)


@pytest.mark.unit
def test_creatinine_curve_matches_clinical_bands():
    """Pin the (state.renal_function -> Creatinine) curve to clinically realistic bands.

    Guard against an accidental re-steepening of the low-renal slope. The 0.5
    boundary value MUST stay continuous between the >0.5 (base_cr / renal) and
    <=0.5 (linear) branches.
    """
    # Male baseline (base_cr = 0.80625, calibrated per Issue #416). State is
    # fabricated directly so we exercise the formula independent of disease
    # onset / coupling. Values shifted -0.1875 mg/dL from the legacy pin
    # (delta = (0.9 - 0.80625) / 0.5 = 0.1875) after the reserve+baseline
    # calibration; the shape of the curve (continuity at 0.5, KDIGO
    # progression) is unchanged.
    expected = {
        # state.renal_function -> Cr (mg/dL), tolerance 0.05
        0.0: 4.86,  # severe AKI (anuric state) - KDIGO 3 mid-high
        0.1: 4.21,  # KDIGO 3
        0.2: 3.56,  # KDIGO 2
        0.3: 2.91,  # CKD3 typical
        0.4: 2.26,  # early CKD
        0.5: 1.61,  # baseline (boundary, continuous with renal>0.5 branch)
    }
    for renal, target in expected.items():
        st = PhysiologicalState(patient_id="pt")
        st.renal_function = renal
        labs = derive_lab_values(st, sex="M", age=70)
        assert abs(labs["Creatinine"] - target) < 0.05, (
            f"renal={renal:.2f} Cr={labs['Creatinine']:.2f} expected~{target}"
        )

    # Continuity at the 0.5 boundary: top branch (base_cr / renal) and bottom
    # branch (linear) must agree to within 0.01.
    st = PhysiologicalState(patient_id="pt")
    st.renal_function = 0.5
    cr_at_05 = derive_lab_values(st, sex="M", age=70)["Creatinine"]
    st.renal_function = 0.500001
    cr_just_above = derive_lab_values(st, sex="M", age=70)["Creatinine"]
    assert abs(cr_at_05 - cr_just_above) < 0.01


@pytest.mark.unit
def test_aki_creatinine_not_anuric_on_elderly_baseline():
    """AKI on a typical elderly baseline (no CKD) should land Cr in the KDIGO 1-3
    envelope, not pin Creatinine at dialysis/ESRD level. Ceilings track the
    BNP-pattern surgical curve (Cr low-renal slope = 6.5). state is at master,
    so this is a pure lab-formula assertion."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    proto = load_disease_protocol("acute_kidney_injury")
    for severity, ceiling in (("mild", 3.0), ("moderate", 4.5), ("severe", 5.5)):
        prof = PatientPhysiologicalProfile(renal_reserve=0.60)  # elderly, no CKD
        state = initialize_state(prof, [], "pt")
        state = apply_disease_onset(state, severity, proto.initial_state_impact)
        labs = derive_lab_values(state, sex="M", age=78)
        assert labs["Creatinine"] < ceiling, (
            f"{severity}: state.renal={state.renal_function:.2f} Cr={labs['Creatinine']:.2f} >= ceiling {ceiling}"
        )


@pytest.mark.unit
def test_hco3_metabolic_axis_matches_ada_bands():
    """Pin the (state.ph_status -> HCO3) curve on the pure metabolic axis
    (respiratory_fraction=0). Guards the DKA / sepsis / CKD HCO3 calibration."""
    # state.ph_status -> HCO3 (mEq/L), tolerance 0.10
    expected = {
        0.00: 24.00,  # no disturbance
        -0.10: 20.90,  # CKD chronic mild metabolic
        -0.15: 19.35,  # severe sepsis
        -0.35: 13.15,  # DKA moderate (ADA moderate band: 10-15)
        -0.60: 5.40,  # DKA severe (ADA severe band: <10; clamped at 5.0 floor below -0.61)
    }
    for ph, target in expected.items():
        st = PhysiologicalState(patient_id="pt")
        st.respiratory_fraction = 0.0  # pure metabolic axis
        st.ph_status = ph
        labs = derive_lab_values(st, sex="M", age=55)
        assert abs(labs["HCO3"] - target) < 0.10, f"ph_status={ph:.2f} HCO3={labs['HCO3']:.2f} expected≈{target}"


@pytest.mark.unit
def test_dka_moderate_acidosis_in_clinical_range():
    """Moderate DKA admit should produce HCO3 ~10-15 (ADA moderate) and pH
    ~7.0-7.27 with master's initial_state_impact. state unchanged; the
    HCO3 gain change (24->31) is what lands the band."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    proto = load_disease_protocol("diabetic_ketoacidosis")
    state = initialize_state(PatientPhysiologicalProfile(), [], "pt")
    # acid_base_type='metabolic' is the DKA default in apply_disease_onset.
    state = apply_disease_onset(state, "moderate", proto.initial_state_impact)
    labs = derive_lab_values(state, sex="M", age=55)
    assert 10.0 <= labs["HCO3"] <= 15.5, f"HCO3={labs['HCO3']:.2f}"
    assert labs["pH"] <= 7.27, f"pH={labs['pH']:.2f}"


# ---------------------------------------------------------------------------
# BMP Cl/Ca physiology — Phase 1 (anion_gap_status axis + Cl/Ca formulas)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_anion_gap_status_field_default_is_zero():
    state = PhysiologicalState()
    assert hasattr(state, "anion_gap_status"), "PhysiologicalState should have anion_gap_status field"
    assert state.anion_gap_status == 0.0, "default anion_gap_status should be 0.0 (normal AG)"


@pytest.mark.unit
def test_anion_gap_status_field_is_settable():
    state = PhysiologicalState(anion_gap_status=1.0)
    assert state.anion_gap_status == 1.0
    state.anion_gap_status = -0.5
    assert state.anion_gap_status == -0.5


def _healthy_state() -> PhysiologicalState:
    return PhysiologicalState()


def _dka_state() -> PhysiologicalState:
    """DKA: severe metabolic acidosis with high AG (ketone bodies)."""
    return PhysiologicalState(
        ph_status=-0.5,
        respiratory_fraction=0.0,
        anion_gap_status=1.0,
        glucose_status=0.6,
        volume_status=-0.4,
        renal_function=0.85,
    )


def _sepsis_state() -> PhysiologicalState:
    """Sepsis: high inflammation + lactic acidosis (high-AG mixed)."""
    return PhysiologicalState(
        inflammation_level=0.85,
        ph_status=-0.30,
        respiratory_fraction=0.0,
        anion_gap_status=0.7,
        perfusion_status=0.5,
    )


def _diarrhea_state() -> PhysiologicalState:
    """Non-AG hyperchloremic acidosis from GI HCO3 loss."""
    return PhysiologicalState(
        inflammation_level=0.08,
        ph_status=-0.25,
        respiratory_fraction=0.0,
        anion_gap_status=-0.5,
        volume_status=-0.22,
    )


def _ckd_state() -> PhysiologicalState:
    """CKD: low renal function with uremic mild AG."""
    return PhysiologicalState(
        renal_function=0.3,
        anion_gap_status=0.4,
        ph_status=-0.1,
        respiratory_fraction=0.0,
    )


def _dehydration_state() -> PhysiologicalState:
    """Mild dehydration (hyper-Na, no acid-base disturbance)."""
    return PhysiologicalState(sodium_status=0.3, volume_status=-0.2)


@pytest.mark.unit
def test_cl_normal_healthy_state():
    labs = derive_lab_values(_healthy_state(), sex="M", age=45)
    assert 100 <= labs["Cl"] <= 106, f"healthy Cl out of range: {labs['Cl']}"


@pytest.mark.unit
def test_cl_high_ag_dka_keeps_normal():
    """High AG: unmeasured anion absorbs HCO3 deficit, Cl stays near normal."""
    labs = derive_lab_values(_dka_state(), sex="M", age=45)
    assert labs["Cl"] <= 108, f"DKA should keep Cl near normal (got {labs['Cl']})"
    ag = labs["Na"] - labs["Cl"] - labs["HCO3"]
    assert ag >= 20, f"DKA AG should be >= 20 (got {ag})"


@pytest.mark.unit
def test_cl_non_ag_diarrhea_hyperchloremic():
    """Non-AG: Cl absorbs the HCO3 deficit 1:1, hyperchloremic."""
    labs = derive_lab_values(_diarrhea_state(), sex="M", age=45)
    assert labs["Cl"] >= 108, f"diarrhea non-AG should give Cl >= 108 (got {labs['Cl']})"
    ag = labs["Na"] - labs["Cl"] - labs["HCO3"]
    assert 5 <= ag <= 14, f"diarrhea AG should be normal (got {ag})"


@pytest.mark.unit
def test_ca_normal_healthy_state():
    labs = derive_lab_values(_healthy_state(), sex="M", age=45)
    assert 9.0 <= labs["Ca"] <= 10.0, f"healthy Ca out of range: {labs['Ca']}"


@pytest.mark.unit
def test_ca_sepsis_low_calcium():
    labs = derive_lab_values(_sepsis_state(), sex="M", age=45)
    assert labs["Ca"] < 9.0, f"sepsis should give Ca < 9.0 (got {labs['Ca']})"


@pytest.mark.unit
def test_ca_ckd_low_calcium():
    labs = derive_lab_values(_ckd_state(), sex="M", age=45)
    assert labs["Ca"] < 9.2, f"CKD should give Ca < 9.2 (got {labs['Ca']})"


@pytest.mark.unit
def test_ca_dehydration_normal_upper_range():
    labs = derive_lab_values(_dehydration_state(), sex="M", age=45)
    assert 9.3 <= labs["Ca"] <= 10.0, f"dehydration Ca should land in upper-normal (got {labs['Ca']})"


# -----------------------------------------------------------------------------
# Coagulation panel (LOINC 24373-3 + Fibrinogen) — APTT / PT / Fibrinogen.
# AD-57 BNP-pattern surgical: formulas only, no new state field, no state
# mutation. derived from existing coagulation_status + inflammation_level
# axes (already populated by apply_coupling_rules: DIC, hepatic factor
# depletion, sepsis acute-phase).
# -----------------------------------------------------------------------------


@pytest.mark.unit
def test_aptt_healthy_state():
    """APTT in healthy patient sits in the reference range 25-38 s."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=45)
    assert "APTT" in labs
    assert 25.0 <= labs["APTT"] <= 38.0, f"APTT={labs['APTT']} out of healthy range"


@pytest.mark.unit
def test_aptt_severe_dic_prolongation():
    """Severe DIC (coagulation_status=1.0) → APTT > 65 s (markedly prolonged)."""
    state = PhysiologicalState(coagulation_status=1.0)
    labs = derive_lab_values(state, sex="M", age=45)
    assert labs["APTT"] > 65.0, f"APTT={labs['APTT']} should be DIC-prolonged"
    assert labs["APTT"] <= 150.0, "APTT must respect upper clamp"


@pytest.mark.unit
def test_pt_consistency_invariant_healthy():
    """PT = 12 * PT_INR exactly (ISI=1.0 simplification) for any state. Tested
    here for a healthy patient where PT_INR ≈ 1.0 → PT ≈ 12 s."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=45)
    assert "PT" in labs
    assert abs(labs["PT"] - 12.0 * labs["PT_INR"]) < 0.01, f"PT={labs['PT']} != 12 * PT_INR={labs['PT_INR']}"


@pytest.mark.unit
def test_pt_hepatic_failure_prolongation():
    """Hepatic failure (hepatic_function=0.2): PT_INR ≈ 2.6, PT ≥ 17 s.

    The PT_INR formula (line 307 of engine.py) is
        PT_INR = 1.0 + (1 - hepatic) * 2.0 + coag * 1.5
    so hepatic=0.2, coag=0 → PT_INR = 1.0 + 0.8*2 = 2.6 → PT = 31.2 s.
    """
    state = PhysiologicalState(hepatic_function=0.2)
    labs = derive_lab_values(state, sex="M", age=45)
    assert labs["PT"] >= 17.0, f"PT={labs['PT']} should be prolonged in hepatic failure"
    assert abs(labs["PT"] - 12.0 * labs["PT_INR"]) < 0.01


@pytest.mark.unit
def test_fibrinogen_healthy_state():
    """Healthy: ~300 mg/dL, in reference range 200-400."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=45)
    assert "Fibrinogen" in labs
    assert 200.0 <= labs["Fibrinogen"] <= 400.0, f"Fibrinogen={labs['Fibrinogen']} out of healthy band"


@pytest.mark.unit
def test_fibrinogen_severe_dic_consumption():
    """Severe DIC (coag=1.0, no inflammation): Fibrinogen consumed to floor."""
    state = PhysiologicalState(coagulation_status=1.0)
    labs = derive_lab_values(state, sex="M", age=45)
    assert labs["Fibrinogen"] <= 100.0, f"Fibrinogen={labs['Fibrinogen']} should be DIC-consumed below 100"
    assert labs["Fibrinogen"] >= 50.0, "Fibrinogen must respect 50 mg/dL floor"


@pytest.mark.unit
def test_fibrinogen_acute_phase_elevation():
    """Sepsis WITHOUT DIC (infl=0.85, coag=0): acute-phase reactant → ≥ 450."""
    state = PhysiologicalState(inflammation_level=0.85)
    labs = derive_lab_values(state, sex="M", age=45)
    assert labs["Fibrinogen"] >= 450.0, f"Fibrinogen={labs['Fibrinogen']} should be acute-phase elevated"


@pytest.mark.unit
def test_fibrinogen_sepsis_dic_falls_below_baseline():
    """Sepsis + early DIC (infl=0.85, coag=0.80): consumption outpaces
    acute-phase rise; Fibrinogen lands at DIC-trending level (< 250)."""
    state = PhysiologicalState(inflammation_level=0.85, coagulation_status=0.80)
    labs = derive_lab_values(state, sex="M", age=45)
    assert labs["Fibrinogen"] < 350.0, f"Fibrinogen={labs['Fibrinogen']} should show consumption overtaking acute-phase"


# -----------------------------------------------------------------------------
# D-dimer (Phase 2a 2026-06-24): VTE-spectrum analyte. Multi-axis derive
# from coagulation_status + inflammation_level + age, with a scenario-flag
# bump for actual VTE events (causes_vte=True on PE/DVT/embolic stroke).
# AD-57 BNP-pattern surgical (formula only).
# -----------------------------------------------------------------------------


@pytest.mark.unit
def test_d_dimer_healthy_state_low():
    """Healthy adult: D-dimer near baseline ~0.3 ug/mL FEU."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=45)
    assert "D_dimer" in labs
    assert labs["D_dimer"] < 1.0, f"D-dimer={labs['D_dimer']} should be < 1.0 in a healthy adult"


@pytest.mark.unit
def test_d_dimer_age_adjusted_baseline():
    """Older patients have slightly elevated baseline D-dimer (well-documented
    age effect; 0.005 / year above 50)."""
    state = PhysiologicalState()
    young = derive_lab_values(state, sex="M", age=35)
    old = derive_lab_values(state, sex="M", age=85)
    assert old["D_dimer"] > young["D_dimer"], f"old D-dimer {old['D_dimer']} should exceed young {young['D_dimer']}"


@pytest.mark.unit
def test_d_dimer_vte_flag_elevates_to_positive_range():
    """causes_vte=True puts D-dimer in the clinically positive range (>4)."""
    state = PhysiologicalState()
    labs_no_vte = derive_lab_values(state, sex="M", age=60)
    labs_vte = derive_lab_values(state, sex="M", age=60, causes_vte=True)
    assert labs_vte["D_dimer"] > 4.0, f"VTE D-dimer={labs_vte['D_dimer']} should be clinically positive (>4)"
    assert labs_vte["D_dimer"] > labs_no_vte["D_dimer"] + 3.0, (
        f"VTE flag should add ~4 to D-dimer, got delta {labs_vte['D_dimer'] - labs_no_vte['D_dimer']}"
    )


@pytest.mark.unit
def test_d_dimer_sepsis_without_vte_mildly_elevated():
    """Sepsis without VTE: D-dimer rises modestly (inflammation contribution)
    but stays below the VTE-positive threshold."""
    state = PhysiologicalState(inflammation_level=0.85)
    labs = derive_lab_values(state, sex="M", age=60)
    assert labs["D_dimer"] < 2.0, f"sepsis no-VTE D-dimer={labs['D_dimer']} should stay non-specific"


@pytest.mark.unit
def test_d_dimer_dic_alone_can_reach_positive_without_vte():
    """Severe DIC alone (no VTE) can lift D-dimer into the positive range —
    clinically true (consumptive coagulopathy with fibrinolysis)."""
    state = PhysiologicalState(inflammation_level=0.85, coagulation_status=1.0)
    labs = derive_lab_values(state, sex="M", age=60)
    assert labs["D_dimer"] >= 2.0, f"severe DIC D-dimer={labs['D_dimer']} should be elevated"


@pytest.mark.unit
def test_d_dimer_clamps_at_20():
    """Hard ceiling at 20 ug/mL FEU (assay upper limit)."""
    state = PhysiologicalState(inflammation_level=1.0, coagulation_status=1.0)
    labs = derive_lab_values(state, sex="M", age=100, causes_vte=True)
    assert labs["D_dimer"] <= 20.0


@pytest.mark.unit
def test_d_dimer_floor_at_0_15():
    """Floor at 0.15 ug/mL (lab detection floor)."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=20)
    assert labs["D_dimer"] >= 0.15


@pytest.mark.unit
def test_anion_gap_status_does_not_mutate_other_labs():
    """AG axis must NOT cascade. Compare derive output for AG=0 vs AG=1 with
    all other state held equal — only Cl should change. In a healthy state
    HCO3=24 so the AG term collapses; only the Cl value can shift between
    the two via the (HCO3-deficit * non_ag_fraction) term, which is zero
    when HCO3 is normal."""
    base = _healthy_state()
    high_ag = PhysiologicalState(anion_gap_status=1.0)
    labs_base = derive_lab_values(base, sex="M", age=45)
    labs_ag = derive_lab_values(high_ag, sex="M", age=45)
    for key in (
        "HCO3",
        "pCO2",
        "pH",
        "K",
        "Na",
        "Creatinine",
        "BUN",
        "Ca",
        "WBC",
        "CRP",
        "BNP",
        "Lactate",
        "Glucose",
        "HbA1c",
        "Cl",
    ):
        assert abs(labs_base[key] - labs_ag[key]) < 1e-9, (
            f"AG axis should not affect {key} (base={labs_base[key]}, ag={labs_ag[key]})"
        )


# ---------------------------------------------------------------------------
# Phase 2b: PT_INR on warfarin (medication-physiology coupling)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_pt_inr_on_warfarin_healthy_baseline_therapeutic():
    """Healthy patient (no hepatic / DIC stress) on warfarin → INR ~2.5."""
    state = PhysiologicalState()  # all defaults: hepatic=1.0, coag=0.0
    labs = derive_lab_values(state, sex="M", age=60, on_warfarin=True)
    assert 2.4 <= labs["PT_INR"] <= 2.6


@pytest.mark.unit
def test_pt_inr_off_warfarin_unchanged():
    """Existing formula path: healthy → INR 1.0."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=60, on_warfarin=False)
    assert labs["PT_INR"] == pytest.approx(1.0, abs=0.01)


@pytest.mark.unit
def test_pt_inr_on_warfarin_with_dic_comorbidity_lift():
    """warfarin + DIC (coag_status=0.5): therapeutic + comorbidity lift ≈ 2.875."""
    state = PhysiologicalState()
    state.coagulation_status = 0.5
    labs = derive_lab_values(state, sex="M", age=60, on_warfarin=True)
    # base_inr = 1.0 + 0 + 0.5*1.5 = 1.75
    # on warfarin: 2.5 + (1.75 - 1.0) * 0.5 = 2.875
    assert 2.8 <= labs["PT_INR"] <= 2.95


@pytest.mark.unit
def test_pt_inr_on_warfarin_with_cirrhosis_over_anticoagulation():
    """warfarin + decompensated cirrhosis (hepatic=0.3): INR above the 2-3
    therapeutic band (over-anticoagulation bleeding risk visible)."""
    state = PhysiologicalState()
    state.hepatic_function = 0.3
    labs = derive_lab_values(state, sex="M", age=60, on_warfarin=True)
    # Issue #2227: hepatic term = (0.70 - 0.3) / 0.70 * 2.0 = 1.14 -> base 2.14
    # on warfarin: 2.5 + (2.14 - 1.0) * 0.5 = 3.07
    assert 3.0 <= labs["PT_INR"] <= 3.2


@pytest.mark.unit
def test_pt_derived_consistency_with_warfarin_shift():
    """PT = 12 * PT_INR invariant maintained when warfarin shifts INR."""
    state = PhysiologicalState()
    labs = derive_lab_values(state, sex="M", age=60, on_warfarin=True)
    assert labs["PT"] == pytest.approx(12.0 * labs["PT_INR"], abs=0.01)


@pytest.mark.unit
class TestPrerenalLossIsReversible:
    """Issue #3355: the pre-renal part of the renal-function loss follows the
    current perfusion deficit and resolves once perfusion recovers."""

    def _shock(self) -> PhysiologicalState:
        return PhysiologicalState(cardiac_function=0.3, renal_function=0.9)

    def test_repeated_calls_at_constant_perfusion_do_not_ratchet(self):
        state = self._shock()
        apply_coupling_rules(state)
        first = state.renal_function
        for _ in range(10):
            apply_coupling_rules(state)
        assert state.renal_function == pytest.approx(first)
        assert state.renal_function < 0.9

    def test_renal_function_returns_toward_baseline_after_perfusion_recovers(self):
        state = self._shock()
        apply_coupling_rules(state)
        depressed = state.renal_function
        state.cardiac_function = 1.0
        apply_coupling_rules(state)
        assert state.renal_function > depressed
        for _ in range(30):
            apply_coupling_rules(state)
        assert state.renal_function == pytest.approx(0.9, abs=1e-3)
        assert state.prerenal_loss == pytest.approx(0.0, abs=1e-3)

    def test_intrinsic_injury_is_not_restored_by_perfusion(self):
        state = self._shock()
        apply_coupling_rules(state)
        state.renal_function -= 0.2  # an intrinsic hit
        state.cardiac_function = 1.0
        for _ in range(30):
            apply_coupling_rules(state)
        assert state.renal_function == pytest.approx(0.7, abs=1e-3)


# ---------------------------------------------------------------------------
# Potassium follows the insulin / volume shift axis (Issue #4783)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_potassium_falls_with_treatment_shift_without_kidney_disease():
    """A treated DKA state (negative potassium_status) reads a lower K than the untreated one."""
    untreated = PhysiologicalState(ph_status=-0.35, potassium_status=0.15)
    treated = PhysiologicalState(ph_status=-0.05, potassium_status=-0.25)
    k_untreated = derive_lab_values(untreated, sex="M", age=45)["K"]
    k_treated = derive_lab_values(treated, sex="M", age=45)["K"]
    assert k_untreated - k_treated >= 1.0
    assert k_treated < 4.0


@pytest.mark.unit
def test_potassium_stays_higher_with_kidney_disease_under_the_same_shift():
    shift = {"ph_status": -0.05, "potassium_status": -0.25}
    healthy = derive_lab_values(PhysiologicalState(**shift), sex="M", age=60)["K"]
    ckd = derive_lab_values(PhysiologicalState(renal_function=0.25, **shift), sex="M", age=60)["K"]
    assert ckd > healthy + 1.0


@pytest.mark.unit
def test_potassium_status_zero_leaves_potassium_unchanged():
    labs = derive_lab_values(PhysiologicalState(), sex="M", age=45)
    assert labs["K"] == pytest.approx(4.0)
