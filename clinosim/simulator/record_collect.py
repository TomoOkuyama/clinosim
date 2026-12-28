"""Collecting a finished record: it keeps the patient as they were at its own visit.

Background: see Issue #5282 for the discussion behind this module.
"""

from __future__ import annotations

import copy
from typing import Any


def collect_record(records: list[Any], record: Any) -> None:
    """Add the finished ``record`` to ``records``, with its own copy of the patient profile.

    One ``PatientProfile`` is shared by every visit of a patient in a calendar year (``patient_cache``, Issue #440), so
    a later visit that adds a chronic condition, a home medication or an entry to the drug-safety log would otherwise
    reach the records of the visits before it: a note written in March listed a condition the patient was given in
    August, and the record of a past day changed when the run was taken further (Issue #5281). The person keeps the
    live profile, so the patient's next visit still sees what this one added (Issue #440, Issue #3263); the record
    keeps what was known at its own visit.

    The visit ledger is the mechanism the visits share (prescription supply, Issue #4785), not data of the record, so
    it stays the person's. Call this once the record is final, after a stay has written back to the person.
    """
    live = getattr(record, "patient", None)
    if live is not None:
        ledger = getattr(live, "visit_ledger", None)
        # Named to deepcopy as already copied: it grows with every visit, so copying it only to put the original back
        # made the cost of a run grow with the square of its length (Issue #5276).
        record.patient = copy.deepcopy(live, {} if ledger is None else {id(ledger): ledger})
    records.append(record)
