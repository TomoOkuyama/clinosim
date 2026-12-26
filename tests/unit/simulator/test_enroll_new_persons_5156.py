"""The newborns to enroll are read from the end of the population, in the order they were added (Issue #5156)."""

from __future__ import annotations

import pickle

from clinosim.simulator.phases._forward_loop import _not_yet_enrolled


def _enrolled_one_by_one(persons: dict[str, object], known: set[str]) -> list[str]:
    """The order the walk over the whole population gave."""
    return [pid for pid in persons if pid not in known]


def test_two_newborns_in_one_step_keep_their_order() -> None:
    persons: dict[str, object] = dict.fromkeys(["P1", "P2"])
    known = set(persons)
    persons.update(dict.fromkeys(["NB-9", "NB-1"]))

    assert _not_yet_enrolled(persons, known) == ["NB-9", "NB-1"] == _enrolled_one_by_one(persons, known)


def test_no_newborn() -> None:
    persons: dict[str, object] = dict.fromkeys(["P1", "P2"])
    assert _not_yet_enrolled(persons, set(persons)) == []
    # A person written again keeps their place.
    persons["P1"] = object()
    assert _not_yet_enrolled(persons, set(persons)) == []


def test_restored_population_and_known_persons() -> None:
    """A resume restores both from the pickled state: the population keeps its order, so the rule still holds."""
    persons: dict[str, object] = dict.fromkeys(["P2", "P10", "P1"])
    persons, known = pickle.loads(pickle.dumps((persons, set(persons))))
    persons["NB-1"] = None

    assert _not_yet_enrolled(persons, known) == ["NB-1"] == _enrolled_one_by_one(persons, known)
