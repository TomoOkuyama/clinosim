"""Issue #4083: the FHIR invariant reader takes a JP request's status from its note.

JP-CLINS eCS fixes ``MedicationRequest.status`` to ``completed``; the export
states the order's own status in ``note`` (Issues #778 / #3130). Since every
CIF order is exported as its own request, a cancelled order reaches JP FHIR as
a ``completed`` request whose note says it was cancelled. The reader of the
record invariants builds the record from what FHIR states, so it reads that
note: a cancelled request is not a running order there either.
"""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.post_process.populate import _effective_status_note
from tests.invariants.fhir import medication_request_status

pytestmark = pytest.mark.unit


def test_a_jp_request_pinned_to_completed_takes_the_status_its_note_states() -> None:
    mr = {"status": "completed", "note": [{"text": _effective_status_note("cancelled")}]}
    assert medication_request_status(mr) == "cancelled"


def test_a_stopped_jp_request_takes_the_status_its_note_states() -> None:
    mr = {"status": "completed", "note": [{"text": _effective_status_note("stopped")}]}
    assert medication_request_status(mr) == "stopped"


def test_a_us_request_keeps_its_status() -> None:
    assert medication_request_status({"status": "cancelled"}) == "cancelled"
    assert medication_request_status({"status": "active", "note": [{"text": "free text"}]}) == "active"
