"""Issue #4245: the process-wide Practitioner emit tracker of the FHIR export
(``inline_bb._PRACTITIONER_EMITTED``) is cleared before every test, as every
export clears it in production, so a test's result does not depend on which
tests ran before it in the same worker."""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.lib import inline_bb

pytestmark = pytest.mark.unit


def test_a_first_test_leaves_a_staff_id_in_the_tracker() -> None:
    assert not inline_bb._PRACTITIONER_EMITTED
    inline_bb._PRACTITIONER_EMITTED.add("DR-EM-003")


def test_b_the_next_test_starts_with_an_empty_tracker() -> None:
    assert not inline_bb._PRACTITIONER_EMITTED
