"""Decides which medications a daily progress note's plan names as started, stopped, given once, held or continued, by
comparing the doses of the note's period with the period before.

The lists are ranked by the tiers of `reference_data/drug_plan_priority.yaml`.

A progress note covers the doses of its period — with an authored time, the
``window_hours`` up to it (``notable_labs.yaml``, since the previous day's
note); without one, its hospital day — and compares them with the period
before: a drug first given in the period (not even as a one-time dose
before it) is started, one given in the previous period and never
again is stopped, a dose of a one-time order is given (not continued), a
held dose is held; a drug given only as needed is neither started nor
stopped. Each list is ranked by the tiers of
``reference_data/drug_plan_priority.yaml``.

Background: see Issue #3247 for the discussion behind this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.fired_counters import count
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.order.stop_marker import (
    STOP_REASON_RENAL_DOSE_CHANGE,
    is_stop_marker,
    is_stop_order_id_lenient,
    stopped_drug,
)
from clinosim.timeutil import parse_iso_datetime

if TYPE_CHECKING:
    from clinosim.types.document import NarrativeContext

__all__ = [
    "MedicationPlanRules",
    "NoteMedications",
    "cap_names",
    "drug_stop_status",
    "drug_tier",
    "load_medication_plan_rules",
    "note_medications",
    "ranked_medication_names",
    "renal_dose_changes_in_period",
]

_RULES_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "drug_plan_priority.yaml"


class _Tier(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    classes: list[str] = Field(default_factory=list)
    route_classes: list[str] = Field(default_factory=list)


class MedicationPlanRules(BaseModel):
    """``drug_plan_priority.yaml`` (Issue #3247)."""

    model_config = ConfigDict(extra="forbid")
    tiers: list[_Tier]
    one_time_frequencies: list[str]
    as_needed_marker: str
    max_listed: int = Field(gt=0)

    @model_validator(mode="after")
    def _known_classes(self) -> MedicationPlanRules:
        from clinosim.codes.drugs import all_drug_ids, drug_classes, load_drug_catalog

        known = {c for d in all_drug_ids() for c in drug_classes(d)}
        routes = set(load_drug_catalog().get("route_classes") or {})
        bad = sorted(c for t in self.tiers for c in t.classes if c not in known)
        bad += sorted(r for t in self.tiers for r in t.route_classes if r not in routes)
        if bad:
            raise ValueError(f"drug_plan_priority.yaml: unknown drug or route classes {bad}")
        return self


@lru_cache(maxsize=1)
def load_medication_plan_rules() -> MedicationPlanRules:
    """The ranking tiers, one-time frequencies and list cap of a note's
    medication plan (``drug_plan_priority.yaml``)."""
    return MedicationPlanRules.model_validate(load_validated_yaml(_RULES_YAML, MedicationPlanRules))


@dataclass
class NoteMedications:
    """The drugs of a note's period by what happened to them, each list
    ranked and in the note's language; ``held`` carries the hold reason and
    ``held_refs`` the drug keys of ``held``."""

    started: list[str] = field(default_factory=list)
    continued: list[str] = field(default_factory=list)
    given_once: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)
    resumed: list[str] = field(default_factory=list)
    stopped: list[str] = field(default_factory=list)
    held_refs: set[str] = field(default_factory=set)


@dataclass
class _Drug:
    name: str
    route: str
    position: int
    current: bool = False
    held_reason: str | None = None
    current_scheduled: bool = False
    current_as_needed_only: bool = True
    previous_any: bool = False
    previous_scheduled: bool = False
    previous_as_needed_only: bool = True
    later: bool = False
    # The latest dose before the note's period (Issue #3411): when it was held
    # the hold carries on until a dose is given.
    prior_at: tuple[datetime, int] | None = None
    prior_held_reason: str | None = None


def drug_tier(drug_ref: str, route: str) -> int:
    """Index of the first tier of ``drug_plan_priority.yaml`` the drug belongs
    to (by catalog class, else by route class); ``len(tiers)`` for none."""
    from clinosim.codes.drugs import drug_classes, route_class

    rules = load_medication_plan_rules()
    classes = set(drug_classes(drug_ref)) if drug_ref else set()
    rclass = route_class(route) if route else ""
    for i, tier in enumerate(rules.tiers):
        if classes & set(tier.classes) or (rclass and rclass in tier.route_classes):
            return i
    return len(rules.tiers)


