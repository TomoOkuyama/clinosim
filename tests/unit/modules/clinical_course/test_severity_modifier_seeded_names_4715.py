"""A severity modifier must not name a history that is seeded at admission (#4715)."""

from __future__ import annotations

import pytest

from clinosim.modules.clinical_course.prior_history import load_prior_history_prevalence
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.reference_ids import known_disease_ids

pytestmark = pytest.mark.unit


def test_no_severity_modifier_names_a_seeded_history() -> None:
    """The severity of an onset is drawn before `seed_prior_history` writes the history that precedes the window."""
    seeded = {name for entries in load_prior_history_prevalence().prevalence.values() for name in entries}
    assert seeded

    found = []
    for disease_id in sorted(known_disease_ids()):
        severity = load_disease_protocol(disease_id).severity or {}
        for modifier in severity.get("modifiers") or []:
            condition = str(modifier.get("condition", ""))
            if condition in seeded or condition.split(" ")[0] in seeded:
                found.append(f"{disease_id}: {condition}")

    assert not found, (
        f"severity modifiers name a seeded history: {found}. The severity draw runs at population time, before "
        "prior_history.seed_prior_history, so the modifier would read the stays of the simulated window only. "
        "Either name the condition in archetype_modifiers, or move the seeding to where the onset is drawn: the "
        "published share is then of the disease's onsets, not of its admitted patients, and has to be converted "
        "(see Issue #4715)."
    )
