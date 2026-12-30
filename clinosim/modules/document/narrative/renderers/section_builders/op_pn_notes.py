"""OPERATIVE_NOTE (LOINC 11504-8) + PROCEDURE_NOTE (LOINC 28570-0)
section builders.

Extracted verbatim from ``template_generator.TemplateNarrativeGenerator``
as step C1d of the full-review Phase C renderer split (CRITICAL C1).
Behavior is byte-identical.

Each builder is a free-standing ``(generator, ctx) -> (text, facts)``
function. The class methods of the same name become thin delegators so
``renderers/composition_sections.py`` (which looks up
``generator._build_<section>`` by name) stays unchanged.

OP builders delegate to ``generator._primary_surgical_procedure`` and
``generator._resolve_procedure_display`` for the shared surgical-
procedure resolution logic that stays on the class. PN builders carry
their own ``_pn_resolve_procedure`` helper (also moved here).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from clinosim.codes import display as registry_display
from clinosim.codes import system_key_for
from clinosim.codes.procedures import (
    procedure_aftercare,
    procedure_default_body_site,
    procedure_is_emergent,
    specimen_label,
)
from clinosim.codes.snomed_concepts import PROCEDURE_UNSUCCESSFUL
from clinosim.countries import country_code
from clinosim.locale.i18n import t
from clinosim.locale.loader import load_narrative_labels
from clinosim.locale.loader import narrative_label as _label
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.clinical_course.complication_labels import complication_label
from clinosim.modules.document.narrative._localization import (
    _localize_op_approach,
    _localize_op_implant,
    _localize_proc_type,
    _op_approach_is_phrase,
)
from clinosim.modules.document.narrative._template_helpers import _resolve_staff_name
from clinosim.modules.document.narrative.renderers._shared_helpers import resolve_procedure_display
from clinosim.modules.document.narrative.renderers.section_builders._registry import section
from clinosim.modules.document.reference_data_loaders import load_death_course
from clinosim.timeutil import parse_iso_datetime
from clinosim.types.document import NarrativeContext

if TYPE_CHECKING:
    from clinosim.modules.document.narrative.template_generator import (
        TemplateNarrativeGenerator,
    )


# ─────────────────────────────────────────────────────────────────────
# OPERATIVE_NOTE (LOINC 11504-8) — surgical procedure note.
# ─────────────────────────────────────────────────────────────────────


@section("op_procedure_name")
def build_op_procedure_name(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """術式名 — procedure code display + K/CPT code + approach modifier."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.procedure_not_documented", lang), []
    facts = ["ctx.procedures"]
    name = generator._resolve_procedure_display(proc, lang)
    code = _o(proc, "procedure_code", "") or _o(proc, "procedure_code_jp", "") or _o(proc, "procedure_code_us", "")
    approach_raw = str(_o(proc, "approach", "") or "").lower()
    approach = _localize_op_approach(approach_raw, lang)
    duration = _o(proc, "duration_minutes", 0) or 0
    head = t("op_note.procedure_head", lang, name=name)
    approach_part = t("op_note.procedure_approach_paren", lang, approach=approach) if approach else ""
    code_part = t("op_note.procedure_code_paren", lang, code=code) if code else ""
    duration_part = t("op_note.procedure_duration_suffix", lang, duration=duration) if duration else ""
    return f"{head}{approach_part}{code_part}{duration_part}", facts


