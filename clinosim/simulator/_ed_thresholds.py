"""Named constants of the emergency-department (ED) simulator: the workflow timings of each visit, the default basic
triage lab panel (white cell count, CRP, creatinine) used when a scenario names no work-up, and the other
clinical-assessment thresholds, each with its unit in its comment.

The ED simulator in ``clinosim/simulator/emergency.py`` shapes each
visit's workflow via families of previously-inline scalars — lifted here per
policy §5 (the vital-sign capture offset and the pain-score model of the
arrival set live in ``clinosim/modules/triage/_triage_thresholds.py``):

Family 1 — **Default workup fallback**. When a scenario protocol
carries no ``workup.labs`` list, the ED still orders a basic
"triage lab" panel with probability
:data:`DEFAULT_TRIAGE_LAB_PROBABILITY` (WBC + CRP + Creatinine).

Family 2 — **Order and result timing distributions**. Every ED order
type (lab-place / lab-result / imaging / treatment) has a
``rng.normal(mean, std)`` offset from ``visit_time`` matching what
you'd see in a real ED workflow: labs go out fast (~10 min from
triage) and result late-hour (~50 min); imaging orders trail (~20
min); therapies follow diagnosis (~30 min).

Byte-diff verification: swapping the inline literals for these named
constants MUST NOT change any RNG-consuming call. ``rng.normal(mean,
std)`` produces bit-identical draws whether the arguments come from
literals or module-scope floats.

Background: see Issue #637 for the discussion behind this module.
"""

from __future__ import annotations

__all__ = [
    "ED_OBSERVATION_EXTENSION_HOURS",
    "ED_OBSERVATION_MAX_EXTENSIONS",
    "ED_REASSESS_BEFORE_DISCHARGE_MIN",
    "ED_RELEASE_PAIN_MAX",
    "ED_RELEASE_SBP_MIN",
    "ED_RELEASE_SPO2_MIN",
    "ED_RELEASE_SPO2_MIN_COPD",
    "ED_TREATMENT_RESPONSE_FACTOR",
    "DEFAULT_TRIAGE_LAB_PANEL",
    "DEFAULT_TRIAGE_LAB_PROBABILITY",
    "ED_IMAGING_ORDER_OFFSET_MEAN_MIN",
    "ED_IMAGING_ORDER_OFFSET_STD_MIN",
    "ED_LAB_ORDER_OFFSET_MEAN_MIN",
    "ED_LAB_ORDER_OFFSET_STD_MIN",
    "ED_LAB_RESULT_OFFSET_MEAN_MIN",
    "ED_LAB_RESULT_OFFSET_STD_MIN",
    "ED_LAB_MIN_TURNAROUND_MIN",
    "ED_MED_ADMINISTRATION_DELAY_MIN",
    "ED_REPEAT_ON_RAISED_LABS",
    "ED_SERIAL_LAB_INTERVAL_HOURS",
    "ED_TREATMENT_ORDER_OFFSET_MEAN_MIN",
    "ED_TREATMENT_ORDER_OFFSET_STD_MIN",
    "ED_ARRIVAL_PROCEDURES",
    "ED_POST_IMAGING_PROCEDURES",
    "ED_IMAGING_READ_MIN",
]


# ---------------------------------------------------------------------------
# Family 1: Default workup fallback (no protocol case)
# ---------------------------------------------------------------------------

DEFAULT_TRIAGE_LAB_PROBABILITY: float = 0.6
"""Probability that an ED visit without a protocol-defined workup
still gets the basic triage-lab panel ordered.

Empirical tuning for the synthetic simulator: 60 % of no-protocol
"walk-in" ED visits (viral URI / minor trauma / vague complaint) get
basic labs; the other 40 % are triaged-and-discharged without lab
draw. Matches the ED-throughput audit's expected lab-order rate for
low-acuity presentations."""

DEFAULT_TRIAGE_LAB_PANEL: tuple[dict[str, str | float], ...] = (
    {"test": "WBC", "probability": 1.0},
    {"test": "CRP", "probability": 1.0},
    {"test": "Creatinine", "probability": 1.0},
)
"""Basic triage-lab panel ordered when :data:`DEFAULT_TRIAGE_LAB_PROBABILITY`
fires and no protocol-defined workup exists.

WBC + CRP screen for infection / inflammation (the two most common
ED workup drivers); Creatinine catches acute renal issues + informs
contrast-safe imaging decisions. Probability 1.0 per analyte means
once the panel is ordered, every component is drawn (matches how a
CBC + BMP tube is processed as one specimen in practice)."""


# ---------------------------------------------------------------------------
# Family 2: Order and result timing distributions (minutes from visit_time)
# ---------------------------------------------------------------------------

ED_LAB_ORDER_OFFSET_MEAN_MIN: float = 10.0
"""Mean minutes from ``visit_time`` at which an ED lab order is placed.

10 min matches the ED-workflow convention "triage → provider first
assessment → lab order" for a typical acute presentation."""

