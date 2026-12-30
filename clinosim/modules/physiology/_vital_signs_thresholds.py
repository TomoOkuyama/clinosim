"""Constants of the formulas that derive vital signs from the physiological state, including the
hypotension of distributive shock (the shock of widespread vessel dilation, for example sepsis).
They set the vital signs of the generated data.

Extracts the scalars of
:func:`clinosim.modules.physiology.engine.derive_vital_signs` per
policy §5. Companion to the ``derive_lab_values`` extraction series
(``_lab_derivation_thresholds.py``).

The two module-level constants that already lived in engine.py
(``DISTRIBUTIVE_THRESHOLD`` and ``DISTRIBUTIVE_SBP_COEFF``) are moved
here too — they described distributive-shock hypotension, which sits
squarely in vital-signs derivation and belongs in the per-topic file.

Byte-diff verification: the vital-signs formulas are deterministic
algebra (no RNG). Byte-identity at the pinned seed is guaranteed as
long as arithmetic order is preserved, which the constant substitution
does exactly.

See Issue #637.
"""

from __future__ import annotations

__all__ = [
    "CONSCIOUSNESS_AVPU_NOISE_SD",
    "CONSCIOUSNESS_AVPU_P_THRESHOLD",
    "CONSCIOUSNESS_AVPU_U_THRESHOLD",
    "CONSCIOUSNESS_AVPU_V_THRESHOLD",
    "OXYGENATION_HR_SCALE",
    "OXYGENATION_RR_SCALE",
    "OXYGENATION_SPO2_SCALE",
    "PAIN_SCORE_SCALE",
    "PAIN_SYMPATHETIC_THRESHOLD",
    "PAIN_SYMPATHETIC_WEIGHT",
    "SYMPATHETIC_DBP_SCALE",
    "SYMPATHETIC_HR_SCALE",
    "SYMPATHETIC_RR_SCALE",
    "SYMPATHETIC_SBP_SCALE",
    "SYMPATHETIC_TEMPERATURE_SCALE",
    "MAX_BP_DBP_CLAMP",
    "MIN_BP_DBP_CLAMP",
    "BP_DBP_DISTRIBUTIVE_RATIO",
    "BP_DBP_PERFUSION_SCALE",
    "BP_DBP_VOLUME_SCALE",
    "MAX_BP_SBP_CLAMP",
    "MIN_BP_SBP_CLAMP",
    "BP_SBP_PERFUSION_SCALE",
    "BP_DBP_SHOCK_PERFUSION_SCALE",
    "BP_SBP_SHOCK_PERFUSION_KNEE",
    "BP_SBP_SHOCK_PERFUSION_SCALE",
    "BP_SBP_VOLUME_SCALE",
    "DISTRIBUTIVE_SBP_COEFF",
    "DISTRIBUTIVE_THRESHOLD",
    "HR_ANEMIA_SCALE",
    "HR_HYPOVOLEMIA_SCALE",
    "MAX_HR_CLAMP",
    "MIN_HR_CLAMP",
    "HR_FEVER_REFERENCE_TEMP_C",
    "HR_PERFUSION_SCALE",
    "HR_TEMPERATURE_SCALE",
    "MAX_OBSERVED_SPO2_CLAMP",
    "MIN_OBSERVED_SPO2_CLAMP",
    "OBSERVED_TEMPERATURE_NOISE_SD",
    "OBSERVED_VITALS_NOISE_SD_DEFAULT",
    "MAX_RR_CLAMP",
    "MIN_RR_CLAMP",
    "RR_INFLAMMATION_SCALE",
    "RR_PH_ACIDOSIS_SCALE",
    "RR_VOLUME_OVERLOAD_SCALE",
    "RR_VOLUME_OVERLOAD_THRESHOLD",
    "MAX_SPO2_CLAMP",
    "MIN_SPO2_CLAMP",
    "SPO2_INFLAMMATION_SCALE",
    "SPO2_INFLAMMATION_THRESHOLD",
    "SPO2_VOLUME_OVERLOAD_SCALE",
    "SPO2_VOLUME_OVERLOAD_THRESHOLD",
    "TEMPERATURE_CIRCADIAN_HOUR_OFFSET",
    "TEMPERATURE_CIRCADIAN_HOUR_PERIOD",
    "TEMPERATURE_CIRCADIAN_SCALE",
    "MAX_TEMPERATURE_CLAMP",
    "MIN_TEMPERATURE_CLAMP",
    "TEMPERATURE_INFLAMMATION_KNEE",
    "TEMPERATURE_INFLAMMATION_SCALE",
]


