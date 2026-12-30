"""Writes the admission physical examination of the admitting disease for the admission note and for the
emergency-department note of an admitted patient.

`disease_exam.yaml` holds, per disease and language, the findings of the affected body systems; the general
appearance follows the consciousness level of the quoted vital signs, clauses that reading contradicts are left out,
and the cardiovascular and neurological findings are made to agree with atrial fibrillation and with an acute stroke
(focal deficit, NIH Stroke Scale score on the admission day).

``disease_exam.yaml`` holds, per disease, the findings of the systems it
affects in every language. :func:`admission_exam` returns them for the note
(the H&P, the ED note of a patient admitted through the ED): the general
appearance with the consciousness level of the quoted vital-sign reading, and
the system findings without the clauses that reading contradicts.
:func:`apply_exam_rules` then makes the cardiovascular and neurological
findings agree with the patient's atrial fibrillation (an irregularly
irregular pulse) and with an acute stroke (the focal deficit, with the NIH
Stroke Scale score on the admission day), on any day.

Background: see Issues #3245, #3227 for the discussion behind this module.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any

from clinosim.locale.i18n import t
from clinosim.locale.localized import localized, normalize_lang
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.disease.laterality import stroke_weakness_side
from clinosim.modules.document.narrative._delivery import delivery_end, delivery_mode
from clinosim.modules.document.narrative._narrative_utils import is_neonate
from clinosim.modules.document.narrative.renderers._exam_agreement import agreeing_clauses
from clinosim.modules.document.reference_data_loaders import load_disease_exam

if TYPE_CHECKING:
    from clinosim.types.document import NarrativeContext

_SEVERITY_ORDER = ("moderate", "mild", "severe")


def _disease_id(ctx: NarrativeContext) -> str:
    """The admitting disease: the disease protocol's, else (a mixed-diagnosis
    admission, Issue #3245) the principal disease of the condition event."""
    proto = ctx.disease_protocol
    if proto is not None:
        return str(_o(proto, "disease_id", "") or "")
    return str(getattr(ctx, "principal_disease_id", "") or "")


def _by_severity(entry: dict[str, Any], severity: str) -> dict[str, str]:
    """The language map of ``entry`` (a language map, or a map by severity)
    for ``severity``; an unlisted severity reads as moderate, mild or severe."""
    if "en" in entry:
        return entry
    for key in (severity, *_SEVERITY_ORDER):
        if key in entry:
            return dict(entry[key])
    return {}


def _stable_int(ctx: NarrativeContext, salt: str, modulo: int) -> int:
    """A number in ``range(modulo)`` fixed by the encounter id and ``salt``
    (SHA-256, no random draw): the same in every document of the stay."""
    enc_id = str(_o(ctx.encounter, "encounter_id", "") or "") if ctx.encounter is not None else ""
    digest = hashlib.sha256(f"{enc_id}|{salt}".encode()).hexdigest()
    return int(digest, 16) % modulo


def admission_exam(ctx: NarrativeContext, reading: Any | None, states: dict[str, str] | None = None) -> dict[str, str]:
    """``{body system: finding}`` of the admitting disease in the note's
    language, ``{}`` when the disease has no authored exam. ``reading`` is the
    vital-sign record the note quotes: its AVPU level gives the consciousness
    clause, and a clause that states a vital sign ``states`` (``{vital: low |
    normal | high}`` of the reading) contradicts is left out."""
    data = load_disease_exam()
    entry = data.diseases.get(_disease_id(ctx))
    if entry is None:
        return _delivery_exam(ctx, reading)
    lang = ctx.target_lang
    severity = str(ctx.severity or "")
    general = entry.general if entry.general is not None else _by_severity(data.general, severity)
    appearance = localized(general, lang)
    level = str(_o(reading, "consciousness_level", "") or "") if reading is not None else ""
    alertness = localized(data.consciousness.get(level, {}), lang)
    findings: dict[str, str] = {
        "general": t("list_sep.serial", lang).join(x for x in (alertness, appearance) if x),
    }
    for system, text in entry.systems.items():
        finding = agreeing_clauses(localized(_by_severity(text, severity), lang), states or {}, lang)
        if finding:
            findings[system] = finding
    return findings


def admission_general_exam(ctx: NarrativeContext, reading: Any | None) -> dict[str, str]:
    """``{"general": ...}``: the consciousness clause of the quoted reading and
    the severity's general appearance, for an admission with no authored exam."""
    data = load_disease_exam()
    lang = ctx.target_lang
    level = str(_o(reading, "consciousness_level", "") or "") if reading is not None else ""
    alertness = localized(data.consciousness.get(level, {}), lang)
    appearance = localized(_by_severity(data.general, str(ctx.severity or "")), lang)
    text = t("list_sep.serial", lang).join(x for x in (alertness, appearance) if x)
    return {"general": text} if text else {}


