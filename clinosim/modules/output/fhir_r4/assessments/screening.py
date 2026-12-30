"""US screening assessments: social needs, depression, exercise and disability.

In plain terms: at a yearly wellness visit a US clinic hands the patient short
questionnaires. This module writes what that produces, from the CIF record only:

* a social-needs screen (the AHC HRSN core questions: housing, food, transport,
  utilities), as one ``QuestionnaireResponse`` and one ``Observation`` per question;
* the PHQ-9 depression questionnaire, as a ``QuestionnaireResponse`` (all nine
  answers) and one total-score ``Observation``;
* the Exercise Vital Sign (days a week and minutes a day of exercise), as a
  ``QuestionnaireResponse``, a panel ``Observation`` and its two item Observations;
* the six disability questions, as one ``Observation`` per question.

Observations conform to ``us-core-observation-screening-assessment``; each one that
comes from a form points at its ``QuestionnaireResponse`` with ``derivedFrom``.

Which visits and how the answers agree with the record (every draw is a SHA-256 hash
of stable ids, so no random stream moves and a patient answers the same way at every
visit):

* a visit carries the forms only when its CIF ``visit_condition_id`` is a wellness
  visit (``health_assessments.yaml`` ``visits``) and a hash of the encounter id falls
  below the form's ``uptake``;
* social needs follow how the patient is insured (public, private, uninsured);
* a PHQ-9 total follows the depression on the problem list (its recorded severity) and,
  for a patient without it, the published positive rate by sex and age;
* exercise follows the age band and a condition that limits walking;
* each disability answer follows the chronic conditions that carry it and, for dressing
  or bathing, the Barthel assessment of the record.

US output only. Public API: :func:`_bb_screening_assessments`.
"""

from __future__ import annotations

import math
from typing import Any

from clinosim.age_bands import lookup_age_band
from clinosim.codes import get_system_uri
from clinosim.codes import lookup as code_lookup
from clinosim.codes.valuesets import concept_group
from clinosim.countries import lang_for
from clinosim.determinism import select_sha_bernoulli, sha_index, sha_quantile, sha_weighted_choice
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.assessments.common import (
    Visit,
    coded,
    is_us_core,
    observation,
    visits_of,
)
from clinosim.modules.output.fhir_r4.assessments.data import Question, load_assessments
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta

__all__ = ["QUESTIONNAIRE_RESPONSE_KEY_SYSTEM", "_bb_screening_assessments", "questionnaire_response_id"]

QUESTIONNAIRE_RESPONSE_KEY_SYSTEM = structural_key_system("questionnaire-response-key")
_SCREENING = "Observation/ScreeningAssessment"


def questionnaire_response_id(encounter_id: str, form: str) -> str:
    """Opaque ``QuestionnaireResponse.id`` of a form filled at an encounter: ``qr-`` and 12 hex
    characters of the SHA-256 of ``questionnaire-response|{encounter_id}|{form}``."""
    return derive_opaque_id("qr-", _qr_key(encounter_id, form))


def _qr_key(encounter_id: str, form: str) -> str:
    return f"questionnaire-response|{encounter_id}|{form}"


def _is_answered(visit: Visit, form: str, uptake: float) -> bool:
    return select_sha_bernoulli(f"assessment-uptake|{visit.encounter_id}|{form}", uptake)


def _select_by_hash(salt: str, weighted: list[list[float]]) -> float:
    """One value of a ``[value, weight]`` list, by the hash of ``salt``."""
    values = tuple(str(v) for v, _ in weighted)
    chosen = sha_weighted_choice(salt, values, tuple(float(w) for _, w in weighted))
    return float(chosen)


def _loinc_text(loinc: str, lang: str) -> str:
    return code_lookup("loinc", loinc, lang)


def _answer_item(ctx: BundleContext, loinc: str, answer: dict[str, Any]) -> dict[str, Any]:
    return {"linkId": f"/{loinc}", "text": _loinc_text(loinc, lang_for(ctx.country)), "answer": [answer]}