def _ranked(drugs: list[_Drug], keys: dict[int, str]) -> list[_Drug]:
    tiers = {d.position: drug_tier(keys[d.position], d.route) for d in drugs}
    return sorted(drugs, key=lambda d: (tiers[d.position], d.position))


def cap_names(names: list[str], lang: str) -> str:
    """``names`` joined as a list, the drugs beyond ``max_listed`` counted."""
    from clinosim.locale.i18n import t

    cap = load_medication_plan_rules().max_listed
    text = t("list_sep.serial", lang).join(names[:cap])
    if len(names) > cap:
        text += t("current_medications.truncate_suffix", lang, n=len(names) - cap)
    return text


def _admission(ctx: NarrativeContext) -> datetime | None:
    enc = getattr(ctx, "encounter", None)
    raw = _o(enc, "admission_datetime", None) if enc is not None else None
    return parse_iso_datetime(raw, lenient=True) if raw is not None else None


def _when(m: Any) -> datetime | None:
    raw = _o(m, "actual_datetime", None) or _o(m, "scheduled_datetime", None)
    return parse_iso_datetime(raw, lenient=True) if raw is not None else None


def _day(m: Any, admitted: datetime | None) -> int | None:
    d = _o(m, "day", None)
    if d is None and admitted is not None:
        when = _when(m)
        if when is not None:
            d = (when.date() - admitted.date()).days
    return d


def drug_stop_status(ctx: NarrativeContext) -> dict[str, str]:
    """The drug stops a daily note can state, by drug key (Issue #3963): the
    one source of its "Stopped" list, its "Continue" list and its stop lines.

    A stop is the ``DISCONTINUE`` order of the record, read at the note's
    authored time (its hospital day, as a calendar day, without one). It is
    ``"now"`` when the order was placed in the note's period (the
    ``window_hours`` up to the authored time) and ``"earlier"`` when before
    it, so an earlier note reported it. An order placed after the note is not
    a stop yet, and a dose given after the order (up to the note) means the
    drug still runs: neither has an entry. The stop of a renal dose change
    (Issue #4316) is not a stop: the drug runs on at its new regimen
    (``renal_dose_changes_in_period``).
    """
    from clinosim.codes.drugs import drug_key

    bounds = _note_period(ctx)
    if bounds is None:
        return {}
    start, end = bounds
    stops: dict[str, datetime] = {}
    for order in list(getattr(ctx, "orders", None) or []):
        name = str(_o(order, "display_name", "") or "")
        if not is_stop_order_id_lenient(order) or not is_stop_marker(name):
            continue
        if _o(order, "stop_reason", "") == STOP_REASON_RENAL_DOSE_CHANGE:
            count("stop_marker.drug_stop_status.renal_dose_change")
            continue
        placed = parse_iso_datetime(_o(order, "ordered_datetime", None), lenient=True)
        count("stop_marker.drug_stop_status.marker")
        ref = drug_key(stopped_drug(name))
        if placed is not None and ref and placed <= end:
            stops[ref] = min(placed, stops.get(ref, placed))
    if not stops:
        return {}
    for m in list(getattr(ctx, "medications", None) or []):
        ref = drug_key(str(_o(m, "drug_id", "") or _o(m, "drug_name", "") or ""))
        when = _when(m)
        if ref in stops and when is not None and stops[ref] < when <= end and _o(m, "status", "given") == "given":
            del stops[ref]
    return {ref: "now" if placed > start else "earlier" for ref, placed in stops.items()}


def _note_period(ctx: NarrativeContext) -> tuple[datetime, datetime] | None:
    """``(start, end]`` of a daily note's period: the ``window_hours`` up to
    its authored time, else its hospital day as a calendar day; ``None``
    without either."""
    as_of = getattr(ctx, "authored_datetime", None)
    if as_of is not None:
        return as_of - timedelta(hours=_window_hours()), as_of
    admitted = _admission(ctx)
    if admitted is None:
        return None
    day = admitted.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=ctx.day_index)
    return day, day + timedelta(days=1) - timedelta(microseconds=1)