def _clause_separator(lang: str) -> str:
    return t("list_sep.serial", lang)


def has_irregular_rhythm(ctx: NarrativeContext) -> bool:
    """True when the patient is in atrial fibrillation at the stay: an
    admission for AF, or chronic AF (ICD-10 ``I48``) outside the paroxysmal
    stage."""
    rule = load_disease_exam().atrial_fibrillation
    if _disease_id(ctx) in rule.disease_ids:
        return True
    stages = {s.lower() for s in rule.irregular_stages}
    for cond in _o(ctx.patient, "chronic_conditions", []) or [] if ctx.patient is not None else []:
        code = str(_o(cond, "code", "") or "")
        stage = str(_o(cond, "stage", "") or "").lower()
        if any(code.startswith(prefix) for prefix in rule.condition_code_prefixes) and stage in stages:
            return True
    return False


def _with_irregular_rhythm(text: str, lang: str) -> str:
    """``text`` (the cardiovascular finding) with an irregularly irregular
    rhythm: its regular-rhythm clause replaced, else the rhythm written first."""
    rule = load_disease_exam().atrial_fibrillation
    irregular = localized(rule.irregular, lang)
    if not text:
        return irregular
    if irregular.lower() in text.lower():
        return text
    code = normalize_lang(lang)
    regular = {c.lower() for c in rule.regular_clauses.get(code) or rule.regular_clauses["en"]}
    sep = _clause_separator(lang)
    clauses = [c.strip() for c in text.split(sep.strip()) if c.strip()]
    if any(c.lower() in regular for c in clauses):
        return sep.join(irregular if c.lower() in regular else c for c in clauses)
    return sep.join([irregular, *clauses])


def stroke_deficit(ctx: NarrativeContext, *, with_nihss: bool) -> str:
    """The focal deficit of an acute stroke admission in the note's language,
    ``""`` for another disease. The side of the weakness and the score are
    fixed per encounter from the encounter id; the score lies in the NIHSS
    band of the severity and is written only when ``with_nihss``."""
    rule = load_disease_exam().stroke
    if _disease_id(ctx) not in rule.disease_ids:
        return ""
    severity = str(ctx.severity or "")
    if severity not in rule.nihss:
        severity = "moderate"
    enc_id = str(_o(ctx.encounter, "encounter_id", "") or "") if ctx.encounter is not None else ""
    side = rule.right if stroke_weakness_side(enc_id) == "right" else rule.left
    deficit = localized(side[severity], ctx.target_lang)
    if not with_nihss:
        return deficit
    low, high = rule.nihss[severity]
    score = low + _stable_int(ctx, "stroke_nihss", high - low + 1)
    return localized(rule.nihss_format, ctx.target_lang).format(deficit=deficit, score=score)


def apply_exam_rules(ctx: NarrativeContext, findings: dict[str, str], *, admission_day: bool) -> dict[str, str]:
    """``findings`` with the rhythm of a patient in atrial fibrillation and the
    deficit of an acute stroke written (Issue #3227); ``findings`` unchanged
    for any other patient. ``admission_day``: the exam is the admission exam,
    so the stroke deficit carries the NIHSS score."""
    out = dict(findings)
    deficit = stroke_deficit(ctx, with_nihss=admission_day)
    if deficit:
        out["neurological"] = deficit
    if has_irregular_rhythm(ctx):
        out["cardiovascular"] = _with_irregular_rhythm(out.get("cardiovascular", ""), ctx.target_lang)
    return out


def exam_findings(
    generator: Any, ctx: NarrativeContext, reading: Any | None, states: dict[str, str]
) -> tuple[dict[str, str], str]:
    """``({body system: finding}, source label)`` of the exam a note on
    ``ctx.day_index`` writes, in the note language: the admission day's is the
    admitting disease's (:func:`admission_exam`); any other day, and a disease
    without one, the protocol / baseline exam of the languages with authored
    narrative content. The AF rhythm and the stroke deficit are applied on any
    day. ``({}, "")`` when there is nothing to write."""
    from clinosim.countries import has_authored_narrative
    from clinosim.modules.document.narrative.renderers._shared_helpers import PHYSICAL_EXAM_SYSTEMS, select_exam_text

    findings: dict[str, str] = {}
    source = ""
    if ctx.day_index == 0:
        findings = admission_exam(ctx, reading, states)
        source = f"physical_exam_findings.disease_exam.{_disease_id(ctx)}" if findings else ""
    if not findings and ctx.day_index == 0 and not _disease_id(ctx) and not is_neonate(ctx):
        # An admission without a diagnosis (Issue #3245): the general appearance
        # only; no system is declared normal without a finding to say so.
        findings = admission_general_exam(ctx, reading)
        source = "physical_exam_findings.disease_exam.general" if findings else ""
    if not findings and has_authored_narrative(ctx.target_lang):
        phys_exam = generator._resolve_physical_exam(ctx, ctx.clinical_course_archetype, ctx.day_index)
        findings = {
            system: text
            for system in PHYSICAL_EXAM_SYSTEMS
            if (text := select_exam_text(phys_exam.get(system), ctx.severity))
        }
        source = f"physical_exam_findings.{ctx.clinical_course_archetype}.day_{ctx.day_index}" if findings else ""
    ruled = apply_exam_rules(ctx, findings, admission_day=ctx.day_index == 0)
    if ruled != findings:
        source = source or "physical_exam_findings.disease_exam.rules"
    return ruled, source


