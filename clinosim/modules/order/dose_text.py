"""The one place that parses a strength out of a dose text (Issue #4507).

A dose text ("Ibuprofen 600mg PO", "4.5g IV q6h", "875/125mg", "80-125 mL/h")
states its strength as a number and a unit. Modules used to carry their own
regular expression for it, each with its own unit set and anchoring; they now
name one variant of :class:`StrengthVariant` and call :func:`parse_strength` or
:func:`rewrite_dose`. Each variant is, unchanged, the pattern one caller used,
so a text gives the same match as before (medication-lifecycle spec section 3).
Merging the variants is a later, behavior-changing step.

Every pattern is case-insensitive and finds the first strength in the text
(``MG_ONLY_ANCHORED`` only at its start, after blanks). The match groups:

==================== ===================================== ===============================
Variant              Accepts                               Groups
==================== ===================================== ===============================
``MG_ONLY``          ``600mg``, ``40 mg``                  amount
``MG_ONLY_ANCHORED`` ``MG_ONLY`` at the start of the text  amount
``MG_OR_G``          ``500mg``, ``4.5 g``                  amount, unit
``COMBINATION``      ``875/125mg``, ``4/0.5 g``            first amount, second amount, unit
``VOLUME``           ``1000mL``, ``1 L``                   amount, unit
``RATE_ML_H``        ``125 mL/h``, ``80-125 mL/h``         none (the whole match)
``MG_PER_KG``        ``15mg/kg``, ``5 mg / kg``            amount
``NARRATIVE_UNITS``  mg, mcg, μg, g, unit(s), IU, mL       amount, unit
==================== ===================================== ===============================

The amounts are the written numbers; converting a unit is the caller's.
Nothing here draws or reads data.
"""

from __future__ import annotations

import re
from enum import StrEnum


class StrengthVariant(StrEnum):
    """A named strength pattern; the members are documented in the module."""

    MG_ONLY = "mg_only"
    MG_ONLY_ANCHORED = "mg_only_anchored"
    MG_OR_G = "mg_or_g"
    COMBINATION = "combination"
    VOLUME = "volume"
    RATE_ML_H = "rate_ml_h"
    MG_PER_KG = "mg_per_kg"
    NARRATIVE_UNITS = "narrative_units"


_PATTERNS: dict[StrengthVariant, re.Pattern[str]] = {
    # label_dose.py, pediatric_dose.py, physiology/statin_response.py
    StrengthVariant.MG_ONLY: re.compile(r"(\d+(?:\.\d+)?)\s*mg\b", re.IGNORECASE),
    # metabolic/statin_monitoring.py (a home medication's dose field)
    StrengthVariant.MG_ONLY_ANCHORED: re.compile(r"^\s*(\d+(?:\.\d+)?)\s*mg\b", re.IGNORECASE),
    # pediatric_dose.py, renal/renal_antibiotic_dose.py (adult antibiotics in grams, Issue #3082)
    StrengthVariant.MG_OR_G: re.compile(r"(\d+(?:\.\d+)?)\s*(mg|g)\b", re.IGNORECASE),
    # pediatric_dose.py: one tablet of two ingredients (Issue #2861, #3829)
    StrengthVariant.COMBINATION: re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(mg|g)\b", re.IGNORECASE),
    # pediatric_dose.py: a fluid bolus volume
    StrengthVariant.VOLUME: re.compile(r"(\d+(?:\.\d+)?)\s*(mL|L)\b", re.IGNORECASE),
    # pediatric_dose.py: an hourly rate as written, a range or one value
    StrengthVariant.RATE_ML_H: re.compile(r"\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\s*mL/h\b", re.IGNORECASE),
    # renal/renal_antibiotic_dose.py: a per-kg strength
    StrengthVariant.MG_PER_KG: re.compile(r"(\d+(?:\.\d+)?)\s*mg\s*/\s*kg\b", re.IGNORECASE),
    # document/narrative/_hospital_course.py: the strength a note quotes
    StrengthVariant.NARRATIVE_UNITS: re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|μg|g|units?|IU|mL)\b", re.IGNORECASE),
}


def parse_strength(text: str, *, variant: StrengthVariant) -> re.Match[str] | None:
    """The first strength of ``variant`` in ``text`` (groups as in the module
    table), or None."""
    return _PATTERNS[variant].search(text)


def rewrite_dose(text: str, replacement: str, *, variant: StrengthVariant) -> str:
    """``text`` with its first strength of ``variant`` replaced by
    ``replacement`` (a regular-expression replacement string); unchanged
    without one."""
    return _PATTERNS[variant].sub(replacement, text, count=1)
