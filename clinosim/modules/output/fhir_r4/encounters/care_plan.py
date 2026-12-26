"""FHIR R4 CarePlan resource builder (US Core 9.0.0 ``us-core-careplan``).

In plain terms: a CarePlan is the written "assessment and plan" of one visit or
hospital stay. For a chronic follow-up visit it lists the patient's chronic
problems, the goals set for them (the Goal resources of ``conditions/goal.py``),
how this visit's measurements compare with those goals, and the plan (current
medicines, what to monitor, when to come back). For a hospital stay it is the
discharge plan (the medicines to take home and where the patient goes).

Everything comes from the CIF record (the patient's chronic conditions and
medicines, the visit's laboratory results and vital signs, the discharge
prescription); nothing is drawn at random. US output only.

Which encounters get a plan (care-goals.yaml ``care_plan``): an outpatient visit
of a chronic-follow-up kind, and an inpatient stay that ended alive. An emergency
visit, an acute outpatient visit and a stay still in progress at the snapshot get
none. A plan with nothing to say (no chronic problem, no goal, no medicine) is not
written.

Field rules:
  encounter_id            -> CarePlan.id (``careplan-`` + hash) and identifier
  encounter start / end   -> CarePlan.period (the plan covers the visit or stay)
  status                  -> ``completed`` once the encounter has ended (the plan
                             of a past visit is closed by the next one), else ``active``
  intent                  -> ``plan``
  attending physician     -> CarePlan.author and contributor
  kind of plan            -> CarePlan.category (SNOMED CT, FHIR care-plan-category value set)
  CareTeam of the encounter -> CarePlan.careTeam
  active chronic problems -> CarePlan.addresses (problem-list Conditions)
  the patient's Goals     -> CarePlan.goal
  narrative               -> CarePlan.text (US Core must-support), status ``generated``
"""

from __future__ import annotations

from html import escape
from typing import Any

from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.loader import chronic_followup_interval_months
from clinosim.locale.localized import localized, localized_field
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.conditions.care_goals import GoalRule, check_target, load_care_goals
from clinosim.modules.output.fhir_r4.conditions.goal import (
    ChronicProblem,
    chronic_problems,
    goal_id,
    goal_rules_of,
)
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.care_team import _resolve_care_team_id
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id, structural_key_system, wrap_as_identifier
from clinosim.next_change import report

__all__ = [
    "CARE_PLAN_ID_PREFIX",
    "CARE_PLAN_KEY_SYSTEM",
    "_bb_care_plans",
    "care_plan_id",
]

CARE_PLAN_ID_PREFIX = "careplan-"
CARE_PLAN_KEY_SYSTEM = structural_key_system("care-plan-key")

_XHTML_NS = "http://www.w3.org/1999/xhtml"


def care_plan_id(encounter_id: str) -> str:
    """Opaque ``CarePlan.id`` of an encounter's plan: ``careplan-`` and 12 hex
    characters of the SHA-256 of ``careplan-{encounter_id}``."""
    return derive_opaque_id(CARE_PLAN_ID_PREFIX, _care_plan_key(encounter_id))


def _care_plan_key(encounter_id: str) -> str:
    return f"careplan-{encounter_id}"


def _number(value: float) -> str:
    return f"{round(value, 1):g}"


def _medication_text(item: Any, lang: str) -> str:
    """One medicine as a line of text: the name, the dose, the route and the
    frequency, each only when the record has it and the dose text does not
    already say it (a discharge dose reads ``40mg PO BID``)."""
    name = localized_field(item, "drug_name", lang)
    dose = str(_o(item, "dose", "") or "")
    parts = [name, dose]
    for extra in (_o(item, "route", ""), _o(item, "frequency", "")):
        extra = str(extra or "")
        if extra and extra.lower() not in dose.lower():
            parts.append(extra)
    return " ".join(p for p in parts if p)