# ---------------------------------------------------------------------------
# Temperature — inflammation lift + circadian variation
# ---------------------------------------------------------------------------

TEMPERATURE_INFLAMMATION_SCALE: float = 3.0
"""°C rise per unit inflammation — at inflammation = 1.0, temperature
lifts by 3°C (37 → 40°C, matching severe febrile response)."""

TEMPERATURE_INFLAMMATION_KNEE: float = 0.5
"""Inflammation level below which the temperature lift grows with the
square of inflammation, ``SCALE * x * (x / KNEE)``, and at or above which
it is the linear ``SCALE * x`` (Issue #3818). Fever follows the cytokine
response and settles before CRP does: treated community-acquired pneumonia
reaches 37.2 °C or lower in a median of 3 days (Halm et al., JAMA
1998;279:1452-7). With the linear lift, inflammation 0.3 (CRP about
11 mg/L) still read 37.4 °C on average and kept recovering patients
febrile for a week. 0.5 is about the presenting level of moderate
infection, so presenting fevers are unchanged; continuous and monotonic at
the knee."""

TEMPERATURE_CIRCADIAN_SCALE: float = 0.3
"""Amplitude (°C) of the circadian temperature variation — matches the
observed 0.5-1.0 °C diurnal range with a 0.3 °C half-amplitude."""

TEMPERATURE_CIRCADIAN_HOUR_OFFSET: int = 4
"""Hour of the day used as the cosine offset in the circadian formula
— places the temperature nadir at ~04:00 (matches the classic
morning-low, afternoon-high circadian pattern)."""

TEMPERATURE_CIRCADIAN_HOUR_PERIOD: int = 12
"""Hour period used as the divisor in the circadian cosine
(``(hour - offset) * π / period``) — 12-hour period matches the
diurnal cycle."""

MIN_TEMPERATURE_CLAMP: float = 35.0
"""Physiologic minimum core temperature (°C) — matches severe
hypothermia floor."""

MAX_TEMPERATURE_CLAMP: float = 42.0
"""Physiologic maximum core temperature (°C) — matches severe
hyperthermia ceiling (heat stroke)."""


# ---------------------------------------------------------------------------
# Heart rate — fever + hypoperfusion + anemia
# ---------------------------------------------------------------------------

HR_FEVER_REFERENCE_TEMP_C: float = 37.0
"""Reference temperature (°C) above which fever-driven tachycardia
starts contributing to heart rate."""

HR_TEMPERATURE_SCALE: int = 10
"""HR lift (bpm per °C above :data:`HR_FEVER_REFERENCE_TEMP_C`).

Empirical tuning for the synthetic simulator: 10 bpm per °C matches
the well-known clinical rule ("~8-10 bpm per °C of fever")."""

HR_PERFUSION_SCALE: int = 40
"""HR lift (bpm per unit ``(1 - perfusion_status)``).

Empirical tuning for the synthetic simulator: 40 bpm at complete
perfusion collapse — matches compensatory tachycardia in septic /
cardiogenic shock."""

HR_ANEMIA_SCALE: int = 15
"""HR lift (bpm per unit ``anemia_level``).

Empirical tuning for the synthetic simulator: 15 bpm at severe anemia
matches the anemia-tachycardia compensatory response."""