def _renal_changes_in_period(ctx: NarrativeContext) -> list[tuple[Any, Any]]:
    """``(marker, replacement)`` of each renal dose change (Issue #4316)
    placed in a daily note's period (``drug_stop_status``'s period), in the
    order placed: the stop marker with the reason ``renal_dose_change`` and
    the order placed with it that replaces the stopped one (``prior_order_id``,
    same time)."""
    bounds = _note_period(ctx)
    if bounds is None:
        return []
    start, end = bounds
    orders = list(getattr(ctx, "orders", None) or [])
    out: list[tuple[Any, Any]] = []
    for marker in orders:
        if _o(marker, "stop_reason", "") != STOP_REASON_RENAL_DOSE_CHANGE:
            continue
        placed = parse_iso_datetime(_o(marker, "ordered_datetime", None), lenient=True)
        stopped = str(_o(marker, "stops_order_id", "") or "")
        if placed is None or not start < placed <= end or not stopped:
            continue
        new = next(
            (
                o
                for o in orders
                if _o(o, "prior_order_id", "") == stopped
                and not _is_marker(o)
                and parse_iso_datetime(_o(o, "ordered_datetime", None), lenient=True) == placed
            ),
            None,
        )
        if new is not None:
            out.append((marker, new))
    return out


def renal_dose_changes_in_period(ctx: NarrativeContext) -> list[str]:
    """The renal dose changes of a daily note's period (Issue #4316), in the
    note's language: the drug, the regimen of the replacement order and the
    clearance it was decided for ("Meropenem 1g q12h (CrCl 16 mL/min)"), in
    the order placed (``_renal_changes_in_period``)."""
    from clinosim.locale.free_text import localize_dose_text, localize_drug_name
    from clinosim.locale.i18n import t

    out: list[str] = []
    for marker, new in _renal_changes_in_period(ctx):
        quantity, crcl = _o(new, "dose_quantity", None), _o(new, "renal_crcl_ml_min", None)
        if quantity is None or crcl is None:
            continue
        frequency = str(_o(new, "frequency", "") or "").lower()
        regimen = f"{float(quantity):g}{_o(new, 'dose_unit', '') or ''} {frequency}".strip()
        count("stop_marker.renal_dose_change.note_line")
        out.append(
            t(
                "progress.renal_dose_change_item",
                ctx.target_lang,
                drug=localize_drug_name(stopped_drug(str(_o(marker, "display_name", ""))), ctx.target_lang),
                regimen=localize_dose_text(regimen, ctx.target_lang),
                crcl=f"{float(crcl):.0f}",
            )
        )
    return out


def _is_marker(order: Any) -> bool:
    """Whether a record order (an ``Order`` or its CIF dict) is a stop marker."""
    return is_stop_marker(str(_o(order, "display_name", "") or ""))


def _window_hours() -> int:
    from clinosim.modules.document.narrative._narrative_interpretation_thresholds import load_notable_lab_rules

    return load_notable_lab_rules().window_hours


def ranked_medication_names(ctx: NarrativeContext, day: int) -> list[str]:
    """The drugs of hospital ``day``'s medication record, ranked, in the
    note's language (the admission plan's initial medications)."""
    from clinosim.locale.free_text import localize_drug_name

    admitted = _admission(ctx)
    seen: dict[str, _Drug] = {}
    keys: dict[int, str] = {}
    for m in list(getattr(ctx, "medications", None) or []):
        name = _o(m, "drug_name", None) or _o(m, "medication", None)
        d = _day(m, admitted)
        if not name or (d is not None and d != day) or name in seen:
            continue
        seen[name] = _Drug(str(name), str(_o(m, "route", "") or ""), len(seen))
        keys[len(seen) - 1] = str(_o(m, "drug_id", "") or name)
    return [localize_drug_name(d.name, ctx.target_lang) for d in _ranked(list(seen.values()), keys)]


