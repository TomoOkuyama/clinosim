"""``pediatric_schedule_labels`` names every ``disease_id`` the pediatric schedule file carries."""

from __future__ import annotations

import pytest

from clinosim.modules.pediatric.calendar import load_pediatric_schedule, load_pediatric_schedule_labels
from clinosim.modules.validator.event_refs import event_ref_kind

pytestmark = pytest.mark.unit


def test_the_labels_cover_every_scheduled_visit() -> None:
    labels = load_pediatric_schedule_labels()
    assert labels >= {str(e["disease_id"]) for e in load_pediatric_schedule().values()}
    assert "immunization_infant" in labels


def test_the_validator_classifies_a_label_and_rejects_an_unknown_one() -> None:
    assert event_ref_kind("immunization_infant") == "label"
    assert event_ref_kind("no_such_pediatric_label") is None