def _loinc_answer(ctx: BundleContext, code: str) -> dict[str, Any]:
    """A QuestionnaireResponse answer naming a LOINC answer code (LOINC displays are English in every country)."""
    return {"valueCoding": coded(ctx, "loinc", code)["coding"][0]}


def _questionnaire_response(visit: Visit, ctx: BundleContext, form: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    qr: dict[str, Any] = {
        "resourceType": "QuestionnaireResponse",
        "id": questionnaire_response_id(visit.encounter_id, form),
        **profile_meta("QuestionnaireResponse", ctx.country, "us_core"),
        "identifier": wrap_as_identifier(_qr_key(visit.encounter_id, form), QUESTIONNAIRE_RESPONSE_KEY_SYSTEM),
        "questionnaire": load_assessments().questionnaires[form],
        "status": "completed",
        "subject": patient_ref(visit.patient_id),
        "encounter": encounter_ref(visit.encounter_id),
        "authored": visit.start,
        "item": items,
    }
    if visit.performer:
        qr["author"] = {"reference": f"Practitioner/{visit.performer}"}
    return qr


# --- social needs -------------------------------------------------------------------------------


def _hrsn(visit: Visit, ctx: BundleContext) -> list[dict[str, Any]]:
    cfg = load_assessments().hrsn
    pid = visit.patient_id
    group = cfg.payer_group.get(visit.insurance_type, "private")
    needs = select_sha_bernoulli(f"hrsn-need|{pid}", cfg.any_need_probability[group].value)
    domains: set[str] = set()
    if needs:
        shares = {d: s.value for d, s in cfg.domain_share_given_need.items()}
        domains = {d for d, share in shares.items() if select_sha_bernoulli(f"hrsn-domain|{pid}|{d}", share)}
        if not domains:  # a patient with a need reports at least one domain
            names = tuple(shares)
            domains = {sha_weighted_choice(f"hrsn-domain-first|{pid}", names, tuple(shares[n] for n in names))}
    qr_id = questionnaire_response_id(visit.encounter_id, "hrsn")
    items: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    for item in cfg.items:
        loinc = item.loinc
        if item.domain in domains:
            answers = tuple(item.need_answers)
            answer = sha_weighted_choice(
                f"hrsn-answer|{pid}|{loinc}", answers, tuple(item.need_answers[a] for a in answers)
            )
        else:
            answer = item.no_need
        items.append(_answer_item(ctx, loinc, _loinc_answer(ctx, answer)))
        observations.append(
            observation(
                visit,
                ctx,
                key=f"hrsn|{visit.encounter_id}|{loinc}",
                profile=_SCREENING,
                categories=["sdoh", "survey"],
                code=coded(ctx, "loinc", loinc),
                value={"valueCodeableConcept": coded(ctx, "loinc", answer)},
                derived_from=qr_id,
            )
        )
    return [_questionnaire_response(visit, ctx, "hrsn", items), *observations]


# --- depression -----------------------------------------------------------------------------------


def _depression_stage(visit: Visit) -> tuple[bool, str]:
    """``(has depression on the problem list, its recorded severity stage)``."""
    group = concept_group("depression")
    for cond in visit.chronic:
        code = str(_o(cond, "code", "") if not isinstance(cond, str) else cond)
        if group.contains(code):
            return True, str(_o(cond, "stage", "") or "") if not isinstance(cond, str) else ""
    return False, ""


def _phq9_total(visit: Visit) -> int:
    cfg = load_assessments().phq9
    pid = visit.patient_id
    depressed, stage = _depression_stage(visit)
    if depressed:
        low, high = cfg.stage_bands.get(stage, cfg.default_stage_band)
        return low + int(sha_quantile(f"phq9-score|{pid}") * (high - low + 1))
    rates = cfg.positive_rate.female if visit.sex == "F" else cfg.positive_rate.male
    published = float(lookup_age_band(rates, visit.age or 0, 0.0, skip_malformed=True))
    if select_sha_bernoulli(f"phq9-positive|{pid}", published * cfg.undiagnosed_share.value):
        low, high = cfg.positive_band
        return low + int(sha_quantile(f"phq9-score|{pid}") * (high - low + 1))
    weights = cfg.negative_weights
    indexes = tuple(str(i) for i in range(len(weights)))
    return int(sha_weighted_choice(f"phq9-score|{pid}", indexes, tuple(weights)))


def _phq9_item_scores(visit: Visit, total: int) -> list[int]:
    """The nine item answers (0-3 each) that add up to ``total``: each point goes to the item
    a hash of the visit picks, moving on to the next item when that one is full."""
    most = len(load_assessments().phq9.answers) - 1  # the most points one item scores
    scores = [0] * 9
    for point in range(total):
        i = sha_index(f"phq9-item|{visit.patient_id}|{point}", 9)
        while scores[i] >= most:
            i = (i + 1) % 9
        scores[i] += 1
    return scores


def _phq9(visit: Visit, ctx: BundleContext) -> list[dict[str, Any]]:
    cfg = load_assessments().phq9
    total = _phq9_total(visit)
    scores = _phq9_item_scores(visit, total)
    items = [
        _answer_item(ctx, loinc, _loinc_answer(ctx, cfg.answers[s]))
        for loinc, s in zip(cfg.item_loinc, scores, strict=True)
    ]
    items.append(_answer_item(ctx, cfg.total_loinc, {"valueInteger": total}))
    total_obs = observation(
        visit,
        ctx,
        key=f"phq9|{visit.encounter_id}|{cfg.total_loinc}",
        profile=_SCREENING,
        categories=["survey"],
        code=coded(ctx, "loinc", cfg.total_loinc),
        value={"valueInteger": total},
        derived_from=questionnaire_response_id(visit.encounter_id, "phq9"),
    )
    return [_questionnaire_response(visit, ctx, "phq9", items), total_obs]


# --- exercise --------------------------------------------------------------------------------------


def _limits_mobility(visit: Visit) -> bool:
    group = concept_group("disability_mobility")
    return any(group.contains(c) for c in visit.chronic_codes)


def _evs_answers(visit: Visit) -> tuple[int, int]:
    cfg = load_assessments().evs
    pid = visit.patient_id
    chance = float(lookup_age_band(cfg.meets_aerobic_guideline.by_age, visit.age or 0, 0.0, skip_malformed=True))
    if _limits_mobility(visit):
        chance *= cfg.limited_mobility_factor.value
    meets = select_sha_bernoulli(f"evs-meets|{pid}", chance)
    days = int(_select_by_hash(f"evs-days|{pid}", cfg.days_meeting if meets else cfg.days_not_meeting))
    minutes = int(_select_by_hash(f"evs-minutes|{pid}", cfg.minutes_meeting if meets else cfg.minutes_not_meeting))
    if days == 0:
        return 0, 0
    if meets and days * minutes < cfg.guideline_minutes_per_week:  # meeting it takes that many minutes a week
        minutes = int(math.ceil(cfg.guideline_minutes_per_week / days / 5) * 5)
    return days, minutes


def _evs(visit: Visit, ctx: BundleContext) -> list[dict[str, Any]]:
    cfg = load_assessments().evs
    days, minutes = _evs_answers(visit)
    qr_id = questionnaire_response_id(visit.encounter_id, "evs")
    items = [
        _answer_item(ctx, cfg.days_loinc, {"valueDecimal": days}),
        _answer_item(ctx, cfg.minutes_loinc, {"valueDecimal": minutes}),
    ]
    quantities = [
        (
            cfg.days_loinc,
            {"value": days, "unit": "days per week", "system": get_system_uri("ucum"), "code": "d/wk"},
        ),
        (
            cfg.minutes_loinc,
            {"value": minutes, "unit": "minutes per day", "system": get_system_uri("ucum"), "code": "min/d"},
        ),
    ]
    members = [
        observation(
            visit,
            ctx,
            key=f"evs|{visit.encounter_id}|{loinc}",
            profile=_SCREENING,
            categories=["survey", "activity"],
            code=coded(ctx, "loinc", loinc),
            value={"valueQuantity": quantity},
            derived_from=qr_id,
        )
        for loinc, quantity in quantities
    ]
    panel = observation(
        visit,
        ctx,
        key=f"evs|{visit.encounter_id}|{cfg.panel_loinc}",
        profile=_SCREENING,
        categories=["survey", "activity"],
        code=coded(ctx, "loinc", cfg.panel_loinc),
        value={},
        derived_from=qr_id,
        members=[m["id"] for m in members],
    )
    return [_questionnaire_response(visit, ctx, "evs", items), panel, *members]


# --- disability -------------------------------------------------------------------------------------


def _impaired_in_daily_living(record: dict[str, Any]) -> bool | None:
    """``True``/``False`` from the Barthel assessments of the record (dressing or bathing short of
    full marks), ``None`` when the record has no assessment."""
    cfg = load_assessments().disability
    assessments = _o(record, "adl_assessments", []) or []
    if not assessments:
        return None
    return any(
        int(_o(a, "dressing", 10)) < cfg.adl_dressing_below or int(_o(a, "bathing", 5)) < cfg.adl_bathing_below
        for a in assessments
    )


def _has_difficulty(visit: Visit, name: str, question: Question) -> bool:
    cfg = load_assessments().disability
    if question.from_adl:
        known = _impaired_in_daily_living(visit.record)
        if known is not None:
            return known
    carried = any(concept_group(g).contains(c) for g in question.conditions for c in visit.chronic_codes)
    if carried:
        chance = cfg.with_condition_probability.value
    else:
        factor = float(lookup_age_band(cfg.age_factor, visit.age or 0, 1.0, skip_malformed=True))
        chance = question.rate * cfg.no_condition_share.value * factor
    return select_sha_bernoulli(f"disability|{visit.patient_id}|{name}", min(chance, 0.95))


def _disability(visit: Visit, ctx: BundleContext) -> list[dict[str, Any]]:
    cfg = load_assessments().disability
    out = []
    for name, question in cfg.questions.items():
        answer = cfg.answer_yes if _has_difficulty(visit, name, question) else cfg.answer_no
        out.append(
            observation(
                visit,
                ctx,
                key=f"disability|{visit.encounter_id}|{question.loinc}",
                profile=_SCREENING,
                categories=["survey", "disability-status"],
                code=coded(ctx, "loinc", question.loinc),
                value={"valueCodeableConcept": coded(ctx, "loinc", answer)},
            )
        )
    return out


# --- the bundle builder ------------------------------------------------------------------------------


def _bb_screening_assessments(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder: the questionnaires of the record's wellness visits (US output only)."""
    if not is_us_core(ctx):
        return []
    cfg = load_assessments()
    forms = (
        ("hrsn", cfg.hrsn.min_age, cfg.hrsn.uptake.value, _hrsn),
        ("phq9", cfg.phq9.min_age, cfg.phq9.uptake.value, _phq9),
        ("evs", cfg.evs.min_age, cfg.evs.uptake.value, _evs),
        ("disability", cfg.disability.min_age, cfg.disability.uptake.value, _disability),
    )
    out: list[dict[str, Any]] = []
    for visit in visits_of(ctx):
        if not visit.is_wellness() or visit.age is None:
            continue
        for form, min_age, uptake, build in forms:
            if visit.age >= min_age and _is_answered(visit, form, uptake):
                out.extend(build(visit, ctx))
    return out
