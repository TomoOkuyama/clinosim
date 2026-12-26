"""Broader medical-statistics verify: chronic prevalence, acute rates,
mortality, encounter mix, age/sex pyramid, cancer prevalence.

Companion to `verify_bundle.py` — compares cohort statistics against
real-world benchmark bands (NHANES / CDC for US, 患者調査 /
国民生活基礎調査 for JP) to catch epidemiological drift. Prints an OK /
OUT verdict per axis with the observed value and benchmark range.
Cohort bias is documented in the session-98 VERIFY_REPORT: hospital
patient population ≠ general population, so some prevalences
(hypertension under-emit, COPD over-emit) legitimately deviate.

Usage:
    python scripts/verify_medical_stats.py <out_dir> {US|JP}
    python scripts/verify_medical_stats.py --multi {US|JP} <dir_seed_a> <dir_seed_b> ...

``--multi`` judges every band over several cohorts of one country (one per
seed, for example 42, 7 and 123): it runs the single-cohort report on each and
prints, per band, the minimum, median and maximum and the OK / OK-HC / OUT
verdict of the median (see ``medical_stats_multiseed.py``). A band with few
cases moves between seeds, so a checkpoint is judged on the median and the range.

The drug-safety section counts a major or contraindicated pair only between
two different drugs whose MedicationRequest periods overlap (``authoredOn`` to
the dispense validity end, else the dosage bounds end, else the expected supply
duration). Two requests for the same drug (a loading dose and its maintenance
order, a home medicine ordered again during a stay, one heparin dose per
dialysis session) are one drug and are not a pair (Issue #4764).

Requires the same bundle layout as `verify_bundle.py` (fhir_r4/*.ndjson).
The simulation window is read from the cohort (``fhir_r4/_generator_metadata.json``,
else ``cif/metadata.json``): ages are the ages on the window start date
computed from ``birthDate``, and every per-year rate uses the observed
person-years of the cohort (each patient from the later of the window start and
the birth to the earlier of the window end and the death), not a head count
times a fixed number of years.

What the judged rows count (Issue #5076). The patients of a cohort are the simulated residents who had an
encounter (about 80 % of a US population and 70 % of a Japanese one, plus newborns), an older group than the
whole population, while most benchmarks count every resident. When the cohort records the simulated
population size (``_cache_manifest.json``, written by ``clinosim simulate``), the rows whose benchmark is a
population rate are judged per simulated resident: acute events and deaths per resident-year (size times the
window length; births and deaths inside the window are not tracked), and for the US also depression per
resident adult and office visits per resident adult-year. The age mix of the residents is
``age_distribution`` of ``clinosim/locale/<country>/demographics.yaml``. Without the manifest these rows fall
back to the patients of the cohort and say so. A resident who never had an encounter has no record, so their
death is in no output resource. The run's log (``simulator.log`` in the cohort, written by ``clinosim simulate``)
counts the deaths of all residents; with it the mortality row judges all of them and prints the recorded ones
beside it, and without it the row judges the recorded deaths and says so (on seeds 42-46 at 1000 residents, 3 of
57 US and 8 of 53 Japanese resident deaths are in no record).

A row ending in ``[no recorded source]`` is judged against a range for which this file names no publication.
The hospital-cohort ranges of chronic prevalence are targets of the generator's own configuration, not sources.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

if len(sys.argv) > 1 and sys.argv[1] == "--multi":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from medical_stats_multiseed import run_multi

    sys.exit(run_multi(sys.argv[2], sys.argv[3:]) if len(sys.argv) > 2 else "usage: --multi {US|JP} <dir> ...")

OUT = Path(sys.argv[1])
COUNTRY = sys.argv[2].upper()
FHIR = OUT / "fhir_r4"
DAYS_PER_YEAR = 365.25
ADULT_AGE = 18


def _load_window() -> tuple[date, date]:
    """First and last day of the cohort's simulation window, from its metadata."""
    for path, keys in (
        (FHIR / "_generator_metadata.json", ("cif_metadata",)),
        (OUT / "cif" / "metadata.json", ()),
    ):
        if not path.exists():
            continue
        meta = json.loads(path.read_text())
        for k in keys:
            meta = meta.get(k, {})
        if meta.get("simulation_period_start") and meta.get("simulation_period_end"):
            return (
                date.fromisoformat(meta["simulation_period_start"][:10]),
                date.fromisoformat(meta["simulation_period_end"][:10]),
            )
    sys.exit(f"no simulation_period_start/end found in the metadata of {OUT}")


WINDOW_START, WINDOW_END = _load_window()


def read_nd(p):
    if not p.exists():
        return
    with p.open() as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