HR_HYPOVOLEMIA_SCALE: int = 55
"""Heart-rate rise per unit of volume depletion (negative ``volume_status``):
baroreflex compensatory tachycardia. -0.25 adds ~14 bpm, -0.4 ~22 bpm,
-0.6 ~33 bpm, so moderate DKA / class II hemorrhage reach ~100-110 and
severe depletion ~120. Volume overload does not raise heart rate."""

MIN_HR_CLAMP: int = 40
"""Physiologic minimum HR (bpm) — matches severe bradycardia floor."""

MAX_HR_CLAMP: int = 180
"""Physiologic maximum HR (bpm) — matches SVT / severe compensatory-
tachycardia ceiling."""


# ---------------------------------------------------------------------------
# Blood pressure — SBP + DBP + distributive-shock overlay
# ---------------------------------------------------------------------------

BP_SBP_VOLUME_SCALE: int = 15
"""SBP lift (mmHg per unit ``volume_status``) — hypervolemia raises
BP, hypovolemia lowers it."""

BP_SBP_PERFUSION_SCALE: int = 40
"""SBP drop (mmHg per unit ``(1 - perfusion_status)``) — matches
cardiogenic-shock BP collapse."""

BP_SBP_SHOCK_PERFUSION_KNEE: float = 0.35
"""Perfusion level (``perfusion_status`` as the acute readers read it) below
which the pressure falls faster than the linear perfusion term: cardiac output
is too low to hold the pressure. It is the level of the ``cardiogenic_shock``
alias of the complication risk conditions (below 0.3), plus a margin."""

BP_SBP_SHOCK_PERFUSION_SCALE: int = 200
"""Extra SBP drop (mmHg per unit of perfusion below
:data:`BP_SBP_SHOCK_PERFUSION_KNEE`). At a perfusion of 0.1 the drop is 50 mmHg
on top of the linear term, so a normotensive or hypertensive patient in
cardiogenic shock falls below 90 mmHg (SBP under 90 for 30 minutes is the
criterion of the shock definitions)."""

BP_DBP_SHOCK_PERFUSION_SCALE: int = 120
"""Extra DBP drop (mmHg per unit of perfusion below
:data:`BP_SBP_SHOCK_PERFUSION_KNEE`). In low-output shock the diastolic
pressure falls with the systolic one, so the mean arterial pressure drops
below 65 mmHg (the second criterion of the shock definitions)."""

MIN_BP_SBP_CLAMP: int = 60
"""Physiologic minimum SBP (mmHg) — matches severe hypotension floor
where cardiac output is grossly inadequate."""

MAX_BP_SBP_CLAMP: int = 220
"""Physiologic maximum SBP (mmHg) — matches hypertensive-urgency
ceiling."""

BP_DBP_VOLUME_SCALE: int = 8
"""DBP lift (mmHg per unit ``volume_status``) — smaller than SBP scale
because DBP is less sensitive to volume."""

BP_DBP_PERFUSION_SCALE: int = 20
"""DBP drop (mmHg per unit ``(1 - perfusion_status)``) — smaller
than SBP scale, matching the observed hypoperfusion pulse-pressure
narrowing."""

BP_DBP_DISTRIBUTIVE_RATIO: float = 0.6
"""Ratio of DBP-to-SBP distributive-shock drop.

Empirical tuning for the synthetic simulator: 0.6 matches the
well-documented observation that vasodilatory shock lowers DBP
proportionally less than SBP (wide pulse pressure of early sepsis)."""

MIN_BP_DBP_CLAMP: int = 30
"""Physiologic minimum DBP (mmHg)."""

MAX_BP_DBP_CLAMP: int = 130
"""Physiologic maximum DBP (mmHg)."""

DISTRIBUTIVE_THRESHOLD: float = 0.7
"""``inflammation_level`` strictly above which distributive
(vasodilatory) shock hypotension begins contributing to the
displayed BP.

Applied at vitals-derivation only (does NOT mutate perfusion_status)
so it does not change the clinical course downstream. Preserved
from engine.py's pre-extraction module-level constant."""

