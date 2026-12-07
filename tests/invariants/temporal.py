"""Temporal invariants: items inside their encounter, in order, and none after death (Issue #3983).

* ``window.before_start`` / ``window.after_end`` - every timed item of a record
  (``cif.TimedItem``) lies in the window of its encounter. An item class of the
  allowance table (``encounter/reference_data/rules/temporal_allowances.yaml``)
  may follow the end by at most its bound; nothing may precede the start.
  ``window.after_snapshot``: an item of an encounter still open at the snapshot
  (AD-32: no event after ``--end``) is dated after the snapshot day; no
  allowance applies. A class of ``cif.SNAPSHOT_ONLY_CLASSES`` (a physiological
  state) is checked by ``window.after_snapshot`` alone.
* ``encounter.discharge_after_snapshot`` - no encounter of a record is completed
  after the snapshot day (AD-32, Issue #4418): a stay that would end later is open
  at it (no discharge / no ``period.end``), so a discharge dated after the end of
  the snapshot day is a violation whatever the items of the encounter.
* ``sequence.*`` - a lab result is not timed before its order (the CIF order
  time is the collection time); a culture is not reported before its specimen
  was collected; an imaging study does not start before its order nor is read
  before it started.
* ``after_death`` - no timed item follows the patient's death; no allowance
  applies (a class of ``cif.SNAPSHOT_ONLY_CLASSES`` excepted).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, time, timedelta

from tests.invariants.cif import (
    NEWBORN_SCREEN_CLASS,
    SNAPSHOT_ONLY_CLASSES,
    RecordView,
    imaging_report_time,
    iso,
    parse_time,
)
from tests.invariants.registry import Invariant, Violation, register_invariant


def allowance_hours(view: RecordView, item_class: str, encounter_type: str) -> float:
    """The bound of ``item_class`` in the allowance table for an encounter of
    ``encounter_type``; a ``document.<type>`` item also takes the bound of
    ``document``. 0 when the class has none."""
    allowance = view.allowances.get(item_class)
    if allowance is None and "." in item_class:
        allowance = view.allowances.get(item_class.split(".", 1)[0])
    if allowance is None:
        return 0.0
    return float(allowance.hours_for(encounter_type) if hasattr(allowance, "hours_for") else allowance)


def window_violations(view: RecordView) -> Iterator[Violation]:
    for item in view.items:
        window = view.window_of(item)
        if window is None:
            continue
        eid = view.encounter_of(item)
        if item.item_class in SNAPSHOT_ONLY_CLASSES:
            if window.open and item.at > window.end:
                yield Violation("window.after_snapshot", eid, item.label, iso(item.at), str(window))
            continue
        if item.at < window.start:
            yield Violation("window.before_start", eid, item.label, iso(item.at), str(window))
        elif window.open and item.at > window.end:
            yield Violation("window.after_snapshot", eid, item.label, iso(item.at), str(window))
        elif item.at > window.end + timedelta(hours=allowance_hours(view, item.item_class, window.encounter_type)):
            yield Violation("window.after_end", eid, item.label, iso(item.at), str(window))


def snapshot_end(view: RecordView) -> datetime | None:
    """The last instant of the snapshot day, the bound of everything a record may hold (AD-32); ``None`` without a
    snapshot."""
    if view.snapshot is None:
        return None
    return datetime.combine(view.snapshot + timedelta(days=1), time()) - timedelta(microseconds=1)


def snapshot_result_violations(view: RecordView) -> Iterator[Violation]:
    """A newborn screening result reported after the snapshot day (AD-32, Issue #4344): whatever the window of
    its encounter (a closed birth stay too), nothing is known after the snapshot."""
    end = snapshot_end(view)
    if end is None:
        return
    for item in view.items:
        if item.item_class == NEWBORN_SCREEN_CLASS and item.at > end:
            yield Violation(
                "result.after_snapshot", view.encounter_of(item), item.label, iso(item.at), f"<= {iso(end)}"
            )


def discharge_after_snapshot_violations(view: RecordView) -> Iterator[Violation]:
    """An encounter discharged after the snapshot day (AD-32, Issue #4418): a stay that would end after it is open
    at it, so its discharge (CIF ``discharge_datetime``, FHIR ``Encounter.period.end``) is not set."""
    end = snapshot_end(view)
    if end is None:
        return
    for enc in view.encounters:
        discharge = parse_time(enc.get("discharge_datetime"))
        if discharge is not None and discharge > end:
            eid = str(enc.get("encounter_id") or "")
            yield Violation(
                "encounter.discharge_after_snapshot", eid, f"discharge {eid}", iso(discharge), f"<= {iso(end)}"
            )


def _sequence(rule: str, eid: str, item: str, later, earlier) -> Iterator[Violation]:
    if later is not None and earlier is not None and later < earlier:
        yield Violation(rule, eid, item, iso(later), f">= {iso(earlier)}")


def sequence_violations(view: RecordView) -> Iterator[Violation]:
    rec = view.record
    for o in rec.get("orders") or []:
        result = o.get("result") or {}
        yield from _sequence(
            "sequence.result_before_order",
            str(o.get("encounter_id") or view.primary_id),
            f"lab_result {o.get('order_id')}",
            parse_time(result.get("result_datetime")),
            parse_time(o.get("ordered_datetime")),
        )
    for i, mb in enumerate(rec.get("microbiology") or []):
        yield from _sequence(
            "sequence.report_before_specimen",
            str(mb.get("encounter_id") or view.primary_id),
            f"microbiology_report {mb.get('test_loinc') or ''}#{i}",
            parse_time(mb.get("reported_datetime")),
            parse_time(mb.get("collected_datetime")),
        )
    for study in (rec.get("extensions") or {}).get("imaging") or []:
        eid = str(study.get("encounter_id") or view.primary_id)
        started = parse_time(study.get("started_datetime"))
        order = view.orders.get(str(study.get("order_id") or ""), {})
        yield from _sequence(
            "sequence.study_before_order",
            eid,
            f"imaging_study {study.get('study_id')}",
            started,
            parse_time(order.get("ordered_datetime")),
        )
        yield from _sequence(
            "sequence.report_before_study",
            eid,
            f"imaging_report {study.get('study_id')}",
            imaging_report_time(study),
            started,
        )


def death_violations(view: RecordView) -> Iterator[Violation]:
    death = view.death
    if death is None:
        return
    for item in view.items:
        if item.item_class not in SNAPSHOT_ONLY_CLASSES and item.at > death:
            yield Violation("after_death", view.encounter_of(item), item.label, iso(item.at), f"<= {iso(death)}")


def _only(rule: str, check):
    def run(view: RecordView) -> Iterator[Violation]:
        return (v for v in check(view) if v.rule == rule)

    return run


for _rule, _desc, _check in (
    (
        "window.before_start",
        "a timed item precedes the start of its encounter (the ED phase included)",
        window_violations,
    ),
    ("window.after_end", "a timed item follows the end of its encounter beyond its allowance", window_violations),
    (
        "window.after_snapshot",
        "a timed item of an encounter open at the snapshot follows the snapshot day",
        window_violations,
    ),
    ("sequence.result_before_order", "a lab result is timed before its order", sequence_violations),
    ("sequence.report_before_specimen", "a culture is reported before its specimen was collected", sequence_violations),
    ("sequence.study_before_order", "an imaging study starts before its order", sequence_violations),
    ("sequence.report_before_study", "an imaging report is issued before its study started", sequence_violations),
):
    register_invariant(Invariant(_rule, _desc, _only(_rule, _check)))
register_invariant(
    Invariant(
        "result.after_snapshot",
        "a newborn screening result is reported after the snapshot day",
        snapshot_result_violations,
    )
)
register_invariant(
    Invariant(
        "encounter.discharge_after_snapshot",
        "an encounter is discharged after the snapshot day (a stay that ends later is open at the snapshot)",
        discharge_after_snapshot_violations,
    )
)
register_invariant(Invariant("after_death", "a timed item follows the patient's death", death_violations))