# --- benchmark table (rough real-world values) ---
BENCH = {
    "US": {
        # Issue #5048 (US): hypertension and diabetes in the record are DIAGNOSED prevalence, not the
        # total (measured-or-medicated, or including undiagnosed) prevalence the bands followed (hypertension
        # 40-50 %, diabetes 9-14 %). NCHS Data Brief 511 (NHANES August 2021-August 2023): hypertension
        # 23.4 / 52.5 / 71.6 % with 27.2 / 56.7 / 73.7 % aware at ages 18-39 / 40-59 / 60+, so 6.4 / 29.8 /
        # 52.8 % diagnosed. NCHS Data Brief 516 (same survey): diagnosed diabetes 2.2 / 12.1 / 20.5 %. At the
        # ages of the five-seed cohorts (seed 42: 168 / 242 / 215 adults) that is 31 % hypertension and
        # 12.3 % diabetes; the bands run from 0.7 to 1.4 times that for the care-seeking skew.
        "hypertension_adult_prev_pct": (22, 44),
        "diabetes_adult_prev_pct": (8.5, 17),
        "copd_adult_prev_pct": (4, 8),  # ~6%
        "asthma_adult_prev_pct": (6, 10),  # ~8%
        # Issue #5069 (US): chronic kidney disease in the record is DIAGNOSED prevalence too (it was the
        # total prevalence of NHANES including people who do not know they have it, band 10-20 %). CDC
        # "Chronic Kidney Disease in the United States" (NHANES August 2021-August 2023): 14 % of adults
        # have CKD stages 1-4 and 87 % of them did not know; NCHS FastStats (NHIS 2018): 2.4 % of adults
        # have diagnosed kidney disease. At the CDC age shape that is 1.0 / 2.0 / 5.0 % at ages 18-39 /
        # 40-59 / 60+, 2.7 % at the ages of the five-seed cohorts (seed 42: 30 / 38 / 32 % of adults).
        # The cohort reads about 1.5 times that (4.0 % on seeds 42-46: CKD is drawn more often with
        # diabetes and hypertension, and arises with other conditions), so the band runs from about 0.7
        # to 2.2 times the age-weighted value.
        "ckd_adult_prev_pct": (2, 6),
        "cad_adult_prev_pct": (4, 8),  # ~6%
        "chf_adult_prev_pct": (1.5, 3.5),  # ~2.4%
        "dyslipidemia_adult_prev_pct": (25, 40),  # ~30-35%
        # NHANES 2021-23 ~40.3 % of adults have a measured BMI >= 30. Measured, not coded
        # (Issue #4776): the E66 Condition is recorded for only part of them.
        "obesity_adult_prev_pct": (35, 45),
        "tobacco_use_adult_prev_pct": (10, 15),  # NHIS 2022 current smoker ~11.5%
        "alcohol_use_disorder_adult_prev_pct": (5, 12),  # NSDUH 2022 AUD ~10%
        "depression_adult_prev_pct": (10, 15),  # NHANES 2021-23 PHQ-9 ≥ 10 ~13.1%
        "anxiety_adult_prev_pct": (2, 5),  # NIMH GAD 12-mo ~3.1%
        "cancer_any_active_prev_pct": (4, 8),  # ~5%
        "mi_incidence_per_1000_yr": (2, 5),  # ~3/1000/year adults
        "stroke_incidence_per_1000_yr": (2, 5),  # ~3/1000/year
        "pneumonia_hosp_per_1000_yr": (3, 10),  # ~5/1000/year
        # HCUP Statistical Brief #277 (2018 National Inpatient Sample): 2,218,800 septicemia stays,
        # 646-698 per 100,000 population by region, i.e. 6.5-7.0 per 1000 per year in the general
        # population. The earlier band 1-5 sat below that published rate. The row is judged per simulated
        # resident-year, as HCUP counts (Issue #5076; 7.2 on seeds 42-46); the upper edge is kept.
        "sepsis_incidence_per_1000_yr": (4, 12),
        # Trauma / injury incidence (Issue #1564 Phase 3, 2026-10-13).
        # Counts unique Conditions whose ICD code is in the trauma-slice
        # prefix list in `acute_prefixes["trauma"]` (S* plus the trauma-
        # relevant T sub-ranges, see comments there). CDC WISQARS 2022
        # estimates ~28M nonfatal injuries treated per year (~85/1000/yr
        # all-ED) and ~1.5M injury hospitalizations (~5/1000/yr); the
        # catalog's severe (always_hospitalize) + minor-trauma protocols
        # together emit a rate between these two reference points.
        # Hospital-skewed cohorts with elderly over-representation push
        # fall-related trauma higher. The band here is a SANITY GATE
        # (catches zero-trauma regressions on the low end and absurd
        # 10x-WISQARS overcounts on the high end) rather than an
        # authoritative benchmark; it is not derived from CDC WISQARS
        # per-age-stratum tables and must not be read as such. A follow-up
        # may narrow the band once per-age-stratum tracking is added.
        # Issue #5147: the row counts the trauma stays that are emergency-department encounters, as the
        # survey does, and the band follows the survey instead of the sanity gate described above (the
        # row used to count the stays of every class, 169 per 1000 on three seeds; that count is
        # printed as "trauma_any_class_stays"). Two readings of CDC NCHS: Health, United States gives
        # 103.6 injury-related ED visits per 1000 people in 2017-2018 (NHAMCS, age adjusted), and
        # the FastStats page on emergency department visits (NHAMCS 2022 National Summary Tables)
        # gives 43.5 million injury-related visits (injury, poisoning and adverse effects) out of
        # 155.4 million visits at 47.3 per 100 persons, which is 132 per 1000 people (the row leaves
        # out poisoning and adverse effects, so this is an upper reading). Both count per resident (the row is
        # judged per simulated resident-year, Issue #5076); the row counts stays, the survey visits.
        # The band is 0.6 times the 2017-2018 rate to 1.15 times the 2022 rate.
        "trauma_incidence_per_1000_yr": (60, 150),
        # General-population crude rate (CDC NCHS FastStats: 903.4 deaths per 100,000, 2024). The row is judged
        # against the life-table expectation instead (see MORTALITY_BAND); this band is the fallback when no life
        # table can be read.
        "mortality_per_1000_yr": (7, 11),  # ~9.0
        "outpatient_share_pct": (60, 90),
        "ed_share_pct": (5, 20),
        "inpatient_share_pct": (1, 8),
        # The census median (38.9). Replaced at run time by the range derived from the residents' age mix and the
        # NAMCS visit rates (Issue #5076, see where ``b`` is built); this value is used only without clinosim.
        "median_age": (35, 45),
    },
    "JP": {
        # Issue #5062: hypertension, diabetes, dyslipidemia, COPD and depression in the record are
        # DIAGNOSED (treated) prevalence, not the screening prevalence the bands used to follow
        # (hypertension 35-50 %, diabetes 10-15 %, dyslipidemia 30-50 %, COPD 3-8 %, depression 4-8 %).
        # MHLW Patient Survey 2023 national table 159 (e-Stat Z159), total patients under continuing care
        # by 5-year age: essential hypertension 16,092 thousand, diabetes (type 2 and other) 5,400 thousand,
        # dyslipidemia 4,587, mood disorders 1,593, COPD 382; population by age from the same survey
        # (table 1-1 patients over table 4 rate). Averaged over adults of the cohort's ages (the generator
        # carries these conditions from age 40) that is about 19.5 % for hypertension, 6.4 % diabetes,
        # 5.5 % dyslipidemia, 1.4 % depression and 0.4 % COPD. The bands run from about 0.7 to 1.6 times
        # that, wider for the rare conditions, for the care-seeking skew of a patient cohort.
        "hypertension_adult_prev_pct": (14, 30),
        "diabetes_adult_prev_pct": (4.5, 11),
        "copd_adult_prev_pct": (0.2, 2),
        "asthma_adult_prev_pct": (6, 12),
        # Issue #5065: chronic kidney disease in the record is DIAGNOSED prevalence too (it was the
        # screening prevalence of the Japanese Society of Nephrology 2018 estimate, band 10-18 %).
        # Table 159: 666 thousand patients, 0.34 / 0.97 / 1.35 % of the population at ages 40-59 /
        # 60-69 / 70 and over, 0.79 % averaged over adults of the cohort's ages. The band runs from
        # about 0.7 to 1.6 times that. The count behind the figure is small: a 1,000-person cohort has
        # 3 to 15 adults with CKD (0.4 to 2.0 %, seeds 42 / 7 / 123 of 2023-2025), so the median of
        # three seeds is noisy; a 4,000-person cohort (seed 42) read 1.02 % (29 of 2,845 adults),
        # inside the band (Issue #5149).
        "ckd_adult_prev_pct": (0.5, 1.3),
        "cad_adult_prev_pct": (3, 7),
        "chf_adult_prev_pct": (1.5, 4),
        "dyslipidemia_adult_prev_pct": (3, 9),
        # MHLW 2019 JP adult ~25 % have a measured BMI >= 25 (JASSO obesity criterion),
        # not 30 as in the US (Issue #4776).
        "obesity_adult_prev_pct": (20, 30),
        # 令和6年国民健康・栄養調査結果の概要 (MHLW, 2025), 図16: current habitual
        # smokers aged 20+ 14.8% (men 24.5%, women 6.5%).
        "tobacco_use_adult_prev_pct": (10, 20),
        # Osaki et al., Alcohol Alcohol 2016;51:465-73 (PMID 26873982, abstract read
        # via Europe PMC): lifetime ICD-10 alcohol dependence in the 2013 national
        # survey 1.9% of men, 0.2% of women (about 1% of adults; Issue #4880
        # sets the JP ``heavy`` share to these). The band is wider than the
        # survey (a hospital cohort carries more diagnosed disorders) and is a
        # sanity band, not a survey value.
        "alcohol_use_disorder_adult_prev_pct": (0.5, 3),
        "depression_adult_prev_pct": (0.8, 3.5),  # Z159 mood disorders, see the note above
        "anxiety_adult_prev_pct": (1.0, 2.0),  # WMH Japan 12-month GAD 1.3% (Ishikawa 2016)
        "cancer_any_active_prev_pct": (5, 10),
        # mi_incidence has no fixed band: it is computed from the registry rates at the residents' ages
        # (SHIGA_AMI_PER_100K below, Issue #5076) and set where ``b`` is built.
        "stroke_incidence_per_1000_yr": (2, 6),  # higher than US
        "pneumonia_hosp_per_1000_yr": (4, 12),
        "sepsis_incidence_per_1000_yr": (1, 4),
        # Trauma / injury incidence (Issue #1564 Phase 3, 2026-10-13).
        # 人口動態統計 2023: 不慮の事故 死亡者数 ~4.4万/年 (死亡率 ≈ 0.35/
        # 1000/yr) で incidence はこれより桁違いに大きい。JP の elderly 比率
        # は転倒 trauma を押し上げるため US より高齢期 trauma 寄り。本 band
        # は US と同じく SANITY GATE 用途 (zero-trauma regression および絶対
        # 的な overcount の検知) で、人口動態 per-age-stratum table から
        # 導出された厳密 benchmark ではないことに注意。per-stratum tracking
        # 追加後に band を絞る follow-up の余地あり。
        "trauma_incidence_per_1000_yr": (5, 120),
        "mortality_per_1000_yr": (9, 13),  # ~11.4 (older pop)
        "outpatient_share_pct": (60, 90),
        "ed_share_pct": (2, 15),  # lower ED reliance in JP
        "inpatient_share_pct": (1, 8),
        "median_age": (43, 52),  # 48.4
    },
}

# --- hospital-cohort (Medicare-user / hospital-catchment) target bands ---
# The chronic_prevalence blocks in clinosim/locale/{us,jp}/demographics.yaml
# explicitly target Medicare-user hospital-catchment prevalences (e.g. COPD
# YAML comment "cohort target ~12% (Medicare-user)"), which sit higher than
# general-population NHANES / MHLW rates. The header note on this script
# already flags "COPD over-emit legitimately deviate"; issues #1109 (COPD),
# #1110 (DM), #1111 (Dyslipidemia) were the surfaced instances of that
# design characteristic.
#
# When present, an axis is considered acceptable if it hits EITHER the
# general benchmark above OR the hospital-cohort target below. Printed
# marker is "OK   " for general match, "OK-HC" for hospital-cohort match
# only, "OUT  " for neither. Absent an entry here, the axis is judged on
# the general benchmark alone (behavior unchanged from pre-#1109).
HOSPITAL_COHORT_TARGET = {
    "US": {
        # Values reflect Medicare-user cohort per the YAML comments in
        # clinosim/locale/us/demographics.yaml chronic_prevalence.
        "copd_adult_prev_pct": (8, 14),  # YAML target ~12% (Medicare-user)
        # Diabetes has no hospital-cohort band for the US since Issue #5048: the record carries its
        # diagnosed prevalence, judged on the general band above.
        "dyslipidemia_adult_prev_pct": (40, 60),  # YAML target ~55% (Medicare-user)
        "outpatient_share_pct": (60, 95),  # chronic-care AMB heavy
    },
    "JP": {
        # Values reflect hospital-cohort skew per YAML comments in
        # clinosim/locale/jp/demographics.yaml chronic_prevalence.
        # COPD, dyslipidemia and diabetes have no hospital-cohort band for Japan since Issue #5062: the
        # record carries their diagnosed prevalence, judged on the general band above.
        # Issue #5150: the cohort is every resident with at least one encounter in the two-year
        # window plus the newborns, so its median age lies between two references, both weighted by
        # the age mix of ``age_distribution`` in clinosim/locale/jp/demographics.yaml (each band spread
        # evenly over its ages, 85-99 as 85 to 99):
        #   - lower, 49: the median age of the whole population (the cohort if everybody came);
        #   - upper, 65: the median age of the 通院者 (people attending a medical institution on the
        #     survey day), the 通院者率 by age from 表13 of 厚生労働省「2022（令和4）年 国民生活基礎調査の
        #     概況」: under 10 years 131.3, 10-19 138.0, 20-29 153.5, 30-39 211.3, 40-49 280.2, 50-59
        #     418.8, 60-69 589.8, 70-79 708.1, 80 and over 727.6 per 1,000. The 通院者 are a point-in-time
        #     subset of the people with any encounter in two years, so they are the older limit.
        # The generator keeps 66 / 59 / 36 / 51 / 95 / 96 / 98 / 100 / 97 % of the people aged 0-9 /
        # 10-19 / 20-29 / 30-39 / 40-49 / 50-59 / 60-69 / 70-79 / 80+ (three seeds pooled), above the
        # 通院者率 of every group, so no group is under-represented. Observed medians are 56 / 57 / 56.
        # Source: 出典：「2022（令和4）年 国民生活基礎調査の概況」（厚生労働省）; the two medians are
        # derived: 「2022（令和4）年 国民生活基礎調査の概況」（厚生労働省）を加工して作成.
        # (This replaces the earlier 58-68 band.)
        "median_age": (49, 65),
        "outpatient_share_pct": (60, 95),  # chronic-care AMB heavy
        # Issue #1115 (C11h, 2026-09-05): 6-seed sweep {100,200,321,500,700,1000}
        # at p=10k 2yr window measured 10.50-12.14 /kyr (mean 11.20, CV 5.3 %).
        # Hospital-catchment JP cohort with 65+ ≈ 50 % and elderly per-100k
        # bands (75-84 M1200 F900, 85+ M2500 F2000 in demographics.yaml
        # disease_incidence.bacterial_pneumonia) puts the central tendency
        # right at the general-population upper (12). Widen HC upper to 14
        # to accept normal seed variance without YAML retune.
        # Issue #5059: the JP row counts inpatient stays whose principal diagnosis is pneumonia
        # (J12-J18). Before, it counted every stay with a pneumonia or influenza code (22.8 per
        # 1000 in five seeds at 1000 residents, outside this band), which also holds influenza
        # and a pneumonia that complicates a stay admitted for another disease; that count is
        # printed as "pneumonia_any_condition_stays". Matched, the five-seed mean is 7.4, inside
        # the band. Two references at the cohort's own ages are printed next to it: Morimoto
        # et al. (PLoS One 2015), 17.4 per 1000 (generator 0.4 times it), and the MHLW Patient
        # Survey 2023 (21 inpatients per 100,000 on the survey day, mean stay 26.0 days),
        # 3.7 per 1000 (generator 2.0 times it). The generator lies between the two, which are
        # 5 times apart, so its rate is not changed.
        # Issue #5076: the row is now per simulated resident-year, as the two references are (the five-seed
        # figures above were per patient-year, about 1.45 times the per-resident ones).
        "pneumonia_hosp_per_1000_yr": (4, 14),
    },
}

