"""A frequency label has one spelling (Issue #5360): the cadence word as the token table spells it, as-needed
as ``PRN``; every YAML ``frequency`` is written that way and another letter case stops the load."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

import clinosim
from clinosim.codes.frequency import frequency_label_as_written, iter_frequency_values, validate_yaml_frequency_label
from clinosim.modules.order.frequency import resolve_timing_repeat

pytestmark = pytest.mark.unit

_ROOT = Path(clinosim.__file__).parent


def test_every_yaml_frequency_is_written_as_its_label():
    """All YAML files, not only the three kinds a loader checks."""
    checked = 0
    wrong: list[str] = []
    for path in sorted(_ROOT.rglob("*.yaml")):
        for label in iter_frequency_values(yaml.safe_load(path.read_text(encoding="utf-8"))):
            checked += 1
            if frequency_label_as_written(label) != label:
                wrong.append(f"{path.relative_to(_ROOT)}: {label!r} -> {frequency_label_as_written(label)!r}")
    assert checked > 400, "the walk found too few frequency values; the key or the tree moved"
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize(
    ("written", "label"),
    [
        ("BID", "bid"),
        ("Q6H PRN", "q6h PRN"),
        ("Q4-6H PRN", "q4-6h PRN"),
        ("tid prn", "tid PRN"),
        ("prn", "PRN"),
        ("q6h_prn", "q6h PRN"),
        ("Q4-6H_PRN", "q4-6h PRN"),
        ("CONTINUOUS", "continuous"),
        ("TID with meals", "tid with meals"),
    ],
)
def test_another_letter_case_is_rejected_with_the_label_to_write(written: str, label: str):
    assert frequency_label_as_written(written) == label
    with pytest.raises(ValueError, match="write " + repr(label).replace("(", r"\\(")):
        validate_yaml_frequency_label(written, source="disease 'x'")


@pytest.mark.parametrize(
    "label",
    [
        "daily",
        "bid",
        "q6h PRN",
        "PRN up to 3x/day",
        "POD0 only",
        "daily_if_severe",
        "q1h for 24h then q2h",
        "PRN (max 2/day)",
    ],
)
def test_a_label_in_its_spelling_and_words_outside_the_table_pass(label: str):
    validate_yaml_frequency_label(label, source="disease 'x'")


@pytest.mark.parametrize(("upper", "lower"), [("BID", "bid"), ("Q6H PRN", "q6h PRN"), ("CONTINUOUS", "continuous")])
def test_the_spelling_does_not_change_what_the_label_means(upper: str, lower: str):
    assert resolve_timing_repeat(upper) == resolve_timing_repeat(lower)


def test_default_frequency_is_walked_too():
    assert list(
        iter_frequency_values({"a": [{"default_frequency": "daily"}, {"frequency": "bid", "x": {"frequency": 3}}]})
    ) == [
        "daily",
        "bid",
    ]
