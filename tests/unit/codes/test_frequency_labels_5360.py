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


@pytest.mark.parametrize(
    ("dose_text", "label"),
    [
        ("500mg PO BID", "bid"),
        ("1g IV Q8H", "q8h"),
        ("5mg PO daily", "daily"),
        ("1g IV q12h PRN", "q12h PRN"),
        ("40mg IV ONCE", "once"),
        ("0.5mg NEB Q4-6H", "q4-6h"),
        ("70mg PO WEEKLY", "weekly"),
    ],
)
def test_the_label_read_from_a_dose_text_has_the_same_spelling(dose_text: str, label: str):
    """The order engine writes the label of an order itself; it is the spelling the YAML files use."""
    from clinosim.modules.order.engine import parse_dose_string

    written = parse_dose_string(dose_text)["frequency"]
    assert written == label
    assert frequency_label_as_written(written) == written


@pytest.mark.parametrize(("interval_hours", "label"), [(24, "daily"), (12, "q12h"), (48, "q48h")])
def test_a_renal_interval_has_the_same_spelling(interval_hours: int, label: str):
    from clinosim.modules.renal.renal_antibiotic_dose import _frequency

    assert _frequency(interval_hours)[0] == label


def test_default_frequency_is_walked_too():
    assert list(
        iter_frequency_values({"a": [{"default_frequency": "daily"}, {"frequency": "bid", "x": {"frequency": 3}}]})
    ) == [
        "daily",
        "bid",
    ]