# Issue #5148: all-cause mortality is judged against the life-table expectation at the ages of the people counted,
# between these multiples of it.
MORTALITY_BAND = (0.7, 1.3)

# Rows whose band has no publication recorded in this file (Issue #5076): printed with "[no recorded source]".
_SHARE_ROWS = ("outpatient_share", "ed_share", "inpatient_share")
UNSOURCED_BANDS = {
    "US": (
        "copd_prev",
        "asthma_prev",
        "cad_prev",
        "chf_prev",
        "dyslipidemia_prev",
        "cancer_any_prev",
        "mi_incidence",
        "stroke_incidence",
        "pneumonia_incidence",
        *_SHARE_ROWS,
    ),
    "JP": (
        "asthma_prev",
        "cad_prev",
        "chf_prev",
        "cancer_any_prev",
        "stroke_incidence",
        "pneumonia_incidence",
        "sepsis_incidence",
        "trauma_incidence",
        *_SHARE_ROWS,
    ),
}

# JP myocardial infarction (Issue #5076): Shiga Stroke and Heart Attack Registry (population-based, AMI by the
# Universal Definition, Shiga prefecture 2014-2015), J Atheroscler Thromb 2023;30(10), Table 1, incidence per 100,000
# person-years by age, both sexes (read at https://www.jstage.jst.go.jp/article/jat/30/10/30_63888/_html/-char/en).
# The registry's totals hold type 3 infarctions (cardiac death before a biomarker could be obtained, 188 of 1,587),
# which leave no admission to count, so their printed rate is taken off the total: 45-54 41.8 - 2.8, 55-64
# 78.7 - 2.9, 65-74 121.9 - 8.7, 75-84 194.8 - 28.8, 85+ 271.9 - 71.8; 35-44 stays 10.1 (type 3 is under 5 cases
# there) and under 35 is 0 (under 5 cases). The registry holds recurrent infarctions (about 10 % of the cases with a
# known history) and left out duplicates of one case transferred between hospitals. One prefecture stands for Japan
# (an assumption).
SHIGA_AMI_PER_100K = ((35, 10.1), (45, 39.0), (55, 75.8), (65, 113.2), (75, 166.0), (85, 200.1))
# ICD-10 I21 covers an infarction up to 4 weeks (28 days) from onset (WHO ICD-10 2019, note of I21): a further stay
# coded I21/I22 that begins within these days of the admission of the same event is that event.
MI_EPISODE_DAYS = 28


def _shiga_ami_rate(age):
    """Acute myocardial infarctions per 1000 person-years at this age, type 3 left out."""
    rate = 0.0
    for lower, value in SHIGA_AMI_PER_100K:
        if age >= lower:
            rate = value
    return rate / 100


def _poisson_range(mean):
    """The case counts a Poisson variable of this mean falls between with probability about 0.95: the smallest
    count whose cumulative probability reaches 0.025, and the smallest one that reaches 0.975."""
    term = cum = math.exp(-mean)
    k, low = 0, None
    while cum < 0.975:
        if low is None and cum >= 0.025:
            low = k
        k += 1
        term *= mean / k
        cum += term
    return (k if low is None else low), k


# CDC NAMCS 2019 web table 3 (office visits per 100 people per year by age): 15-24 155.5,
# 25-44 198.9, 45-64 374.9, 65-74 661.8, 75+ 776.4.
_NAMCS_2019_PER_PERSON = ((25, 1.989), (45, 3.749), (65, 6.618), (75, 7.764))


# NAMCS samples office-based physicians, not hospital outpatient departments (OPD), which NHAMCS covered. Every
# AMB encounter of the generator belongs to a department of its one hospital and none is marked office-based or
# OPD, so the generated visits stand for both (Issue #5076). No OPD rate by age was readable as an HTML page; the
# all-ages rate is 30.0 OPD visits per 100 people in 2007 ("NCHS Dataline",
# https://pmc.ncbi.nlm.nih.gov/articles/PMC3056046/). It is printed beside the judged row and not added to the
# band: it is of another year than the NAMCS 2019 rates and has no age split.
_NHAMCS_2007_OPD_PER_PERSON = 0.300


def _namcs_rate(age):
    """Office visits per person per year at this age. No rate under 15 is recorded here: those ages take the
    15-24 rate."""
    rate = 1.555
    for lower, value in _NAMCS_2019_PER_PERSON:
        if age >= lower:
            rate = value
    return rate


def _resident_age_shares():
    """``{age: share}`` of the simulated population at the window start, from the country's
    ``age_distribution`` (each band spread evenly over its ages), or None without clinosim."""
    try:
        from clinosim.locale.loader import load_demographics
    except ImportError:
        return None
    shares = {}
    for label, share in load_demographics(COUNTRY)["age_distribution"].items():
        low, high = (int(v) for v in str(label).split("-"))
        for age in range(low, high + 1):
            shares[age] = share / (high - low + 1)
    total = sum(shares.values())
    return {age: share / total for age, share in shares.items()}


def _weighted_median_age(weights):
    """Age at which the cumulated weight of ``{age: weight}`` reaches half."""
    half, cum = sum(weights.values()) / 2, 0.0
    for age in sorted(weights):
        cum += weights[age]
        if cum >= half:
            return age
    return None


def _all_resident_deaths():
    """Deaths in the window of all simulated residents, with or without a record: hospital plus community of the
    last ``deaths_by_place`` event in the cohort's ``simulator.log``, or None without that log."""
    path = OUT / "simulator.log"
    if not path.exists():
        return None
    deaths = None
    with path.open(encoding="utf-8") as f:
        for line in f:
            if '"deaths_by_place"' in line:
                event = json.loads(line)
                deaths = event["hospital"] + event["community"]
    return deaths


def _resident_count():
    """Simulated population size the cohort records, or None."""
    path = OUT / "_cache_manifest.json"
    if not path.exists():
        return None
    return json.loads(path.read_text()).get("population_size") or None


RESIDENT_SHARES = _resident_age_shares()
RESIDENTS = _resident_count() if RESIDENT_SHARES else None
WINDOW_YEARS = ((WINDOW_END - WINDOW_START).days + 1) / DAYS_PER_YEAR
RES_PY = RESIDENTS * WINDOW_YEARS if RESIDENTS else 0.0
RES_ADULTS = RESIDENTS * sum(s for a, s in RESIDENT_SHARES.items() if a >= ADULT_AGE) if RESIDENTS else 0.0

b = dict(BENCH[COUNTRY])
b_hc = HOSPITAL_COHORT_TARGET.get(COUNTRY, {})
# US median age (Issue #5076): the census median is the median of the residents, but the patients of a cohort are
# the residents with an encounter, who are older. Their median lies between the residents' median (everybody came)
# and the median age of office visits (the residents weighted by the NAMCS visit rate of their age: people with
# many visits are older than people with any visit). The JP band is derived the same way in BENCH.
if COUNTRY == "US" and RESIDENT_SHARES:
    b["median_age"] = (
        _weighted_median_age(RESIDENT_SHARES),
        _weighted_median_age({a: s * _namcs_rate(a) for a, s in RESIDENT_SHARES.items()}),
    )

