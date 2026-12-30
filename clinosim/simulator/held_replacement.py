"""Decides what happens to a held home medication when the patient has meanwhile started a drug that must not be
combined with it (an ARB held for acute kidney injury, an ACE inhibitor started by a later stay).

Which pairs must not be combined is the reconciliation decision of the drug safety rules
(``drug_safety.reconciliation_drops_candidate``); which drugs wait for the kidneys is the restart rule of the hold
(``disease.discharge_holds.resume_rule``) and the AKI hold list (``renal.aki_response.holds_for_aki``). No drug is
named here and no random number is drawn.

Three places read it (Issues #4764, #4765): a visit does not restart such a held drug (the hold ends with the
outcome ``replaced``), a discharge does not start the second drug of the pair while the kidneys have not recovered,
and a discharge that does start it ends the hold. A discharge does not restart the held drug itself before
the recovery either.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from clinosim.codes.drugs import drug_key
from clinosim.fired_counters import count
from clinosim.types.patient import RENAL_HOLD_REASON, RESUME_WHEN_RENAL_RECOVERED


def replacing_verdict(drug_name: str, current_medications: Iterable[Any]) -> Any | None:
    """The reconciliation verdict by which a long-term drug the patient takes rules out ``drug_name``, or ``None``.

    A bounded course (``course_end``) replaces nothing: it ends. The drug itself among the current medications is
    not a second drug.

    Args:
        drug_name: The held drug.
        current_medications: The patient's ``HomeMedication`` list.

    Returns:
        The first ``SafetyVerdict`` under which the reconciliation drops ``drug_name``, or ``None``.
    """
    from clinosim.modules import drug_safety

    key = drug_key(drug_name)
    taken = [
        m.drug_name for m in current_medications if m.drug_name and not m.course_end and drug_key(m.drug_name) != key
    ]
    return next(
        (
            v
            for v in drug_safety.check_candidate_against_active(drug_name, taken)
            if drug_safety.reconciliation_drops_candidate(v, drug_name)
        ),
        None,
    )


def is_held_for_the_kidneys(hold: Any) -> bool:
    """True when the hold waits for renal function: a renal hold, or a restart rule that reads renal recovery."""
    from clinosim.modules.disease.discharge_holds import resume_rule

    if hold.reason == RENAL_HOLD_REASON:
        return True
    rule = resume_rule(hold)
    return rule is not None and rule.when == RESUME_WHEN_RENAL_RECOVERED


def waiting_hold(
    drug_name: str,
    holds: Sequence[Any],
    current_medications: Sequence[Any],
    creatinine: float | None,
) -> tuple[Any, Any | None] | None:
    """The open hold whose unmet renal recovery keeps ``drug_name`` off a discharge prescription.

    It applies to a drug the patient does not take now, while the hold's restart rule reads the renal recovery and
    ``creatinine`` (mg/dL, the stay's last) does not show it (without a creatinine or a baseline the recovery is not
    shown, as at a visit), and the drug is either

    * the held drug (or one of the class the hold covers): the discharge would restart it from the baseline list
      although the stay's own AKI course has ended, or
    * the other drug of an exclusive pair with it that the AKI hold list holds for the same reason: starting it
      would get around the hold.

    Args:
        drug_name: The drug about to be prescribed.
        holds: The patient's ``HeldMedication`` list.
        current_medications: The patient's ``HomeMedication`` list.
        creatinine: The last creatinine resulted by the discharge, or ``None``.

    Returns:
        ``(hold, verdict)`` (``verdict`` is ``None`` for the held drug itself), or ``None`` when the drug may be
        prescribed.
    """
    from clinosim.modules import drug_safety
    from clinosim.modules.disease.discharge_holds import held_drug_keys, resume_rule
    from clinosim.modules.renal.aki_response import holds_for_aki, is_renal_recovered

    key = drug_key(drug_name)
    if key in {drug_key(m.drug_name) for m in current_medications if m.drug_name}:
        return None
    for hold in holds:
        if hold.hold_end_date is not None:
            continue
        rule = resume_rule(hold)
        if rule is None or rule.when != RESUME_WHEN_RENAL_RECOVERED:
            continue
        baseline = hold.baseline_creatinine
        if creatinine is not None and baseline is not None and is_renal_recovered(creatinine, float(baseline)):
            continue
        if key in held_drug_keys(hold):
            return hold, None
        if not holds_for_aki(drug_name):
            continue
        for verdict in drug_safety.check_candidate_against_active(drug_name, [hold.medication.drug_name]):
            if drug_safety.reconciliation_drops_candidate(verdict, drug_name):
                return hold, verdict
    return None


def log_pair_skip(
    patient: Any,
    drug_name: str,
    drug_name_ja: str,
    verdict: Any,
    encounter_id: str,
    at: datetime,
) -> None:
    """Log on ``patient.safety_skip_log`` that ``drug_name`` was not given because of ``verdict``'s pair."""
    from clinosim.modules import drug_safety
    from clinosim.modules.drug_safety.verdict import SafetySkipEntry

    conflict_en, conflict_ja = drug_safety.conflict_display(verdict)
    patient.safety_skip_log.append(
        SafetySkipEntry(
            encounter_id=encounter_id,
            candidate_drug=drug_name,
            candidate_drug_ja=drug_safety.japanese_display(drug_name) or drug_name_ja or drug_name,
            active_conflict=conflict_en,
            active_conflict_ja=conflict_ja,
            verdict=verdict,
            substituted_with=None,
            substituted_with_ja=None,
            context_hint="held_medication",
            timestamp=at.isoformat(),
        )
    )


def end_as_replaced(hold: Any, verdict: Any, patient: Any, encounter_id: str, at: datetime) -> None:
    """End ``hold`` with the outcome ``replaced`` on the day of ``at`` and log why the drug is not restarted."""
    hold.hold_end_date = at.date()
    hold.outcome = "replaced"
    med = hold.medication
    log_pair_skip(patient, med.drug_name, med.drug_name_ja, verdict, encounter_id, at)
    count("held_medication.ended.replaced")
