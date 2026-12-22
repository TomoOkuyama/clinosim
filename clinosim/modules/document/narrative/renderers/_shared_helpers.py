"""Shared leaf helpers — small, cohesive utilities used across section
builders that make no self-recursive dispatch back to the class.

Extracted from ``template_generator.TemplateNarrativeGenerator`` as step
C1s of the full-review Phase C renderer split (CRITICAL C1). Behavior is
byte-identical — the four class methods are now thin delegators.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any

from clinosim.codes.icd10 import condition_label, icd10_display
from clinosim.codes.procedures import catalog_procedure_types, procedure_code_display, procedure_type_display
from clinosim.codes.snomed_concepts import SURGICAL_PROCEDURE
from clinosim.countries import country_code
from clinosim.locale.i18n import t
from clinosim.locale.loader import map_diagnosis_code
from clinosim.locale.loader import narrative_label as _label
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.document.narrative._as_of import procedures_after, procedures_started_by
from clinosim.modules.population.condition_mutex import without_redundant_uncomplicated_diabetes
from clinosim.timeutil import parse_iso_datetime

if TYPE_CHECKING:
    from clinosim.types.document import NarrativeContext


def pydantic_day_findings_to_dict(day_findings: Any) -> dict[str, Any]:
    """Convert a Pydantic PhysicalExamDayFindings to a plain dict."""
    if isinstance(day_findings, dict):
        return day_findings
    result: dict[str, Any] = {}
    for sys_key in ("general", "cardiovascular", "respiratory", "abdominal", "neurological", "psychiatric"):
        val = _o(day_findings, sys_key, None)
        if val is not None:
            if isinstance(val, str):
                result[sys_key] = val
            else:
                result[sys_key] = {
                    "mild": _o(val, "mild", ""),
                    "moderate": _o(val, "moderate", ""),
                    "severe": _o(val, "severe", ""),
                    "all": _o(val, "all", None),
                }
    return result


# Head-to-toe order of the exam systems. ``umbilicus`` / ``hips`` appear only
# in the newborn exam set (Issue #3260); ``head`` / ``skin`` / ``musculoskeletal``
# / ``extremities`` in the newborn set and the disease exams (Issue #3245).
PHYSICAL_EXAM_SYSTEMS: tuple[str, ...] = (
    "general",
    "head",
    "skin",
    "cardiovascular",
    "respiratory",
    "abdominal",
    "obstetric",
    "musculoskeletal",
    "extremities",
    "umbilicus",
    "hips",
    "neurological",
    "psychiatric",
)
"""The body systems of a physical exam findings dict, in written order."""


def select_exam_text(entry: Any, severity: str) -> str:
    """The finding of one body system for ``severity``: a plain string as is;
    of a per-severity dict the "all" text, else the severity's, else the
    moderate, mild or severe text; ``""`` when none."""
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return (
            entry.get("all")
            or entry.get(severity)
            or entry.get("moderate")
            or entry.get("mild")
            or entry.get("severe")
            or ""
        )
    return ""


def format_physical_exam(phys_exam: dict[str, Any], severity: str, lang: str) -> str:
    """Format a physical exam findings dict to a single text string.

    Picks the most appropriate severity level per system:
      - prefer "all" (severity-agnostic) if present
      - else pick severity-matched text (mild/moderate/severe)
      - else pick any non-empty text
    """
    if not phys_exam:
        return ""

    parts = []
    for sys_key in PHYSICAL_EXAM_SYSTEMS:
        entry = phys_exam.get(sys_key)
        if entry is None:
            continue
        text = select_exam_text(entry, severity)
        if text:
            label = _label("body_system", sys_key, lang, fallback=sys_key)
            parts.append(f"{label}: {text}")

    # A system text that already ends with a terminator must not get a second
    # one from the join; the last item keeps its own ending as callers append
    # further clauses (Issue #3410).
    period = t("list_sep.period", lang)
    parts = [p.removesuffix(period) for p in parts[:-1]] + parts[-1:]
    return t("list_sep.period_space", lang).join(parts)


def primary_surgical_procedure(ctx: NarrativeContext) -> Any | None:
    """Return the encounter's earliest surgical ProcedureRecord (or None).

    Mirrors the engine's ``per_surgical_encounter`` selection: filter
    ``ctx.procedures`` to entries whose ``encounter_id`` matches the
    current encounter AND whose SNOMED ``category_code`` is ``SURGICAL_PROCEDURE``
    (surgical procedure), then pick the earliest by ``start_datetime``.
    Bedside/diagnostic/therapeutic procedures never satisfy the
    category filter, so this is safe to call on non-surgical encounters
    (returns None). The engine's own choice of primary is deterministic
    and independent, so template + engine agree on which procedure
    the note describes.
    """
    enc_id = _o(ctx.encounter, "encounter_id", "") or ""
    candidates = [
        p
        for p in (ctx.procedures or [])
        if _o(p, "encounter_id", "") == enc_id and str(_o(p, "category_code", "") or "") == SURGICAL_PROCEDURE
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda p: _o(p, "start_datetime", None) or datetime(2000, 1, 1))


def resolve_procedure_display(proc: Any, lang: str) -> str:
    """Resolve procedure display via code_lookup (k-codes / cpt).

    Mirrors ``clinosim/modules/output/hospital_course_extractor._resolve_procedure_name``
    so the operative note reads the same authoritative code catalog as
    the FHIR emit path — a single edit of the k-codes yaml updates both
    (single-edit-point rule). Unlike that extractor, a procedure with no
    code display is named from the procedure catalog, not its raw type.
    """
    disp = procedure_code_display(
        (str(_o(proc, key, "") or "") for key in ("procedure_code", "procedure_code_jp", "procedure_code_us")), lang
    )
    if disp:
        return disp
    # A code with no K-code / CPT display (the SNOMED CT newborn screens) is
    # named from the procedure catalog in ``lang`` (then English), never by
    # its raw ``procedure_type`` slug — as the FHIR emit does (Issue #3081).
    return procedure_type_display(str(_o(proc, "procedure_type", "") or ""), lang)


def procedure_prose_name(proc: Any, lang: str) -> str:
    """Name of a CIF procedure in running text (Issue #3246): the procedure
    catalog's clinical name ("Arterial line insertion", 「動脈ライン挿入」),
    the name the FHIR ``Procedure`` falls back to (Issue #2263), else the code
    display from ``resolve_procedure_display``. A billing descriptor such as
    CPT 36620 "Arterial catheterization or cannulation for sampling,
    monitoring or transfusion; percutaneous" reads poorly in a list."""
    ptype = str(_o(proc, "procedure_type", "") or "")
    if ptype in catalog_procedure_types():
        return procedure_type_display(ptype, lang)
    return resolve_procedure_display(proc, lang)


def procedure_names(
    procedures: Any,
    lang: str,
    *,
    admission: Any = None,
    day: int | None = None,
    as_of: datetime | None = None,
    later: bool = False,
) -> list[str]:
    """Distinct prose names of CIF procedures, in record order (Issue #3246).

    CIF ``ProcedureRecord`` holds codes only (AD-30), so each name comes from
    ``procedure_prose_name``. With ``day``, only the procedures that
    started on that hospital day (calendar-day offset of ``start_datetime``
    from ``admission``) are named; a procedure whose day cannot be derived
    (no admission or start time) is kept, like a medication without a day.
    With ``as_of`` (the note's authored time), only the procedures started by
    then are named (they are done); ``later=True`` names instead those that
    start after it (planned, Issue #3468)."""
    procedures = (procedures_after if later else procedures_started_by)(procedures, as_of)
    adm = parse_iso_datetime(admission, lenient=True) if admission is not None else None
    names: list[str] = []
    for proc in procedures or []:
        if day is not None and adm is not None:
            start = parse_iso_datetime(_o(proc, "start_datetime", None), lenient=True)
            if start is not None and (start.date() - adm.date()).days != day:
                continue
        name = procedure_prose_name(proc, lang)
        if name and name not in names:
            names.append(name)
    return names


def secondary_diagnosis_codes(diagnoses: Any) -> list[str]:
    """The stay's secondary diagnosis codes (the co-disease of a mixed
    admission, Issue #3392), which the FHIR output codes as secondary
    Conditions: in record order, without a code whose ICD-10 category (the
    part before the dot) is the final diagnosis's (discharge code, else
    admission code) or an earlier secondary code's. One walk shared by the
    discharge summary, the death certificate and the death summary."""
    seen: set[str] = set()
    for dx in diagnoses or []:
        code = str(_o(dx, "discharge_diagnosis_code", "") or "") or str(_o(dx, "admission_diagnosis_code", "") or "")
        if code:
            seen.add(code.split(".")[0])
    codes: list[str] = []
    for dx in diagnoses or []:
        for code in _o(dx, "secondary_diagnosis_codes", []) or []:
            code = str(code or "")
            if not code or code.split(".")[0] in seen:
                continue
            seen.add(code.split(".")[0])
            codes.append(code)
    return codes


def chronic_condition_code(code: str, country: str, sex: str = "", chronic_codes: Sequence[str] | None = None) -> str:
    """The code the output emits for a patient's chronic condition stored
    under the internal key ``code`` (``map_diagnosis_code``: US ``F00`` →
    ``F03.90``, JP identity). ``chronic_codes`` is the patient's problem list, so a
    combination code (US ``I10`` with CKD is ``I12.9``) matches the FHIR Condition (Issue #5089)."""
    return map_diagnosis_code(code, country, sex=sex, chronic_codes=chronic_codes) or code


def chronic_condition_label(
    code: str, country: str, lang: str, sex: str = "", chronic_codes: Sequence[str] | None = None
) -> str | None:
    """Name of a chronic problem in prose (Issue #2994): the condition label
    (``codes.icd10.condition_label``: short name, else official display) of
    the code the output emits for it, so the narrative names the condition
    the FHIR ``Condition`` codes (US dementia ``F03.90`` "Dementia", not the
    ``F00`` category title "Dementia in Alzheimer disease"). ``None`` when
    the code has no label."""
    return condition_label(chronic_condition_code(code, country, sex, chronic_codes), country, lang) if code else None


def diagnosis_coded(
    code: str, country: str, lang: str, sex: str = "", chronic_codes: Sequence[str] | None = None
) -> tuple[str, str]:
    """``(emitted code, name)`` of a CIF diagnosis code — a chronic condition
    or an encounter diagnosis, both stored as internal codes — for a coded
    list ("name [code]", "name（code）"; Issue #3259). The code is the one
    the output emits (``map_diagnosis_code``: JP folds ICD-10-CM E11.311 to
    MHLW E11.3). The name follows ``narrative_labels.coded_diagnosis_name``
    for the language: the official display (English) or the clinical name
    of ``condition_label`` (Japanese: the MHLW title carries classification
    notation); either falls back to the other, then to the code."""
    emit = chronic_condition_code(code, country, sex, chronic_codes)
    official = icd10_display(emit, country, lang)
    clinical = condition_label(emit, country, lang)
    if _label("coded_diagnosis_name", "source", lang, fallback="display") == "label":
        return emit, clinical or official or emit
    return emit, official or clinical or emit


def _code_category(code: str) -> str:
    return str(code).split(".")[0].strip().upper()


def patient_problem_codes(ctx: NarrativeContext) -> list[str]:
    """The codes of the patient's problem list at this note, so a coded diagnosis that ICD-10-CM
    combines with another problem (US hypertension with heart failure or kidney disease) is the
    combination code the FHIR output emits (Issues #5089, #5104). Empty without a patient."""
    patient = ctx.patient
    if patient is None:
        return []
    return [
        str(c if isinstance(c, str) else _o(c, "code", "") or "") for c in (_o(patient, "chronic_conditions", []) or [])
    ]


def ordered_chronic_conditions(ctx: NarrativeContext) -> list[Any]:
    """The patient's chronic conditions, every one of them, the encounter's own
    problem first (Issue #3248): a condition whose ICD category is that of the
    encounter's diagnosis (admission, discharge or working diagnosis — the
    visit code of an outpatient follow-up) leads, the rest keep their stored
    order. Entries without a code are dropped. A problem list renders this
    whole list rather than the first few conditions in stored order."""
    patient = ctx.patient
    # Issue #3873: E11.9 is not listed beside a diabetic complication code.
    conditions = (
        without_redundant_uncomplicated_diabetes(_o(patient, "chronic_conditions", []) or [])
        if patient is not None
        else []
    )
    country = country_code(ctx.locale)
    sex = str(_o(patient, "sex", "") or "") if patient is not None else ""
    visit_categories: set[str] = set()
    for dx in getattr(ctx, "diagnoses", None) or []:
        for key in ("admission_diagnosis_code", "discharge_diagnosis_code"):
            if code := str(_o(dx, key, "") or ""):
                visit_categories.add(_code_category(code))
        for wd in _o(dx, "working_diagnoses", []) or []:
            if code := str(_o(wd, "code", "") or ""):
                visit_categories.add(_code_category(code))
    own: list[Any] = []
    rest: list[Any] = []
    for c in conditions:
        code = str(_o(c, "code", "") or (c if isinstance(c, str) else ""))
        if not code:
            continue
        categories = {_code_category(code), _code_category(chronic_condition_code(code, country, sex))}
        (own if categories & visit_categories else rest).append(c)
    return own + rest
