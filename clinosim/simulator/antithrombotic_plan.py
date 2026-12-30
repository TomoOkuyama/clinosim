"""Turns a stroke protocol's antithrombotic plan (antiplatelet and anticoagulant drugs, the chronic conditions that
call for an oral anticoagulant, the in-stay start days by country and severity) into the start or stop steps of each
hospital day and into the drugs of the discharge prescription.

The discharge regimen continues the in-stay one: an anticoagulant for a patient with an indication, otherwise
aspirin (plus clopidogrel for a minor stroke).

A protocol's ``antithrombotic_plan`` (``DiseaseProtocol.antithrombotic_plan``)
names its antiplatelet and anticoagulant ``drugs`` blocks, the chronic
conditions that indicate an oral anticoagulant, and the in-stay start days by
country and severity. This module turns it into

- the steps of one day of the stay (:func:`steps_for_day`): start or stop an
  agent, executed by the daily loop; and
- the drugs of the discharge prescription (:func:`discharge_specs`), so the
  discharge regimen continues the in-stay one: an anticoagulant for a patient
  with an indication, otherwise aspirin (plus clopidogrel for a minor stroke),
  never both for the same indication, and none after a bleed held them.

Nothing here draws from a random stream: the anticoagulant of a stay is chosen
by a hash of the patient and encounter ids, the same choice in the stay and at
discharge.

Background: see Issue #3277 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from clinosim import determinism
from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import AntithromboticPlanSpec, DiseaseProtocol
from clinosim.types.patient import PatientProfile

_ANTICOAGULANT_CLASSES = frozenset({"anticoagulant.doac", "anticoagulant.vka"})


@dataclass(frozen=True)
class PlanStep:
    """One action of the plan on one day: ``start`` an agent (``spec`` is its
    drug entry, the in-stay dose with its loading dose) or ``stop`` it."""

    action: str
    spec: dict[str, Any]


def _classes(drug_name: str) -> set[str]:
    from clinosim.modules import drug_safety

    return set(drug_safety.resolve_classes(drug_name) or ())


def _entries(protocol: DiseaseProtocol, block: str, country_key: str) -> list[dict[str, Any]]:
    entries = (protocol.drugs.get(block) or {}).get(country_key) or []
    return [entries] if isinstance(entries, dict) else [e for e in entries if isinstance(e, dict)]


def has_home_anticoagulant(patient: PatientProfile) -> bool:
    """True when the patient takes an oral anticoagulant at home."""
    meds = [*(patient.baseline_chronic_medications or []), *(patient.current_medications or [])]
    return any(_ANTICOAGULANT_CLASSES & _classes(m.drug_name) for m in meds if m.drug_name)


def is_anticoagulant_indicated(
    patient: PatientProfile, protocol: DiseaseProtocol, plan: AntithromboticPlanSpec
) -> bool:
    """True when the patient has a chronic condition of the plan's
    ``oac_indication_codes`` (atrial fibrillation), or takes an oral
    anticoagulant at home.

    The patient's chronic list is the single source of truth: it holds the
    atrial fibrillation the population model gave the patient, and the one the
    protocol's ``implied_chronic_codes`` added for the share of patients that
    ``implied_chronic_prevalence.yaml`` gives it. The problem list, the
    discharge prescription and the narratives read the same list."""
    for c in patient.chronic_conditions or []:
        code = str(getattr(c, "code", c) or "")
        if code and any(code.startswith(prefix) for prefix in plan.oac_indication_codes):
            return True
    return has_home_anticoagulant(patient)


def is_dapt(plan: AntithromboticPlanSpec, severity: str) -> bool:
    """True when a stay of ``severity`` (a minor stroke) gets short-term dual
    antiplatelet therapy."""
    return severity in plan.dapt_severities


def without_home_anticoagulants(meds: list[Any]) -> list[Any]:
    """``meds`` without the oral anticoagulants (the forced-scenario knob ``anticoagulant_choice`` leaves the
    patient indicated for the plan's agent but not on one at home)."""
    return [m for m in meds if not (m.drug_name and _ANTICOAGULANT_CLASSES & _classes(m.drug_name))]


def chosen_anticoagulant(
    protocol: DiseaseProtocol,
    plan: AntithromboticPlanSpec,
    country_key: str,
    patient_id: str,
    encounter_id: str,
    forced_drug_id: str | None = None,
) -> dict[str, Any] | None:
    """The anticoagulant of the stay: a hash-weighted choice among the block's
    oral entries by their ``probability`` (DOAC 0.8 / warfarin 0.2).

    ``forced_drug_id`` is the test-only knob of a forced scenario (``PatientProfile.anticoagulant_choice``):
    the entry of that ``drug_id`` is chosen, and a block without it raises. ``None`` in every other run."""
    entries = [
        e for e in _entries(protocol, plan.anticoagulant_block, country_key) if str(e.get("route", "PO")) == "PO"
    ]
    if not entries:
        return None
    if forced_drug_id is not None:
        forced = [e for e in entries if e.get("drug_id") == forced_drug_id]
        if not forced:
            raise ValueError(f"anticoagulant_choice {forced_drug_id!r} is not an oral entry of the plan's block")
        return forced[0]
    ids = tuple(str(i) for i in range(len(entries)))
    weights = tuple(float(e.get("probability", 1.0)) for e in entries)
    pick = determinism.sha_weighted_choice(f"antithrombotic|{patient_id}|{encounter_id}", ids, weights)
    return entries[int(pick)]


def _antiplatelets(
    protocol: DiseaseProtocol, plan: AntithromboticPlanSpec, country_key: str, dapt: bool
) -> list[dict[str, Any]]:
    entries = _entries(protocol, plan.antiplatelet_block, country_key)
    # The second agent of DAPT is given for ``dapt_days`` only.
    return [
        {**e, "duration_days": plan.dapt_days} if e.get("dapt_addon") else e
        for e in entries
        if dapt or not e.get("dapt_addon")
    ]


def _in_stay_dose(spec: dict[str, Any]) -> dict[str, Any]:
    """The entry with its in-stay dose: the loading dose, then the maintenance
    dose ("160-300mg PO loading, then 100mg PO daily")."""
    loading = spec.get("loading_dose")
    if not loading:
        return spec
    return {**spec, "dose": f"{loading} loading, then {spec.get('dose', '')}"}


def steps_for_day(
    patient: PatientProfile,
    protocol: DiseaseProtocol,
    *,
    severity: str,
    country_key: str,
    encounter_id: str,
    day: int,
    is_running: Callable[[str], bool],
    hemorrhage: bool,
) -> list[PlanStep]:
    """The antithrombotic steps of ``day`` of the stay (empty for a protocol
    without a plan, or a day with none).

    A patient already on an oral anticoagulant at home continues it (the home
    medication order) and gets nothing more. A patient with an indication
    gets aspirin from the antiplatelet start day until the anticoagulant starts
    on the start day of the severity, then the anticoagulant alone. Every other
    patient gets aspirin, plus clopidogrel for a minor stroke. After an
    intracranial hemorrhage (hemorrhagic transformation) none is started, and
    none is stopped: the complication's ``hold_antithrombotics`` stopped every
    running agent at its onset (Issue #4295), and the plan step of a loop day
    runs before the complications of that day, so a step that sees the
    hemorrhage is of a later day and nothing of the plan is running.
    ``is_running`` tells whether a drug's order is running.
    """
    plan = getattr(protocol, "antithrombotic_plan", None)
    if plan is None:
        return []
    country_plan = plan.by_country.get(country_key)
    if country_plan is None:
        return []
    if hemorrhage:
        return []
    dapt = is_dapt(plan, severity)
    single = _antiplatelets(protocol, plan, country_key, dapt=dapt)
    anticoagulant = chosen_anticoagulant(
        protocol, plan, country_key, patient.patient_id, encounter_id, patient.anticoagulant_choice
    )
    if has_home_anticoagulant(patient):
        return []
    steps: list[PlanStep] = []
    if is_anticoagulant_indicated(patient, protocol, plan) and anticoagulant is not None:
        start_day = country_plan.anticoagulant_start_day[severity]
        aspirin = [e for e in single if not e.get("dapt_addon")]
        if day == country_plan.antiplatelet_start_day and day < start_day:
            steps.extend(PlanStep("start", _in_stay_dose(e)) for e in aspirin)
        if day == start_day:
            steps.extend(PlanStep("stop", e) for e in aspirin if is_running(str(e.get("drug_id", ""))))
            steps.append(PlanStep("start", anticoagulant))
        return steps
    start_day = country_plan.dapt_start_day if dapt else country_plan.antiplatelet_start_day
    if day == start_day:
        steps.extend(PlanStep("start", _in_stay_dose(e)) for e in single)
    return steps


def started_in_stay_keys(protocol: DiseaseProtocol, country_key: str) -> frozenset[str]:
    """Drug keys of the plan's antiplatelet and anticoagulant agents: one the
    patient was started on in this stay is carried to discharge by the plan,
    not by the generic transcription of the stay's new medications."""
    plan = getattr(protocol, "antithrombotic_plan", None)
    if plan is None:
        return frozenset()
    entries = [*_entries(protocol, plan.antiplatelet_block, country_key)]
    entries += _entries(protocol, plan.anticoagulant_block, country_key)
    return frozenset(drug_key(str(e.get("drug_id", ""))) for e in entries) - {""}


def discharge_specs(
    patient: PatientProfile,
    protocol: DiseaseProtocol,
    block_name: str,
    *,
    severity: str,
    country_key: str,
    encounter_id: str,
    prescribed: list[str],
    hemorrhage: bool = False,
) -> list[dict[str, Any]] | None:
    """The drug entries the plan gives to the discharge prescription from the
    protocol's ``block_name`` block; ``None`` when the block is not one of the
    plan's (the caller reads it as any other discharge block).

    The anticoagulant block yields the stay's anticoagulant for a patient with
    an indication (nothing when ``prescribed`` already holds an anticoagulant,
    the home one); the antiplatelet block yields aspirin, plus clopidogrel for
    a minor stroke, for a patient without one.

    ``hemorrhage`` (Issue #4294): a bleed held the stay's antithrombotics (the
    hemorrhagic transformation's ``hold_antithrombotics`` stop markers, read by
    ``complication_actions.held_antithrombotics``). As in the stay
    (:func:`steps_for_day`: after the hemorrhage every agent is stopped and none
    is started), neither block yields anything: the protocol's own decision
    ``hemorrhagic_transformation_detected`` -> ``hold_all_antithrombotics``. When
    to restart is a later decision, not the discharge prescription's.
    """
    plan = getattr(protocol, "antithrombotic_plan", None)
    if plan is None or block_name not in (plan.antiplatelet_block, plan.anticoagulant_block):
        return None
    if hemorrhage:
        return []
    indicated = is_anticoagulant_indicated(patient, protocol, plan)
    if block_name == plan.antiplatelet_block:
        if indicated:
            return []
        return _antiplatelets(protocol, plan, country_key, dapt=is_dapt(plan, severity))
    if not indicated or any(_ANTICOAGULANT_CLASSES & _classes(name) for name in prescribed if name):
        return []
    chosen = chosen_anticoagulant(
        protocol, plan, country_key, patient.patient_id, encounter_id, patient.anticoagulant_choice
    )
    return [chosen] if chosen else []