# --- Patient roll: sex, age, deceased ---
patients = {}
for p in read_nd(FHIR / "Patient.ndjson"):
    try:
        birth = date.fromisoformat(p.get("birthDate", "")[:10])
    except ValueError:
        birth = None
    patients[p["id"]] = {
        "sex": p.get("gender", ""),
        "birth": birth,
        "age": (
            WINDOW_START.year - birth.year - ((WINDOW_START.month, WINDOW_START.day) < (birth.month, birth.day))
            if birth
            else None
        ),
        "deceased": bool(p.get("deceasedDateTime") or p.get("deceasedBoolean")),
        "death_date": p.get("deceasedDateTime", "")[:10],
    }
n_pat = len(patients)
n_adult = sum(1 for x in patients.values() if x["age"] is not None and x["age"] >= ADULT_AGE)
n_deceased = sum(1 for x in patients.values() if x["deceased"])


def _person_years(x):
    """Years the patient is observed in the window: from the later of the window
    start and the birth to the earlier of the day after the window end and the death."""
    lo = max(WINDOW_START, x["birth"]) if x["birth"] else WINDOW_START
    hi = WINDOW_END + timedelta(days=1)
    if x["death_date"]:
        try:
            hi = min(hi, date.fromisoformat(x["death_date"]))
        except ValueError:
            pass
    return max((hi - lo).days, 0) / DAYS_PER_YEAR


PY_ALL = sum(_person_years(x) for x in patients.values())
PY_ADULT = sum(_person_years(x) for x in patients.values() if x["age"] is not None and x["age"] >= ADULT_AGE)

# JP myocardial infarction: the registry's rate at the residents' ages (the patients' ages without the simulated
# population size), and the band the counting noise of that many cases allows.
if COUNTRY == "JP":
    if RES_PY:
        _mi_expected = sum(_shiga_ami_rate(a) * s for a, s in RESIDENT_SHARES.items())
        _mi_py = RES_PY
    else:
        _mi_py = PY_ALL
        _mi_expected = (
            sum(_shiga_ami_rate(x["age"]) * _person_years(x) for x in patients.values() if x["age"] is not None)
            / _mi_py
            if _mi_py
            else 0.0
        )
    _mi_low, _mi_high = _poisson_range(_mi_expected * _mi_py / 1000)
    # Rounded outwards to two decimals, so a count on the edge of the range stays inside it.
    b["mi_incidence_per_1000_yr"] = (
        math.floor(_mi_low / _mi_py * 100000) / 100 if _mi_py else 0.0,
        math.ceil(_mi_high / _mi_py * 100000) / 100 if _mi_py else 0.0,
    )