ED_LAB_ORDER_OFFSET_STD_MIN: float = 5.0
"""Standard deviation for the ED lab-order timing draw. 5 min captures
the practical spread — some patients get labs drawn during triage
(faster), others wait for the attending's decision (slower)."""

ED_LAB_RESULT_OFFSET_MEAN_MIN: float = 50.0
"""Mean minutes from ``visit_time`` at which an ED lab result is
available. 50 min matches the standard "STAT chemistry / hematology"
processing time in a hospital core lab."""

ED_LAB_RESULT_OFFSET_STD_MIN: float = 15.0
"""Standard deviation for the ED lab-result timing draw. 15 min
captures the practical spread of core-lab throughput at different
times of day (staffing / instrument queue)."""

ED_LAB_MIN_TURNAROUND_MIN: int = 15
"""Shortest minutes from an ED lab order to its result (Issue #2635).

The order and result offsets are drawn independently from ``visit_time``,
so a late order with an early result draw would be resulted before it was
ordered. A STAT specimen still has to be drawn, sent and run: the result
comes no sooner than this after the order."""

ED_SERIAL_LAB_INTERVAL_HOURS: float = 3.0
"""Default hours between the two draws of a serial ED lab (Issue #2854) when
the protocol's lab spec gives no ``interval_hours``: the 0 h / 3 h
high-sensitivity troponin rule-out of the 2021 AHA/ACC chest pain guideline."""

ED_REPEAT_ON_RAISED_LABS: tuple[str, ...] = ("Troponin_I",)
"""Analytes repeated after ``ED_SERIAL_LAB_INTERVAL_HOURS`` whenever the first
ED result is flagged high, even if the protocol did not ask for a serial draw:
a raised troponin is not acted on (or dismissed) from one value (Issue #2854)."""

ED_MED_ADMINISTRATION_DELAY_MIN: int = 10
"""Minutes from an in-department ED medication order to its administration
(Issue #2866): STAT doses are drawn up and given shortly after the order."""

ED_IMAGING_ORDER_OFFSET_MEAN_MIN: float = 20.0
"""Mean minutes from ``visit_time`` at which an ED imaging order is
placed. Imaging trails labs because most ED imaging is second-line —
CT / X-ray only after the initial history / exam / basic labs suggest
the need."""

ED_IMAGING_ORDER_OFFSET_STD_MIN: float = 8.0
"""Standard deviation for the ED imaging-order timing draw."""

ED_TREATMENT_ORDER_OFFSET_MEAN_MIN: float = 30.0
"""Mean minutes from ``visit_time`` at which an ED treatment order is
placed. Treatment follows diagnosis, so ~30 min matches the workflow
"triage → labs → provisional dx → treatment order"."""

ED_TREATMENT_ORDER_OFFSET_STD_MIN: float = 10.0
"""Standard deviation for the ED treatment-order timing draw."""

ED_ARRIVAL_PROCEDURES: frozenset[str] = frozenset({"ecg_12lead", "iv_line", "oxygen_therapy"})
"""ED procedures started at rooming, with the triage vitals (Issue #2863):
door-to-ECG, IV access for the blood draw and IV drugs, supplemental oxygen.
Every other ED procedure follows the treatment orders (or imaging, below)."""

ED_POST_IMAGING_PROCEDURES: frozenset[str] = frozenset({"reduction_closed", "short_arm_splint"})
"""ED procedures performed once the visit's imaging has been read (Issue
#2863): a fracture is reduced and splinted after its X-ray, never before."""

ED_IMAGING_READ_MIN: int = 30
"""Minutes from an ED imaging order to the read that a post-imaging
procedure waits for (Issue #2863): portable / ED X-ray acquisition plus a
preliminary read."""


# ---------------------------------------------------------------------------
# Post-treatment reassessment before treat-and-release (Issue #2090)
# ---------------------------------------------------------------------------

ED_TREATMENT_RESPONSE_FACTOR: float = 0.5
"""Fraction of each symptom axis (pain, oxygenation, sympathetic,
consciousness) and of a volume deficit left after one round of ED treatment
(analgesia, bronchodilators / oxygen, benzodiazepines, IV fluids)."""

ED_REASSESS_BEFORE_DISCHARGE_MIN: int = 20
"""Minutes before ED departure at which the reassessment vitals are taken."""

ED_OBSERVATION_EXTENSION_HOURS: float = 4.0
"""Additional ED observation (and another treatment round) when the
reassessment does not meet release criteria."""

ED_OBSERVATION_MAX_EXTENSIONS: int = 2
"""Maximum observation extensions (up to ~8 extra hours) before release."""

ED_RELEASE_SPO2_MIN: float = 92.0
"""Room-air SpO2 required for release (asthma / pneumonia / general)."""

ED_RELEASE_SPO2_MIN_COPD: float = 88.0
"""Room-air SpO2 required for release in COPD (88-92% target band)."""

ED_RELEASE_SBP_MIN: int = 90
"""Systolic BP required for release."""

ED_RELEASE_PAIN_MAX: int = 7
"""Highest pain score (NRS) compatible with release; 8+ is not controlled."""