def note_medications(ctx: NarrativeContext) -> NoteMedications:
    """The drugs of a daily note's period (module docstring), by what
    happened to them."""
    from clinosim.codes.drugs import drug_key
    from clinosim.locale.free_text import localize_drug_name
    from clinosim.locale.loader import hold_reason_display
    from clinosim.modules.document.narrative._narrative_interpretation_thresholds import load_notable_lab_rules

    rules = load_medication_plan_rules()
    lang = ctx.target_lang
    admitted = _admission(ctx)
    as_of = getattr(ctx, "authored_datetime", None)
    window = timedelta(hours=load_notable_lab_rules().window_hours)
    stop_status = drug_stop_status(ctx)
    orders = {str(_o(o, "order_id", "")): o for o in list(getattr(ctx, "orders", None) or []) if _o(o, "order_id", "")}
    one_time = {f.casefold() for f in rules.one_time_frequencies}

    def order_kind(m: Any) -> tuple[bool, bool]:
        order = orders.get(str(_o(m, "order_id", "") or ""))
        if order is None:
            return False, False
        freq = str(_o(order, "frequency", "") or "").casefold()
        return bool(_o(order, "single_dose", False)) or freq in one_time, rules.as_needed_marker in freq

    def period(m: Any) -> int:
        """0 = the note's period, -1 = the one before, -2 = earlier, 1 = after
        the note."""
        when = _when(m)
        if as_of is not None and when is not None:
            if when > as_of:
                return 1
            if when > as_of - window:
                return 0
            return -1 if when > as_of - 2 * window else -2
        d = _day(m, admitted)
        if d is None:
            return 0
        offset = d - ctx.day_index
        return max(-2, min(offset, 1))

    if as_of is not None:
        has_previous = admitted is None or as_of - window > admitted
    else:
        has_previous = ctx.day_index >= 1

    drugs: dict[str, _Drug] = {}
    keys: dict[int, str] = {}
    for index, m in enumerate(list(getattr(ctx, "medications", None) or [])):
        name = _o(m, "drug_name", None) or _o(m, "medication", None) or _o(m, "name", None)
        p = period(m)
        if not name:
            continue
        ref = str(_o(m, "drug_id", "") or "") or drug_key(str(name))
        drug = drugs.get(ref)
        if drug is None:
            drug = drugs[ref] = _Drug(str(name), str(_o(m, "route", "") or ""), len(drugs))
            keys[drug.position] = ref
        is_once, as_needed = order_kind(m)
        if p == 1:
            drug.later = True
        elif p == 0:
            if not drug.current:
                drug.name, drug.route = str(name), str(_o(m, "route", "") or drug.route)
            drug.current = True
            if _o(m, "status", None) == "held" and drug.held_reason is None:
                drug.held_reason = str(_o(m, "hold_reason", None) or "")
            if not is_once:
                drug.current_scheduled = True
                drug.current_as_needed_only = drug.current_as_needed_only and as_needed
        else:
            drug.previous_any = True
            # Issue #3411: the latest earlier dose decides whether a hold
            # carries on into this period.
            day_of = _day(m, admitted)
            stamp = _when(m) or (datetime.min + timedelta(days=day_of or 0))
            if drug.prior_at is None or (stamp, index) >= drug.prior_at:
                drug.prior_at = (stamp, index)
                drug.prior_held_reason = (
                    str(_o(m, "hold_reason", None) or "") if _o(m, "status", None) == "held" else None
                )
        if p == -1 and not is_once:
            drug.previous_scheduled = True
            drug.previous_as_needed_only = drug.previous_as_needed_only and as_needed

    # Issue #4316: a drug whose renal dose changed in the period is named by
    # the regimen in force at the note (the replacement order), not by the
    # first dose of the period.
    changed_name = {
        drug_key(stopped_drug(str(_o(marker, "display_name", "")))): str(_o(new, "display_name", "") or "")
        for marker, new in _renal_changes_in_period(ctx)
    }
    out = NoteMedications()
    for drug in _ranked(list(drugs.values()), keys):
        renamed = changed_name.get(drug_key(keys[drug.position])) if drug.current else None
        count("stop_marker.renal_dose_change.note_name", when=bool(renamed))
        shown = localize_drug_name(renamed or drug.name, lang)
        # Issue #3963: a drug whose stop an earlier note reported is not listed
        # again; one stopped in this period is stopped, not continued.
        stop = stop_status.get(drug_key(keys[drug.position]))
        if stop == "earlier":
            continue
        if stop == "now" and drug.current and drug.current_scheduled and not drug.current_as_needed_only:
            out.stopped.append(shown)
            continue
        # A hold goes on until a dose is given (Issue #3411): a drug whose
        # latest earlier dose was held and has none in this period stays held.
        carried = not drug.current and drug.prior_held_reason is not None
        reason = drug.prior_held_reason if carried else drug.held_reason
        if reason is not None:
            # The reason in the note's language (Issue #3233); a measured
            # value ("SBP < 90", "K 6.5 mmol/L") is written as stored.
            out.held.append(f"{shown} ({hold_reason_display(reason, lang)})" if reason else shown)
            out.held_refs.add(drug_key(keys[drug.position]))
        elif drug.current and drug.current_scheduled and drug.prior_held_reason is not None:
            out.resumed.append(shown)
        elif drug.current and not drug.current_scheduled:
            out.given_once.append(shown)
        elif drug.current:
            started = has_previous and not drug.previous_any and not drug.current_as_needed_only
            (out.started if started else out.continued).append(shown)
        elif drug.previous_scheduled and drug.later:
            out.continued.append(shown)
        elif drug.previous_scheduled and has_previous and not drug.previous_as_needed_only:
            out.stopped.append(shown)
    return out