@section("op_anesthesia")
def build_op_anesthesia(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """麻酔法 — anesthesia type + ASA class + anesthesiologist."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.anesthesia_not_documented", lang), []
    facts = ["ctx.procedures"]
    atype = str(_o(proc, "anesthesia_type", "") or "").lower()
    # ``_OP_ANESTHESIA_JA/EN`` moved to
    # ``narrative_labels.yaml::op_anesthesia_type`` (Phase 1d-24).
    anes_label = _label("op_anesthesia_type", atype, lang, fallback=atype or t("op_note.anes_no_record", lang))
    asa = _o(proc, "asa_class", 0) or 0
    anes_id = _o(proc, "anesthesiologist_id", "") or ""
    anes_name = _resolve_staff_name(anes_id, ctx.roster_map) if anes_id else ""
    head = t("op_note.anesthesia_head", lang, label=anes_label)
    asa_part = t("op_note.anesthesia_asa_suffix", lang, asa=asa) if asa else ""
    anes_part = t("op_note.anesthesia_anesthesiologist_suffix", lang, name=anes_name) if anes_name else ""
    return f"{head}{asa_part}{anes_part}", facts


@section("op_surgeon")
def build_op_surgeon(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """執刀医・助手 — primary surgeon + assistant list (name-resolved)."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.surgeon_not_documented", lang), []
    facts = ["ctx.procedures"]
    surgeon_id = _o(proc, "primary_surgeon_id", "") or ""
    surgeon_name = _resolve_staff_name(surgeon_id, ctx.roster_map) if surgeon_id else ""
    assistant_ids = list(_o(proc, "assistant_ids", []) or [])
    assistant_names = [_resolve_staff_name(a, ctx.roster_map) for a in assistant_ids if a]
    sep = t("list_sep.serial", lang)
    surgeon_part = (
        t("op_note.surgeon_line", lang, surgeon=surgeon_name) if surgeon_name else t("op_note.surgeon_none", lang)
    )
    # Issue #3549: assistants are stated only when the record has some; an empty
    # list means none recorded, not that there were none.
    assist_part = t("op_note.assistants_suffix", lang, list=sep.join(assistant_names)) if assistant_names else ""
    return f"{surgeon_part}{assist_part}", facts


def _encounter_operative_diagnoses(ctx: NarrativeContext) -> tuple[str, str]:
    """``(pre-operative, post-operative)`` diagnosis text taken from the
    encounter's diagnosis record: the admission diagnosis before the operation,
    the discharge diagnosis after it, each as "name (code)". ``("", "")`` when
    the stay records no diagnosis."""
    from clinosim.modules.document.narrative.renderers._shared_helpers import diagnosis_coded, patient_problem_codes

    lang = ctx.target_lang
    country = country_code(ctx.locale)
    sex = str(_o(ctx.patient, "sex", "") or "") if ctx.patient is not None else ""

    def render(code: str) -> str:
        emitted, display = diagnosis_coded(code, country, lang, sex, patient_problem_codes(ctx))
        return (
            t("list_item.inline_dx_with_code", lang, display=display, code=emitted) if display != emitted else emitted
        )

    for dx in ctx.diagnoses or []:
        adm = str(_o(dx, "admission_diagnosis_code", "") or "")
        dis = str(_o(dx, "discharge_diagnosis_code", "") or "")
        pre = adm or dis
        if pre:
            return render(pre), render(dis) if dis else ""
    return "", ""


def _prior_same_procedure_text(ctx: NarrativeContext, proc: Any, lang: str) -> str:
    """The line naming the patient's earlier procedure of the same type (Issue
    #3549): a repeat PCI refers to the stent placed before, with its date. Taken
    from the procedures of the patient's other encounters (``ctx.prior_procedures``)
    and of this record; "" when the patient has no earlier one."""
    ptype = str(_o(proc, "procedure_type", "") or "")
    start = parse_iso_datetime(_o(proc, "start_datetime", None), lenient=True)
    if not ptype or start is None:
        return ""
    own_id = str(_o(proc, "procedure_id", "") or "")
    earlier: list[tuple[datetime, Any]] = []
    for cand in [*(ctx.prior_procedures or []), *(ctx.procedures or [])]:
        if str(_o(cand, "procedure_type", "") or "") != ptype or str(_o(cand, "procedure_id", "") or "") == own_id:
            continue
        when = parse_iso_datetime(_o(cand, "start_datetime", None), lenient=True)
        if when is not None and when.replace(tzinfo=None) < start.replace(tzinfo=None):
            earlier.append((when, cand))
    if not earlier:
        return ""
    when, cand = max(earlier, key=lambda x: x[0])
    date = when.strftime("%Y-%m-%d")
    implants = [_localize_op_implant(str(x), lang) for x in (_o(cand, "implants_used", []) or []) if x]
    if implants:
        return t("op_note.findings_prior_implant", lang, implant=t("list_sep.serial", lang).join(implants), date=date)
    return t("op_note.findings_prior_procedure", lang, name=resolve_procedure_display(cand, lang), date=date)


