"""US pregnancy status and pregnancy intention.

In plain terms: a US clinic records whether a woman of childbearing age is pregnant
when she is in the emergency department, admitted, at a wellness visit or already
pregnant, and at a wellness visit it asks whether she plans a pregnancy in the next
year. This module writes both answers as ``Observation`` resources
(``us-core-observation-pregnancystatus`` and ``-pregnancyintent``).

The status is read from the record, not drawn: the patient is pregnant at an encounter
when its date falls in a pregnancy period of the patient's state history (from
conception to the delivery or abortion encounter), else not pregnant. So the status
always agrees with the pregnancy Conditions, the delivery and the abortion of the
record. The intention is asked of women in the age range who are not pregnant, and is
chosen by a hash of the patient id by age band (``health_assessments.yaml``).

US output only. Public API: :func:`_bb_pregnancy_assessments`, :func:`is_pregnant_on`.
"""

from __future__ import annotations

from typing import Any

from clinosim.age_bands import lookup_age_band
from clinosim.determinism import select_sha_bernoulli, sha_weighted_choice
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.assessments.common import Visit, coded, is_us_core, observation, visits_of
from clinosim.modules.output.fhir_r4.assessments.data import load_assessments
from clinosim.modules.output.fhir_r4.lib.context import BundleContext

__all__ = ["_bb_pregnancy_assessments", "is_pregnant_on"]


def is_pregnant_on(patient: Any, day: str) -> bool:
    """True when ``day`` (``YYYY-MM-DD``) falls in a pregnancy period of the patient's state history.

    A period runs from its start date to its end date (the delivery or abortion), both
    inclusive; a period without an end date is still going on.
    """
    for period in _o(patient, "state_periods", []) or []:
        if _o(period, "state_type", "") != "pregnancy":
            continue
        start = str(_o(period, "start_date", "") or "")[:10]
        end = str(_o(period, "end_date", "") or "")[:10]
        if start and start <= day and (not end or day <= end):
            return True
    return False


def _is_in_range(age: int | None, bounds: list[int]) -> bool:
    return age is not None and bounds[0] <= age <= bounds[1]


def _status(visit: Visit, ctx: BundleContext, pregnant: bool) -> dict[str, Any]:
    cfg = load_assessments().pregnancy
    state = "pregnant" if pregnant else "not_pregnant"
    return observation(
        visit,
        ctx,
        key=f"pregnancy-status|{visit.encounter_id}",
        profile="Observation/PregnancyStatus",
        categories=["social-history"],
        code=coded(ctx, "loinc", cfg.status_loinc),
        value={
            "valueCodeableConcept": coded(
                ctx, "snomed-ct", cfg.status_values[state], text=cfg.status_display_text[state]
            )
        },
    )


def _intent(visit: Visit, ctx: BundleContext) -> dict[str, Any]:
    cfg = load_assessments().pregnancy
    weights = lookup_age_band(cfg.intent_weights, visit.age or 0, {}, skip_malformed=True)
    names = tuple(weights)
    chosen = sha_weighted_choice(f"pregnancy-intent|{visit.patient_id}", names, tuple(float(weights[n]) for n in names))
    value = coded(ctx, "snomed-ct", cfg.intent_values[chosen])
    value["coding"][0]["version"] = cfg.intent_code_version
    return observation(
        visit,
        ctx,
        key=f"pregnancy-intent|{visit.encounter_id}",
        profile="Observation/PregnancyIntent",
        categories=["social-history"],
        code=coded(ctx, "loinc", cfg.intent_loinc),
        value={"valueCodeableConcept": value},
    )


def _bb_pregnancy_assessments(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder: pregnancy status and intention at the record's encounters (US output only)."""
    if not is_us_core(ctx):
        return []
    cfg = load_assessments().pregnancy
    patient = _o(ctx.record, "patient", {}) or {}
    out: list[dict[str, Any]] = []
    for visit in visits_of(ctx):
        if visit.sex != "F" or not _is_in_range(visit.age, cfg.status_age_range):
            continue
        pregnant = is_pregnant_on(patient, visit.start[:10])
        asked = pregnant or visit.is_wellness() or visit.encounter_type in cfg.status_encounter_types
        if asked:
            out.append(_status(visit, ctx, pregnant))
        asked_intent = (
            not pregnant
            and visit.is_wellness()
            and _is_in_range(visit.age, cfg.intent_age_range)
            and select_sha_bernoulli(
                f"assessment-uptake|{visit.encounter_id}|pregnancy-intent", cfg.intent_uptake.value
            )
        )
        if asked_intent:
            out.append(_intent(visit, ctx))
    return out
