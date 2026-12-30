"""Chart notation of emitted medication text in the output language.

The rules are data (``reference_data/emitted_text_notation.yaml``); a language
without rules keeps the text as written.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from clinosim.countries import lang_for
from clinosim.datafiles import load_data_yaml

_DATA_FILE = Path(__file__).resolve().parents[1] / "reference_data" / "emitted_text_notation.yaml"


@lru_cache(maxsize=1)
def _load_table() -> dict[str, Any]:
    return load_data_yaml(_DATA_FILE)


def _rules(section: str, country: str) -> list[dict[str, str]]:
    return list((_load_table().get(section) or {}).get(lang_for(country)) or [])


def dose_text_notation(text: str, country: str) -> str:
    """``text`` (a dosage text) with the dose units written as the chart of the
    output language writes them ("50.0 mcg" -> "50μg")."""
    for rule in _rules("dose_text", country):
        text = re.sub(rule["match"], rule["as"], text)
    return text


def administration_text_notation(text: str, country: str) -> str:
    """``text`` (the dosage text of one administration) in chart notation: the dose-unit rules, then the rules
    for one administration ("500mg" -> "500mg 1回")."""
    text = dose_text_notation(text, country)
    for rule in _rules("administration_text", country):
        text = re.sub(rule["match"], rule["as"], text)
    return text


def measured_hold_reason(reason: str, country: str) -> str:
    """A hold reason that is a bare measured value or threshold ("K 5.8 mmol/L",
    "SBP < 90") worded in the output language; any other reason as given."""
    for rule in _rules("hold_reason", country):
        found = re.fullmatch(rule["match"], reason)
        if found:
            return found.expand(rule["as"])
    return reason