# Median age on the window start date
ages = sorted(x["age"] for x in patients.values() if x["age"] is not None)
median_age = ages[len(ages) // 2] if ages else None
mean_age = sum(ages) / len(ages) if ages else None

# Sex ratio
sex_dist = Counter(x["sex"] for x in patients.values())

# Age pyramid buckets
buckets = Counter()
for a in ages:
    if a < 5:
        buckets["00-04"] += 1
    elif a < 15:
        buckets["05-14"] += 1
    elif a < 25:
        buckets["15-24"] += 1
    elif a < 45:
        buckets["25-44"] += 1
    elif a < 65:
        buckets["45-64"] += 1
    elif a < 75:
        buckets["65-74"] += 1
    elif a < 85:
        buckets["75-84"] += 1
    else:
        buckets["85+"] += 1

# --- Chronic disease prevalence (adult, unique patients with any Condition of code) ---
prefixes = {
    "hypertension": ("I10", "I11", "I12", "I13", "I15"),
    "diabetes": ("E10", "E11", "E13", "E14"),
    "copd": ("J44",),
    "asthma": ("J45",),
    "ckd": ("N18",),
    "cad": ("I20", "I21", "I22", "I23", "I24", "I25"),
    "chf": ("I50", "I11.0", "I13.0"),
    "dyslipidemia": ("E78",),
    "obesity_coded": ("E66",),  # recorded Condition, informational (Issue #4776)
    "tobacco_use": ("F17.210", "F17.211", "F17.220", "F17.290"),
    "alcohol_use_disorder": ("F10.20", "F10.21", "F10.22"),
    "depression": ("F32", "F33"),
    "anxiety": ("F41.1",),
    "cancer_any": tuple(f"C{n:02d}" for n in range(0, 100)) + tuple(f"D{n:02d}" for n in range(0, 49)),
}
# Issue #3839: a JP cohort emits WHO ICD-10 (JP diagnosis code mapping,
# locale/jp/code_mapping_diagnosis.yaml), which has no 5-character
# ICD-10-CM leaves: nicotine dependence is F17.2 and alcohol dependence F10.2.
# Each metric counts the codes of the cohort's own code system.
COUNTRY_PREFIXES = {
    "JP": {
        "tobacco_use": ("F17.2",),
        "alcohol_use_disorder": ("F10.2",),
    },
}
prefixes = {**prefixes, **COUNTRY_PREFIXES.get(COUNTRY, {})}
# Issue #4776: the obesity benchmarks (NHANES BMI >= 30 for the US, MHLW / JASSO
# BMI >= 25 for JP) are shares of MEASURED BMI. The E66 Condition is recorded for
# only part of the measured cases (modules/metabolic/reference_data/e66_coding_rates.yaml),
# so the obesity metric reads the BMI Observation (LOINC 39156-5), and the share of
# adults with an E66 Condition is printed as an informational row.
OBESITY_BMI_CUTOFF = {"US": 30.0, "JP": 25.0}[COUNTRY]
EXCLUDED_CODES = {}
adult_with_dx = {k: set() for k in prefixes}
# also incidence tallies (encounters or conditions with dates in sim period)
acute_prefixes = {
    "mi": ("I21", "I22"),
    "stroke": ("I63", "I61", "I60", "I64", "I65", "I66", "I67", "I68"),
    "sepsis": ("A40", "A41", "R65.20", "R65.21"),
    "pneumonia": ("J13", "J14", "J15", "J16", "J17", "J18", "J12", "J09", "J10", "J11"),
    "appendicitis": ("K35", "K36", "K37"),
    "cholecystitis": ("K80", "K81"),
    # Issue #1564 Phase 3 (2026-10-13): trauma / injury (ICD-10 chapter XIX,
    # S00-T88, trauma slice only). The T chapter is mixed, so prefixes are
    # enumerated precisely rather than using broad T0-T7 wildcards.
    # Included:
    #   S00-S99  all injuries by body region
    #   T00-T19  multiple-region / unspecified / foreign-body injuries
    #   T20-T34  burns, corrosions, frostbite
    #   T66-T77  other external-cause effects (radiation, heat/cold,
    #            pressure, asphyxiation, maltreatment, electrical) — note
    #            T72 and T77 are reserved/unused in current ICD-10 but
    #            kept in the list for schema stability
    #   T79      early complications of trauma
    # Explicitly EXCLUDED:
    #   T36-T50  drug poisoning / adverse drug effects (overdose, not trauma)
    #   T51-T65  toxic effects of nonmedicinal substances
    #   T78      adverse effects NEC — this is allergy / anaphylaxis emitted
    #            by allergic_reaction_mild + asthma_exacerbation protocols,
    #            not trauma
    #   T80-T88  complications of surgical and medical care
    #   T90-T98  sequelae of prior injuries (double-counts historical trauma)
    #   M80      pathological / osteoporotic fracture (musculoskeletal, not
    #            trauma per se — emitted by vertebral_compression_fracture)
    #   V89 / W19 external-cause codes used by minor-trauma protocols
    #            (traffic_accident_minor, elderly_fall) — not primary
    #            injury codes
    "trauma": (
        ("S",)
        + tuple(f"T{n:02d}" for n in range(0, 35))  # T00-T34
        + tuple(f"T{n:02d}" for n in range(66, 78))  # T66-T77
        + ("T79",)
    ),
}
# Issue #3839: the sepsis severity codes of a JP cohort are the WHO ones
# (R65.20 -> R65.1, R65.21 -> R57.2 in locale/jp/code_mapping_diagnosis.yaml).
if COUNTRY == "JP":
    acute_prefixes["sepsis"] = ("A40", "A41", "R65.1", "R57.2")
acute_cases = {k: set() for k in acute_prefixes}  # unique (patient, year, code_prefix)
acute_case_patient = {k: {} for k in acute_prefixes}  # stay -> patient id


def code_starts(codes, prefixes_tuple):
    """True when a code starts with one of the prefixes, ignoring the dot: a JP cohort writes
    WHO ICD-10 codes without the dot (``F172``, ``F411``, ``R651``) where the ICD-10-CM prefixes
    below carry it (``F17.2``)."""
    undotted = tuple(p.replace(".", "") for p in prefixes_tuple)
    return any(cc.replace(".", "").startswith(undotted) for cc in codes)


cond_codes_by_ref: dict[str, list[str]] = {}  # "Condition/<id>" -> its codes, for the principal diagnosis of a stay
for c in read_nd(FHIR / "Condition.ndjson"):
    pid = (c.get("subject", {}).get("reference", "") or "").replace("Patient/", "")
    if pid not in patients:
        continue
    age = patients[pid]["age"]
    codes = [cd.get("code", "") for cd in c.get("code", {}).get("coding", [])]
    cond_codes_by_ref[f"Condition/{c.get('id', '')}"] = codes
    for name, pfx in prefixes.items():
        kept = [cc for cc in codes if not cc.startswith(EXCLUDED_CODES.get(name, ()))]
        if code_starts(kept, pfx):
            if age is not None and age >= 18:
                adult_with_dx[name].add(pid)
    onset = c.get("onsetDateTime", "")[:10]
    # An acute event counts once per stay: a stay carries its admission code,
    # its organism-specific discharge code and a severity code (A41.9, A41.51,
    # R65.20) as separate Conditions. A Condition without an Encounter counts
    # on its own.
    stay = (c.get("encounter") or {}).get("reference") or c.get("id")
    for name, pfx in acute_prefixes.items():
        if code_starts(codes, pfx):
            acute_cases[name].add(stay)
            acute_case_patient[name].setdefault(stay, pid)

# --- Measured BMI (latest BMI Observation per adult; Issue #4776) ---
_bmi_latest = {}
for o in read_nd(FHIR / "Observation.ndjson"):
    if not any(cd.get("code") == "39156-5" for cd in o.get("code", {}).get("coding", [])):
        continue
    pid = (o.get("subject", {}).get("reference", "") or "").replace("Patient/", "")
    val = (o.get("valueQuantity") or {}).get("value")
    when = o.get("effectiveDateTime", "") or ""
    if pid in patients and val is not None and (pid not in _bmi_latest or when >= _bmi_latest[pid][0]):
        _bmi_latest[pid] = (when, float(val))
_adult_bmi = [
    v for pid, (_, v) in _bmi_latest.items() if patients[pid]["age"] is not None and patients[pid]["age"] >= ADULT_AGE
]
obesity_measured_pct = (
    (sum(1 for v in _adult_bmi if v >= OBESITY_BMI_CUTOFF) / len(_adult_bmi) * 100) if _adult_bmi else 0
)

# --- Encounter mix ---
enc_class = Counter()
enc_dates = Counter()
total_enc = 0
# Issue #1241 (2026-09-10): split AMB into NAMCS-compatible (physician-visit
# scope) vs total broader AMB. CDC NAMCS ~3.5-3.78 visits/adult/yr covers
# office-based physician visits; clinosim's total AMB additionally counts
# companion vaccination encounters (`ENC-VAX-*`, Issue #1197 Pass 5 fix),
# chemo cycle visits (oncology regimen module), and post-discharge follow-
# ups, so a raw total-AMB-per-adult rate legitimately runs above the NAMCS
# benchmark without any code regression. Report both, comparing the narrow
# rate against NAMCS.
# The AMB encounters of adults, and among them the companion vaccinations (ENC-VAX-* id prefix or reasonCode Z23) and
# the maintenance dialysis sessions (reasonCode Z99.2 in ICD-10-CM, Z992 without the dot in WHO ICD-10).
amb_adult = amb_adult_vax = amb_adult_dialysis = 0
amb_patient_days: set[tuple[str, str]] = (
    set()
)  # (patient id, start date) of every AMB encounter, for the JP one-day rate
enc_class_by_ref = {}  # "Encounter/<id>" -> class code
principal_codes_by_stay: dict[str, list[str]] = {}  # "Encounter/<id>" -> codes of its discharge (principal) diagnosis
stay_start_by_ref: dict[str, str] = {}  # "Encounter/<id>" -> first day of the encounter
for e in read_nd(FHIR / "Encounter.ndjson"):
    cls = e.get("class", {}).get("code", "")
    enc_class[cls] += 1
    stay_start_by_ref[f"Encounter/{e.get('id', '')}"] = (e.get("period", {}) or {}).get("start", "")[:10]
    enc_class_by_ref[f"Encounter/{e.get('id', '')}"] = cls
    total_enc += 1
    for _dx in e.get("diagnosis", []) or []:
        if "DD" in [_cd.get("code") for _cd in (_dx.get("use") or {}).get("coding", [])]:
            principal_codes_by_stay[f"Encounter/{e.get('id', '')}"] = cond_codes_by_ref.get(
                (_dx.get("condition") or {}).get("reference", ""), []
            )
            break
    if cls == "AMB" or cls == "ambulatory":
        _cif_id = ""
        for _ident in e.get("identifier", []) or []:
            _v = _ident.get("value", "")
            if isinstance(_v, str) and _v:
                _cif_id = _v
                break
        _reason_codes: list[str] = []
        for _rc in e.get("reasonCode", []) or []:
            for _coding in _rc.get("coding", []) or []:
                _c = _coding.get("code", "")
                if _c:
                    _reason_codes.append(_c)
        _pid = (e.get("subject", {}).get("reference", "") or "").removeprefix("Patient/")
        _is_vax = _cif_id.startswith("ENC-VAX-") or "Z23" in _reason_codes
        _is_dialysis = any(_c.replace(".", "") == "Z992" for _c in _reason_codes)
        # The per-adult rows count the visits of adults only (Issue #5076: the visits of children were in the
        # numerator while the denominator held the adults).
        if (patients.get(_pid, {}).get("age") or 0) >= ADULT_AGE:
            amb_adult += 1
            amb_adult_vax += _is_vax
            amb_adult_dialysis += _is_dialysis and not _is_vax
        _start = (e.get("period", {}) or {}).get("start", "")[:10]
        if _pid and _start:
            amb_patient_days.add((_pid, _start))

# ED = 'EMER', inpatient = 'IMP', outpatient = 'AMB' (or others)
ed = enc_class.get("EMER", 0)
imp = enc_class.get("IMP", 0)
amb = enc_class.get("AMB", 0) + enc_class.get("ambulatory", 0)
other = total_enc - ed - imp - amb


# --- Print report ---
def band(name, val, low, high, unit="", hc_key=""):
    """Format an axis line. When ``hc_key`` is set and the value falls outside
    the general benchmark but inside the hospital-cohort target for that key,
    prints "OK-HC" (hospital-cohort acceptable) with both bands. Otherwise
    prints "OK " or "OUT" against the general benchmark alone."""
    ok = low <= val <= high if val is not None else False
    hc_lo, hc_hi = b_hc.get(hc_key, (None, None)) if hc_key else (None, None)
    hc_ok = (hc_lo is not None and hc_lo <= val <= hc_hi) if val is not None else False
    if ok:
        marker = "OK "
        tail = ""
    elif hc_ok:
        marker = "OK-HC"
        tail = f" hospital-cohort {hc_lo}-{hc_hi}{unit}"
    else:
        marker = "OUT"
        tail = f" hospital-cohort {hc_lo}-{hc_hi}{unit}" if hc_lo is not None else ""
    if name.split()[0] in UNSOURCED_BANDS[COUNTRY]:
        tail += " [no recorded source]"
    return f"  [{marker}] {name:44s} = {val:>8.2f}{unit}  benchmark {low}-{high}{unit}{tail}"


print(
    f"===== {COUNTRY}  p={n_pat} adults={n_adult}  ({WINDOW_START} to {WINDOW_END}, {PY_ALL:.0f} person-years) =====\n"
)

print("--- Demographics ---")
print(f"  patients: {n_pat}, adults(≥18 on window start): {n_adult}, deceased: {n_deceased}")
print(f"  sex distribution: {dict(sex_dist)}")
print(f"  median age (window start): {median_age}, mean age: {mean_age:.1f}")
print(band("median_age", median_age, *b["median_age"], hc_key="median_age"))
if RESIDENTS:
    print(
        f"  [   ] {'median_age_residents':44s} = {_weighted_median_age(RESIDENT_SHARES):>8.0f}     "
        f"(simulated population of {RESIDENTS}, from age_distribution; the patients are "
        f"{n_pat / RESIDENTS:.2f} of it; informational, no band)"
    )
print(f"  age pyramid: {dict(sorted(buckets.items()))}")

print("\n--- Chronic disease prevalence (unique adult patients) ---")


def prev_pct(name):
    return (len(adult_with_dx[name]) / n_adult * 100) if n_adult else 0


_CHRONIC_ROW_ORDER = [
    "hypertension",
    "diabetes",
    "copd",
    "asthma",
    "ckd",
    "cad",
    "chf",
    "dyslipidemia",
    "obesity_coded",
    "tobacco_use",
    "alcohol_use_disorder",
    "depression",
    "anxiety",
    "cancer_any",
]
for name in _CHRONIC_ROW_ORDER:
    if name == "obesity_coded":
        print(
            f"  [   ] {'obesity_coded_prev (E66 recorded)':44s} = {prev_pct(name):>8.2f} %  "
            f"(informational, no band; unique adults n={len(adult_with_dx[name])})"
        )
        continue
    v = prev_pct(name)
    hc_key = f"{name}_adult_prev_pct" if name != "cancer_any" else "cancer_any_active_prev_pct"
    lo, hi = b.get(hc_key, ("", ""))
    # US depression (Issue #5076): the benchmark is a survey of every resident (PHQ-9 >= 10, NCHS Data Brief 527),
    # so the adults with a depression diagnosis are counted against the resident adults, not against the patients.
    # The two still differ in what they detect (a recorded diagnosis, not a symptom score).
    if COUNTRY == "US" and name == "depression" and RESIDENTS:
        print(
            band("depression_prev", len(adult_with_dx[name]) / RES_ADULTS * 100, lo, hi, "%", hc_key=hc_key)
            + f"  (unique adults n={len(adult_with_dx[name])} of {RES_ADULTS:.0f} resident adults)"
        )
        print(
            f"  [   ] {'depression_prev_among_patients':44s} = {v:>8.2f} %  "
            f"(n={len(adult_with_dx[name])} of {n_adult} adult patients; informational, no band)"
        )
        # Data Brief 527 (NHANES August 2021-August 2023): PHQ-9 >= 10 at 20-39 / 40-59 / 60+ is
        # 16.6 / 10.8 / 8.7 %. Ages 18-19 take the 20-39 value.
        adults = {a: s for a, s in RESIDENT_SHARES.items() if a >= ADULT_AGE}
        expected = sum(s * (16.6 if a < 40 else 10.8 if a < 60 else 8.7) for a, s in adults.items()) / sum(
            adults.values()
        )
        print(
            f"  [   ] {'depression_phq9_expected_at_resident_ages':44s} = {expected:>8.2f} %  "
            "(NCHS Data Brief 527 by age; symptom screening, not diagnosis; informational, no band)"
        )
        continue
    print(band(f"{name}_prev", v, lo, hi, "%", hc_key=hc_key) + f"  (unique adults n={len(adult_with_dx[name])})")

_ob_lo, _ob_hi = b["obesity_adult_prev_pct"]
print(
    band(
        f"obesity_prev (measured BMI >= {OBESITY_BMI_CUTOFF:g})",
        obesity_measured_pct,
        _ob_lo,
        _ob_hi,
        "%",
        hc_key="obesity_adult_prev_pct",
    )
    + f"  (adults with a BMI n={len(_adult_bmi)})"
)

# JP pneumonia: a stay counts as a pneumonia admission when it is an inpatient stay whose principal (discharge)
# diagnosis is pneumonia (ICD-10 J12-J18, the survey's "pneumonia"). The stay-level count above also holds
# influenza codes (J09-J11) and a pneumonia that complicates a stay admitted for another disease (a fracture, heart
# failure, COPD), which neither the Patient Survey (main disease of the inpatient) nor Morimoto et al.
# (community-onset pneumonia) count. The unmatched count is printed as its own row.
PNEUMONIA_PRINCIPAL_PREFIXES = ("J12", "J13", "J14", "J15", "J16", "J17", "J18")
pneumonia_any_stays = len(acute_cases["pneumonia"])
if COUNTRY == "JP":
    _pn_principal = {
        _stay
        for _stay in acute_cases["pneumonia"]
        if enc_class_by_ref.get(_stay) == "IMP"
        and code_starts(principal_codes_by_stay.get(_stay, []), PNEUMONIA_PRINCIPAL_PREFIXES)
    }
    acute_cases["pneumonia"] = _pn_principal
    acute_case_patient["pneumonia"] = {
        _stay: _pid for _stay, _pid in acute_case_patient["pneumonia"].items() if _stay in _pn_principal
    }

# JP myocardial infarction (Issue #5076): the registry counts infarctions that reached care, the recurrent ones too.
# So the row counts the inpatient and emergency stays with an I21/I22 code (not an outpatient visit or a problem-list
# entry that repeats the code), and counts the stays of one patient within MI_EPISODE_DAYS of an event's admission as
# that event.
mi_stays = len(acute_cases["mi"])
if COUNTRY == "JP":
    _mi_events: set[str] = set()
    _event_start: dict[str, date] = {}  # patient id -> admission day of the patient's latest event
    for _stay in sorted(
        (s for s in acute_cases["mi"] if enc_class_by_ref.get(s) in ("IMP", "EMER") and stay_start_by_ref.get(s)),
        key=lambda s: (stay_start_by_ref[s], s),
    ):
        _pid = acute_case_patient["mi"][_stay]
        _day = date.fromisoformat(stay_start_by_ref[_stay])
        if _pid not in _event_start or (_day - _event_start[_pid]).days > MI_EPISODE_DAYS:
            _mi_events.add(_stay)
            _event_start[_pid] = _day
    acute_cases["mi"] = _mi_events
    acute_case_patient["mi"] = {_stay: _pid for _stay, _pid in acute_case_patient["mi"].items() if _stay in _mi_events}

# US trauma (Issue #5147): the survey behind the band (NHAMCS injury-related emergency department visits) counts
# emergency-department visits, so the banded row counts the trauma stays that are emergency-department encounters.
# Every trauma stay of any class (also the ambulatory and inpatient ones, which the survey does not count as
# visits) is printed as its own informational row below.
trauma_any_class_stays = len(acute_cases["trauma"])
if COUNTRY == "US":
    _tr_ed = {_stay for _stay in acute_cases["trauma"] if enc_class_by_ref.get(_stay) == "EMER"}
    acute_cases["trauma"] = _tr_ed
    acute_case_patient["trauma"] = {
        _stay: _pid for _stay, _pid in acute_case_patient["trauma"].items() if _stay in _tr_ed
    }

# Every acute benchmark counts a whole population, so the events (stays of the residents who had one; a resident
# without any encounter had none) are divided by the simulated resident-years.
EVENT_PY = RES_PY or PY_ALL
print("\n--- Acute / incidence (per 1000 population per year) ---")
print(
    f"  denominator: {RES_PY:.0f} simulated resident-years ({RESIDENTS} residents)"
    if RES_PY
    else f"  denominator: {PY_ALL:.0f} person-years of the patients (no simulated population size recorded)"
)
for name in ["mi", "stroke", "sepsis", "pneumonia", "trauma"]:
    n = len(acute_cases[name])
    per_1000_yr = (n / EVENT_PY * 1000) if EVENT_PY else 0
    if name == "pneumonia":
        key = "pneumonia_hosp_per_1000_yr"
    else:
        key = f"{name}_incidence_per_1000_yr"
    lo, hi = b.get(key, (0, 100))
    patients_n = len(set(acute_case_patient[name].values()))
    print(
        band(f"{name}_incidence", per_1000_yr, lo, hi, "/1000/yr", hc_key=key)
        + f"  (cases n={n}, patients {patients_n}; {n / PY_ALL * 1000 if PY_ALL else 0:.2f} per patient-year)"
    )
    if name == "mi" and COUNTRY == "JP":
        print(
            f"  [   ] {'mi_expected_shiga_registry':44s} = {_mi_expected:>8.2f}/1000/yr  "
            f"(Shiga registry rates without type 3 MI at these ages; band = 95 % Poisson range of the expected "
            f"{_mi_expected * _mi_py / 1000:.1f} cases; {mi_stays} encounters with an I21/I22 code, {n} events; "
            "informational, no band)"
        )
for name in ["appendicitis", "cholecystitis"]:
    n = len(acute_cases[name])
    per_1000_yr = (n / EVENT_PY * 1000) if EVENT_PY else 0
    print(f"  [   ] {name + '_incidence':44s} = {per_1000_yr:>8.2f}/1000/yr  (no benchmark; n={n})")

# Reference rows read from published sources (informational, no band): they put the cohort next to
# the survey at the cohort's own ages, as the mortality row does with the life table.
#
# JP pneumonia: Morimoto et al., PLoS One 2015;10(3):e0122247 (Table 3), a prospective study of
# community-onset pneumonia at four community hospitals in Japan, population incidence for 2012,
# HOSPITALISED cases per 1000 person-years by age.
_MORIMOTO_HOSP_PER_1000 = ((15, 3.2), (25, 1.7), (35, 1.4), (45, 2.5), (55, 6.5), (65, 16.9), (75, 43.4), (85, 75.4))


def _morimoto_rate(age):
    """Hospitalised community-onset pneumonia per 1000 person-years at this age (15 and older)."""
    rate = 0.0
    for lo, r in _MORIMOTO_HOSP_PER_1000:
        if age >= lo:
            rate = r
    return rate


if COUNTRY == "JP":
    _exp_pn = sum(
        _morimoto_rate(x["age"]) / 1000 * _person_years(x)
        for x in patients.values()
        if x["age"] is not None and x["age"] >= 15
    )
    _obs_pn = sum(
        1
        for _stay, _pid in acute_case_patient["pneumonia"].items()
        if patients.get(_pid, {}).get("age") is not None and patients[_pid]["age"] >= 15
    )
    _py15 = sum(_person_years(x) for x in patients.values() if x["age"] is not None and x["age"] >= 15)
    if _py15 and _exp_pn:
        print(
            f"  [   ] {'pneumonia_expected_morimoto_2015':44s} = {_exp_pn / _py15 * 1000:>8.2f}/1000/yr  "
            f"(hospitalised community-onset pneumonia at this cohort's ages, 15+; observed 15+ = "
            f"{_obs_pn / _py15 * 1000:.2f}, observed / expected = {_obs_pn / _exp_pn:.2f}; informational, no band)"
        )

# JP pneumonia: MHLW Patient Survey 2023 (令和5年患者調査), statistical tables 3 and 4 (one-day census of
# inpatients, October 2023) and table 7 (mean length of stay of the patients discharged in September 2023).
# The survey gives inpatients with pneumonia on the survey day by age group (thousands, table 3), the inpatients
# of all diseases by age group (table 3) and the inpatient rate per 100,000 by age group (table 4), so the
# population of a group is inpatients / rate; the pneumonia inpatient rate of the group is pneumonia inpatients /
# population. A one-day census becomes admissions per year by x 365.25 / mean length of stay (26.0 days for
# pneumonia, table 7), an approximation (all diseases: it gives 121 per 1000 residents against 134 from the
# discharges of table 8). Age groups: table 3 lists 0-14, 15-34, 35-64, 65 and over, 70 and over, 75 and over;
# 65-69 and 70-74 are the differences.
_PS2023_PNEUMONIA_INPATIENTS_K = {"0-14": 0.6, "15-34": 0.2, "35-64": 1.2, "65+": 24.2, "70+": 23.4, "75+": 21.5}
_PS2023_ALL_INPATIENTS_K = {"0-14": 23.2, "15-34": 42.0, "35-64": 222.2, "65+": 887.2, "70+": 805.3, "75+": 672.9}
_PS2023_INPATIENT_RATE_PER_100K = {"0-14": 164, "15-34": 171, "35-64": 450, "65+": 2449, "70+": 2787, "75+": 3351}
_PS2023_PNEUMONIA_STAY_DAYS = 26.0


def _ps2023_pneumonia_admissions_per_1000_yr(age):
    """Pneumonia admissions per 1000 residents per year at this age, from the survey's one-day inpatient census."""
    pop = {g: _PS2023_ALL_INPATIENTS_K[g] * 1e5 / _PS2023_INPATIENT_RATE_PER_100K[g] for g in _PS2023_ALL_INPATIENTS_K}
    pn = _PS2023_PNEUMONIA_INPATIENTS_K
    if age < 15:
        census = pn["0-14"] / pop["0-14"]
    elif age < 35:
        census = pn["15-34"] / pop["15-34"]
    elif age < 65:
        census = pn["35-64"] / pop["35-64"]
    elif age < 70:
        census = (pn["65+"] - pn["70+"]) / (pop["65+"] - pop["70+"])
    elif age < 75:
        census = (pn["70+"] - pn["75+"]) / (pop["70+"] - pop["75+"])
    else:
        census = pn["75+"] / pop["75+"]
    return census * 1000 * DAYS_PER_YEAR / _PS2023_PNEUMONIA_STAY_DAYS


if COUNTRY == "JP" and PY_ALL:
    _exp_ps = sum(
        _ps2023_pneumonia_admissions_per_1000_yr(x["age"]) / 1000 * _person_years(x)
        for x in patients.values()
        if x["age"] is not None
    )
    _obs_ps = len(acute_cases["pneumonia"])
    print(
        f"  [   ] {'pneumonia_expected_mhlw_ps2023':44s} = {_exp_ps / PY_ALL * 1000:>8.2f}/1000/yr  "
        f"(admissions with pneumonia as the principal diagnosis at this cohort's ages, all ages; observed = "
        f"{_obs_ps / PY_ALL * 1000:.2f}, observed / expected = {_obs_ps / _exp_ps if _exp_ps else 0:.2f}; "
        "informational, no band)"
    )
    print(
        f"  [   ] {'pneumonia_any_condition_stays':44s} = {pneumonia_any_stays / PY_ALL * 1000:>8.2f}/1000/yr  "
        "(every stay with a pneumonia or influenza code, also a complication of a stay admitted for another "
        f"disease, n={pneumonia_any_stays}; the rows above count principal-diagnosis inpatient stays only; "
        "informational, no band)"
    )

# US trauma: the row above counts emergency-department stays only (NHAMCS counts visits); the stays of every
# class are printed next to it, over the same denominator.
if COUNTRY == "US" and EVENT_PY:
    print(
        f"  [   ] {'trauma_any_class_stays':44s} = {trauma_any_class_stays / EVENT_PY * 1000:>8.2f}/1000/yr  "
        f"(trauma stays of every class, n={trauma_any_class_stays}, ambulatory and inpatient stays included; "
        "informational, no band)"
    )

print("\n--- Mortality (per 1000 per year) ---")
mort = (n_deceased / PY_ALL * 1000) if PY_ALL else 0
# The patients are the residents who had an encounter, an older and sicker group than the whole population, so
# their death rate differs from the population rate by design. The judged row is therefore the deaths per
# simulated resident-year against the project's own life table at the residents' ages (Issue #5076): the deaths of
# all residents when the cohort holds its simulator.log, else only those with a record. The life table at the
# patients' ages is printed next to it. Without the simulated population size both sides are the patients.
_expected = 0.0
_expected_res = 0.0
try:
    from clinosim.modules.population.mortality import qx_for as _qx_for

    _expected = sum(
        _qx_for(COUNTRY, "M" if x["sex"] == "male" else "F" if x["sex"] == "female" else "", x["age"])
        * _person_years(x)
        for x in patients.values()
        if x["age"] is not None
    )
    if RES_PY:
        # Both sexes in equal parts at every age.
        _expected_res = sum(
            s * (_qx_for(COUNTRY, "M", a) + _qx_for(COUNTRY, "F", a)) / 2 for a, s in RESIDENT_SHARES.items()
        )
except ImportError:
    print("  [SKIP] clinosim not importable: no life-table expectation")
lo, hi = b["mortality_per_1000_yr"]
judged, deaths_note = mort, f"  (deceased n={n_deceased})"
reference = _expected / PY_ALL * 1000 if PY_ALL else 0
all_deaths = _all_resident_deaths() if RES_PY else None
if RES_PY and _expected_res:
    reference = _expected_res * 1000
    if all_deaths is None:
        judged = n_deceased / RES_PY * 1000
        deaths_note = (
            f"  (deaths with a record n={n_deceased} per {RES_PY:.0f} resident-years; no simulator.log, so deaths "
            "without a record are not counted)"
        )
    else:
        judged = all_deaths / RES_PY * 1000
        deaths_note = f"  (deaths of all residents n={all_deaths} per {RES_PY:.0f} resident-years)"
if reference:
    # Issue #5148: the band is the life-table rate at those ages, 0.7 to 1.3 times (about the spread of 20
    # deaths, a Poisson count, around its mean). The crude general-population bands of BENCH (US 7-11, CDC NCHS
    # FastStats 903.4 per 100,000 in 2024; JP 9-13) are the fallback when no life table can be read.
    lo, hi = round(reference * MORTALITY_BAND[0], 2), round(reference * MORTALITY_BAND[1], 2)
print(band("mortality_all_cause", judged, lo, hi, "/1000/yr") + deaths_note)
if all_deaths is not None:
    print(
        f"  [   ] {'mortality_recorded':44s} = {n_deceased / RES_PY * 1000:>8.2f}/1000/yr  "
        f"(deaths with a record n={n_deceased}; {max(0, all_deaths - n_deceased)} of {all_deaths} residents who died "
        "never had an encounter and are in no record; informational, no band)"
    )
if PY_ALL and _expected:
    if RES_PY:
        print(
            f"  [   ] {'mortality_among_patients':44s} = {mort:>8.2f}/1000/yr  "
            f"(per patient-year, n={n_deceased}; informational, no band)"
        )
    print(
        f"  [   ] {'mortality_life_table_expected':44s} = {_expected / PY_ALL * 1000:>8.2f}/1000/yr  "
        f"(life table at this cohort's ages and sexes; observed / expected = {n_deceased / _expected:.2f}; "
        "informational, no band)"
    )

print("\n--- Encounter mix ---")


def enc_pct(k):
    return (k / total_enc * 100) if total_enc else 0


print(f"  total encounters: {total_enc}, class dist: {dict(enc_class)}")
print(band("outpatient_share (AMB)", enc_pct(amb), *b["outpatient_share_pct"], "%", hc_key="outpatient_share_pct"))
print(band("ed_share (EMER)", enc_pct(ed), *b["ed_share_pct"], "%"))
print(band("inpatient_share (IMP)", enc_pct(imp), *b["inpatient_share_pct"], "%"))
if other:
    print(f"  other encounter classes: {other} ({enc_pct(other):.1f}%)")

# Issue #1241: AMB per adult per year, the NAMCS-scoped visits (without the companion vaccinations) and all of
# them. NAMCS counts office-based physician visits of every resident; clinosim's AMB also holds chemotherapy
# cycle visits, post-discharge follow-ups and dialysis sessions.
# Issue #5076: the US row used to divide the visits of every AMB encounter, children's included, by the adult
# patients' years and judge the figure against the all-adult average 3.0-4.5 of a younger population (the
# residents). It is now the adults' visits per resident adult-year against the NAMCS 2019 rate at the resident
# adults' ages. The band keeps the earlier relative width: 3.0 and 4.5 over 3.65, the middle of the 3.5-3.8
# visits per adult they were written from.
_AMB_NAMCS_RATIO = (3.0 / 3.65, 4.5 / 3.65)
print()
_total_adult = (amb_adult / PY_ADULT) if PY_ADULT else 0
print(f"  total_amb_per_adult_yr    = {_total_adult:>8.2f} /yr  (adult patients, all AMB incl. VAX / chemo / post-dc)")
_adult_visits = amb_adult - amb_adult_vax
_narrow = (_adult_visits / PY_ADULT) if PY_ADULT else 0
if COUNTRY == "US":
    _at_cohort = [
        _namcs_rate(x["age"]) * _person_years(x)
        for x in patients.values()
        if x["age"] is not None and x["age"] >= ADULT_AGE
    ]
    _expected_cohort = sum(_at_cohort) / PY_ADULT if PY_ADULT else 0
    _per_adult_py = RES_ADULTS * WINDOW_YEARS
    if RES_ADULTS:
        _adults = {a: s for a, s in RESIDENT_SHARES.items() if a >= ADULT_AGE}
        _judged = _adult_visits / _per_adult_py
        _expected_visits = sum(_namcs_rate(a) * s for a, s in _adults.items()) / sum(_adults.values())
        _unit_note = f"per resident adult ({RES_ADULTS:.0f})"
    else:
        _judged, _expected_visits, _unit_note = _narrow, _expected_cohort, "per adult patient"
    print(
        band(
            "namcs_amb_per_adult_yr",
            _judged,
            round(_expected_visits * _AMB_NAMCS_RATIO[0], 2),
            round(_expected_visits * _AMB_NAMCS_RATIO[1], 2),
            "/yr",
        )
        + f"  ({_unit_note}; NAMCS at these ages {_expected_visits:.2f}; excludes {amb_adult_vax} companion-vax "
        "encounters)"
    )
    _with_opd = _expected_visits + _NHAMCS_2007_OPD_PER_PERSON
    print(
        f"  [   ] {'namcs_plus_opd_expected':44s} = {_with_opd:>8.2f}/yr  "
        f"(NAMCS 2019 at these ages plus NHAMCS 2007 OPD {_NHAMCS_2007_OPD_PER_PERSON:.2f}, all ages; "
        f"observed / expected = {_judged / _with_opd:.2f}; informational, no band)"
    )
    if RES_ADULTS:
        print(
            f"  [   ] {'namcs_amb_per_adult_patient_yr':44s} = {_narrow:>8.2f}/yr  "
            "(per adult patient-year; informational, no band)"
        )
    # Whether NAMCS covers maintenance dialysis sessions is not stated on the CDC pages read ("National Ambulatory
    # Medical Care Survey", https://www.cdc.gov/nchs/ahcd/about_ahcd.htm, and "National Ambulatory Medical Care Survey
    # | NAMCS | CDC", https://www.cdc.gov/nchs/namcs/about/index.html): they describe office-based physicians and health
    # centers, and name only radiologists, pathologists and Indian Health Service centers as not collected. They say
    # nothing about dialysis facilities, hospital outpatient departments or chemotherapy, so the judged count above
    # is not narrowed further; the dialysis-excluded rate is printed for information only, with no band.
    # Issue #5074: the same two pages were read for outpatient rehabilitation (physical or occupational therapy)
    # visits, chemotherapy visits and vaccination-only visits. They state "NAMCS collects data about medical services
    # provided to patients in office-based health care settings" and exclude only "radiologists or pathologists" and
    # "Indian Health Service Centers"; none of the three kinds is named as in or out of scope, so no further kind is
    # removed from the judged count (the companion-vaccination removal above predates this reading and is kept
    # unchanged). The unscoped total is the total_amb_per_adult_yr row.
    _no_dialysis = (max(0, _adult_visits - amb_adult_dialysis) / PY_ADULT) if PY_ADULT else 0
    print(
        f"  [   ] {'namcs_amb_excl_dialysis_per_adult_yr':44s} = {_no_dialysis:>8.2f}/yr  "
        f"(per adult patient-year; also excludes {amb_adult_dialysis} maintenance-dialysis sessions; no band: "
        "the CDC NAMCS pages do not say whether dialysis is in scope)"
    )
else:
    # The visits-per-adult band is the US NAMCS office-visit figure, which has no basis for Japan, so the JP run
    # prints the count without a band. The MHLW Patient Survey 2023 gives a one-day rate, compared below.
    print(
        f"  [   ] {'amb_per_adult_yr':44s} = {_narrow:>8.2f}/yr  "
        f"(excludes {amb_adult_vax} companion-vax encounters; informational, no band: "
        "the US NAMCS band does not apply to Japan)"
    )
# The NAMCS rate at the patients' own adult ages, next to the judged row (the rate table is near BENCH).
if COUNTRY == "US" and PY_ADULT:
    print(
        f"  [   ] {'namcs_expected_at_cohort_ages':44s} = {_expected_cohort:>8.2f}/yr  "
        "(NAMCS 2019 office visits per person at this cohort's adult ages; informational, no band)"
    )
else:
    # MHLW Patient Survey 2023 (令和5年患者調査 概況), section 2 受療率, table 4: outpatient patients receiving care on
    # the survey day per 100,000 population, both sexes, by age (totals include dental care, which this generator
    # does not model). It is a one-day rate; no source read here converts it to visits per year, so it is compared
    # with the cohort's own one-day equivalent (adults with an AMB encounter on a day) and not turned into a band.
    # The 15-19 group is applied from age 18 (the adult cut-off).
    _MHLW_PS2023_OUTPATIENT_PER_100K = (
        (15, 2459),
        (20, 2367),
        (25, 2837),
        (30, 3201),
        (35, 3353),
        (40, 3501),
        (45, 3912),
        (50, 4395),
        (55, 5171),
        (60, 6320),
        (65, 8108),
        (70, 9395),
        (75, 11197),
        (80, 12010),
        (85, 11483),
        (90, 10021),
    )

    def _mhlw_rate(age):
        rate = _MHLW_PS2023_OUTPATIENT_PER_100K[0][1]
        for lower, value in _MHLW_PS2023_OUTPATIENT_PER_100K:
            if age >= lower:
                rate = value
        return rate

    if PY_ADULT:
        _adult_ids = {pid for pid, x in patients.items() if x["age"] is not None and x["age"] >= ADULT_AGE}
        _adult_days = len({(pid, day) for pid, day in amb_patient_days if pid in _adult_ids})
        _mhlw_expected = (
            sum(_mhlw_rate(x["age"]) * _person_years(x) for x in patients.values() if x["age"] in range(ADULT_AGE, 130))
            / PY_ADULT
        )
        _cohort_one_day = _adult_days / (PY_ADULT * DAYS_PER_YEAR) * 100000
        print(
            f"  [   ] {'mhlw_ps2023_outpatient_one_day_rate':44s} = {_mhlw_expected:>8.0f} per 100,000 "
            "at this cohort's adult ages; "
            f"cohort one-day equivalent = {_cohort_one_day:.0f} per 100,000 "
            "(MHLW Patient Survey 2023 incl. dental; informational, no band)"
        )


# ---------------------------------------------------------------------------
# Issue #1066 (drug_safety): contraindicated pair count in FHIR MRs
# ---------------------------------------------------------------------------
try:
    from clinosim.modules.drug_safety.classifier import canonical_name as _canonical_name
    from clinosim.modules.drug_safety.engine import check_pair as _check_pair

    print("\n--- Drug safety (Issue #1066) ---")
    fhir_dir = Path(sys.argv[1]) / "fhir_r4"
    if not fhir_dir.exists():
        fhir_dir = Path(sys.argv[1])  # caller may pass fhir dir directly
    mr_file = fhir_dir / "MedicationRequest.ndjson"
    if not mr_file.exists():
        print(f"  [WARN] MedicationRequest.ndjson not found under {fhir_dir}")
    else:

        def _when(value):
            """Naive datetime of a FHIR dateTime string, or None."""
            try:
                return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                return None

        def _request_period(mr):
            """Start and end of the time a MedicationRequest is in force.

            It starts at ``authoredOn`` and ends at the dispense validity end, else at the
            dosage ``boundsPeriod`` end, else after the expected supply duration; a single
            dose lasts its administration time (a point in time when none is given).
            """
            start = _when(mr.get("authoredOn"))
            if start is None:
                return None
            disp = mr.get("dispenseRequest") or {}
            end = _when((disp.get("validityPeriod") or {}).get("end"))
            if end is None:
                for dosage in mr.get("dosageInstruction") or []:
                    bounds = ((dosage.get("timing") or {}).get("repeat") or {}).get("boundsPeriod") or {}
                    end = _when(bounds.get("end"))
                    if end is not None:
                        break
            if end is None:
                repeats = [((d.get("timing") or {}).get("repeat") or {}) for d in mr.get("dosageInstruction") or []]
                if repeats and all(r.get("count") == 1 for r in repeats):
                    # A single dose: the supply duration is a dispensing window, not a course.
                    minutes = max((r.get("duration", 0) for r in repeats if r.get("durationUnit") == "min"), default=0)
                    end = start + timedelta(minutes=minutes)
                else:
                    days = (disp.get("expectedSupplyDuration") or {}).get("value")
                    end = start + timedelta(days=days) if isinstance(days, (int, float)) and days > 0 else start
            return start, max(start, end)

        per_patient: dict[str, list[tuple[str, datetime, datetime]]] = {}
        for line in mr_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            mr = json.loads(line)
            subject = mr.get("subject", {}).get("reference", "")
            display = ""
            med = mr.get("medicationCodeableConcept", {})
            for cd in med.get("coding", []) or []:
                if cd.get("display"):
                    display = cd["display"]
                    break
            if not display:
                display = med.get("text", "")
            period = _request_period(mr)
            if display and subject and period:
                per_patient.setdefault(subject, []).append((display, period[0], period[1]))
        # Two requests are a pair only while both are in force (their periods overlap), and only
        # when they name two different drugs: a second request for the same drug (loading dose,
        # home medicine ordered again) is not an interaction, and a drug that ends when the
        # other starts (a switch) is not given with it (Issue #4764).
        pair_counts: Counter = Counter()
        for drugs in per_patient.values():
            drugs.sort(key=lambda d: d[1])
            for i, (a, a_start, a_end) in enumerate(drugs):
                for b_, b_start, _b_end in drugs[i + 1 :]:
                    if b_start > a_end:
                        break  # sorted by start: no later request overlaps either
                    if b_start == a_end or _b_end == a_start:
                        continue  # one ends as the other starts
                    name_a = _canonical_name(a)
                    if name_a is not None and name_a == _canonical_name(b_):
                        continue  # the same drug twice
                    v = _check_pair(a, b_)
                    if v.severity in {"major", "contraindicated"}:
                        pair_counts[v.rule_id or "unknown"] += 1
        total = sum(pair_counts.values())
        print(f"  contraindicated_pair_count (major + contraindicated): {total} (target: 0)")
        if pair_counts:
            for rule_id, cnt in pair_counts.most_common():
                print(f"    {rule_id}: {cnt}")
except ImportError:
    print("\n[SKIP] clinosim.modules.drug_safety not importable — skip drug_safety metrics")
