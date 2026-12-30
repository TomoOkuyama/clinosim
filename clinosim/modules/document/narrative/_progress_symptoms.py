"""Writes the respiratory symptom a daily progress note's Subjective states: how breathing is going, from the
respiratory rate, oxygen saturation (SpO2) and oxygen therapy of the latest reading of the period against the
previous period, for the diseases listed in `reference_data/progress_symptoms.yaml`.

Whether the symptom is new or resolved is decided as in the Objective section. The CIF holds no cough, wheeze or
sputum, so none is stated.

Background: see Issues #3454, #4016 for the discussion behind this module."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.locale.i18n import t
from clinosim.locale.localized import normalize_lang
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.disease import known_disease_ids
from clinosim.modules.document.narrative._state_change import (
    RespiratoryDirectionRule,
    RespiratoryPeriod,
    Transition,
    classify_transition,
)

if TYPE_CHECKING:
    from clinosim.types.document import NarrativeContext

__all__ = ["ProgressSymptomRules", "load_progress_symptom_rules", "respiratory_symptom_line"]

_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "progress_symptoms.yaml"


class _RespiratoryGroup(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    diseases: list[str] = Field(min_length=1)
    dyspnea_terms: dict[str, list[str]]

    @model_validator(mode="after")
    def _valid(self) -> _RespiratoryGroup:
        if "en" not in self.dyspnea_terms or not self.dyspnea_terms["en"]:
            raise ValueError("progress_symptoms.yaml: dyspnea_terms need English terms")
        known = set(known_disease_ids())
        unknown = sorted(d for d in self.diseases if d not in known)
        if unknown:
            raise ValueError(f"progress_symptoms.yaml: unknown disease ids {unknown}")
        return self


class _WithdrawalGroup(BaseModel):
    """The withdrawal heart-rate line of the progress note (Issue #4501)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    diseases: list[str] = Field(min_length=1)
    heart_rate_above_bpm: int = Field(gt=0)

    @model_validator(mode="after")
    def _valid(self) -> _WithdrawalGroup:
        unknown = sorted(set(self.diseases) - set(known_disease_ids()))
        if unknown:
            raise ValueError(f"progress_symptoms.yaml: unknown disease ids {unknown}")
        return self


class ProgressSymptomRules(BaseModel):
    """``progress_symptoms.yaml`` (Issues #3454, #4501)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    respiratory: _RespiratoryGroup
    withdrawal: _WithdrawalGroup


@lru_cache(maxsize=1)
def load_progress_symptom_rules() -> ProgressSymptomRules:
    """The respiratory and withdrawal disease groups (``progress_symptoms.yaml``)."""
    return ProgressSymptomRules.model_validate(load_validated_yaml(_YAML, ProgressSymptomRules))


def _min_change(vital: str) -> float:
    """The move of ``vital`` that is a change worth stating: the ``min_change``
    of its ``progress_exam.yaml`` course item."""
    from clinosim.modules.document.narrative._progress_exam import load_progress_exam_rules

    for item in load_progress_exam_rules().course_items:
        if item.vital == vital and item.min_change is not None:
            return item.min_change
    raise ValueError(f"progress_exam.yaml: no min_change for course item {vital!r}")


# The course items of ``progress_exam.yaml`` that make up breathing, and the
# ``finding_states`` states that say a finding is present at the latest reading
# (``_PRESENT``) or was present, or still within its exit margin, over the
# previous period (``_PRIOR``).
_BREATHING_ITEMS = (("respiratory_rate", "high"), ("spo2", "low"), ("on_oxygen", "high"))
_PRESENT = frozenset({Transition.NEW, Transition.PERSISTING, Transition.UNOBSERVED_BEFORE})
_PRIOR = frozenset({Transition.PERSISTING, Transition.IMPROVING, Transition.RESOLVED, Transition.BORDERLINE})


def _breathing_state(states: dict[tuple[str, str], str]) -> str:
    """The one state of the breathing line from the ``finding_states`` of its
    items (Issue #4016): the Subjective says new / resolved exactly when the
    Objective's findings do, with the same entry limit and exit margin.
    ``"stable"`` when nothing is present and no course is to be stated (a value
    inside the exit margin is borderline, neither resolved nor new)."""
    seen = {states.get(item, Transition.UNKNOWN) for item in _BREATHING_ITEMS}
    now, prior = bool(seen & _PRESENT), bool(seen & _PRIOR)
    if now and prior:
        return "present_both"
    if now:
        return Transition.NEW if Transition.NEW in seen else "present"
    if Transition.IMPROVING in seen:
        return Transition.IMPROVING
    if Transition.RESOLVED in seen and Transition.BORDERLINE not in seen:
        return Transition.RESOLVED
    return Transition.STABLE


def _direction_rule() -> RespiratoryDirectionRule:
    """The breathing direction between two periods (Issue #4503): the
    respiratory rate is better lower, the SpO2 higher, each by its
    ``min_change``."""
    return RespiratoryDirectionRule(
        better_when_higher={"respiratory_rate": False, "spo2": True},
        min_change={vital: _min_change(vital) for vital in ("respiratory_rate", "spo2")},
    )


def _detail(prev: dict[str, Any], cur: dict[str, Any], lang: str, *, with_prev: bool) -> str:
    bits: list[str] = []
    for vital, key in (("respiratory_rate", "rr"), ("spo2", "spo2")):
        now = _o(cur, vital, None)
        if now is None:
            continue
        before = _o(prev, vital, None) if with_prev else None
        now_text = f"{float(now):.0f}"
        before_text = None if before is None else f"{float(before):.0f}"
        value = now_text if before_text in (None, now_text) else f"{before_text} → {now_text}"
        bits.append(t(f"progress.resp_detail_{key}", lang, v=value))
    return t("progress.resp_detail", lang, list=t("list_sep.serial", lang).join(bits)) if bits else ""


def respiratory_symptom_line(ctx: NarrativeContext, today: list, prev: list) -> str:
    """How breathing is going since the previous period, or ``""`` for a
    disease outside the respiratory group or a period without a reading.
    Dyspnea is named only for a disease whose chief complaint is dyspnea."""
    from clinosim.modules.document.narrative._progress_state import finding_states
    from clinosim.modules.document.narrative._vitals_line import latest_vitals_set

    rules = load_progress_symptom_rules().respiratory
    disease_id = getattr(getattr(ctx, "disease_protocol", None), "disease_id", "") or ""
    if disease_id not in rules.diseases or not today:
        return ""
    lang = ctx.target_lang
    code = normalize_lang(lang)
    from clinosim.modules.document.narrative.renderers.section_builders.chief_complaint import (
        chief_complaint_texts,
    )

    complaint = " ".join(chief_complaint_texts(ctx)).lower()
    terms = rules.dyspnea_terms.get(code) or rules.dyspnea_terms["en"]
    family = "dyspnea" if any(term.lower() in complaint for term in terms) else "status"

    cur, before = latest_vitals_set(today), latest_vitals_set(prev) if prev else {}
    detail = _detail(before, cur, lang, with_prev=bool(prev))
    state = _breathing_state(finding_states(ctx, today, prev))
    if state == "present_both":
        move = classify_transition(
            RespiratoryPeriod(before, bool(_o(before, "on_supplemental_oxygen", False))),
            RespiratoryPeriod(cur, bool(_o(cur, "on_supplemental_oxygen", False))),
            _direction_rule(),
        )
        # The phrase keys spell an unchanged present-both course "persistent".
        state = "persistent" if move is Transition.PERSISTING else move
    if state == Transition.STABLE:
        return t("progress.resp_status_stable", lang, detail=detail)
    return t(f"progress.resp_{family}_{state}", lang, detail=detail)
