"""What the export of one CIF record takes from the patient's other records, decided once before any record is written.

A record's output is a function of three things: its own CIF record, the end date of the run, and the facts here:

* the order in which a patient's records are written, earliest contact first, so that a resource several records
  build (an allergy, a problem-list entry, a Coverage) belongs to the earliest record that builds it;
* the closing of each take-home prescription by a later renewal or by the end of its supply;
* the day each condition of the patient was first recorded, as far as the record can read it (:meth:`ExportFacts.
  first_seen_for`);
* the plan behind the patient's advance directives;
* the record that carries the patient's family history rows in the CSV export;
* the earlier records of the patient, which the notes of a record draw on (past results, procedures and visits).

:meth:`ExportFacts.inputs` puts those of one record into one text. A resume compares its digest with the one of the
run before: a record whose inputs are the same and whose own next-change date has not come has the same output and is
not written again (docs/reference/incremental-generation.md).
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from clinosim.country_profile import country_profile
from clinosim.locale.loader import changes_combined_code
from clinosim.modules.order.prescription_supersede import prescription_closures
from clinosim.modules.output.fhir_r4.conditions.advance_directive import DirectiveFacts, plan_for_patient
from clinosim.modules.output.fhir_r4.conditions.conditions import _chronic_fields, record_first_start
from clinosim.modules.output.fhir_r4.conditions.primary_ref import DIALYSIS_CKD_CODE, end_stage_aware_codes
from clinosim.modules.output.fhir_r4.medications.dispense import authorized_refills
from clinosim.modules.population.condition_mutex import is_complicated_diabetes_code

# Where a record without any encounter start sorts: after every dated one.
_UNDATED = "9999-12-31"
_ENCOUNTER_TIMES = ("admission_datetime", "discharge_datetime")


def _patient_of(record: dict[str, Any]) -> str:
    return str((record.get("patient") or {}).get("patient_id") or "")


def _last_moment(record: dict[str, Any]) -> str:
    """The latest admission, discharge or note time of ``record``, as an ISO string (``""``: none)."""
    moments = [str(e.get(k) or "") for e in record.get("encounters") or [] for k in _ENCOUNTER_TIMES]
    moments.extend(str(d.get("authored_datetime") or "") for d in record.get("documents") or [])
    return max(moments, default="")


@dataclass
class ExportFacts:
    """The facts of a set of CIF records; build one with :func:`gather_export_facts`."""

    country: str = ""
    # Per record key: the start of the record and the key itself, which orders the records.
    marks: dict[str, tuple[str, str]] = field(default_factory=dict)
    patients: dict[str, str] = field(default_factory=dict)
    closures: dict[tuple[str, int], dict[str, Any]] = field(default_factory=dict)
    first_seen: dict[str, dict[str, str]] = field(default_factory=dict)
    directives: dict[str, DirectiveFacts] = field(default_factory=dict)
    # Per patient: the record that carries the family history rows.
    family_history: dict[str, str] = field(default_factory=dict)
    _encounters: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _ends: dict[str, str] = field(default_factory=dict)
    _keys: dict[str, list[str]] = field(default_factory=dict)

    def order(self) -> list[str]:
        """The record keys, earliest record first."""
        return sorted(self.marks, key=self.marks.__getitem__)

    def add_record(self, key: str, record: dict[str, Any]) -> None:
        """Fold one CIF record into the facts that need no other record."""
        patient = _patient_of(record)
        mark = (str(record_first_start(record) or _UNDATED), key)
        self.marks[key] = mark
        self.patients[key] = patient
        self._encounters[key] = tuple(str(e.get("encounter_id") or "") for e in record.get("encounters") or [])
        self._ends[key] = _last_moment(record)
        if not patient:
            return
        self._keys.setdefault(patient, []).append(key)
        if record.get("family_history"):
            held = self.family_history.get(patient)
            if held is None or mark < self.marks[held]:
                self.family_history[patient] = key
        self.directives.setdefault(patient, DirectiveFacts()).add_record(record)

    def first_seen_for(self, key: str) -> dict[str, str]:
        """The part of the patient's table of first recordings that the output of record ``key`` may read.

        A condition first recorded after the record began is not known at the record, so it is left out, with the
        exceptions that reach back: a birth, and a condition that changes how an earlier one is stated (a diabetes
        complication ends the uncomplicated diabetes, end stage ends the staged kidney disease, and kidney disease or
        heart failure changes the code of hypertension). The export hands a record this table and no other, so what is
        left out here can neither appear in a record nor make a resume write it again (Issue #5273).
        """
        start = self.marks[key][0]
        return {
            code: first
            for code, first in self.first_seen.get(self.patients[key], {}).items()
            if first <= start or code.startswith("birth:") or self._reaches_back(code)
        }

    def _reaches_back(self, code: str) -> bool:
        """Whether a condition ``code`` changes how the records before it state another condition."""
        return (
            code == DIALYSIS_CKD_CODE or is_complicated_diabetes_code(code) or changes_combined_code(code, self.country)
        )

    def inputs(self, digests: dict[str, str], extracts: dict[str, str]) -> Iterator[tuple[str, str]]:
        """``(record key, inputs)`` of every record, the inputs as one canonical text.

        ``digests`` holds the digest of each record's structural file, ``extracts`` that of the values the patient's
        other records read of it.
        """
        closures: dict[str, list[tuple[int, dict[str, Any]]]] = {}
        for (encounter, seq), closure in sorted(self.closures.items()):
            closures.setdefault(encounter, []).append((seq, closure))
        plans: dict[str, Any] = {}
        for patient, facts in self.directives.items():
            plan = plan_for_patient(facts)
            plans[patient] = None if plan is None else dataclasses.asdict(plan)
        for key, patient in self.patients.items():
            end = self._ends[key]
            earlier = sorted(k for k in self._keys.get(patient, ()) if k != key and self.marks[k][0] <= end)
            values = {
                "record": digests[key],
                "closures": [closures[e] for e in self._encounters[key] if e in closures],
                "first_seen": self.first_seen_for(key),
                "directives": plans.get(patient),
                "family_history": self.family_history.get(patient) == key,
                "earlier": [extracts[k] for k in earlier],
            }
            yield key, json.dumps(values, sort_keys=True, ensure_ascii=False, default=str)


def gather_export_facts(
    read: Callable[[], Iterable[tuple[str, dict[str, Any]]]], country: str, snapshot_date: str | None
) -> ExportFacts:
    """The facts of the records ``read`` yields as ``(record key, record)``; it is called twice.

    ``snapshot_date`` is the end date of the run (``YYYY-MM-DD``), by which a supply may have run out.
    """
    facts = ExportFacts(country=country)

    def noting() -> Iterator[dict[str, Any]]:
        for key, record in read():
            facts.add_record(key, record)
            yield record

    facts.first_seen = first_seen_by_patient(noting())
    if not country_profile(country).uses("us_core"):
        facts.directives = {}
    facts.closures = prescription_closures(
        (record for _key, record in read()),
        date.fromisoformat(snapshot_date) if snapshot_date else None,
        authorized_refills(),
    )
    return facts


def first_seen_by_patient(records: Iterable[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Per patient, the earliest Encounter start across the patient's records
    under the key ``""`` (Issue #3694), and per chronic condition code the
    earliest start of the records whose patient snapshot carries that code
    (Issue #3826): a disease diagnosed later in the window is first recorded
    then, not at the patient's first visit. A delivered pregnancy ending on
    ``D`` gets the key ``birth:D``: the earliest record start on or after
    ``D``, the first visit at which the birth is history."""
    first: dict[str, dict[str, tuple[Any, str]]] = {}
    starts: dict[str, list[tuple[Any, str]]] = {}
    births: dict[str, set[str]] = {}
    for rec in records:
        pid = str((rec.get("patient") or {}).get("patient_id", ""))
        start = record_first_start(rec)
        if not pid or not start:
            continue
        parsed = datetime.fromisoformat(start.replace("Z", "+00:00")).replace(tzinfo=None)
        codes = end_stage_aware_codes(
            [_chronic_fields(c)[0] for c in (rec.get("patient") or {}).get("chronic_conditions") or []]
        )
        seen = first.setdefault(pid, {})
        for key in ["", *(c for c in codes if c)]:
            if key not in seen or parsed < seen[key][0]:
                seen[key] = (parsed, start)
        starts.setdefault(pid, []).append((parsed, start))
        for period in (rec.get("patient") or {}).get("state_periods") or []:
            if (
                period.get("state_type") == "pregnancy"
                and period.get("outcome") == "delivered"
                and period.get("end_date")
            ):
                births.setdefault(pid, set()).add(str(period["end_date"])[:10])
    for pid, ends in births.items():
        for end in ends:
            after = [s for s in starts[pid] if s[0].date().isoformat() >= end]
            if after:
                first[pid][f"birth:{end}"] = min(after)
    return {pid: {key: v[1] for key, v in seen.items()} for pid, seen in first.items()}
