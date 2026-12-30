"""Writes the sentences of the hospital-course section of a discharge summary (readmission, treatments, procedures,
complications, notable labs, medication changes).

A sentence is empty when the record holds nothing for it.

Each function reads one part of the record and returns its sentence in the
note's language, with the ``ctx`` field it read, or ``("", "")`` when the
record has nothing for it (silence, never a filler):

- :func:`readmission_sentence` — the stay is a readmission (``is_readmission``);
  the previous stay is not described, because the record holds only its id;
- :func:`treatments_sentence` — the drugs given, grouped by the tiers of
  ``drug_plan_priority.yaml``;
- :func:`procedures_sentence` — the procedures with the date each was first done;
- :func:`complications_sentence` — the in-hospital complications with the
  hospital day of onset;
- :func:`notable_labs_sentence` — panic results and results naming an
  abnormality (``lab_timeseries.select_notable_labs`` day by day), with the
  drugs given for them;
- :func:`medication_changes_sentence` — home medications at admission
  against the discharge prescription; a home medication the protocol held at
  discharge is listed as held (:func:`held_home_medications_at_discharge`,
  Issue #4243);
- :func:`withheld_anticoagulation_sentence` — a therapeutic anticoagulant a
  complication's treatment withheld, with the reason (Issue #3972);
- :func:`bleed_withheld_sentence` — an anticoagulant or antiplatelet a bleed held in
  hospital, not prescribed at discharge (Issue #4294).
- :func:`renal_withheld_sentence` — a drug the discharge prescription left off
  for the creatinine clearance, with the reason and what the follow-up decides
  (Issue #4266);
- :func:`home_anticoagulant_kept_sentence` — the oral anticoagulant the
  protocol planned, left off because the patient already takes another, which
  continues (Issue #4284);
- :func:`discharge_condition_sentence` — disposition and the Barthel Index in
  force at discharge.

The limits and the abnormality-treatment table are in
``reference_data/hospital_course.yaml``. Hospital day N is the calendar day
N-1 after admission (the admission day is hospital day 1).

Background: see Issue #3246 for the discussion behind this module.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.countries import country_code
from clinosim.datafiles import load_validated_yaml
from clinosim.locale.i18n import t
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.order.dose_text import StrengthVariant, parse_strength
from clinosim.timeutil import parse_iso_datetime

if TYPE_CHECKING:
    from clinosim.types.document import NarrativeContext

__all__ = [
    "HospitalCourseRules",
    "bleed_withheld_drug_names",
    "bleed_withheld_sentence",
    "complications_sentence",
    "discharge_condition_sentence",
    "held_home_medications_at_discharge",
    "home_anticoagulant_kept_sentence",
    "load_hospital_course_rules",
    "medication_changes_sentence",
    "notable_labs_sentence",
    "procedures_sentence",
    "previous_stroke_name",
    "readmission_sentence",
    "stroke_recurrence_sentence",
    "renal_withheld_sentence",
    "treatments_sentence",
    "withheld_anticoagulation_sentence",
]

_RULES_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "hospital_course.yaml"


class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drugs: list[str] = Field(default_factory=list)
    classes: list[str] = Field(default_factory=list)


class _Sides(BaseModel):
    model_config = ConfigDict(extra="forbid")
    high: _Response | None = None
    low: _Response | None = None


class _Treatments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_named_per_tier: int = Field(gt=0)
    excluded_classes: list[str] = Field(default_factory=list)
    excluded_drugs: list[str] = Field(default_factory=list)


class _NotableLabs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_listed: int = Field(gt=0)
    response_window_hours: float = Field(gt=0)
    responses: dict[str, _Sides] = Field(default_factory=dict)


class _MedicationChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_listed: int = Field(gt=0)


class HospitalCourseRules(BaseModel):
    """``hospital_course.yaml`` (Issue #3246)."""

    model_config = ConfigDict(extra="forbid")
    treatments: _Treatments
    notable_labs: _NotableLabs
    medication_changes: _MedicationChanges

    @model_validator(mode="after")
    def _known_drugs(self) -> HospitalCourseRules:
        from clinosim.codes.drugs import all_drug_ids, drug_classes

        ids = set(all_drug_ids())
        known = {c for d in ids for c in drug_classes(d)}
        responses = [r for s in self.notable_labs.responses.values() for r in (s.high, s.low) if r is not None]
        bad = sorted(c for c in self.treatments.excluded_classes if c not in known)
        bad += sorted(c for r in responses for c in r.classes if c not in known)
        bad += sorted(d for r in responses for d in r.drugs if d not in ids)
        bad += sorted(d for d in self.treatments.excluded_drugs if d not in ids)
        if bad:
            raise ValueError(f"hospital_course.yaml: unknown drug ids or classes {bad}")
        return self


@lru_cache(maxsize=1)
def load_hospital_course_rules() -> HospitalCourseRules:
    """The limits and abnormality treatments of the hospital course."""
    return HospitalCourseRules.model_validate(load_validated_yaml(_RULES_YAML, HospitalCourseRules))


def _admission(ctx: NarrativeContext) -> datetime | None:
    enc = getattr(ctx, "encounter", None)
    raw = _o(enc, "admission_datetime", None) if enc is not None else None
    return parse_iso_datetime(raw, lenient=True) if raw is not None else None


def _capped(names: list[str], cap: int, lang: str) -> str:
    text = t("list_sep.serial", lang).join(names[:cap])
    if len(names) > cap:
        text += t("current_medications.truncate_suffix", lang, n=len(names) - cap)
    return text


def _is_known_at(ctx: NarrativeContext, when: datetime | None) -> bool:
    as_of = getattr(ctx, "authored_datetime", None)
    return as_of is None or when is None or when <= as_of


def _drug_ref(m: Any) -> str:
    from clinosim.modules.document.narrative._drug_names import administered_drug_key

    return administered_drug_key(m)


def _drug_name(m: Any, lang: str) -> str:
    from clinosim.modules.document.narrative._drug_names import administered_drug_name

    return administered_drug_name(m, lang)


def _given(ctx: NarrativeContext) -> list[tuple[datetime | None, Any]]:
    """The MAR doses given (not held) by the time the summary is written, in
    time order (undated doses last, in record order)."""
    doses: list[tuple[int, datetime | None, Any]] = []
    for i, m in enumerate(ctx.medications or []):
        if str(_o(m, "status", "") or "given") != "given":
            continue
        raw = _o(m, "actual_datetime", None) or _o(m, "scheduled_datetime", None)
        when = parse_iso_datetime(raw, lenient=True) if raw is not None else None
        if _is_known_at(ctx, when):
            doses.append((i, when, m))
    doses.sort(key=lambda d: (d[1] is None, d[1] or datetime.min, d[0]))
    return [(when, m) for _, when, m in doses]


def readmission_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """That the stay is a readmission after a recent discharge, with its
    number; nothing about the previous stay (the record holds only its id)."""
    if not getattr(ctx, "is_readmission", False):
        return "", ""
    number = int(getattr(ctx, "readmission_number", 0) or 0)
    key = "hospital_course.readmission_numbered" if number > 0 else "hospital_course.readmission"
    return t(key, ctx.target_lang, n=number), "ctx.is_readmission"


def previous_stroke_name(ctx: NarrativeContext) -> str:
    """The name of the earlier stroke of ``ctx.prior_stroke``, "" when its stay is not in the record."""
    from clinosim.modules.document.narrative.renderers._shared_helpers import diagnosis_coded

    prior = getattr(ctx, "prior_stroke", None) or {}
    if not prior.get("discharge_date"):
        return ""
    sex = str(_o(ctx.patient, "sex", "") or "") if ctx.patient is not None else ""
    return diagnosis_coded(prior.get("code", ""), country_code(ctx.locale), ctx.target_lang, sex)[1]


def stroke_recurrence_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """That the stroke of this stay is a recurrence (Issue #4764), naming the
    earlier stroke and its stay when the record holds them."""
    prior = getattr(ctx, "prior_stroke", None) or {}
    if not prior:
        return "", ""
    name = previous_stroke_name(ctx)
    if not name:
        return t("hospital_course.stroke_recurrence_undated", ctx.target_lang), "ctx.prior_stroke"
    sentence = t(
        "hospital_course.stroke_recurrence",
        ctx.target_lang,
        name=name,
        admitted=prior.get("admission_date", ""),
        discharged=prior["discharge_date"],
    )
    return sentence, "ctx.prior_stroke"


def treatments_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The drugs given during the stay by tier of ``drug_plan_priority.yaml``
    (vasoactive, antimicrobial, ...), first given first within a tier."""
    from clinosim.codes.drugs import drug_classes
    from clinosim.modules.document.narrative._medication_plan import drug_tier, load_medication_plan_rules

    lang = ctx.target_lang
    rules = load_hospital_course_rules().treatments
    tiers = load_medication_plan_rules().tiers
    excluded = set(rules.excluded_classes)
    by_tier: dict[int, list[str]] = {}
    seen: set[str] = set()
    for _, m in _given(ctx):
        ref = _drug_ref(m)
        if not ref or ref in seen:
            continue
        seen.add(ref)
        if ref in rules.excluded_drugs or excluded & set(drug_classes(ref)):
            continue
        tier = drug_tier(ref, str(_o(m, "route", "") or ""))
        if tier >= len(tiers):
            continue
        name = _drug_name(m, lang)
        if name and name not in by_tier.setdefault(tier, []):
            by_tier[tier].append(name)
    if not by_tier:
        return "", ""
    groups = [
        t(
            "hospital_course.treatment_group",
            lang,
            label=t(f"hospital_course.treatment_tier.{tiers[i].name}", lang),
            list=_capped(names, rules.max_named_per_tier, lang),
        )
        for i, names in sorted(by_tier.items())
    ]
    return t("hospital_course.treatments_line", lang, list=t("hospital_course.group_sep", lang).join(groups)), (
        "ctx.medications"
    )


def procedures_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The procedures of the stay, each with the date it was first done."""
    from clinosim.modules.document.narrative.renderers._shared_helpers import procedure_prose_name

    lang = ctx.target_lang
    first: dict[str, str] = {}
    for proc in ctx.procedures or []:
        start = parse_iso_datetime(_o(proc, "start_datetime", None), lenient=True)
        if not _is_known_at(ctx, start):
            continue
        name = procedure_prose_name(proc, lang)
        if name and name not in first:
            first[name] = start.date().isoformat() if start is not None else ""
    if not first:
        return "", ""
    items = [
        t("hospital_course.procedure_with_date", lang, name=name, date=date) if date else name
        for name, date in first.items()
    ]
    return t("hospital_course.procedures_line", lang, list=t("list_sep.serial", lang).join(items)), "ctx.procedures"


def delivery_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The delivery of a delivery stay: mode, gestational age and estimated
    blood loss, then the complications of the pregnancy (Issue #3663); each
    part only when the record holds it. ``""`` for any other stay."""
    from clinosim.modules.document.narrative._delivery import (
        blood_loss_ml,
        complication_codes,
        delivery_mode,
        gestational_age,
    )
    from clinosim.modules.document.narrative.renderers._shared_helpers import chronic_condition_label

    mode = delivery_mode(ctx)
    if mode is None:
        return "", ""
    lang = ctx.target_lang
    age = gestational_age(ctx)
    ml = blood_loss_ml(ctx)
    sentences = [
        t(
            "delivery.course",
            lang,
            mode=t(f"delivery.mode.{mode}", lang),
            age=t("delivery.course_age", lang, weeks=age[0], days=age[1]) if age else "",
            ebl=t("delivery.course_ebl", lang, ml=ml) if ml else "",
        )
    ]
    country = country_code(ctx.locale)
    sex = str(_o(ctx.patient, "sex", "") or "") if ctx.patient is not None else ""
    labels = [label for c in complication_codes(ctx) if (label := chronic_condition_label(c, country, lang, sex))]
    if labels:
        sentences.append(t("delivery.course_complications", lang, list=t("list_sep.serial", lang).join(labels)))
    return t("list_sep.sentence_gap", lang).join(sentences), "ctx.delivery"


def complications_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The in-hospital complications with the hospital day of onset (the
    event's own onset, else that of the working diagnosis of the same id)."""
    from clinosim.modules.clinical_course.complication_labels import complication_label

    lang = ctx.target_lang
    wd_onset = {
        str(_o(wd, "disease_id", "")): _o(wd, "onset_day", None) for wd in (getattr(ctx, "working_diagnoses", []) or [])
    }
    phrases: list[str] = []
    seen: set[str] = set()
    for event in getattr(ctx, "complications_events", []) or []:
        name = str(_o(event, "name", "") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        onset = parse_iso_datetime(_o(event, "onset_datetime", None), lenient=True)
        if not _is_known_at(ctx, onset):
            continue
        day = _o(event, "onset_day", None)
        if day is None:
            day = wd_onset.get(name)
        label = complication_label(name, lang)
        phrases.append(
            t("hospital_course.complication_with_onset", lang, day=int(day) + 1, label=label)
            if isinstance(day, int)
            else label
        )
    if not phrases:
        return "", ""
    return t("hospital_course.complications_line", lang, list=t("list_sep.serial", lang).join(phrases)), (
        "ctx.complications_events"
    )


def _response_drugs(ctx: NarrativeContext, lab: Any, side: str | None) -> list[str]:
    """The drugs of the abnormality's response list given within the response
    window after ``lab`` (``hospital_course.yaml``), first given first."""
    from clinosim.codes.drugs import drug_classes
    from clinosim.modules.document.narrative.lab_timeseries import _lab_name
    from clinosim.modules.observation.engine import canonical_lab_name

    rules = load_hospital_course_rules().notable_labs
    sides = rules.responses.get(canonical_lab_name(_lab_name(lab)))
    response = getattr(sides, side) if sides is not None and side in ("high", "low") else None
    at = parse_iso_datetime(_o(lab, "result_datetime", None), lenient=True)
    if response is None or at is None:
        return []
    until = at + timedelta(hours=rules.response_window_hours)
    names: list[str] = []
    for when, m in _given(ctx):
        if when is None or not at <= when <= until:
            continue
        ref = _drug_ref(m)
        if ref in response.drugs or set(drug_classes(ref)) & set(response.classes):
            name = _drug_name(m, ctx.target_lang)
            if name and name not in names:
                names.append(name)
    return names


def notable_labs_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The stay's panic results and results naming an abnormality, one per
    analyte and abnormality at its most extreme value, with its hospital day
    and the drugs given for it."""
    from clinosim.modules.document.narrative._notable_labs import notable_lab_entry
    from clinosim.modules.document.narrative.lab_timeseries import (
        _PANIC_FLAGS,
        _lab_day,
        _lab_name,
        _numeric,
        flag_side,
        select_notable_labs,
    )
    from clinosim.modules.observation.engine import canonical_lab_name

    lang = ctx.target_lang
    admitted = _admission(ctx)
    labs = [
        lab
        for lab in ctx.lab_results or []
        if _is_known_at(ctx, parse_iso_datetime(_o(lab, "result_datetime", None), lenient=True))
    ]
    days = sorted({d for d in (_lab_day(lab, admitted) for lab in labs) if d is not None})
    picked: dict[tuple[str, str], tuple[int, Any]] = {}
    for day in days:
        for item in select_notable_labs(labs, admitted, day):
            flag = str(_o(item.lab, "flag", "") or "")
            if flag not in _PANIC_FLAGS and item.finding is None:
                continue
            side = flag_side(item.lab) or ""
            key = (canonical_lab_name(_lab_name(item.lab)), item.finding or side)
            value = _numeric(_o(item.lab, "value", None))
            current = picked.get(key)
            if current is not None:
                old = _numeric(_o(current[1].lab, "value", None))
                worse = value is not None and old is not None and (value < old if side == "low" else value > old)
                if not worse:
                    continue
            picked[key] = (day, item)
    if not picked:
        return "", ""
    rules = load_hospital_course_rules().notable_labs
    items: list[str] = []
    for day, item in sorted(picked.values(), key=lambda p: p[0])[: rules.max_listed]:
        text = t("hospital_course.lab_on_day", lang, entry=notable_lab_entry(item, lang), day=day + 1)
        drugs = _response_drugs(ctx, item.lab, flag_side(item.lab))
        if drugs:
            text = t("hospital_course.lab_treated", lang, item=text, list=t("list_sep.serial", lang).join(drugs))
        items.append(text)
    rest = len(picked) - rules.max_listed
    if rest > 0:
        items.append(t("progress.notable_labs_more", lang, count=rest))
    return t("hospital_course.labs_line", lang, list=t("hospital_course.group_sep", lang).join(items)), (
        "ctx.lab_results"
    )


def _strength(med: Any) -> str:
    # Strength of a dose instruction ("25mg", "81mg PO daily", "8.4 g").
    match = parse_strength(str(_o(med, "dose", "") or ""), variant=StrengthVariant.NARRATIVE_UNITS)
    return f"{match.group(1)}{match.group(2)}" if match else ""


def held_home_medications_at_discharge(ctx: NarrativeContext) -> list[Any]:
    """The home medications at admission that the stay's disease protocol held
    off the discharge prescription (Issue #4243), read by the hospital course
    and the discharge instructions; ``[]`` without the admission snapshot, a
    discharge prescription or a protocol."""
    from clinosim.modules.disease.discharge_holds import held_home_medications

    home = getattr(ctx, "home_medications_at_admission", None)
    discharge = list(getattr(ctx, "discharge_medications", None) or [])
    protocol = getattr(ctx, "disease_protocol", None)
    if not home or not discharge or protocol is None:
        return []
    return held_home_medications(protocol, home, [str(_o(m, "drug_name", "") or "") for m in discharge])


def medication_changes_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The home medications at admission against the discharge prescription:
    drugs started, stopped and with a changed strength. Written only when
    the record has both the admission snapshot and a discharge prescription
    (else a change cannot be told from a missing list)."""
    from clinosim.modules.document.narrative._drug_names import administered_drug_key, administered_drug_label
    from clinosim.modules.document.narrative._template_helpers import _render_home_med_name

    lang = ctx.target_lang
    home = getattr(ctx, "home_medications_at_admission", None)
    discharge = list(getattr(ctx, "discharge_medications", None) or [])
    if home is None or not discharge:
        return "", ""

    key = administered_drug_key

    before = {key(m): m for m in home if key(m)}
    after = {key(m): m for m in discharge if key(m)}
    started = [administered_drug_label(m, lang) for k, m in after.items() if k not in before]
    # Issue #4243: a home medication the protocol held is held, not stopped.
    held_keys = {key(m) for m in held_home_medications_at_discharge(ctx)}
    held = [_render_home_med_name(m, lang=lang) for k, m in before.items() if k not in after and k in held_keys]
    stopped = [_render_home_med_name(m, lang=lang) for k, m in before.items() if k not in after and k not in held_keys]
    changed: list[str] = []
    for k, m in before.items():
        if k not in after:
            continue
        old, new = _strength(m), _strength(after[k])
        if old and new and old.casefold() != new.casefold():
            changed.append(
                t("hospital_course.med_dose_item", lang, name=_render_home_med_name(m, lang=lang), old=old, new=new)
            )
    # Issue #3896: a home anticoagulant held in hospital for a bleed and resumed at discharge.
    resumed = [
        administered_drug_label(m, lang)
        for k, m in after.items()
        if k in before and _o(m, "reconciliation", "") == "resumed"
    ]
    cap = load_hospital_course_rules().medication_changes.max_listed
    groups = [
        t(phrase, lang, list=_capped([n for n in names if n], cap, lang))
        for phrase, names in (
            ("hospital_course.med_started", started),
            ("hospital_course.med_stopped", stopped),
            ("hospital_course.med_held", held),
            ("hospital_course.med_dose_changed", changed),
            ("hospital_course.med_resumed", resumed),
        )
        if any(names)
    ]
    if not groups:
        return t("hospital_course.med_unchanged", lang), "ctx.discharge_medications"
    line = t("hospital_course.med_changes_line", lang, list=t("hospital_course.group_sep", lang).join(groups))
    return line, "ctx.discharge_medications"


def withheld_anticoagulation_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The anticoagulant withholds the stay recorded (an active bleeding complication,
    or an intracranial hemorrhage as the principal diagnosis; Issues #3960, #3972), in
    the wording of the progress note's withhold line without its bullet. ``""`` when
    the stay recorded none."""
    from clinosim.modules.document.narrative._safety_skips import complication_withhold_skips
    from clinosim.modules.document.narrative._template_helpers import _render_safety_skips_line

    skips = complication_withhold_skips(list(getattr(ctx, "safety_skips", None) or []))
    if not skips:
        return "", ""
    lines = _render_safety_skips_line(skips, ctx.target_lang).splitlines()
    return " ".join(re.sub(r"^\W+", "", line) for line in lines), "ctx.safety_skips"


def renal_withheld_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The drugs the discharge prescription left off for the creatinine
    clearance (Issue #4266: the label contraindicates or does not recommend the
    drug there, ``discharge_rx._dose_for_renal``), each with the reason and what
    the follow-up decides: for an anticoagulant, whether to anticoagulate,
    weighing bleeding against thromboembolism (2023 ACC/AHA/ACCP/HRS atrial
    fibrillation guideline 6.8.4, synopsis of end-stage CKD: shared decision
    making "incorporating risks of bleeding and thromboembolism is encouraged").
    ``""`` when the stay recorded none. An anticoagulant withheld while another
    one stays on the discharge prescription (a home apixaban) names the one that
    continues instead."""
    from clinosim.codes.drugs import drug_classes
    from clinosim.locale.free_text import localize_drug_name
    from clinosim.locale.localized import localized_field
    from clinosim.modules.document.narrative._safety_skips import discharge_renal_withhold_skips

    lang = ctx.target_lang

    def name(raw: str) -> str:
        return str(localize_drug_name(raw, lang) or raw)

    continuing = list(
        dict.fromkeys(
            name(str(_o(med, "drug_name", "") or ""))
            for med in getattr(ctx, "discharge_medications", None) or []
            if "anticoagulant" in drug_classes(str(_o(med, "drug_name", "") or ""))
        )
    )
    sentences: list[str] = []
    for skip in discharge_renal_withhold_skips(list(getattr(ctx, "safety_skips", None) or [])):
        if "anticoagulant" not in drug_classes(str(skip.get("considered") or "")):
            follow_up = t("hospital_course.renal_withheld_follow_up", lang)
        elif continuing:
            follow_up = t(
                "hospital_course.renal_withheld_anticoagulant_continues",
                lang,
                list=t("list_sep.serial", lang).join(continuing),
            )
        else:
            follow_up = t("hospital_course.renal_withheld_anticoagulant_follow_up", lang)
        sentences.append(
            t(
                "hospital_course.renal_withheld",
                lang,
                drug=name(localized_field(skip, "considered", lang)),
                reason=localized_field(skip, "avoided_due_to", lang).rstrip(" .。"),
                follow_up=follow_up,
            )
        )
    if not sentences:
        return "", ""
    return t("list_sep.sentence_gap", lang).join(sentences), "ctx.safety_skips"


def home_anticoagulant_kept_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The oral anticoagulants the protocol planned and the discharge
    prescription left off because the patient already takes another agent of
    the class (Issue #4284, ``discharge_rx._keep_taken_agent``: two DOACs), each
    with the anticoagulant taken at home that continues. ``""`` when the stay
    recorded none."""
    from clinosim.codes.drugs import drug_classes
    from clinosim.locale.free_text import localize_drug_name
    from clinosim.locale.localized import localized_field
    from clinosim.modules.document.narrative._safety_skips import discharge_home_anticoagulant_kept_skips

    lang = ctx.target_lang
    skips = discharge_home_anticoagulant_kept_skips(list(getattr(ctx, "safety_skips", None) or []))
    if not skips:
        return "", ""

    def name(raw: str) -> str:
        return str(localize_drug_name(raw, lang) or raw)

    continuing = list(
        dict.fromkeys(
            name(str(_o(med, "drug_name", "") or ""))
            for med in getattr(ctx, "discharge_medications", None) or []
            if "anticoagulant" in drug_classes(str(_o(med, "drug_name", "") or ""))
        )
    )
    if not continuing:
        return "", ""
    sentences = [
        t(
            "hospital_course.home_anticoagulant_kept",
            lang,
            drug=name(localized_field(skip, "considered", lang)),
            list=t("list_sep.serial", lang).join(continuing),
        )
        for skip in skips
    ]
    return t("list_sep.sentence_gap", lang).join(sentences), "ctx.safety_skips"


def bleed_withheld_drug_names(ctx: NarrativeContext, lang: str) -> list[str]:
    """The anticoagulants and antiplatelets a bleed held in hospital and the
    discharge prescription did not restart (Issue #4294,
    ``discharge_bleed_withhold_skips``), named in ``lang``, in log order."""
    from clinosim.locale.free_text import localize_drug_name
    from clinosim.locale.localized import localized_field
    from clinosim.modules.document.narrative._safety_skips import discharge_bleed_withhold_skips

    names: list[str] = []
    for skip in discharge_bleed_withhold_skips(list(getattr(ctx, "safety_skips", None) or [])):
        raw = localized_field(skip, "considered", lang)
        name = str(localize_drug_name(raw, lang) or raw)
        if name and name not in names:
            names.append(name)
    return names


def bleed_withheld_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The anticoagulants and antiplatelets a bleed held in hospital and the
    discharge prescription did not restart (Issue #4294: the stroke plan's agents
    and a complication's anticoagulant after a hemorrhagic transformation,
    ``discharge_rx._hold_bleed_antithrombotics``), with the decision left to the
    follow-up. ``""`` when the stay recorded none."""
    lang = ctx.target_lang
    names = bleed_withheld_drug_names(ctx, lang)
    if not names:
        return "", ""
    return t("hospital_course.bleed_withheld", lang, list=t("list_sep.serial", lang).join(names)), "ctx.safety_skips"


def stay_vaccines(ctx: NarrativeContext) -> list[tuple[str, int | None]]:
    """The vaccines given during the stay (the hepatitis B birth dose), as
    ``(name, day of life)`` in the note language, from the ``Immunization``
    records of the stay's encounter (Issue #3688); the day of life is ``None``
    when the birth date or the dose date is missing. A dose dated after the
    note's authored time is not yet given."""
    from datetime import date

    from clinosim.codes import display as registry_display
    from clinosim.modules.document.narrative._narrative_utils import _birth_and_visit_dates

    enc_id = str(_o(ctx.encounter, "encounter_id", "") or "") if ctx.encounter is not None else ""
    dates = _birth_and_visit_dates(ctx)
    out: list[tuple[str, int | None]] = []
    for imm in getattr(ctx, "immunizations", None) or []:
        if str(_o(imm, "status", "completed") or "completed") != "completed":
            continue
        if enc_id and str(_o(imm, "encounter_id", "") or "") != enc_id:
            continue
        name = registry_display("cvx", str(_o(imm, "vaccine_cvx", "") or ""), ctx.target_lang) or ""
        if not name:
            continue
        given = _o(imm, "occurrence_date", None)
        if isinstance(given, str):
            try:
                given = date.fromisoformat(given[:10])
            except ValueError:
                given = None
        authored = getattr(ctx, "authored_datetime", None)
        if isinstance(given, date) and authored is not None and given > authored.date():
            continue
        out.append((name, (given - dates[0]).days if isinstance(given, date) and dates is not None else None))
    return out


def newborn_prophylaxis_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The doses given to a newborn during the stay (vitamin K, eye
    prophylaxis), each with its day of life, as the medication administration
    record shows them (Issue #3260). Only recorded doses are stated; no further
    dose or schedule is asserted. ``""`` for any other patient."""
    from clinosim.modules.document.narrative._narrative_utils import _birth_and_visit_dates, is_neonate

    if not is_neonate(ctx):
        return "", ""
    dates = _birth_and_visit_dates(ctx)
    lang = ctx.target_lang
    items: list[str] = []
    seen: set[str] = set()
    for when, med in _given(ctx):
        ref = _drug_ref(med)
        if ref in seen:
            continue
        seen.add(ref)
        name = _drug_name(med, lang)
        if when is not None and dates is not None:
            items.append(t("hospital_course.newborn_dose_on_day", lang, name=name, day=(when.date() - dates[0]).days))
        else:
            items.append(name)
    for name, day in stay_vaccines(ctx):
        item = t("hospital_course.newborn_dose_on_day", lang, name=name, day=day) if day is not None else name
        if item not in items:
            items.append(item)
    if not items:
        return "", ""
    return t("hospital_course.newborn_given_line", lang, list=t("list_sep.serial", lang).join(items)), "ctx.medications"


def culture_labels(culture: Any, lang: str) -> tuple[str, str]:
    """The specimen and the organism of a culture in the note language: the
    registry display of its SNOMED codes (the specimen suffix dropped), the
    controlled specimen key when the code has no display. Shared with the
    referral letter's culture results (Issue #3679)."""

    specimen = str(snomed_text(str(_o(culture, "specimen_snomed", "") or ""), lang) or "")
    specimen = specimen.removesuffix(t("referral.specimen_suffix", lang)).strip()
    if not specimen:
        specimen = str(_o(culture, "specimen", "") or "")
    organism = str(snomed_text(str(_o(culture, "organism_snomed", "") or ""), lang) or "")
    return specimen, organism


def microbiology_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The positive cultures of the stay known at the note, each with its
    specimen, organism and collection date (Issue #3679). A culture without
    growth is not a significant result of the stay and is not written."""
    lang = ctx.target_lang
    items: list[str] = []
    for culture in getattr(ctx, "microbiology", None) or []:
        if not _o(culture, "growth", False):
            continue
        collected = parse_iso_datetime(_o(culture, "collected_datetime", None), lenient=True)
        if not _is_known_at(ctx, collected):
            continue
        specimen, organism = culture_labels(culture, lang)
        if not (specimen and organism):
            continue
        key = "hospital_course.culture_growth_dated" if collected is not None else "referral.culture_growth"
        item = t(
            key, lang, specimen=specimen, organism=organism, date=collected.date().isoformat() if collected else ""
        )
        if item not in items:
            items.append(item)
    if not items:
        return "", ""
    return t("hospital_course.microbiology_line", lang, list=t("list_sep.semicolon", lang).join(items)), (
        "ctx.microbiology"
    )


def discharge_vitals_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """The last vital signs before discharge (Issue #3679): the latest value of
    each vital over the readings of the day before the note's authored time
    (the encounter's discharge time without one), SpO2 with its oxygen device
    and flow or room air. Omitted when no reading was taken in that period."""
    from clinosim.modules.document.narrative._as_of import recorded_by
    from clinosim.modules.document.narrative._narrative_interpretation_thresholds import load_notable_lab_rules
    from clinosim.modules.document.narrative._vitals_line import PROGRESS_DAY, format_vitals_line, latest_vitals_set

    lang = ctx.target_lang
    enc = getattr(ctx, "encounter", None)
    as_of = getattr(ctx, "authored_datetime", None)
    if as_of is None and enc is not None:
        as_of = parse_iso_datetime(_o(enc, "discharge_datetime", None), lenient=True)
    if as_of is None:
        return "", ""
    start = as_of - timedelta(hours=load_notable_lab_rules().window_hours)
    readings = []
    for v in recorded_by(list(getattr(ctx, "vitals", None) or []), as_of):
        when = parse_iso_datetime(_o(v, "timestamp", None), lenient=True)
        if when is not None and when > start:
            readings.append((when, v))
    readings.sort(key=lambda x: x[0])
    line = format_vitals_line(latest_vitals_set([v for _, v in readings]), PROGRESS_DAY, lang)
    if not line:
        return "", ""
    return t("hospital_course.discharge_vitals_line", lang, vitals=line), "ctx.vitals"


def discharge_condition_sentence(ctx: NarrativeContext) -> tuple[str, str]:
    """Where the patient went and the Barthel Index in force at discharge."""
    from clinosim.locale.loader import narrative_label
    from clinosim.modules.document.narrative._as_of import in_force_at

    lang = ctx.target_lang
    enc = getattr(ctx, "encounter", None)
    disposition = str(_o(enc, "discharge_disposition", "") or "") if enc is not None else ""
    parts: list[str] = []
    if disposition:
        label = narrative_label("discharge_disposition", disposition, lang, fallback="")
        if label and label != disposition:
            parts.append(label)
    adl = in_force_at(list(getattr(ctx, "adl_assessments", None) or []), getattr(ctx, "authored_datetime", None))
    barthel = _o(adl, "barthel_score", None) if adl is not None else None
    if barthel is not None:
        parts.append(t("hospital_course.barthel", lang, score=barthel))
    if not parts:
        return "", ""
    line = t("hospital_course.discharge_condition_line", lang, list=t("list_sep.serial", lang).join(parts))
    return line, "ctx.encounter.discharge_disposition"