def _is_plan_encounter(enc: Any, record: dict[str, Any], ctx: BundleContext) -> str:
    """``"outpatient"`` or ``"discharge"`` when the encounter gets a care plan,
    else ``""``."""
    table = load_care_goals()
    kind = str(_o(enc, "encounter_type", "") or "")
    if kind == "outpatient":
        condition_type = str((_o(record, "condition_event", {}) or {}).get("condition_type", ""))
        return "outpatient" if condition_type in table.outpatient_condition_types else ""
    if kind != "inpatient":
        return ""
    discharge = str(_o(enc, "discharge_datetime", "") or "")
    if not discharge or _o(record, "deceased", False):
        return ""
    if str(_o(enc, "discharge_disposition", "") or "") in table.no_plan_dispositions:
        return ""
    snapshot = getattr(ctx, "snapshot_date", None)
    if snapshot and discharge[:10] > str(snapshot)[:10]:
        report(ctx.patient_id, discharge)
        return ""
    return "discharge"


def _activities(
    rules: list[GoalRule],
    record: dict[str, Any],
    problems: list[ChronicProblem],
    kind: str,
    patient_id: str,
    lang: str,
    country: str,
) -> list[dict[str, Any]]:
    activities: list[dict[str, Any]] = []
    for rule in rules:
        activities.append(
            {
                "detail": {
                    "status": "in-progress",
                    "goal": [{"reference": f"Goal/{goal_id(patient_id, rule.key)}"}],
                    "description": localized(rule.monitoring, lang),
                }
            }
        )
    if kind == "discharge":
        items = (_o(record, "discharge_prescription", {}) or {}).get("items") or []
    else:
        items = _o(_o(record, "patient", {}) or {}, "current_medications", []) or []
    for item in items:
        text = _medication_text(item, lang)
        if text:
            activities.append({"detail": {"kind": "MedicationRequest", "status": "in-progress", "description": text}})
    if kind == "outpatient":
        months = chronic_followup_interval_months([p.code for p in problems], country)
        if months is not None:
            activities.append(
                {
                    "detail": {
                        "kind": "Appointment",
                        "status": "scheduled",
                        "description": t("care_plan_fhir.followup_visit", lang, months=months),
                    }
                }
            )
    return activities


def _assessment_lines(rules: list[GoalRule], record: dict[str, Any], lang: str) -> list[str]:
    """One line per measurable target: this visit's value against the goal."""
    lines: list[str] = []
    for rule in rules:
        for target in rule.targets:
            if not target.observed_source:
                continue
            label = localized(target.label, lang)
            result = check_target(target, record)
            if result is None:
                lines.append(t("care_plan_fhir.assess_not_measured", lang, label=label))
                continue
            found, met = result
            key = "care_plan_fhir.assess_at_goal" if met else "care_plan_fhir.assess_above_goal"
            lines.append(t(key, lang, label=label, value=_number(found.value), unit=target.unit, date=found.date))
    return lines


def _narrative(title: str, sections: list[tuple[str, list[str]]]) -> dict[str, str]:
    """The ``CarePlan.text`` narrative: the title and one bulleted section per
    non-empty list (every string escaped)."""
    body = [f"<p><b>{escape(title)}</b></p>"]
    for heading, lines in sections:
        if lines:
            items = "".join(f"<li>{escape(line)}</li>" for line in lines)
            body.append(f"<p>{escape(heading)}</p><ul>{items}</ul>")
    return {"status": "generated", "div": f'<div xmlns="{_XHTML_NS}">{"".join(body)}</div>'}


def _problem_text(problem: ChronicProblem) -> str:
    code = problem.condition.get("code") or {}
    text = code.get("text") or next((c.get("display", "") for c in code.get("coding", [])), "")
    return str(text)