DISTRIBUTIVE_SBP_COEFF: float = 60.0
"""SBP drop (mmHg per unit ``inflammation`` above
:data:`DISTRIBUTIVE_THRESHOLD`).

Calibrated by generation audit against the "sepsis SBP<90" target
(~15-25% of septic cohort). Preserved from engine.py's pre-extraction
module-level constant."""


# ---------------------------------------------------------------------------
# Respiratory rate — acidosis + inflammation + volume overload
# ---------------------------------------------------------------------------

RR_PH_ACIDOSIS_SCALE: int = 10
"""RR lift (breaths/min per unit acidosis; ``max(0, -ph_status)``).

Empirical tuning for the synthetic simulator: 10 breaths/min at
extreme acidosis models Kussmaul-pattern compensatory
hyperventilation."""

RR_INFLAMMATION_SCALE: int = 4
"""RR lift (breaths/min per unit inflammation) — matches sepsis-
associated tachypnea."""

RR_VOLUME_OVERLOAD_THRESHOLD: float = 0.5
"""``volume_status`` strictly above which volume-overload tachypnea
begins contributing (pulmonary congestion → work of breathing)."""

RR_VOLUME_OVERLOAD_SCALE: int = 8
"""RR lift (breaths/min per unit volume above
:data:`RR_VOLUME_OVERLOAD_THRESHOLD`) — matches CHF-associated
tachypnea."""

MIN_RR_CLAMP: int = 8
"""Physiologic minimum RR (breaths/min) — matches severe respiratory
depression floor."""

MAX_RR_CLAMP: int = 45
"""Physiologic maximum RR (breaths/min) — matches severe
distress ceiling before mechanical ventilation is initiated. Adults and
children from 12 years; younger children get the higher age-banded ceiling
of ``pediatric_reference_ranges.yaml::max_physiological_value`` (Issue #2926,
``engine.rr_clamp_max``)."""


# ---------------------------------------------------------------------------
# SpO2 — inflammation (pulmonary involvement) + volume overload
# ---------------------------------------------------------------------------

SPO2_INFLAMMATION_THRESHOLD: float = 0.3
"""``inflammation_level`` strictly above which pulmonary involvement
begins depressing SpO2 (until a dedicated respiratory / oxygenation
state variable exists — AD-57 follow-up)."""

SPO2_INFLAMMATION_SCALE: int = 10
"""SpO2 drop (percentage points per unit inflammation above
:data:`SPO2_INFLAMMATION_THRESHOLD`)."""

SPO2_VOLUME_OVERLOAD_THRESHOLD: float = 0.3
"""``volume_status`` strictly above which pulmonary congestion begins
depressing SpO2 (pulmonary edema physiology)."""

SPO2_VOLUME_OVERLOAD_SCALE: int = 5
"""SpO2 drop (percentage points per unit volume above
:data:`SPO2_VOLUME_OVERLOAD_THRESHOLD`)."""

MIN_SPO2_CLAMP: int = 60
"""Physiologic minimum SpO2 (%) — matches severe hypoxemia floor
requiring immediate intervention."""

MAX_SPO2_CLAMP: int = 100
"""Physiologic maximum SpO2 (%) — saturation cannot exceed 100%."""


# ---------------------------------------------------------------------------
# Observed-vitals measurement noise + SpO2 physiologic re-clamp
# (``derive_observed_vitals`` — device / observer variation on top of the
# hidden physiologic state)
# ---------------------------------------------------------------------------

OBSERVED_TEMPERATURE_NOISE_SD: float = 0.5
"""Measurement noise SD (°C) applied to observed temperature — the
smaller noise reflects the higher precision of clinical thermometry
vs cuff-based BP or manual RR counting.

Empirical tuning for the synthetic simulator."""

OBSERVED_VITALS_NOISE_SD_DEFAULT: float = 2.0
"""Measurement noise SD applied to observed BP / HR / RR / SpO2 —
larger than the temperature SD because cuff-BP, palpated HR, and
counted RR carry more observer-driven variance.

Units are per-vital: mmHg for BP, bpm for HR, breaths/min for RR,
% for SpO2. Empirical tuning for the synthetic simulator."""

