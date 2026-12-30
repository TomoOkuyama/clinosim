"""Words the drug-safety events (a drug considered but avoided, held, substituted, switched or de-escalated) once, for
both the deterministic template text and the LLM prompt, so the two paths state the same facts.

A safety-skip entry records a drug that was considered but avoided, held,
substituted, switched or de-escalated. The deterministic template renders it
in the plan section (``safety_skips.*`` phrases); the LLM prompt receives the
same facts as a leading-marker bullet (``safety_skips_prompt.*`` phrases).
Both read the event the same way through :func:`safety_skip_line`.

Background: see Issue #2519 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from datetime import datetime

from clinosim.codes.drugs import drug_key
from clinosim.locale.i18n import t
from clinosim.locale.loader import hold_reason_change
from clinosim.locale.localized import localized_field
from clinosim.modules._shared import (
    COMPLICATION_ANTICOAGULATION_WITHHELD_RULE,
    DISCHARGE_AKI_HOLD_RULE,
    DISCHARGE_BLEED_WITHHOLD_RULE,
    DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE,
    DISCHARGE_LACTATE_HOLD_RULE,
    DISCHARGE_RENAL_WITHHOLD_RULE,
)
from clinosim.modules.document.narrative._as_of import recorded_by

__all__ = [
    "complication_withhold_skips",
    "discharge_home_anticoagulant_kept_skips",
    "discharge_bleed_withhold_skips",
    "discharge_renal_withhold_skips",
    "known_by_hospital_day",
    "progress_note_safety_skips",
    "safety_skip_line",
]

# event_type -> phrase-key stem; an absent or unknown event is the legacy
# pair-conflict avoidance (Issue #1403).
_EVENT_STEMS = {
    "hold": "hold",
    "substitute": "substitute",
    "switch": "switch",
    "deescalate": "deescalate",
}
_EVENTS_WITHOUT_SUBSTITUTE_VARIANT = frozenset({"hold"})
# conflict_kind -> phrase-key stem of an avoidance that is not a drug-drug
# conflict (the conflict is the allergy or the condition, not a drug).
_AVOID_KIND_STEMS = {"allergy": "avoid_allergy", "disease": "avoid_condition"}
# rule_id of the hold logged while writing the discharge prescription
# (``simulator/discharge_rx.py``): a decision about the prescription, not a
# hold during the stay.
_DISCHARGE_HOLD_RULE = "discharge-medication-hold"
# Issue #4266: the discharge holds, the renal withhold of a planned drug included
# (stated by the discharge summary's hospital course, not by the progress notes).
# Issue #4284: and the planned agent left off for the one the patient takes.
# Issue #4294: and an antithrombotic a bleed held, not restarted at discharge.
# Issue #4434: and the drugs held for acute kidney injury or a high lactate.
_DISCHARGE_RULES = frozenset(
    {
        _DISCHARGE_HOLD_RULE,
        DISCHARGE_RENAL_WITHHOLD_RULE,
        DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE,
        DISCHARGE_BLEED_WITHHOLD_RULE,
        DISCHARGE_AKI_HOLD_RULE,
        DISCHARGE_LACTATE_HOLD_RULE,
    }
)
# Issue #3458: only a rule of ``contraindicated`` severity is a contraindication;
# a drug-drug avoidance of a lower severity is an interaction risk.
_INTERACTION_SEVERITIES = frozenset({"minor", "moderate", "major"})


def _identity(name: object) -> str:
    """The drug identity of a name (``KCl`` and ``塩化カリウム`` are one drug),
    the lower-cased text itself for a reason that is not a drug."""
    text = str(name or "").strip()
    return drug_key(text) or text.lower()


def _is_stop_not_for_this_note(skip: dict, stops: Mapping[str, str]) -> bool:
    """True for a stop event (one with a ``stopped_on_day``) the note's stop
    status does not put in its period (Issue #3963). A hold is not a stop: no
    stop order exists for a drug that was never ordered (Issue #3972), so only
    its day (``known_by_hospital_day``) decides."""
    if str(skip.get("event_type") or "avoid").lower() == "hold":
        return False
    return bool(skip.get("stopped_on_day")) and stops.get(drug_key(str(skip.get("considered") or ""))) != "now"


def complication_withhold_skips(skips: list[dict]) -> list[dict]:
    """The anticoagulant withholds a complication's treatment recorded (Issues #3960,
    #3972), one per drug (the first), for the discharge summary's hospital course."""
    out: list[dict] = []
    seen: set[str] = set()
    for skip in skips:
        if skip.get("rule_id") != COMPLICATION_ANTICOAGULATION_WITHHELD_RULE:
            continue
        ref = _identity(skip.get("considered"))
        if ref not in seen:
            seen.add(ref)
            out.append(skip)
    return out


def _first_per_drug(skips: list[dict], rule_id: str) -> list[dict]:
    """The entries of ``rule_id``, one per drug (the first)."""
    out: list[dict] = []
    seen: set[str] = set()
    for skip in skips:
        if skip.get("rule_id") != rule_id:
            continue
        ref = _identity(skip.get("considered"))
        if ref not in seen:
            seen.add(ref)
            out.append(skip)
    return out


def discharge_renal_withhold_skips(skips: list[dict]) -> list[dict]:
    """The drugs the discharge prescription left off for the creatinine
    clearance (Issue #4266), one per drug (the first), for the discharge
    summary's hospital course."""
    return _first_per_drug(skips, DISCHARGE_RENAL_WITHHOLD_RULE)


def discharge_home_anticoagulant_kept_skips(skips: list[dict]) -> list[dict]:
    """The planned agents the discharge prescription left off because the
    patient already takes another of the class (Issue #4284), one per drug
    (the first), for the discharge summary's hospital course."""
    return _first_per_drug(skips, DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE)


def discharge_bleed_withhold_skips(skips: list[dict]) -> list[dict]:
    """The anticoagulants and antiplatelets a bleed held in hospital and the
    discharge prescription did not restart (Issue #4294), one per drug (the
    first), for the discharge summary's hospital course and the discharge
    instructions."""
    out: list[dict] = []
    seen: set[str] = set()
    for skip in skips:
        if skip.get("rule_id") != DISCHARGE_BLEED_WITHHOLD_RULE:
            continue
        ref = _identity(skip.get("considered"))
        if ref not in seen:
            seen.add(ref)
            out.append(skip)
    return out


def known_by_hospital_day(skips: list[dict], hospital_day: int | None, *, as_of: datetime | None = None) -> list[dict]:
    """The events a note written on ``hospital_day`` (1-based; the admission
    day is 1) at ``as_of`` can state (Issues #3914, #4560): an event dated
    ``stopped_on_day`` later than the note has not happened yet, nor has one
    logged (``timestamp``) after ``as_of`` (``_as_of.recorded_by``; an event
    without a day number is placed by its logged time). An event with neither,
    or a note without a day and time (a whole-stay document), is kept."""
    if as_of is not None:
        skips = recorded_by(skips, _naive(as_of), key="timestamp")
    if hospital_day is None:
        return list(skips)
    return [s for s in skips if not s.get("stopped_on_day") or int(s["stopped_on_day"]) <= hospital_day]


def _naive(when: datetime) -> datetime:
    """``when`` without its zone: the log times are written without one."""
    return when.replace(tzinfo=None)


def progress_note_safety_skips(
    skips: list[dict],
    held_refs: Collection[str] = (),
    *,
    hospital_day: int | None = None,
    stops: Mapping[str, str] | None = None,
    as_of: datetime | None = None,
) -> list[dict]:
    """The safety events a daily progress note's plan states (Issue #3411):
    the in-stay ones, one hold per drug and each other event once.

    A hold logged by the discharge prescription is left to the discharge
    documents; a drug is held once, by the first hold event (a protocol logs
    the admission hold and the discharge one for the same drug); and a drug
    the day's medication record already names as held (``held_refs``: drug
    keys) is not stated a second time, its record carrying the day's reason. With
    ``hospital_day`` a switch dated after the note's own day is left out
    (Issue #3914), and with ``as_of`` (the note's authored time) an event
    logged after it (Issue #4560). With ``stops`` (``_medication_plan.drug_stop_status``, the
    source of the note's medication lists) a stop is stated only in the note
    whose period holds the stop order (Issue #3963): a stop order placed after
    the note, or one the drug was given after, and one an earlier note
    reported are left out.
    """
    skips = known_by_hospital_day(skips, hospital_day, as_of=as_of)
    if stops is not None:
        skips = [s for s in skips if not _is_stop_not_for_this_note(s, stops)]
    out: list[dict] = []
    held = set(held_refs)
    seen: set[tuple] = set()
    for skip in skips:
        if skip.get("rule_id") in _DISCHARGE_RULES:
            continue
        # The same event logged twice (a candidate drug avoided for the same
        # reason on two orders, or one drug under two raw names; Issue #3458)
        # is stated once.
        same = (
            str(skip.get("event_type") or "avoid").lower(),
            _identity(skip.get("considered")),
            _identity(skip.get("avoided_due_to")),
            _identity(skip.get("substituted_with")),
        )
        if same in seen:
            continue
        seen.add(same)
        if str(skip.get("event_type") or "avoid").lower() == "hold":
            ref = drug_key(str(skip.get("considered") or ""))
            if ref in held:
                continue
            held.add(ref)
        out.append(skip)
    return out


def safety_skip_line(
    skip: dict,
    lang: str,
    *,
    prefix: str,
    drug_name: Callable[[str], str] | None = None,
) -> str:
    """The sentence for one safety-skip entry under the ``prefix`` phrase set
    (``"safety_skips"`` or ``"safety_skips_prompt"``). ``drug_name`` maps a
    drug name to its display form (the template path's katakana
    localization); identity when None."""
    event = str(skip.get("event_type") or "avoid").lower()
    stem = _EVENT_STEMS.get(event, "avoid")
    if stem == "avoid" and skip.get("conflict_kind") in _AVOID_KIND_STEMS:
        # Issue #2930: an allergy is not a co-administration conflict;
        # Issue #3283: neither is a condition.
        stem = _AVOID_KIND_STEMS[str(skip.get("conflict_kind"))]
    elif stem == "avoid" and str(skip.get("severity") or "").lower() in _INTERACTION_SEVERITIES:
        # Issue #3458: a major / moderate interaction is a risk, not a
        # contraindication; the wording follows the rule's severity. An entry
        # with no severity (an older log) keeps the legacy phrase.
        stem = "avoid_interaction"
    localize = drug_name or (lambda name: name)
    considered = localize(localized_field(skip, "considered", lang))
    # Issue #2992: the phrase supplies the sentence's own full stop, so a
    # reason written as a sentence does not end in "..".
    conflict = localized_field(skip, "avoided_due_to", lang).rstrip(" .。")
    substituted = localize(localized_field(skip, "substituted_with", lang))
    day = skip.get("stopped_on_day")
    day_phrase = (
        t("safety_skips.day_phrase_specific", lang, day=int(day)) if day else t("safety_skips.day_phrase_default", lang)
    )
    reason_key = str(skip.get("hold_reason_key") or "")
    change = hold_reason_change(reason_key, lang) if stem == "hold" and prefix == "safety_skips" else ""
    if change:
        # Issue #3411: the oral diuretic "held" at a heart-failure admission is
        # a route switch; the reason beside it is the clinical state.
        return t(
            f"{prefix}.change",
            lang,
            considered=considered,
            change=change,
            conflict=hold_reason_change(reason_key, lang, reason_text=True),
        )
    if stem in _EVENTS_WITHOUT_SUBSTITUTE_VARIANT:
        key = f"{prefix}.{stem}" if conflict or prefix != "safety_skips" else f"{prefix}.hold_no_reason"
    else:
        key = f"{prefix}.{stem}_with_sub" if substituted else f"{prefix}.{stem}_no_sub"
    return t(key, lang, considered=considered, conflict=conflict, substituted=substituted, day_phrase=day_phrase)
