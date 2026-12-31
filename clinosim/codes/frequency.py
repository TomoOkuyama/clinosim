"""How a frequency label is written in a YAML file.

A frequency label ("bid", "q6h PRN", "PRN up to 3x/day") is kept in the record as the author typed it, so
the same cadence written in two letter cases comes out as two values. The cadence words are the keys of
``codes/data/frequency-tokens.yaml`` (lower case) and of an interval range (``q4-6h``); as-needed is the
upper-case word ``PRN``. What the label means (the cadence, whether it is as-needed) is decided in
``clinosim/modules/order/frequency.py``, which reads labels without regard to case (Issue #5360).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from functools import cache
from typing import Any

from clinosim.codes import data_table

__all__ = ["frequency_label_as_written", "iter_frequency_values", "validate_yaml_frequency_label"]

_FREQUENCY_KEYS = frozenset({"frequency", "default_frequency"})
_INTERVAL_RANGE = re.compile(r"q\d+-\d+h", re.IGNORECASE)


@cache
def _load_cadence_tokens() -> frozenset[str]:
    return frozenset(str(token) for token in (data_table("frequency-tokens").get("tokens") or {}))


def _word_as_written(word: str) -> str:
    lower = word.lower()
    if lower == "prn":
        return "PRN"
    if lower in _load_cadence_tokens() or _INTERVAL_RANGE.fullmatch(word):
        return lower
    cadence, joined, tail = lower.rpartition("_")
    if joined and tail == "prn" and (cadence in _load_cadence_tokens() or _INTERVAL_RANGE.fullmatch(cadence)):
        return f"{cadence} PRN"
    return word


def frequency_label_as_written(label: str) -> str:
    """``label`` with each cadence word in the spelling of the token table and as-needed as ``PRN``.

    A cadence joined to as-needed with an underscore ("q6h_prn") is split, because the reader of a label
    takes as-needed from a separate word. Other words (a condition, a day of the course, a cap such as
    "(max 2/day)") are returned unchanged."""
    return " ".join(_word_as_written(word) for word in label.split(" "))


def iter_frequency_values(data: Any) -> Iterator[str]:
    """Yield every string keyed ``frequency`` or ``default_frequency`` anywhere in a nested YAML structure."""
    if isinstance(data, dict):
        for key, value in data.items():
            if key in _FREQUENCY_KEYS and isinstance(value, str):
                yield value
            else:
                yield from iter_frequency_values(value)
    elif isinstance(data, list):
        for item in data:
            yield from iter_frequency_values(item)


def validate_yaml_frequency_label(raw_label: str, source: str) -> None:
    """Raise ValueError when a cadence word of ``raw_label`` is in another letter case than the token table,
    or as-needed is not ``PRN``; the message gives the label to write. ``source`` names the file or entry."""
    written = frequency_label_as_written(raw_label)
    if written != raw_label:
        raise ValueError(
            f"{source}: frequency {raw_label!r} is not written as its label; write {written!r} "
            f"(docs/design-guides/naming-spec.md section 3)"
        )