MIN_OBSERVED_SPO2_CLAMP: float = 60.0
"""Physiologic SpO2 (%) lower re-clamp applied AFTER the observation
noise draw — real pulse oximeters saturate around 60% (values below
are non-clinical / device-artifact territory)."""

MAX_OBSERVED_SPO2_CLAMP: float = 100.0
"""Physiologic SpO2 (%) upper re-clamp applied AFTER the observation
noise draw — SpO2 cannot exceed 100% by definition."""


# ---------------------------------------------------------------------------
# Issue #2053 axes: sympathetic activation, pain, oxygenation, consciousness
# ---------------------------------------------------------------------------

SYMPATHETIC_HR_SCALE: float = 35.0
"""HR rise (bpm) at full sympathetic activation (1.0). 0.5 ≈ +17 bpm, the
typical moderate alcohol-withdrawal / acute-pain picture."""

SYMPATHETIC_SBP_SCALE: float = 30.0
"""SBP rise (mmHg) at full sympathetic activation."""

SYMPATHETIC_DBP_SCALE: float = 15.0
"""DBP rise (mmHg) at full sympathetic activation."""

SYMPATHETIC_RR_SCALE: float = 6.0
"""Respiratory-rate rise (breaths/min) at full sympathetic activation."""

SYMPATHETIC_TEMPERATURE_SCALE: float = 0.8
"""Temperature rise (°C) at full sympathetic activation (e.g. delirium
tremens low-grade fever)."""

PAIN_SYMPATHETIC_THRESHOLD: float = 0.4
"""``pain_level`` at or below which pain adds no sympathetic drive (Issue
#2061): mild / chronic pain (NRS <= 4, e.g. osteoarthritis at follow-up)
does not cause tachycardia or hypertension; moderate-severe acute pain
does."""

PAIN_SYMPATHETIC_WEIGHT: float = 0.8
"""Fraction of ``pain_level`` above ``PAIN_SYMPATHETIC_THRESHOLD`` added to
the sympathetic drive used for vitals: pain 0.75 → +0.28 (HR ~+10 bpm),
0.9 → +0.40 (~+14 bpm), 1.0 → +0.48 (~+17 bpm)."""

PAIN_SCORE_SCALE: float = 10.0
"""Numeric rating scale points per unit ``pain_level`` (0-10 scale)."""

OXYGENATION_SPO2_SCALE: float = 25.0
"""SpO2 drop (percentage points) at full oxygenation impairment; 0.4 ≈ -10
points (SpO2 ~88% from a 98% baseline)."""

OXYGENATION_RR_SCALE: float = 14.0
"""Respiratory-rate rise at full oxygenation impairment."""

RESPIRATORY_DEPRESSION_RR_SCALE: float = 16.0
"""Respiratory-rate fall at full ``respiratory_depression`` (Issue #2154):
opioid toxicity suppresses the respiratory drive, so hypoxia comes with
bradypnea rather than tachypnea; 0.5 brings a 16/min baseline with mild
hypoxia to ~10/min (overdose criterion RR <= 12)."""

OXYGENATION_HR_SCALE: float = 20.0
"""HR rise (bpm) at full oxygenation impairment (hypoxic tachycardia)."""

CONSCIOUSNESS_AVPU_NOISE_SD: float = 0.12
"""Bedside variability of the observed AVPU around ``consciousness_impairment``
(one normal draw per assessment, only for impaired patients): patients with
the same underlying impairment fluctuate by about one AVPU level."""

CONSCIOUSNESS_AVPU_V_THRESHOLD: float = 0.25
"""``consciousness_impairment`` at or above which AVPU is at least V."""

CONSCIOUSNESS_AVPU_P_THRESHOLD: float = 0.5
"""``consciousness_impairment`` at or above which AVPU is at least P."""

CONSCIOUSNESS_AVPU_U_THRESHOLD: float = 0.75
"""``consciousness_impairment`` at or above which AVPU is U."""