def _site_label(code: str, lang: str) -> str:
    """Name of a recorded site (SNOMED CT code) in ``lang``: the clinician
    wording of ``procedure_site_name``, else the registry display; "" when
    neither resolves (never the raw code; Issue #3549)."""
    if not code:
        return ""
    named = _label("procedure_site_name", code, lang, fallback="")
    if named:
        return str(named)
    shown = snomed_text(code, lang)
    return shown if shown and shown != code else ""


def _side_label(proc: Any, lang: str) -> str:
    """The recorded side of a paired-site procedure in ``lang``, "" when none."""
    side = str(_o(proc, "laterality", "") or "")
    return str(_label("procedure_side", side, lang, fallback="")) if side else ""


def _urgency_key(ctx: NarrativeContext) -> str:
    """``emergency`` / ``urgent`` / ``elective`` from the encounter's priority
    (Issue #3549), "" when it records none (routine or unset)."""
    raw = _o(ctx.encounter, "priority", "") or ""
    code = str(_o(raw, "value", raw) or "").split(".")[-1].upper()
    return {"EM": "emergency", "UR": "urgent", "EL": "elective"}.get(code, "")


@section("op_findings")
def build_op_findings(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """術中所見 — body site + preop/postop diagnosis + intraop complications."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.findings_not_documented", lang), []
    facts = ["ctx.procedures"]
    body_site_code = _o(proc, "body_site_code", "") or ""
    # snomed-ct is the canonical system key (loader.py). Lookup returns
    # the code string itself when unresolved — treat that as "no display"
    # so we never leak raw SNOMED numeric codes into the narrative.
    body_site_disp = snomed_text(body_site_code, lang) if body_site_code else ""
    body_site = body_site_disp if body_site_disp and body_site_disp != body_site_code else ""
    preop = _o(proc, "preop_diagnosis", "") or ""
    postop = _o(proc, "postop_diagnosis", "") or ""
    intraop = list(_o(proc, "intraop_complications", []) or [])
    # Phase 1c-6 (Category K, 2026-09-23): preop / postop diagnosis
    # are stamped with the disease_id slug (hip_fracture /
    # acute_cholecystitis / …) and intraop_complications are
    # complication slugs — route through ``complication_label``
    # so JA reads 「術前診断：大腿骨近位部骨折」 rather than
    # 「術前診断：hip_fracture」.
    preop_disp = complication_label(preop, lang) if preop else ""
    postop_disp = complication_label(postop, lang) if postop else ""
    if not preop_disp:
        # Issue #3472: a procedure recorded by an isolated rule or at the
        # bedside carries no diagnosis; the stay's own diagnoses stand in.
        fb_pre, fb_post = _encounter_operative_diagnoses(ctx)
        if fb_pre:
            preop_disp = fb_pre
            postop_disp = postop_disp or fb_post
            facts.append("ctx.diagnoses")
    intraop_disp = [complication_label(str(c), lang) for c in intraop]
    parts = []
    if body_site:
        parts.append(t("op_note.findings_line", lang, body_site=body_site))
    # Issue #3549: the side, and for a PCI the treated vessel and access site,
    # are stated only when the record has them.
    side = _side_label(proc, lang)
    if side:
        parts.append(t("op_note.findings_laterality", lang, side=side))
        facts.append("ctx.procedures.laterality")
    vessel = _site_label(str(_o(proc, "target_vessel", "") or ""), lang)
    if vessel:
        parts.append(t("op_note.findings_target_vessel", lang, vessel=vessel))
        facts.append("ctx.procedures.target_vessel")
    access = _site_label(str(_o(proc, "access_site", "") or ""), lang)
    if access:
        parts.append(t("op_note.findings_access_site", lang, access=access))
        facts.append("ctx.procedures.access_site")
    prior = _prior_same_procedure_text(ctx, proc, lang)
    if prior:
        parts.append(prior)
        facts.append("ctx.prior_procedures")
    if preop_disp:
        parts.append(t("op_note.findings_preop", lang, dx=preop_disp))
    else:
        parts.append(t("op_note.indication_not_documented", lang))
    if postop_disp and postop_disp != preop_disp:
        parts.append(t("op_note.findings_postop", lang, dx=postop_disp))
    if intraop_disp:
        sep = t("list_sep.serial", lang)
        parts.append(t("op_note.findings_intraop", lang, list=sep.join(intraop_disp)))
    else:
        parts.append(t("op_note.findings_intraop_none", lang))
    chunk_sep = t("list_sep.slash", lang)
    return chunk_sep.join(parts) if parts else t("op_note.findings_none_default", lang), facts


@section("op_course")
def build_op_course(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """手術経過 — approach + duration + outcome + timing narrative."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.course_not_documented", lang), []
    facts = ["ctx.procedures"]
    approach_raw = str(_o(proc, "approach", "") or "").lower()
    approach = _localize_op_approach(approach_raw, lang)
    duration = _o(proc, "duration_minutes", 0) or 0
    outcome_code = str(_o(proc, "outcome_code", "") or "")
    # ``_OP_OUTCOME_JA/EN`` moved to
    # ``narrative_labels.yaml::op_outcome_code`` (Phase 1d-24).
    outcome = _label("op_outcome_code", outcome_code, lang, fallback="") if outcome_code else ""
    start_dt = _o(proc, "start_datetime", None)
    end_dt = _o(proc, "end_datetime", None)
    approach_part = ""
    if approach:
        # Issue #3284: an approach entry marked ``phrase`` in
        # narrative_op_approach.yaml is a whole description ("medial
        # parapatellar approach", 「3ポート法」) that takes no "approach" /
        # 「アプローチ」 suffix; a single token ("laparoscopic") does.
        key = (
            "op_note.course_approach_part_bare"
            if _op_approach_is_phrase(approach_raw)
            else "op_note.course_approach_part"
        )
        approach_part = t(key, lang, approach=approach)
    time_part = ""
    if isinstance(start_dt, datetime) and isinstance(end_dt, datetime):
        time_part = t(
            "op_note.course_time_part",
            lang,
            start=start_dt.strftime("%H:%M"),
            end=end_dt.strftime("%H:%M"),
        )
    duration_part = t("op_note.course_duration_part", lang, duration=duration) if duration else ""
    outcome_part = t("op_note.course_outcome_part", lang, outcome=outcome) if outcome else ""
    urgency = _urgency_key(ctx)
    urgency_part = t(f"op_note.course_urgency_{urgency}", lang) if urgency else ""
    return (
        t(
            "op_note.course_head",
            lang,
            urgency_part=urgency_part,
            approach_part=approach_part,
            time_part=time_part,
            duration_part=duration_part,
            outcome_part=outcome_part,
        ),
        facts,
    )


