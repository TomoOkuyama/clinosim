"""A patient is in one place at a time (Issue #4763): no two encounters of one patient overlap.

The one documented nesting is an admission from the ED: the ED part of the stay
is not an encounter of its own in the CIF (``admit_source_encounter_id`` names
the bridge encounter id); a pair in which one encounter names the other as its
admit source is therefore not counted. Periods that only touch do not overlap.
The check reads the encounters of every record of a patient, so it is a cohort
check and not a per-record invariant of ``registry``.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from tests.invariants.cif import parse_time


def overlapping_pairs(records: Iterable[Mapping[str, Any]]) -> list[tuple[str, str, str]]:
    """(patient id, encounter id, encounter id) of each overlapping pair of
    encounters of one patient across ``records``, an open encounter lasting
    to the end of time."""
    by_patient: dict[str, list[tuple[datetime, datetime, str, str]]] = defaultdict(list)
    for record in records:
        for enc in record.get("encounters") or []:
            start = parse_time(enc.get("admission_datetime"))
            if start is None:
                continue
            end = parse_time(enc.get("discharge_datetime")) or datetime.max
            by_patient[str(enc.get("patient_id"))].append(
                (start, end, str(enc.get("encounter_id")), str(enc.get("admit_source_encounter_id") or ""))
            )
    pairs: list[tuple[str, str, str]] = []
    for patient, encounters in by_patient.items():
        encounters.sort()
        for i, (_s1, e1, id1, src1) in enumerate(encounters):
            for s2, _e2, id2, src2 in encounters[i + 1 :]:
                if s2 >= e1:
                    break
                if src1 == id2 or src2 == id1:
                    continue
                pairs.append((patient, id1, id2))
    return pairs
