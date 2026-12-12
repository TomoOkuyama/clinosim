"""Keeps the timeline of a person's home medications so the list in effect on any given day can be
read: the simulation changes the list at encounters (discharge prescription, statin titration) and
at year boundaries, and the forward loop notes the list after each encounter. The health-checkup
enricher reads it. It sets the home medication list recorded on generated encounters.

The home medications in effect on a given day (Issue #3199).

The simulation changes a patient's home medications at encounters (a
discharge prescription, a statin titration or add-on at a monitoring
visit) and at year boundaries (the longitudinal engine), and a record's
patient carries only the list the simulation ends with. The forward loop
therefore notes, after each encounter, the medications the patient takes
from its end on (:func:`note_encounter_medications`), on the visit ledger the
per-year profiles of one person share; the profile first activated notes
the medications it started with (``medications_at_activation``). A reader
that needs the list as of an earlier day — the health-checkup enricher —
calls :func:`medications_on`; a simulator building an encounter's record
calls :func:`medications_at_encounter`. The CIF writer and the readers that
run after the forward loop take a record's list from
:func:`medications_of_record` (Issue #4577), since the patient a record
shares with the person's other records holds the list the simulation ends
with. No random draws.
"""

from __future__ import annotations

import copy
import dataclasses
from datetime import date, datetime
from typing import Any

from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.timeutil import parse_iso_date


def _encounter_end(encounter: Any) -> datetime | None:
    end = _o(encounter, "discharge_datetime", None) or _o(encounter, "admission_datetime", None)
    return end if isinstance(end, datetime) else None


def note_encounter_medications(record: Any) -> None:
    """Note on the patient's ledger the medications they take from the end
    of ``record``'s last encounter on."""
    patient = _o(record, "patient", None)
    ledger = _o(patient, "visit_ledger", None)
    ends = [e for e in (_encounter_end(enc) for enc in _o(record, "encounters", None) or []) if e is not None]
    if ledger is None or not ends:
        return
    ledger.medication_timeline.append((max(ends), tuple(_o(patient, "current_medications", None) or [])))


def _without_ended_courses(meds: Any, day: date) -> list[Any]:
    """``meds`` without the bounded courses (``HomeMedication.course_end``) that end on or before ``day``."""
    out = []
    for med in meds:
        end = parse_iso_date(_o(med, "course_end", ""))
        if end is None or end > day:
            out.append(med)
    return out


def expire_ended_courses(patient: Any, when: datetime) -> None:
    """Drop from ``patient.current_medications`` the bounded courses that have ended by ``when``
    (Issue #4762): a discharge course of ``course: acute`` is a home medication from its issue to its
    end (``HomeMedication.course_end``), seen by every encounter inside it, and is not a home
    medication after it. Called where an encounter reads the list."""
    current = list(_o(patient, "current_medications", None) or [])
    kept = _without_ended_courses(current, when.date())
    if len(kept) != len(current):
        patient.current_medications = kept


def medications_on(patient: Any, when: datetime) -> list[Any]:
    """The home medications ``patient`` takes at ``when``: those noted after
    the last encounter that ended by then, else those the patient started
    the simulation with; the current list when nothing was noted (a record
    built outside the forward loop)."""
    ledger = _o(patient, "visit_ledger", None)
    timeline = list(getattr(ledger, "medication_timeline", None) or [])
    current = list(_o(patient, "current_medications", None) or [])
    if not timeline:
        return _without_ended_courses(current, when.date())
    noted = [meds for end, meds in sorted(timeline, key=lambda e: e[0]) if end <= when]
    if noted:
        return _without_ended_courses(noted[-1], when.date())
    at_activation = getattr(ledger, "medications_at_activation", None)
    return _without_ended_courses(at_activation if at_activation is not None else current, when.date())


def medications_at_encounter(patient: Any, start: datetime) -> list[Any]:
    """The home medications ``patient`` takes when an encounter starting at
    ``start`` is simulated (Issue #3262): the live list, unless the ledger
    notes an encounter that ends after ``start`` — the forward loop simulates
    a stay whole when it begins, so the live list then already holds that
    stay's discharge changes — in which case :func:`medications_on`."""
    ledger = _o(patient, "visit_ledger", None)
    timeline = getattr(ledger, "medication_timeline", None) or []
    if any(end > start for end, _ in timeline):
        return medications_on(patient, start)
    expire_ended_courses(patient, start)
    return list(_o(patient, "current_medications", None) or [])


def medications_of_record(record: Any) -> list[Any]:
    """The home medications ``record``'s encounter began with (Issue #4577):
    the list the simulator kept on the record (``home_medications_at_admission``),
    else the patient's as of the start of the record's first encounter
    (:func:`medications_on`); the patient's current list for a record
    without a dated encounter."""
    snapshot = _o(record, "home_medications_at_admission", None)
    if snapshot is not None:
        return list(snapshot)
    patient = _o(record, "patient", None)
    starts = [_o(enc, "admission_datetime", None) for enc in _o(record, "encounters", None) or []]
    dated = [s for s in starts if isinstance(s, datetime)]
    if not dated:
        return list(_o(patient, "current_medications", None) or [])
    return medications_on(patient, min(dated))


def with_medications(patient: Any, medications: list[Any]) -> Any:
    """``patient`` taking ``medications``: the same object when they are its
    current list, else a copy with them (a dataclass replaced, a dict
    updated, another object copied). ``patient`` itself is not changed, so a
    reader of an earlier record does not alter the shared profile (Issues
    #3199, #4577)."""
    if list(medications) == list(_o(patient, "current_medications", None) or []):
        return patient
    if dataclasses.is_dataclass(patient) and not isinstance(patient, type):
        return dataclasses.replace(patient, current_medications=list(medications))
    if isinstance(patient, dict):
        return {**patient, "current_medications": list(medications)}
    other = copy.copy(patient)
    other.current_medications = list(medications)
    return other