@section("op_specimens")
def build_op_specimens(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """摘出臓器・組織 — specimens_sent list."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.specimens_not_documented", lang), []
    facts = ["ctx.procedures"]
    specimens = _specimen_labels(proc, lang)
    if not specimens:
        return t("op_note.specimens_none", lang), facts
    sep = t("list_sep.serial", lang)
    return t("op_note.specimens_line", lang, list=sep.join(specimens)), facts


def _specimen_labels(proc: Any, lang: str) -> list[str]:
    """Labels, in ``lang``, of the specimens a procedure sent to pathology
    (``specimens_sent`` keys, Issue #3284)."""
    return [specimen_label(str(s), lang) for s in (_o(proc, "specimens_sent", []) or []) if s]


@section("op_blood_loss")
def build_op_blood_loss(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """出血量・輸血 — estimated_blood_loss_ml + transfusion note."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.blood_loss_not_documented", lang), []
    facts = ["ctx.procedures"]
    ebl = _o(proc, "estimated_blood_loss_ml", None)
    # Transfusion inference: check ctx.procedures for a blood_transfusion
    # ProcedureRecord in the same encounter (K920 / procedure_type
    # "blood_transfusion" from clinosim.modules.procedure.engine).
    enc_id = _o(ctx.encounter, "encounter_id", "") or ""
    transfused = any(
        (_o(p, "encounter_id", "") == enc_id and str(_o(p, "procedure_type", "") or "").lower() == "blood_transfusion")
        for p in (ctx.procedures or [])
    )
    if ebl is None:
        # Issue #3257: blood loss is recorded only where it is modelled. Issue
        # #3549: with no estimate there is no basis to deny a transfusion, so
        # only a recorded transfusion is stated.
        transfusion_part = t("op_note.blood_loss_transfusion_yes", lang) if transfused else ""
        return t("op_note.blood_loss_not_recorded_line", lang, transfusion_part=transfusion_part), facts
    transfusion_part = t(
        "op_note.blood_loss_transfusion_yes" if transfused else "op_note.blood_loss_transfusion_no",
        lang,
    )
    return t("op_note.blood_loss_line", lang, ebl=ebl, transfusion_part=transfusion_part), facts


@section("op_equipment")
def build_op_equipment(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """使用機器・材料 — implants_used list."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.equipment_not_documented", lang), []
    facts = ["ctx.procedures"]
    implants = [str(x) for x in (_o(proc, "implants_used", []) or []) if x]
    if not implants:
        return (t("op_note.implants_none", lang)), facts
    # Route each implant name through the
    # `narrative_op_implants.yaml` translation table. Case-
    # insensitive lookup on the full string; unmapped names pass
    # through unchanged. Only JA has a translation table today,
    # so `_localize_op_implant(x, "en")` returns `x` verbatim
    # — dropping the outer `lang == "ja"` guard is a no-op and
    # keeps the callsite lang-agnostic.
    implants = [_localize_op_implant(x, lang) for x in implants]
    sep = t("list_sep.serial", lang)
    return t("op_note.equipment_head", lang, list=sep.join(implants)), facts


@section("op_postop_plan")
def build_op_postop_plan(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """術後方針 — recovery destination + the procedure's aftercare.

    Issue #3257: the destination is where the patient was when the procedure
    ended (ICU or ward), not inferred from complications; the monitoring
    sentence is the catalog aftercare of the procedure type (access site
    after PCI, wound after open surgery)."""
    lang = ctx.target_lang
    proc = generator._primary_surgical_procedure(ctx)
    if proc is None:
        return t("op_note.postop_plan_not_documented", lang), []
    facts = ["ctx.procedures", "ctx.icu_transferred_day"]
    in_icu = _is_in_icu_at(ctx, _o(proc, "end_datetime", None) or _o(proc, "start_datetime", None))
    dest = t("op_note.postop_dest_icu" if in_icu else "op_note.postop_dest_ward", lang)
    return t("op_note.postop_plan_line", lang, dest=dest, monitor=_aftercare_text(proc, lang)), facts


def _is_in_icu_at(ctx: NarrativeContext, when: Any) -> bool:
    """Whether the patient was in the ICU at ``when``: an ICU encounter, or a
    stay transferred to the ICU on or before that time. The ICU period starts
    ``icu_transferred_day`` days after admission and lasts to the step-down
    (``icu_discharge_day``) or discharge, the interval FHIR
    ``Encounter.classHistory`` gives it. A transfer with no recorded day counts
    for the whole stay."""
    enc_type_raw = _o(ctx.encounter, "encounter_type", None)
    if str(_o(enc_type_raw, "value", enc_type_raw) or "").lower() == "icu":
        return True
    if not getattr(ctx, "icu_transferred", False):
        return False
    day = getattr(ctx, "icu_transferred_day", -1)
    admitted = parse_iso_datetime(_o(ctx.encounter, "admission_datetime", None), lenient=True)
    at = parse_iso_datetime(when, lenient=True)
    if not isinstance(day, int) or day < 0 or admitted is None or at is None:
        return True
    if at < admitted + timedelta(days=day):
        return False
    out = getattr(ctx, "icu_discharge_day", -1)
    return not (isinstance(out, int) and out > day and at >= admitted + timedelta(days=out))


def _aftercare_text(proc: Any, lang: str) -> str:
    """The aftercare sentence of a procedure: ``procedure_aftercare.<category>``
    for the catalog category of its type, else the ``general`` one."""
    category = procedure_aftercare(str(_o(proc, "procedure_type", "") or ""))
    return (t(f"procedure_aftercare.{category}", lang) if category else "") or t("procedure_aftercare.general", lang)


# ─────────────────────────────────────────────────────────────────────
# PROCEDURE_NOTE (LOINC 28570-0) — bedside / minor-procedure note.
#
# Each builder resolves the ProcedureRecord identified by
# ``ctx.related_procedure_id`` (populated per-stub by
# ``NarrativePass.run``) out of ``ctx.procedures`` and renders one
# section of the note. When the procedure is missing (defensive
# fallback — should never happen because the enricher only creates a
# stub when a matching ProcedureRecord exists) the builders emit a
# short "記録なし" / "not documented" line rather than raising, so a
# single stale narrative version never blocks the whole pipeline.
# ─────────────────────────────────────────────────────────────────────


def _pn_resolve_procedure(ctx: NarrativeContext) -> tuple[Any | None, list[str]]:
    """Locate the ProcedureRecord this stub describes."""
    proc_id = str(getattr(ctx, "related_procedure_id", "") or "")
    if not proc_id:
        return None, []
    for proc in ctx.procedures or []:
        if str(_o(proc, "procedure_id", "") or "") == proc_id:
            return proc, [f"ctx.procedures[{proc_id}]"]
    return None, []


@section("pn_procedure_name")
def build_pn_procedure_name(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """処置名 / Procedure name — resolved from procedure_code."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.procedure_not_documented", lang), facts
    code_jp = str(_o(proc, "procedure_code_jp", "") or "")
    code_us = str(_o(proc, "procedure_code_us", "") or "")
    code = str(_o(proc, "procedure_code", "") or "")
    # The procedure code system is the country profile's: the procedure carries
    # one slot per code system (``code_jp`` for K-codes / 診療報酬点数コード,
    # ``code_us`` for CPT); the slot of the country's system is used, and the
    # base ``code`` field when that slot is empty or the system has no slot.
    country_system = system_key_for("procedure", ctx.locale)
    primary_code = {"k-codes": code_jp, "cpt": code_us}.get(country_system, "")
    if primary_code:
        system_key = country_system
    else:
        primary_code = code
        system_key = "k-codes"
    display = registry_display(system_key, primary_code, lang) or primary_code or ""
    proc_type = str(_o(proc, "procedure_type", "") or "")
    # Phase 1c-6 (2026-09-23): localize the procedure_type slug
    # (urinary_catheter / central_line / intubation / …) via the
    # bedside-procedures SoT so JA emits 「術式区分: 尿道カテーテル
    # 挿入」 rather than 「術式区分: urinary_catheter」.
    proc_type_display = _localize_proc_type(proc_type, lang) if proc_type else ""
    facts.append("ctx.procedures.procedure_code")
    core = t("proc_note.procedure_head", lang, display=display)
    if primary_code:
        core += t("proc_note.procedure_code_paren", lang, code=primary_code)
    if proc_type_display:
        core += t("proc_note.procedure_type_suffix", lang, ptype=proc_type_display)
    # The site is named only when the record holds one: the type-level body
    # site (an organ system such as the cardiovascular system) is not an
    # insertion site, so a central line without a recorded vein names none.
    site_code = str(_o(proc, "body_site_code", "") or "")
    if site_code and site_code != procedure_default_body_site(proc_type):
        site = _site_label(site_code, lang)
        if site:
            side = _side_label(proc, lang)
            if side:
                site = t("proc_note.site_with_side", lang, site=site, side=side)
                facts.append("ctx.procedures.laterality")
            core += t("proc_note.site_suffix", lang, site=site)
            facts.append("ctx.procedures.body_site_code")
    return core + t("list_sep.period", lang), facts


def _consciousness_at(ctx: NarrativeContext, when: Any) -> str:
    """AVPU level of the last vital reading at or before ``when`` ("" when the
    record has none, or no start time)."""
    start = parse_iso_datetime(when) if when else None
    if start is None:
        return ""
    best: tuple[datetime, str] | None = None
    for v in ctx.vitals or []:
        ts = parse_iso_datetime(_o(v, "recorded_datetime", None))
        level = str(_o(v, "consciousness_level", "") or "")
        if ts is None or ts > start or not level:
            continue
        if best is None or ts >= best[0]:
            best = (ts, level)
    return best[1] if best else ""


@section("pn_consent")
def build_pn_consent(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """インフォームド・コンセント / Consent, worded from the record (Issue #3550).

    clinosim does not model per-Procedure consent artefacts, so the standard
    written-consent line is kept only for an alert patient in a non-emergency
    procedure. An emergency (the encounter priority, or a procedure the catalog
    marks emergent such as intubation) is stated as implied consent, and a
    patient whose last charted consciousness before the procedure was reduced
    (V / P / U) is stated as unable to consent.
    """
    proc, facts = _pn_resolve_procedure(ctx)
    lang = ctx.target_lang
    emergent = _urgency_key(ctx) == "emergency" or (
        proc is not None and procedure_is_emergent(str(_o(proc, "procedure_type", "") or ""))
    )
    level = _consciousness_at(ctx, _o(proc, "start_datetime", None)) if proc is not None else ""
    reduced = level in ("V", "P", "U")
    if level:
        facts.append("ctx.vitals.consciousness_level")
    if emergent and reduced:
        key = "consent_emergency_reduced"
    elif emergent:
        key = "consent_emergency"
    elif reduced:
        key = "consent_reduced"
    else:
        key = "consent_line"
    text = t(f"proc_note.{key}", lang)
    # Issue #3551: an intubation of a not-for-resuscitation patient states the status
    # and that the ventilation is a time-limited trial (the status does not decline it).
    if (
        proc is not None
        and str(_o(proc, "procedure_type", "") or "") == "intubation"
        and ctx.code_status in load_death_course().not_for_resuscitation_codes
    ):
        text = f"{text}{t('proc_note.consent_code_status', lang)}"
        facts.append("ctx.code_status")
    return text, facts


@section("pn_performer")
def build_pn_performer(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """実施者 / Performer — from ProcedureRecord.primary_surgeon_id."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.operator_not_documented", lang), facts
    performer_id = str(_o(proc, "primary_surgeon_id", "") or "")
    assistant_ids = list(_o(proc, "assistant_ids", []) or [])
    anesth_id = str(_o(proc, "anesthesiologist_id", "") or "")

    # Roster lookup — if the pass populated ``ctx.roster_map`` we can
    # substitute the raw id with a full name; otherwise the raw id
    # goes through and downstream roster localizers may still
    # rewrite it (feedback: staff-id leak was already fixed for
    # Composition, this keeps parity).
    def _localise(raw_id: str) -> str:
        entry = (ctx.roster_map or {}).get(raw_id) if raw_id else None
        if entry:
            name = str(_o(entry, "name", "") or _o(entry, "display", "") or raw_id)
            return t("proc_note.performer_role_suffix", lang, name=name)
        return raw_id

    performer = _localise(performer_id)
    assistants = [_localise(a) for a in assistant_ids if a]
    anesth = _localise(anesth_id) if anesth_id else ""
    facts.extend(["ctx.procedures.primary_surgeon_id"])
    parts = [
        t("proc_note.performer_head", lang, performer=performer) if performer else t("proc_note.performer_none", lang)
    ]
    if assistants:
        # Assistants join uses ", " for both locales in the source
        # (JA also used ", " inline). Preserve that.
        parts.append(t("proc_note.performer_assistants", lang, list=", ".join(assistants)))
    if anesth:
        parts.append(t("proc_note.performer_anesth", lang, name=anesth))
    return t("list_sep.period_space", lang).join(parts) + t("list_sep.period", lang), facts


@section("pn_analgesia")
def build_pn_analgesia(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """麻酔・鎮静 / Analgesia — from ProcedureRecord.anesthesia_type."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.analgesia_not_documented", lang), facts
    anesth = str(_o(proc, "anesthesia_type", "") or "").strip().lower()
    facts.append("ctx.procedures.anesthesia_type")
    # Issue #3257: "none" is a procedure done without anesthesia; an empty
    # or unlabelled type is not recorded (never assumed to be local).
    if anesth == "none":
        return t("proc_note.analgesia_none", lang), facts
    if anesth not in (load_narrative_labels().get("pn_analgesia_type") or {}):
        return t("proc_note.analgesia_not_documented", lang), facts
    return t("proc_note.analgesia_line", lang, method=_label("pn_analgesia_type", anesth, lang)), facts


@section("pn_course")
def build_pn_course(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """処置経過 / Procedure course — from duration + approach + outcome."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.course_not_documented", lang), facts
    duration = int(_o(proc, "duration_minutes", 0) or 0)
    approach = str(_o(proc, "approach", "") or "")
    outcome_code = str(_o(proc, "outcome_code", "") or "")
    # SNOMED outcome codes 385669000 / 385670004 / 385671000 moved
    # to ``narrative_labels.yaml::pn_outcome_code`` (Phase 1d-25).
    # Missing / unknown code falls back to the "planned completion"
    # phrase (still language-agnostic via the same YAML).
    # No outcome recorded: state none (nothing is claimed about completion).
    outcome = _label("pn_outcome_code", outcome_code, lang, fallback="") if outcome_code else ""
    facts.extend(["ctx.procedures.duration_minutes", "ctx.procedures.outcome_code"])
    core = t("proc_note.course_duration_head", lang, duration=duration)
    if approach:
        core += t("proc_note.course_approach_part", lang, approach=approach)
    if outcome:
        core += t("proc_note.course_outcome_suffix", lang, outcome=outcome)
    return core, facts


@section("pn_complications")
def build_pn_complications(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """合併症の有無 / Complications — from intraop_complications + complication_codes."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.complications_not_documented", lang), facts
    intraop = [str(x) for x in (_o(proc, "intraop_complications", []) or []) if x]
    codes = [str(x) for x in (_o(proc, "complication_codes", []) or []) if x]
    facts.append("ctx.procedures.intraop_complications")
    if intraop or codes:
        code_display = []
        for c in codes:
            disp = snomed_text(c, lang)
            if disp:  # a complication with no wording is not listed as a bare code
                code_display.append(t("list_item.inline_dx_with_code", lang, display=disp, code=c))
        all_items = intraop + code_display
        # Complications use "; " in EN (semicolon-space) not "; ".
        # Reuse list_sep.semicolon which is 「、」 / 「; 」.
        sep = t("list_sep.semicolon", lang)
        joined = sep.join(all_items)
        return t("proc_note.complications_present", lang, list=joined), facts
    return t("proc_note.complications_none", lang), facts


@section("pn_specimens")
def build_pn_specimens(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """検体の有無 / Specimens — from ProcedureRecord.specimens_sent."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.specimens_not_documented", lang), facts
    specimens = _specimen_labels(proc, lang)
    facts.append("ctx.procedures.specimens_sent")
    if specimens:
        sep = t("list_sep.serial", lang)
        joined = sep.join(specimens)
        return t("proc_note.specimens_present", lang, list=joined), facts
    return t("proc_note.specimens_none", lang), facts


@section("pn_postop_plan")
def build_pn_postop_plan(generator: TemplateNarrativeGenerator, ctx: NarrativeContext) -> tuple[str, list[str]]:
    """術後方針 / Post-procedure plan — the procedure's aftercare.

    An unsuccessful procedure gets the escalation-of-care plan; otherwise the
    plan is the catalog aftercare of the procedure type (Issue #3257: catheter
    care after a urinary catheter, tube position after intubation), never one
    puncture-site / follow-up-imaging boilerplate for every procedure."""
    lang = ctx.target_lang
    proc, facts = _pn_resolve_procedure(ctx)
    if proc is None:
        return t("proc_note.postop_plan_not_documented", lang), facts
    outcome_code = str(_o(proc, "outcome_code", "") or "")
    facts.extend(["ctx.procedures.outcome_code", "ctx.procedures.procedure_type"])
    if outcome_code == PROCEDURE_UNSUCCESSFUL:
        return t("proc_note.postop_unsuccessful", lang), facts
    return t("proc_note.postop_plan_line", lang, plan=_aftercare_text(proc, lang)), facts
