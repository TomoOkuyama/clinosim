"""FHIR R4 Goal resource builder (US Core 9.0.0 ``us-core-goal``).

In plain terms: when a patient is first seen with a chronic problem that has a
treatment goal (diabetes: HbA1c below 7 %; hypertension: blood pressure below
130/80 mmHg; ...), the clinic records that goal once. This module writes that
Goal. The rules live in ``reference_data/care-goals.yaml`` and are read through
:mod:`care_goals`; US output only (JP Core has no Goal profile in use here).

One Goal per patient and goal rule, written by the record in which the goal is
first established (the patient's first record that carries the problem), so the
content (start date, who set it) never depends on which record is written first.
The CarePlan of every later visit points at it.

No-drop and reference invariants:
  rule key + patient          -> Goal.id (``goal-`` + hash) and Goal.identifier
  first record start          -> Goal.startDate
  attending of that record    -> Goal.expressedBy (Practitioner)
  chronic problem Condition   -> Goal.addresses (the Condition of the same record)
"""

from __future__ import annotations

from html import escape
from typing import Any

from clinosim.codes import get_system_uri
from clinosim.codes.valuesets import concept_group
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.localized import localized
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.conditions.care_goals import (
    GoalRule,
    GoalTarget,
    established_at,
    goals_for,
    same_instant,
)
from clinosim.modules.output.fhir_r4.conditions.conditions import (
    _build_conditions,
    _chronic_fields,
    _end_stage_problem_list,
    record_first_start,
)
from clinosim.modules.output.fhir_r4.conditions.primary_ref import chronic_condition_key, chronic_condition_ranks
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_date
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier

__all__ = [
    "GOAL_ID_PREFIX",
    "GOAL_KEY_SYSTEM",
    "ChronicProblem",
    "_bb_goals",
    "chronic_problems",
    "goal_addresses",
    "goal_id",
    "goal_rules_of",
]

GOAL_ID_PREFIX = "goal-"
GOAL_KEY_SYSTEM = structural_key_system("goal-key")


def goal_id(patient_id: str, rule_key: str) -> str:
    """Opaque ``Goal.id`` of a patient's goal: ``goal-`` and 12 hex characters of
    the SHA-256 of ``goal-{patient_id}-{rule_key}``."""
    return derive_opaque_id(GOAL_ID_PREFIX, _goal_key(patient_id, rule_key))


def _goal_key(patient_id: str, rule_key: str) -> str:
    return f"goal-{patient_id}-{rule_key}"


class ChronicProblem:
    """A chronic problem of the record with the problem-list Condition emitted for it."""

    __slots__ = ("code", "condition")

    def __init__(self, code: str, condition: dict[str, Any]) -> None:
        self.code = code
        self.condition = condition


def chronic_problems(ctx: BundleContext) -> list[ChronicProblem]:
    """The active problem-list Conditions of this record, each with the chronic
    code (as the CIF stores it) it was emitted for. A chronic entry whose
    Condition is not emitted by this record (merged into the principal diagnosis,
    superseded) is left out, so a reference to a listed Condition always resolves."""
    patient = _o(ctx.record, "patient", {}) or {}
    chronic_list = _end_stage_problem_list(_o(patient, "chronic_conditions", []) or [])
    codes = [_chronic_fields(c)[0] for c in chronic_list]
    ranks = chronic_condition_ranks(codes)
    patient_id = _o(patient, "patient_id", "") or ctx.patient_id
    emitted: dict[str, dict[str, Any]] = {}
    for cond in _build_conditions(ctx.record, patient_id, ctx.country, getattr(ctx, "first_seen", None)):
        if _is_problem_list_item(cond):
            for ident in cond.get("identifier", []):
                emitted[str(ident.get("value", ""))] = cond
    out: list[ChronicProblem] = []
    for code, rank in zip(codes, ranks, strict=True):
        found = emitted.get(chronic_condition_key(patient_id, code, rank)) if code else None
        if found is not None and _is_active(found):
            out.append(ChronicProblem(code, found))
    return out


def _is_problem_list_item(cond: dict[str, Any]) -> bool:
    return any(
        coding.get("code") == "problem-list-item"
        for cat in cond.get("category", [])
        for coding in cat.get("coding", [])
    )


def _is_active(cond: dict[str, Any]) -> bool:
    return any(c.get("code") == "active" for c in (cond.get("clinicalStatus") or {}).get("coding", []))


def goal_rules_of(ctx: BundleContext) -> list[GoalRule]:
    """The goal rules that apply to the record's chronic conditions and the
    patient's age. The rules read the record's chronic codes, not the emitted
    Conditions, so they agree with the table of first-seen dates the export
    builds from the same codes (the record that establishes a goal always finds
    it applicable)."""
    patient = _o(ctx.record, "patient", {}) or {}
    chronic_list = _end_stage_problem_list(_o(patient, "chronic_conditions", []) or [])
    age = _o(patient, "age", None)
    return goals_for([_chronic_fields(c)[0] for c in chronic_list], age if isinstance(age, (int, float)) else None)