def _build_care_plan(
    enc: Any, kind: str, ctx: BundleContext, patient_id: str, problems: list[ChronicProblem], rules: list[GoalRule]
) -> dict[str, Any] | None:
    lang = lang_for(ctx.country)
    record = ctx.record
    encounter_id = str(_o(enc, "encounter_id", "") or "")
    start = _o(enc, "admission_datetime", None)
    end = _o(enc, "discharge_datetime", None)
    if not encounter_id or not start:
        return None
    activities = _activities(rules, record, problems, kind, patient_id, lang, ctx.country)
    if not (problems or rules or activities):
        return None

    snapshot = getattr(ctx, "snapshot_date", None)
    ended = bool(end) and not (snapshot and str(end)[:10] > str(snapshot)[:10])
    if end and not ended:
        report(patient_id, str(end))
    date = to_fhir_datetime(start)[:10]
    title = t(
        "care_plan_fhir.title_discharge" if kind == "discharge" else "care_plan_fhir.title_chronic", lang, date=date
    )
    description = ""
    if kind == "discharge":
        disposition = str(_o(enc, "discharge_disposition", "") or "")
        shown = dual_slot_concept("hl7-discharge-disposition", disposition, lang).get("text", "") if disposition else ""
        if shown:
            description = t("care_plan_fhir.discharged_to", lang, disposition=shown)

    sections = [
        (t("care_plan_fhir.heading_problems", lang), [_problem_text(p) for p in problems if _problem_text(p)]),
        (t("care_plan_fhir.heading_goals", lang), [localized(r.description, lang) for r in rules]),
        (t("care_plan_fhir.heading_assessment", lang), _assessment_lines(rules, record, lang)),
        (
            t("care_plan_fhir.heading_plan", lang),
            ([description] if description else []) + [str(a["detail"]["description"]) for a in activities],
        ),
    ]
    period: dict[str, str] = {"start": to_fhir_datetime(start)}
    if ended:
        period["end"] = to_fhir_datetime(end)
    plan: dict[str, Any] = {
        "resourceType": "CarePlan",
        "id": care_plan_id(encounter_id),
        "identifier": [wrap_as_identifier(_care_plan_key(encounter_id), CARE_PLAN_KEY_SYSTEM)],
        "text": _narrative(title, sections),
        "status": "completed" if ended else "active",
        "intent": "plan",
        "category": [dual_slot_concept("snomed-ct", load_care_goals().category_codes[kind], lang)],
        "title": title,
        "subject": patient_ref(patient_id),
        "encounter": encounter_ref(encounter_id),
        "period": period,
        "created": to_fhir_datetime(end if kind == "discharge" and end else start),
        "careTeam": [{"reference": f"CareTeam/{_resolve_care_team_id(encounter_id)}"}],
    }
    if description:
        plan["description"] = description
    attending = str(_o(enc, "attending_physician_id", "") or "")
    if attending:
        plan["author"] = {"reference": f"Practitioner/{attending}"}
        plan["contributor"] = [{"reference": f"Practitioner/{attending}"}]
    if problems:
        plan["addresses"] = [{"reference": f"Condition/{p.condition['id']}"} for p in problems]
    if rules:
        plan["goal"] = [{"reference": f"Goal/{goal_id(patient_id, r.key)}"} for r in rules]
    if activities:
        plan["activity"] = activities
    return plan


def _bb_care_plans(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder: one CarePlan per qualifying encounter (US output only)."""
    if not country_profile(ctx.country).uses("us_core"):
        return []
    record = ctx.record
    encounters = _o(record, "encounters", []) or []
    kinds = [(enc, _is_plan_encounter(enc, record, ctx)) for enc in encounters]
    if not any(kind for _, kind in kinds):
        return []
    patient_id = _o(_o(record, "patient", {}) or {}, "patient_id", "") or ctx.patient_id
    problems = chronic_problems(ctx)
    rules = goal_rules_of(ctx)
    plans = [_build_care_plan(enc, kind, ctx, patient_id, problems, rules) for enc, kind in kinds if kind]
    return [p for p in plans if p is not None]
