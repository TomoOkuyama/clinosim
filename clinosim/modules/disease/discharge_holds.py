"""Decides which home medications a disease protocol holds at discharge and when such a hold is
lifted. It returns the drugs held off the discharge prescription, which the simulator records as
held medications and the discharge documents name, and the rule for restarting them at an
outpatient visit. It sets the discharge medication list and the held-medication records.

The home medications a disease protocol holds at discharge (Issue #4243).

A protocol's ``medication_holds`` entry with ``applies_at_discharge`` holds its
drugs on the discharge prescription (Issues #3441, #4221), the patient's home
medications included. :func:`discharge_hold_drug_keys` is that rule, by drug
identity; :func:`held_home_medications` names the home medications it kept off
a discharge prescription. The simulator's write-back of the stay records them
as held medications and the discharge documents name them, from this one
function. :func:`resumption_due` is the restart rule of such a hold (an
entry's ``resume`` block, Issue #4288; a renal-recovery condition for the
holds of an acute kidney injury, Issue #4350), applied at an outpatient visit.
Draws nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any

from clinosim.codes.drugs import drug_key
from clinosim.codes.valuesets import concept_group, iter_chronic_codes
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.disease.protocol_blocks import HoldResumeSpec, MedicationHoldSpec


def discharge_hold_drug_keys(protocol: Any) -> frozenset[str]:
    """The drug keys of ``protocol``'s ``medication_holds`` entries that apply
    at discharge (``applies_at_discharge``; the default is admission only)."""
    keys: set[str] = set()
    for hold in _o(protocol, "medication_holds", None) or []:
        if not hold.get("applies_at_discharge", False):
            continue
        for drug in hold.get("drugs", []) or []:
            if key := drug_key(str(drug)):
                keys.add(key)
    return frozenset(keys)


def held_home_medications(protocol: Any, home_medications: Iterable[Any], prescribed: Iterable[str]) -> list[Any]:
    """The home medications (``HomeMedication`` or dict) that ``protocol``
    holds at discharge and that are not among the ``prescribed`` drug names,
    each drug once, in home-list order."""
    held_keys = discharge_hold_drug_keys(protocol) if protocol is not None else frozenset()
    if not held_keys:
        return []
    on_rx = {drug_key(str(name)) for name in prescribed}
    out: list[Any] = []
    seen: set[str] = set()
    for med in home_medications or []:
        key = drug_key(str(_o(med, "drug_name", "") or ""))
        if key and key in held_keys and key not in on_rx and key not in seen:
            seen.add(key)
            out.append(med)
    return out


def held_drug_keys(hold: Any) -> frozenset[str]:
    """The drug keys a held medication (``HeldMedication`` or dict) covers
    (Issue #4288): every drug of the discharge-hold entry of its protocol
    (``reason``) that names its drug, the class held together (all oral
    anticoagulants after an intracerebral hemorrhage); the drug alone when
    no protocol entry names it."""
    from clinosim.modules.disease import known_disease_ids
    from clinosim.modules.disease.protocol import load_disease_protocol

    key = drug_key(str(_o(_o(hold, "medication", None), "drug_name", "") or ""))
    reason = str(_o(hold, "reason", "") or "")
    protocol = load_disease_protocol(reason) if reason in known_disease_ids() else None
    for entry in _o(protocol, "medication_holds", None) or []:
        if not entry.get("applies_at_discharge", False):
            continue
        keys = {k for d in entry.get("drugs", []) or [] if (k := drug_key(str(d)))}
        if key in keys:
            return frozenset(keys)
    return frozenset({key}) if key else frozenset()


def hold_resume_rule(protocol: Any, drug_name: str) -> HoldResumeSpec | None:
    """The ``resume`` rule of ``protocol``'s discharge hold of ``drug_name``
    (the first ``applies_at_discharge`` entry that names the drug), ``None``
    when the entry has none or no discharge hold names the drug."""
    key = drug_key(str(drug_name))
    for hold in _o(protocol, "medication_holds", None) or []:
        if not hold.get("applies_at_discharge", False):
            continue
        if key and key in {drug_key(str(d)) for d in hold.get("drugs", []) or []}:
            return MedicationHoldSpec.model_validate(hold).resume
    return None


def resume_rule(hold: Any) -> HoldResumeSpec | None:
    """The restart rule of the held medication ``hold`` (``HeldMedication`` or
    dict): for a protocol hold (``reason`` a disease id) the ``resume`` block of
    the protocol's discharge hold of its drug (:func:`hold_resume_rule`); for
    a hold of the acute kidney injury course (``AKI_HOLD_REASON``, Issue
    #4350) the ``resume`` block of ``renal/reference_data/aki_response.yaml``
    for its drug (``renal.aki_response.aki_hold_resume_when``); for a hold of
    the lactate (``LACTATE_HOLD_REASON``, Issue #4434) the ``resume_when`` of
    ``lactate_hold`` in the same file; ``None`` otherwise (a renal hold is
    re-evaluated by the discharge's renal rules)."""
    from clinosim.modules.disease import known_disease_ids
    from clinosim.modules.disease.protocol import load_disease_protocol
    from clinosim.types.patient import AKI_HOLD_REASON, LACTATE_HOLD_REASON

    reason = str(_o(hold, "reason", "") or "")
    drug = str(_o(_o(hold, "medication", None), "drug_name", "") or "")
    if reason == AKI_HOLD_REASON:
        from clinosim.modules.renal.aki_response import aki_hold_resume_when

        return HoldResumeSpec(when=aki_hold_resume_when(drug)) if drug else None
    if reason == LACTATE_HOLD_REASON:
        from clinosim.modules.renal.aki_response import lactate_hold_resume_when

        return HoldResumeSpec(when=lactate_hold_resume_when())
    if reason not in known_disease_ids():
        return None
    return hold_resume_rule(load_disease_protocol(reason), drug)


def resumption_due(hold: Any, visit_day: date, chronic_conditions: Iterable[Any], *, creatinine: float | None) -> bool:
    """Whether an outpatient visit on ``visit_day`` restarts the held home
    medication ``hold`` (``HeldMedication`` or dict, Issue #4288): the hold is
    open and its restart rule (:func:`resume_rule`) is met.

    - ``after_days`` with ``indication``: the patient has a chronic condition
      of the ``indication`` group and ``visit_day`` is at least ``after_days``
      after the first day of the stay (``admitted_on``; the discharge day
      ``held_on`` when the stay's start is not recorded).
    - ``when: renal_recovered`` (Issue #4350): the visit resulted a
      ``creatinine`` (mg/dL) that no longer meets the acute kidney injury
      definition against the hold's ``baseline_creatinine``
      (``renal.aki_response.renal_recovered``). Without either value the hold
      stays open.
    - ``when: never``: never due."""
    from clinosim.types.patient import RESUME_WHEN_RENAL_RECOVERED

    if _o(hold, "ended_on", None) is not None:
        return False
    rule = resume_rule(hold)
    if rule is None:
        return False
    if rule.when is not None:
        baseline = _o(hold, "baseline_creatinine", None)
        if rule.when != RESUME_WHEN_RENAL_RECOVERED or creatinine is None or baseline is None:
            return False
        from clinosim.modules.renal.aki_response import renal_recovered

        return renal_recovered(float(creatinine), float(baseline))
    start = _o(hold, "admitted_on", None) or _o(hold, "held_on", None)
    if start is None or rule.indication is None or rule.after_days is None:
        return False
    group = concept_group(rule.indication)
    if not any(group.contains(code) for code in iter_chronic_codes(chronic_conditions)):
        return False
    return (visit_day - start).days >= rule.after_days
