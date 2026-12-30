"""ADMISSION_CARE_PLAN (LOINC 18776-5) + NUTRITION_CARE_PLAN
(LOINC 80791-7) + REHABILITATION_PLAN (LOINC 34823-5) section builders.

Extracted verbatim from ``template_generator.TemplateNarrativeGenerator``
as step C1e of the full-review Phase C renderer split (CRITICAL C1).
Behavior is byte-identical.

Each builder is a free-standing ``(generator, ctx) -> (text, facts)``
function. The class methods of the same name become thin delegators so
``renderers/composition_sections.py`` (which looks up
``generator._build_<section>`` by name) stays unchanged.

Shared helpers accessed via ``generator``:
  - ``section_builder("chief_complaint")`` (acp_symptoms, acp_diagnosis fallback)
  - ``section_builder("assessment_and_plan")`` (acp_treatment_plan)
  - ``generator._estimated_los_days`` (acp_estimated_los, rp_discharge_estimate)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from clinosim.codes.snomed_concepts import SURGICAL_PROCEDURE
from clinosim.countries import country_code
from clinosim.locale.i18n import t
from clinosim.locale.loader import narrative_label as _label
from clinosim.locale.loader import vocab_display
from clinosim.locale.loaders.medical_display import load_diet_supply_route
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules._shared import select_allied_staff_id
from clinosim.modules.document.narrative._as_of import in_force_at
from clinosim.modules.document.narrative._localization import _localize_proc_type
from clinosim.modules.document.narrative._narrative_interpretation_thresholds import (
    NUTRITION_ENERGY_KCAL_PER_KG_MIDPOINT,
    NUTRITION_PROTEIN_G_PER_KG_MIDPOINT,
    bmi_band,
)
from clinosim.modules.document.narrative._narrative_utils import is_death_encounter
from clinosim.modules.document.narrative._progress_course import diet_display, diet_order_at
from clinosim.modules.document.narrative._template_helpers import _resolve_staff_name, allergen_display
from clinosim.modules.document.narrative.renderers._shared_helpers import diagnosis_coded, patient_problem_codes
from clinosim.modules.document.narrative.renderers.section_builders._registry import (
    SectionBuilder,
    section,
    section_builder,
)
from clinosim.modules.document.reference_data_loaders import load_nutrition_care_plan
from clinosim.types.document import NarrativeContext

if TYPE_CHECKING:
    from clinosim.modules.document.narrative.template_generator import (
        TemplateNarrativeGenerator,
    )


def _category(code: Any) -> str:
    """ICD-10 3-character category of a condition code (``E11.9`` -> ``E11``)."""
    return str(code or "").split(".")[0].upper()


def _chronic_categories(patient: Any) -> set[str]:
    conds = _o(patient, "chronic_conditions", []) or []
    return {_category(_o(c, "code", "") or (c if isinstance(c, str) else "")) for c in conds}


@dataclass(frozen=True)
class _NutritionState:
    """What the record says about the patient's nutrition, read once for the
    nutrition care plan and the admission care plan's special-nutrition
    field so both forms agree (Issue #3553)."""

    high_risk: bool
    overnutrition: bool
    npo: bool
    restriction_keys: tuple[str, ...]
    dysphagia_risk: bool
    facts: tuple[str, ...]

    @property
    def is_special(self) -> bool:
        return self.high_risk or self.npo or self.dysphagia_risk or bool(self.restriction_keys)


def _nutrition_state(ctx: NarrativeContext) -> _NutritionState:
    """Malnutrition risk (BMI band), restricted-diet conditions, nil-by-mouth
    (the diet active when the plan is written) and swallowing-related
    diagnoses from the record."""
    spec = load_nutrition_care_plan()
    facts: list[str] = []
    bmi = _o(ctx.patient, "bmi", None)
    band = bmi_band(round(float(bmi), 1), country_code(ctx.locale)) if bmi is not None else "normal"
    if bmi is not None:
        facts.append("patient.bmi")
    chronic = _chronic_categories(ctx.patient)
    restriction = tuple(key for cat, key in spec.restriction_conditions.items() if cat in chronic)
    if restriction:
        facts.append("ctx.patient.chronic_conditions")
    active = diet_order_at(ctx, ctx.authored_datetime)
    npo = active is not None and load_diet_supply_route().get(active[1]) == "none"
    if active is not None:
        facts.append("ctx.orders.diet")
    dx_categories = set(chronic)
    for dx in ctx.diagnoses or []:
        for code in (
            _o(dx, "admission_diagnosis_code", ""),
            _o(dx, "discharge_diagnosis_code", ""),
            *(_o(dx, "secondary_diagnosis_codes", []) or []),
        ):
            if code:
                dx_categories.add(_category(code))
    dysphagia = bool(dx_categories & set(spec.dysphagia_risk_categories))
    if dysphagia:
        facts.append("ctx.diagnoses")
    return _NutritionState(
        high_risk=band == "underweight",
        overnutrition=band not in ("underweight", "normal"),
        npo=npo,
        restriction_keys=restriction,
        dysphagia_risk=dysphagia,
        facts=tuple(facts),
    )


def _restriction_text(state: _NutritionState, lang: str) -> str:
    return t("list_sep.serial", lang).join(t(k, lang) for k in state.restriction_keys)


# ─────────────────────────────────────────────────────────────────────
# ADMISSION_CARE_PLAN (LOINC 18776-5) section builders.
# ─────────────────────────────────────────────────────────────────────


@section("ward_and_room")
def build_acp_ward_and_room(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """病棟（病室）— Encounter.ward_id + bed_number, the ward written as its
    name (「3階西病棟」「新生児室」) and the bed without the ward prefix
    (Issue #3267)."""
    facts: list[str] = []
    lang = ctx.target_lang
    ward = str(_o(ctx.encounter, "ward_id", "") or "")
    bed = str(_o(ctx.encounter, "bed_number", "") or "")
    if not ward and not bed:
        return (t("fallback.acp_ward_room_fallback", lang)), facts
    if ward:
        facts.append("encounter.ward_id")
    if bed:
        facts.append("encounter.bed_number")
    tbd = t("acp.ward_tbd", lang)
    if ward:
        ward = (
            vocab_display("ward_name", ward, lang)
            or vocab_display("care_location", ward, lang)
            or t("fhir_emit_text.ward", lang, n=ward)
        )
    if bed:
        number = (
            bed.split("-", 1)[1] if "-" in bed and bed.split("-", 1)[0] == _o(ctx.encounter, "ward_id", "") else bed
        )
        bed = t("acp.bed_display", lang, n=number)
    return t("acp.ward_and_room_line", lang, ward=ward or tbd, bed=bed or tbd), facts


@section("other_staff")
def build_acp_other_staff(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """Healthcare staff names other than attending physician — mapped to
    Encounter.primary_nurse_id (shares field with CareTeam)."""
    facts: list[str] = []
    lang = ctx.target_lang
    nurse_id = str(_o(ctx.encounter, "primary_nurse_id", "") or "")
    if not nurse_id:
        return (t("fallback.acp_other_staff_fallback", lang)), facts
    facts.append("encounter.primary_nurse_id")
    nurse_disp = _resolve_staff_name(nurse_id, ctx.roster_map)
    return t("acp.assigned_nurse_line", lang, name=nurse_disp), facts


@section("diagnosis")
def build_acp_diagnosis(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """病名（他に考え得る病名）— ctx.diagnoses, admission code preferred
    (discharge dx is not yet known when this document is written at
    admission — unlike build_discharge_diagnoses which prefers discharge)."""
    facts: list[str] = []
    lang = ctx.target_lang
    diagnoses = ctx.diagnoses or []
    if not diagnoses:
        return section_builder("chief_complaint")(generator, ctx)

    facts.append("ctx.diagnoses")
    parts: list[str] = []
    for dx in diagnoses:
        admission_code = _o(dx, "admission_diagnosis_code", "")
        discharge_code = _o(dx, "discharge_diagnosis_code", "")
        code = str(admission_code or discharge_code or "")
        if not code:
            continue
        # Issue #3259: the emitted code and its prose name.
        code, display = diagnosis_coded(
            code, country_code(ctx.locale), ctx.target_lang, chronic_codes=patient_problem_codes(ctx)
        )
        if display and display != code:
            parts.append(t("list_item.inline_dx_with_code", lang, display=display, code=code))
        else:
            parts.append(code)

    if parts:
        return "; ".join(parts), facts
    return section_builder("chief_complaint")(generator, ctx)


@section("symptoms")
def build_acp_symptoms(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """症状 — reuses chief_complaint extraction (presenting symptom)."""
    return section_builder("chief_complaint")(generator, ctx)


@section("treatment_plan")
def build_acp_treatment_plan(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """治療計画 — reuses assessment_and_plan extraction (admission_hp precedent)."""
    return section_builder("assessment_and_plan")(generator, ctx)


@section("test_schedule")
def build_acp_test_schedule(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """検査内容及び日程 — distinct test names from ctx.lab_results.

    ctx has no separate "orders" field (only already-resulted lab_results);
    distinct test names is the best available data-driven proxy within
    NarrativeContext's existing schema (spec §3b decision)."""
    facts: list[str] = []
    lang = ctx.target_lang
    names: set[str] = set()
    for lab in ctx.lab_results or []:
        name = _o(lab, "test_name", None)
        if name:
            names.add(str(name))
    if not names:
        fallback = t("fallback.acp_test_schedule_fallback", lang)
        return fallback, facts
    facts.append("ctx.lab_results")
    joined = t("list_sep.serial", lang).join(sorted(names))
    return t("acp.test_schedule_line", lang, joined=joined), facts


@section("surgery_schedule")
def build_acp_surgery_schedule(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """手術内容及び日程 — ctx.procedures filtered to category_code=387713003 (surgical)."""
    facts: list[str] = []
    lang = ctx.target_lang
    surgical = [p for p in (ctx.procedures or []) if str(_o(p, "category_code", "") or "") == SURGICAL_PROCEDURE]
    if not surgical:
        return (t("fallback.acp_surgery_none", lang)), facts
    facts.append("ctx.procedures")
    # Phase 1c-6 (2026-09-23): localize each procedure_type slug via
    # `_localize_proc_type` so JA emits 「手術予定：経皮的冠動脈形成術、
    # ペースメーカー移植術」 rather than 「手術予定：coronary_pci、
    # pacemaker_implant」. ~50 leaks in the JP p=10000 audit.
    types = [
        _localize_proc_type(str(_o(p, "procedure_type", "") or ""), ctx.target_lang)
        for p in surgical
        if _o(p, "procedure_type", "")
    ]
    joined = t("list_sep.serial", lang).join(types)
    return t("acp.surgery_schedule_line", lang, joined=joined), facts


@section("estimated_los")
def build_acp_estimated_los(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """推定される入院期間 — see _estimated_los_days for the shared calculation."""
    lang = ctx.target_lang
    los_days, facts = generator._estimated_los_days(ctx)
    if not los_days:
        return t("acp.estimated_los_undetermined", lang), facts
    return t("acp.estimated_los_line", lang, days=los_days), facts


# ─────────────────────────────────────────────────────────────────────
# NUTRITION_CARE_PLAN (LOINC 80791-7, 栄養管理計画書) section builders.
#
# MHLW form 別紙23 (verified 2026-07-03 — design spec §2). JP-only,
# LOS>7-gated. Only 3 of 12 sections are data-driven (ward_and_physician /
# nutrition_risk / nutrition_supply); the rest are MVP fixed fallbacks —
# no dietitian role or real nutrition-assessment data source exists yet
# (TODO.md tracks this). Both language branches implemented for
# consistency with every other builder in this file, though this doc
# type is JP-only in production.
# ─────────────────────────────────────────────────────────────────────


@section("ward_and_physician")
def build_ncp_ward_and_physician(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """病棟／担当医師名／入院日 — same Encounter fields as admission_care_plan."""
    facts: list[str] = []
    lang = ctx.target_lang
    ward = str(_o(ctx.encounter, "ward_id", "") or "")
    physician = str(_o(ctx.encounter, "attending_physician_id", "") or "")
    if ward:
        facts.append("encounter.ward_id")
    if physician:
        facts.append("encounter.attending_physician_id")
    ward_disp = ward or t("common.tbd", lang)
    physician_disp = _resolve_staff_name(physician, ctx.roster_map) if physician else t("common.tbd", lang)
    return t("ncp.ward_and_physician_line", lang, ward=ward_disp, physician=physician_disp), facts


@section("nutrition_risk")
def build_ncp_nutrition_risk(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """入院時栄養状態に関するリスク — BMI 3-tier threshold (coarse screening
    proxy, not a validated instrument like GLIM/MUST — design spec §4)."""
    facts: list[str] = []
    lang = ctx.target_lang
    bmi = _o(ctx.patient, "bmi", None)
    if bmi is None:
        fallback = t("section_none.nutrition_risk_no_data", lang)
        return fallback, facts
    facts.append("patient.bmi")
    bmi_r = round(float(bmi), 1)
    band = bmi_band(bmi_r, country_code(ctx.locale))
    if band == "underweight":
        return t("nutrition.malnutrition_high_line", lang, bmi=bmi_r), facts
    if band != "normal":
        return t("nutrition.overnutrition_line", lang, bmi=bmi_r), facts
    return t("ncp.nutrition_low_risk_line", lang, bmi=bmi_r), facts


@section("nutrition_assessment")
def build_ncp_nutrition_assessment(
    generator: TemplateNarrativeGenerator, ctx: NarrativeContext
) -> tuple[str, list[str]]:
    """栄養状態の評価と課題 — v9 density fix: compose from BMI +
    chronic disease + ADL (Barthel) rather than MVP placeholder."""
    facts: list[str] = []
    lang = ctx.target_lang
    patient = ctx.patient
    if patient is None:
        return (t("fallback.ncp_assessment_fallback", lang)), facts
    parts: list[str] = []
    # The recorded BMI (the one the nutrition-risk section shows), else
    # weight / height (Issue #2528).
    bmi: float | None = None
    if _o(patient, "bmi", None) is not None:
        bmi = float(_o(patient, "bmi", None))
        facts.append("patient.bmi")
    else:
        weight = _o(patient, "weight_kg", None)
        height = _o(patient, "height_cm", None)
        if weight and height:
            try:
                bmi = float(weight) / ((float(height) / 100) ** 2)
                facts.append("patient.weight_kg+height_cm")
            except (TypeError, ValueError, ZeroDivisionError):
                bmi = None
    if bmi is not None:
        bmi_r = round(bmi, 1)
        parts.append(f"BMI {bmi_r:.1f} ({t(f'bmi_band.{bmi_band(bmi_r, country_code(ctx.locale))}', lang)})")
    # Nutrition-relevant chronic diseases
    conds = _o(patient, "chronic_conditions", []) or []
    codes = {(_o(c, "code", "") or (c if isinstance(c, str) else "")).split(".")[0].upper() for c in conds}
    risk_conds = []
    risk_map = {
        "E11": t("diet_plan.diabetic", lang),
        "N18": t("diet_plan.ckd_protein_restriction", lang),
        "I50": t("diet_plan.hf_fluid_salt_restriction", lang),
        "K70": t("diet_plan.hepatic", lang),
    }
    for k, label in risk_map.items():
        if k in codes:
            risk_conds.append(label)
    if risk_conds:
        facts.append("ctx.patient.chronic_conditions")
        parts.append(t("nutrition_special.prefix", lang) + t("list_sep.serial", lang).join(risk_conds))
    # ADL
    # Issue #3236: the ADL assessment in force when the plan was written.
    adl = in_force_at(list(getattr(ctx, "adl_assessments", None) or []), getattr(ctx, "authored_datetime", None))
    if adl is not None:
        b = _o(adl, "barthel_score", None)
        if b is not None and b < 60:
            parts.append(t("nutrition.feeding_assist", lang))
            facts.append("ctx.adl_assessments@authored")
    if not parts:
        return (t("fallback.ncp_assessment_fallback", lang)), facts
    head = t("nutrition.assessment_head", lang)
    return head + t("list_sep.semicolon", lang).join(parts) + t("list_sep.period", lang), facts


@section("nutrition_supply")
def build_ncp_nutrition_supply(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """栄養補給に関する事項 (エネルギー/たんぱく質/補給方法) — standard
    initial-planning estimation formulas from PatientProfile.weight_kg
    (25-30 kcal/kg/day energy midpoint, 1.0-1.2 g/kg/day protein
    midpoint — design spec §3c). The route follows the diet order active at
    the plan's authored time (Issue #3412): 経口, or none while fasting."""
    facts: list[str] = []
    lang = ctx.target_lang
    weight = _o(ctx.patient, "weight_kg", None)
    if weight is None:
        fallback = t("section_none.nutrition_supply_no_data", lang)
        return fallback, facts
    facts.append("patient.weight_kg")
    active = diet_order_at(ctx, ctx.authored_datetime)
    if active is not None and load_diet_supply_route().get(active[1]) == "none":
        # Nil by mouth: the CIF holds no parenteral or enteral order, so no
        # energy target is stated against a supply route that gives none
        # (Issue #3553).
        facts.append("ctx.orders.diet")
        return t("ncp.supply_not_calculated_line", lang, route=t("ncp.supply_route_none", lang)), facts
    energy = round(float(weight) * NUTRITION_ENERGY_KCAL_PER_KG_MIDPOINT)
    protein = round(float(weight) * NUTRITION_PROTEIN_G_PER_KG_MIDPOINT, 1)
    route = t("ncp.supply_route_oral", lang)
    return t("ncp.nutrition_supply_line", lang, energy=energy, protein=protein, route=route), facts


@section("dietary_content")
def build_ncp_dietary_content(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """食事内容 — the diet order active at the plan's authored time (Issue
    #3412), not a fixed regular diet; "to be determined" before any order."""
    lang = ctx.target_lang
    active = diet_order_at(ctx, ctx.authored_datetime)
    if active is None:
        return t("ncp.dietary_content_undetermined", lang), []
    slug = active[1]
    key = "ncp.dietary_content_npo_line" if load_diet_supply_route().get(slug) == "none" else "ncp.dietary_content_line"
    return t(key, lang, diet=diet_display(slug, lang)), ["ctx.orders.diet"]


@section("other_issues")
def build_ncp_other_issues(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """その他栄養管理上解決すべき課題 — v9 density fix: derive from
    allergies + high-risk chronic combo. Falls back to placeholder
    when CIF has no relevant markers."""
    facts: list[str] = []
    lang = ctx.target_lang
    parts: list[str] = []
    # Food allergies (subset)
    for a in (ctx.allergies or [])[:3]:
        substance = allergen_display(a, lang)
        if substance:
            parts.append(t("allergy.avoidance_line", lang, substance=substance))
    if parts:
        facts.append("ctx.allergies")
    # Combined chronic (DM+CKD) — polyrestrictive diet
    conds = _o(ctx.patient, "chronic_conditions", []) or [] if ctx.patient else []
    codes = {(_o(c, "code", "") or (c if isinstance(c, str) else "")).split(".")[0].upper() for c in conds}
    if "E11" in codes and "N18" in codes:
        parts.append(t("nutrition.dm_ckd_combined", lang))
        facts.append("ctx.patient.chronic_conditions")
    if not parts:
        return (t("fallback.ncp_other_issues_fallback", lang)), facts
    return t("nutrition.other_head", lang) + t("list_sep.semicolon", lang).join(parts) + t(
        "list_sep.period", lang
    ), facts


# ─────────────────────────────────────────────────────────────────────
# REHABILITATION_PLAN (LOINC 34823-5) section builders.
# ─────────────────────────────────────────────────────────────────────


@section("patient_and_diagnosis")
def build_rp_patient_and_diagnosis(
    generator: TemplateNarrativeGenerator, ctx: NarrativeContext
) -> tuple[str, list[str]]:
    """患者・原因疾患 — reuses admission_care_plan's diagnosis extraction
    (same ctx.diagnoses source, design spec §3e)."""
    return build_acp_diagnosis(generator, ctx)


def _rp_sessions_known(ctx: NarrativeContext) -> tuple[list[Any], Any | None]:
    """Issue #3261: the rehabilitation plan (別紙様式21) is written when
    rehabilitation starts, from the initial evaluation. Returns the sessions
    recorded at or before ``ctx.authored_datetime`` (sorted by date) and the
    session in force at that time (the evaluation the plan rests on). Before
    the first session: that first session only. No authored time: the whole
    stay (the latest session in force)."""
    sessions = sorted(ctx.rehab_sessions or [], key=lambda s: _o(s, "session_datetime", datetime(1970, 1, 1)))
    if not sessions:
        return [], None
    as_of = getattr(ctx, "authored_datetime", None)
    baseline = in_force_at(sessions, as_of, key="session_datetime")
    if as_of is None:
        return sessions, baseline
    known = [s for s in sessions if _o(s, "session_datetime", datetime(1970, 1, 1)) <= as_of]
    return (known or [sessions[0]]), baseline


@section("rehab_team")
def build_rp_rehab_team(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """リハ担当医・PT・OT・ST — therapy_type set from the sessions known when
    the plan is written (Issue #3261). generate_rehab_sessions
    (modules/procedure/engine.py) currently only produces "PT" — this renders
    whatever therapy types are actually present rather than implying
    multi-disciplinary coverage that doesn't exist (design spec §3e / §4
    out-of-scope note). The named therapist is the roster therapist recorded
    on the sessions (``RehabSession.therapist_id``, Issue #3319)."""
    facts: list[str] = []
    lang = ctx.target_lang
    known, _ = _rp_sessions_known(ctx)
    therapy_types = sorted({str(_o(s, "therapy_type", "") or "") for s in known if _o(s, "therapy_type", "")})
    if not therapy_types:
        return (t("fallback.rp_team_fallback", lang)), facts
    facts.append("ctx.rehab_sessions@authored")
    joined = t("list_sep.serial", lang).join(_label("rp_therapy_type", tt, lang, fallback=tt) for tt in therapy_types)
    # The therapists who delivered the sessions known when the plan is
    # written (Issue #3319), in order of first session; "not yet assigned"
    # only when no known session records one (the narrative never invents a
    # name).
    names: list[str] = []
    for s in known:
        name = _resolve_staff_name(str(_o(s, "therapist_id", "") or ""), ctx.roster_map)
        if name and name not in names:
            names.append(name)
    therapist_note = (
        t("rp_note.therapist_named", lang, names=t("list_sep.serial", lang).join(names))
        if names
        else t("fallback.rp_therapist_fallback", lang)
    )
    return t("rp_note.rehab_team_line", lang, disciplines=joined, therapist_note=therapist_note), facts


@section("functional_status")
def build_rp_functional_status(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """機能評価 — the evaluation in force when the plan is written (Issue
    #3261): its date, patient_participation and pain_score. No functional
    progress: progress is judged against this evaluation later."""
    facts: list[str] = []
    lang = ctx.target_lang
    _, baseline = _rp_sessions_known(ctx)
    if baseline is None:
        return (t("fallback.rp_functional_fallback", lang)), facts
    facts.append("ctx.rehab_sessions@authored")
    participation = str(_o(baseline, "patient_participation", "") or "")
    pain = _o(baseline, "pain_score", None)
    participation_label = _label("rp_participation", participation, lang, fallback=participation)
    pain_text = f"{pain}/10" if pain is not None else t("section_none.pain_not_assessed", lang)
    return (
        t(
            "rp_note.functional_status_line",
            lang,
            date=_o(baseline, "session_datetime", datetime(1970, 1, 1)).date().isoformat(),
            participation=participation_label,
            pain=pain_text,
        ),
        facts,
    )


@section("basic_movement")
def build_rp_basic_movement(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """基本動作 — day_post_op of the session in force when the plan is written
    (Issue #3261) から phase (early/mid/late) を再導出。
    generate_rehab_sessions (modules/procedure/engine.py) が内部で使う閾値
    (<=3 early, <=14 mid, else late) と同一 — RehabSession に phase フィールド
    is absent, so recalculation is required. RehabSession.activities raw English
    text is not used (per design spec §4)。"""
    facts: list[str] = []
    lang = ctx.target_lang
    _, baseline = _rp_sessions_known(ctx)
    if baseline is None:
        return (t("fallback.rp_movement_fallback", lang)), facts
    facts.append("ctx.rehab_sessions@authored")
    day_post_op = _o(baseline, "day_post_op", 0) or 0
    if day_post_op <= 3:
        phase = "early"
    elif day_post_op <= 14:
        phase = "mid"
    else:
        phase = "late"
    return _label("rp_phase", phase, lang), facts


@section("session_frequency")
def build_rp_session_frequency(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """実施頻度・1回あたりの時間・開始日 — planned values (Issue #3261): one
    session a day (generate_rehab_sessions schedules at most one per day),
    the session length and the start date. Neither the number of sessions nor
    the last session date is known when the plan is written; the expected
    end is the discharge_estimate section."""
    facts: list[str] = []
    lang = ctx.target_lang
    known, baseline = _rp_sessions_known(ctx)
    if baseline is None:
        return (t("fallback.rp_frequency_fallback", lang)), facts
    facts.append("ctx.rehab_sessions@authored")
    start = _o(known[0], "session_datetime", datetime(1970, 1, 1))
    duration = _o(baseline, "duration_minutes", 0) or 0
    return (
        t("rp_note.session_frequency_line", lang, start=start.date().isoformat(), duration=duration),
        facts,
    )


@section("explanation_consent")
def build_rp_explanation_consent(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """本人・家族への説明 — the plan is explained to the patient when it is
    written (別紙様式21), so the explanation is given on the authored date
    (Issue #3261). No authored time: the fixed "pending" phrase."""
    lang = ctx.target_lang
    as_of = getattr(ctx, "authored_datetime", None)
    if as_of is None:
        return t("fallback.rp_explanation_fallback", lang), []
    return t("rp_note.explanation_given_line", lang, date=as_of.date().isoformat()), ["ctx.authored_datetime"]


@section("discharge_estimate")
def build_rp_discharge_estimate(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """リハビリテーション終了の目安・時期 — _estimated_los_days を再利用
    (admission_care_plan の estimated_los と同じ target_los データ、
    リハ完了フレーミングの文言のみ異なる)。"""
    lang = ctx.target_lang
    los_days, facts = generator._estimated_los_days(ctx)
    if not los_days:
        return t("rp_note.discharge_estimate_undetermined", lang), facts
    return t("rp_note.discharge_estimate_line", lang, days=los_days), facts


@section("special_nutrition_management")
def build_acp_special_nutrition_management(
    generator: TemplateNarrativeGenerator, ctx: NarrativeContext
) -> tuple[str, list[str]]:
    """特別な栄養管理の必要性 — 有 (with the reasons) when the record shows a
    high malnutrition risk, a restricted-diet condition, nil by mouth or a
    swallowing-related diagnosis, else 無 (Issue #3553)."""
    lang = ctx.target_lang
    state = _nutrition_state(ctx)
    if not state.is_special:
        return t("fallback.acp_nutrition_no", lang), list(state.facts)
    reasons: list[str] = []
    if state.high_risk:
        reasons.append(t("ncp.special_reason_high_risk", lang))
    if state.restriction_keys:
        reasons.append(_restriction_text(state, lang))
    if state.npo:
        reasons.append(t("ncp.special_reason_npo", lang))
    if state.dysphagia_risk:
        reasons.append(t("ncp.special_reason_dysphagia", lang))
    return t("acp.special_nutrition_yes", lang, reasons=t("list_sep.serial", lang).join(reasons)), list(state.facts)


@section("dietitian")
def build_ncp_dietitian(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """担当管理栄養士名 — the roster dietitian assigned to the stay (the one the
    encounter's CareTeam lists, ``select_allied_staff_id``), else not yet
    assigned; no name is invented (Issue #3553)."""
    lang = ctx.target_lang
    pool = [sid for sid, staff in (ctx.roster_map or {}).items() if (staff or {}).get("role") == "dietitian"]
    staff_id = select_allied_staff_id(pool, "dietitian", str(_o(ctx.encounter, "encounter_id", "") or ""))
    name = _resolve_staff_name(staff_id, ctx.roster_map) if staff_id else ""
    if not name:
        return t("ncp.dietitian_unassigned", lang), []
    return t("ncp.dietitian_named", lang, name=name), ["ctx.roster_map"]


@section("nutrition_goals")
def build_ncp_nutrition_goals(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """栄養管理計画の目標 — keyed by the nutrition state: high malnutrition risk,
    nil by mouth, a restricted diet, overnutrition, else maintain (Issue #3553)."""
    lang = ctx.target_lang
    state = _nutrition_state(ctx)
    facts = list(state.facts)
    if state.high_risk:
        return t("ncp.goal_high_risk", lang), facts
    if state.npo:
        return t("ncp.goal_npo", lang), facts
    if state.restriction_keys:
        return t("ncp.goal_restriction", lang, conditions=_restriction_text(state, lang)), facts
    if state.overnutrition:
        return t("ncp.goal_overnutrition", lang), facts
    return t("fallback.ncp_goals_fallback", lang), facts


@section("dysphagia_diet")
def build_ncp_dysphagia_diet(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """嚥下調整食の必要性 — なし only with an oral diet and no swallowing-related
    diagnosis; the CIF holds no swallowing evaluation, so otherwise the need
    is stated as not yet evaluated (Issue #3553)."""
    lang = ctx.target_lang
    state = _nutrition_state(ctx)
    if state.dysphagia_risk:
        return t("ncp.dysphagia_pending", lang, reason=t("ncp.dysphagia_reason_swallowing", lang)), list(state.facts)
    if state.npo:
        return t("ncp.dysphagia_pending", lang, reason=t("ncp.dysphagia_reason_npo", lang)), list(state.facts)
    return t("fallback.ncp_dysphagia_none", lang), list(state.facts)


@section("discharge_evaluation")
def build_ncp_discharge_evaluation(
    generator: TemplateNarrativeGenerator, ctx: NarrativeContext
) -> tuple[str, list[str]]:
    """退院時及び終了時の総合的評価 — to be assessed at discharge, except for a
    stay that ended in death, where no evaluation is made (Issue #3553)."""
    lang = ctx.target_lang
    if is_death_encounter(ctx.encounter):
        return t("ncp.discharge_eval_death", lang), ["encounter.discharge_disposition"]
    return t("fallback.ncp_discharge_eval_fallback", lang), []


# Sections whose text is one fixed phrase (no patient data feeds them yet). The
# nutrition fields of the two care plans are derived from the record instead
# (``_nutrition_state``, Issue #3553).
_FIXED_PHRASE_SECTIONS: dict[str, str] = {
    "other_plans": "fallback.acp_other_plans",  # その他（看護計画・リハビリテーション等の計画）— fixed cross-reference
    "nutrition_counseling": "fallback.ncp_counseling_fallback",  # 栄養食事相談に関する事項
    "reassessment_timing": "fallback.ncp_reassessment_fallback",  # 栄養状態の再評価の時期
    "goals": "fallback.rp_goals_fallback",  # 本人の希望・家族の希望
    "policy": "fallback.rp_policy_fallback",  # リハビリテーション治療方針
}


def _fixed_phrase(key: str) -> SectionBuilder:
    def build(generator: Any, ctx: NarrativeContext) -> tuple[str, list[str]]:
        return t(key, ctx.target_lang), []

    return build


for _section_name, _phrase_key in _FIXED_PHRASE_SECTIONS.items():
    section(_section_name)(_fixed_phrase(_phrase_key))