def _established_here(rule: GoalRule, ctx: BundleContext, record_start: str) -> bool:
    """True when this record is the one that establishes the goal: its first
    start is the moment the patient first had the goal. A record built without
    the export's first-seen table (a single-record caller) establishes it."""
    first_seen = getattr(ctx, "first_seen", None) or {}
    established = established_at(rule, first_seen) if first_seen else ""
    if not established:
        return True
    return same_instant(established, record_start)


def _target(target: GoalTarget, lang: str) -> dict[str, Any]:
    out: dict[str, Any] = {"measure": dual_slot_concept(target.measure_system, target.measure_code, lang)}
    if target.limit is not None:
        value: float | int = int(target.limit) if float(target.limit).is_integer() else target.limit
        out["detailQuantity"] = {
            "value": value,
            "comparator": "<",
            "unit": target.unit,
            "system": get_system_uri("ucum"),
            "code": target.ucum,
        }
    else:
        out["detailCodeableConcept"] = dual_slot_concept(target.state_system, target.state_code, lang)
    return out


def _narrative(description: str) -> dict[str, str]:
    """``Goal.text``: the goal in one escaped line (FHIR dom-6 asks a resource for a narrative)."""
    return {"status": "generated", "div": f'<div xmlns="http://www.w3.org/1999/xhtml">{escape(description)}</div>'}


def _build_goal(
    rule: GoalRule,
    patient_id: str,
    lang: str,
    start: str,
    expressed_by: str,
    addresses: list[str],
    death_date: str = "",
) -> dict[str, Any]:
    description = localized(rule.description, lang)
    goal: dict[str, Any] = {
        "resourceType": "Goal",
        "id": goal_id(patient_id, rule.key),
        "identifier": [wrap_as_identifier(_goal_key(patient_id, rule.key), GOAL_KEY_SYSTEM)],
        "lifecycleStatus": "active",
        "text": _narrative(description),
        "description": {"text": description},
        "subject": patient_ref(patient_id),
        "startDate": to_fhir_date(start),
        "target": [_target(t, lang) for t in rule.targets],
    }
    if death_date:
        # A goal is no longer pursued once the patient has died: FHIR R4 `cancelled` is "The goal has
        # been abandoned" (`completed` would say the goal was achieved or ended by outcome). The
        # date is the death date, like the CarePlans of the patient end.
        goal["lifecycleStatus"] = "cancelled"
        goal["statusDate"] = to_fhir_date(death_date)
        goal["statusReason"] = t("care_plan_fhir.goal_status_reason_died", lang)
    if expressed_by:
        goal["expressedBy"] = {"reference": f"Practitioner/{expressed_by}"}
    if addresses:
        goal["addresses"] = [{"reference": f"Condition/{cid}"} for cid in addresses]
    return goal


def _bb_goals(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder: the Goals this record establishes (US output only)."""
    if not country_profile(ctx.country).uses("us_core"):
        return []
    record = ctx.record
    encounters = _o(record, "encounters", []) or []
    record_start = record_first_start(record)
    if not encounters or not record_start:
        return []
    patient_id = _o(_o(record, "patient", {}) or {}, "patient_id", "") or ctx.patient_id
    problems = chronic_problems(ctx)
    lang = lang_for(ctx.country)
    attending = str(_o(encounters[0], "attending_physician_id", "") or "")
    death_date = _death_date(ctx)
    goals: list[dict[str, Any]] = []
    for rule in goal_rules_of(ctx):
        if not _established_here(rule, ctx, record_start):
            continue
        addressed = [p.condition["id"] for p in problems if goal_addresses(rule, p.code)]
        goals.append(_build_goal(rule, patient_id, lang, record_start, attending, addressed, death_date))
    return goals


def _death_date(ctx: BundleContext) -> str:
    """The patient's date of death (YYYY-MM-DD) as the export knows it, or ``""`` when alive.
    The export copies a death into ``patient_data`` when only the record flag carries it."""
    for source in (getattr(ctx, "patient_data", None), _o(ctx.record, "patient", None)):
        for key in ("date_of_death", "dod"):
            value = _o(source, key, "") if source else ""
            if value:
                return str(value)[:10]
    return ""


def goal_addresses(rule: GoalRule, code: str) -> bool:
    """True when the chronic ``code`` is a problem the rule's goal is about
    (the code belongs to one of the rule's ``value_sets`` groups)."""
    return any(concept_group(g).contains(code) for g in rule.value_sets)