def _gestational_age_days(ctx: NarrativeContext) -> int | None:
    """Days from the LMP of the mother's pregnancy period to the admission
    (``None`` without a pregnancy period that has an LMP and spans it)."""
    from datetime import date

    from clinosim.timeutil import parse_iso_datetime

    admitted = parse_iso_datetime(_o(ctx.encounter, "admission_datetime", None), lenient=True)
    if admitted is None:
        return None
    day = admitted.date()
    for period in _o(ctx.patient, "state_periods", []) or [] if ctx.patient is not None else []:
        if _o(period, "state_type", "") != "pregnancy":
            continue
        lmp = (_o(period, "metadata", {}) or {}).get("lmp")
        end = _o(period, "end_date", None)
        start = _o(period, "start_date", None)
        try:
            lmp_day = date.fromisoformat(str(lmp)[:10]) if lmp else None
            start_day = date.fromisoformat(str(start)[:10]) if start else None
            end_day = date.fromisoformat(str(end)[:10]) if end else None
        except ValueError:
            continue
        if (
            lmp_day
            and lmp_day <= day
            and (start_day is None or start_day <= day)
            and (end_day is None or day <= end_day)
        ):
            return (day - lmp_day).days
    return None


def _is_after_delivery(ctx: NarrativeContext) -> bool:
    """Whether the note was written after the birth (Issue #3403): the
    stay's delivery procedure has ended by the note's authored time. A note
    with no authored time is the day's record of a stay whose admission is the
    birth, so it is after the birth; a stay with no delivery procedure keeps
    the antepartum exam."""
    from clinosim.types.document import DocumentType

    first_end = delivery_end(ctx)
    if first_end is None:
        return False
    # The admission H&P records the state on admission: a mother admitted in
    # labor is described as in labor even when the note is signed after the
    # birth (Issue #3663).
    if ctx.document_type == DocumentType.ADMISSION_HP:
        return False
    authored = ctx.authored_datetime
    return authored is None or authored >= first_end


def postpartum_obstetric_exam(ctx: NarrativeContext) -> str:
    """The postpartum obstetric finding of the stay's mode of delivery in the
    note language (``disease_exam.yaml`` ``delivery.modes.<mode>``), ``""`` for
    a stay that is not a delivery."""
    mode = delivery_mode(ctx)
    if mode is None:
        return ""
    return localized(load_disease_exam().delivery.modes[mode].obstetric_postpartum, ctx.target_lang)


def _delivery_exam(ctx: NarrativeContext, reading: Any | None) -> dict[str, str]:
    """The exam of a delivery admission (the delivery extension, else admission diagnosis O80 / O82):
    general appearance and the obstetric finding with the gestational age,
    ``{}`` for any other stay."""
    rule = load_disease_exam().delivery
    # The mode of the delivery is the record's (Issue #3661: a complicated
    # delivery is admitted under its complication, not O80 / O82); a record
    # without the delivery extension gives it by the admission diagnosis.
    mode = delivery_mode(ctx)
    if mode is None:
        return {}
    data = load_disease_exam()
    lang = ctx.target_lang
    exam = rule.modes[mode]
    level = str(_o(reading, "consciousness_level", "") or "") if reading is not None else ""
    alertness = localized(data.consciousness.get(level, {}), lang)
    if _is_after_delivery(ctx):
        return {
            "general": t("list_sep.serial", lang).join(
                x for x in (alertness, localized(exam.general_postpartum, lang)) if x
            ),
            "obstetric": localized(exam.obstetric_postpartum, lang),
        }
    days = _gestational_age_days(ctx)
    if days is not None and days > 0:
        obstetric = localized(exam.obstetric, lang).format(weeks=days // 7, days=days % 7)
    else:
        obstetric = localized(exam.obstetric_no_age, lang)
    return {
        "general": t("list_sep.serial", lang).join(x for x in (alertness, localized(exam.general, lang)) if x),
        "obstetric": obstetric,
    }
