"""The one place that parses a strength (number and unit) out of a dose text such as "Ibuprofen 600mg
PO" or "80-125 mL/h", and rewrites it. Several modules used to carry their own patterns, which are
now named variants of one parser. It sets the doses read from protocol text.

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

The order engine's ``parse_dose_string`` and the FHIR administration's MAR
parser read their dose texts here too (Issue #4509), each with its own
variants, unchanged:

=========================== ============================================ ==============================
Variant                     Accepts                                      Groups
=========================== ============================================ ==============================
``ORDER_FIRST_QUANTITY``    the order's first quantity of any unit       none (the whole match)
``ORDER_RATE_ANCHORED``     a rate at the start (``0.3ug/kg/min``)       amount, per-time unit
``ORDER_PER_BODY``          ``85mg/m2``, ``6mg/kg``, ``60U/kg``          amount, per-body unit
``ORDER_COMBINATION_FIRST`` ``875/125mg`` (the first ingredient)         first amount, unit
``ORDER_AMOUNT``            ``500mg``, ``2 puffs``, ``1 vial``, ``1 tablet``, ``mEq``  amount, unit
``MAR_AMOUNT``              ``718mg``, and a per-unit suffix             amount, unit, suffix or None
``ML_PER_KG_BOLUS``         ``20 mL/kg bolus``                           amount
=========================== ============================================ ==============================

A milliequivalent per litre ("20 mEq/L") is not an order quantity, and a MAR
amount with a per-unit suffix ("400mg/m2") is not an amount given. The route
of a dose text is read by :func:`parse_route` (:class:`RouteVariant`), the
phases by :func:`split_loading_dose` and :func:`first_phase`, and the stated
course length by :func:`stated_course_days`.

The amounts are the written numbers; converting a unit is the caller's.
Nothing here draws or reads data.

See Issue #4507.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from enum import StrEnum
from typing import NamedTuple

from clinosim.codes.route import canonical_route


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
    ORDER_FIRST_QUANTITY = "order_first_quantity"
    ORDER_RATE_ANCHORED = "order_rate_anchored"
    ORDER_PER_BODY = "order_per_body"
    ORDER_COMBINATION_FIRST = "order_combination_first"
    ORDER_AMOUNT = "order_amount"
    MAR_AMOUNT = "mar_amount"
    ML_PER_KG_BOLUS = "ml_per_kg_bolus"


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
    # order/engine.py parse_dose_string (Issue #4509): where the order's first
    # quantity starts; a per-litre milliequivalent is not one (Issue #4291).
    StrengthVariant.ORDER_FIRST_QUANTITY: re.compile(
        r"\d+(?:\.\d+)?\s*(?:mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%|mEq(?!\s*/\s*m?L\b))", re.IGNORECASE
    ),
    # parse_dose_string: a rate as the order's first quantity (Issue #2752); read
    # from where ORDER_FIRST_QUANTITY starts, so anchored at the text's start.
    StrengthVariant.ORDER_RATE_ANCHORED: re.compile(
        r"^(\d+(?:\.\d+)?)\s*((?:mg|mcg|ug|mL|U|units|IU|mEq)\s*/\s*(?:kg/)?(?:min|hr|h))\b", re.IGNORECASE
    ),
    # parse_dose_string: a BSA / weight-based dose (Issue #1331)
    StrengthVariant.ORDER_PER_BODY: re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg/m2|mg/kg|mcg/kg|mcg/m2|ug/kg|U/kg|IU/kg|units/kg)\b", re.IGNORECASE
    ),
    # parse_dose_string: the first ingredient of a combination strength (Issue #2861)
    StrengthVariant.ORDER_COMBINATION_FIRST: re.compile(
        r"(\d+(?:\.\d+)?)\s*/\s*\d+(?:\.\d+)?\s*(mg|g|mcg|ug)\b", re.IGNORECASE
    ),
    # parse_dose_string: a plain amount, puffs (Issue #3594), vials (Issue #4348), tablets and capsules
    # (Issue #4908), mEq (Issue #4291)
    StrengthVariant.ORDER_AMOUNT: re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%|puffs?|vials?\b|tablets?\b|tabs?\b|capsules?\b|caps?\b|mEq(?!\s*/\s*m?L\b))",
        re.IGNORECASE,
    ),
    # output/fhir_r4/lib/dosage.py _parse_dose_for_mar: an amount and its
    # per-unit suffix, which makes it not an amount given (Issue #2750)
    StrengthVariant.MAR_AMOUNT: re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%)\b(\s*/\s*[A-Za-z0-9²]+)?", re.IGNORECASE
    ),
    # order/engine.py: a weight-based fluid bolus (Issue #2611)
    StrengthVariant.ML_PER_KG_BOLUS: re.compile(r"(\d+(?:\.\d+)?)\s*mL/kg\s+bolus", re.IGNORECASE),
}


class RouteVariant(StrEnum):
    """A named route vocabulary of a dose text (Issue #4509)."""

    ORDER = "order"  # parse_dose_string: PO IV SC IM SL PR NG inhaled topical nebulized
    MAR = "mar"  # the FHIR administration: the same without nebulized


_ROUTES: dict[RouteVariant, re.Pattern[str]] = {
    RouteVariant.ORDER: re.compile(r"\b(PO|IV|SC|IM|SL|PR|NG|inhaled|topical|nebulized)\b", re.IGNORECASE),
    RouteVariant.MAR: re.compile(r"\b(PO|IV|SC|IM|SL|PR|NG|inhaled|topical)\b", re.IGNORECASE),
}

# Issue #3002: "<loading dose> loading, then <maintenance regimen>"
# ("300mg loading, then 75mg PO daily", "0.5mg IV load, then 0.125mg PO daily").
_LOADING_THEN = re.compile(r"^(?P<load>.+?)\s+load(?:ing)?(?:\s+dose)?\s*,?\s*then\s+(?P<maint>.+)$", re.IGNORECASE)

# Issue #3864: a first phase that states its own length, then a later regimen.
_PHASED_THEN = re.compile(r"^(?P<first>.+?\bx\s*\d+(?:\s*-\s*\d+)?\s*days?)\s*,?\s*then\b.+$", re.IGNORECASE)

# Issue #3640: the course length a dose text states ("daily x5 days", "x5-7
# days", "x 3-5 days"; a range gives its upper bound). A course that goes on
# after it ("x21 days, then 20mg PO daily") is not a stop, so it gives none.
_STATED_COURSE = re.compile(r"\bx\s*(\d+)(?:\s*-\s*(\d+))?\s*days?\b(?!.*\bthen\b)", re.IGNORECASE | re.DOTALL)


def parse_strength(text: str, *, variant: StrengthVariant) -> re.Match[str] | None:
    """The first strength of ``variant`` in ``text`` (groups as in the module
    table), or None."""
    return _PATTERNS[variant].search(text)


def rewrite_dose(text: str, replacement: str, *, variant: StrengthVariant) -> str:
    """``text`` with its first strength of ``variant`` replaced by
    ``replacement`` (a regular-expression replacement string); unchanged
    without one."""
    return _PATTERNS[variant].sub(replacement, text, count=1)


def parse_route(text: str, *, variant: RouteVariant) -> str | None:
    """The token of the first route of ``variant`` in ``text`` ("po" → "PO", "inhaled" → "INH";
    ``clinosim.codes.route.canonical_route``), or None (Issue #4509)."""
    m = _ROUTES[variant].search(text)
    return canonical_route(m.group(1)) if m else None


def split_loading_dose(dose_str: str) -> tuple[str, str] | None:
    """``(loading dose, maintenance regimen)`` of a "X loading, then Y" dose
    string (Issue #3002); ``None`` for any other dose string."""
    m = _LOADING_THEN.match((dose_str or "").strip())
    return (m.group("load").strip(), m.group("maint").strip()) if m else None


def first_phase(text: str) -> str | None:
    """The first phase of a "<phase> x<N> days, then <later regimen>" dose
    text ("15mg PO BID x21 days, then 20mg PO daily" → "15mg PO BID x21
    days"), or None (Issue #3864)."""
    m = _PHASED_THEN.match(text)
    return m.group("first") if m else None


def stated_course_days(text: str) -> int | None:
    """The course length in days a dose text states ("x5-7 days" → 7), or
    None, also when the course goes on after it ("x21 days, then ...")
    (Issue #3640)."""
    m = _STATED_COURSE.search(text)
    return int(m.group(2) or m.group(1)) if m else None


# Issue #4899: a dose text of phases, each with its own length ("15mg PO BID x21 days, then 20mg PO daily",
# "150mg IV over 10min, then 1mg/min x6h, then 0.5mg/min", "500mg PO day1, then 250mg PO days 2-5").
_THEN = re.compile(r",?\s*\bthen\s+", re.IGNORECASE)
_LENGTH_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\s*\bx\s*(\d+)\s*(?:days?|d)\b", re.IGNORECASE), "days"),
    (re.compile(r"\s*\bx\s*(\d+)\s*(?:hours?|hrs?|h)\b", re.IGNORECASE), "hours"),
    (re.compile(r"\s*\bover\s+(\d+)\s*min\b", re.IGNORECASE), "minutes"),
    (re.compile(r"\s*\bdays?\s*(\d+)\s*-\s*(\d+)\b", re.IGNORECASE), "day_range"),
    (re.compile(r"\s*\bday\s*(\d+)\b", re.IGNORECASE), "day_last"),
)
_NOT_PHASED = re.compile(r"\bbolus\b|\bload(?:ing)?\b", re.IGNORECASE)


class Phase(NamedTuple):
    """One phase of a phased dose text: its dose text (without its length) and how long it lasts
    (``None`` for the last, open phase)."""

    text: str
    length: timedelta | None


def _phase_of(segment: str) -> Phase:
    for pattern, kind in _LENGTH_PATTERNS:
        m = pattern.search(segment)
        if not m:
            continue
        n = int(m.group(1))
        length = {
            "days": timedelta(days=n),
            "hours": timedelta(hours=n),
            "minutes": timedelta(minutes=n),
            "day_last": timedelta(days=n),
            "day_range": timedelta(days=int(m.group(2)) - n + 1) if kind == "day_range" else timedelta(),
        }[kind]
        return Phase(" ".join((segment[: m.start()] + segment[m.end() :]).split()), length)
    return Phase(" ".join(segment.split()), None)


def split_phases(dose_str: str) -> list[Phase] | None:
    """The phases of a "<phase> <length>, then <phase> ..." dose text, or ``None`` for any other text (a
    loading dose, a bolus then an infusion, a text with no stated length of a phase before the last)."""
    text = (dose_str or "").strip()
    if not text or _NOT_PHASED.search(text):
        return None
    segments = _THEN.split(text)
    if len(segments) < 2:
        return None
    phases = [_phase_of(seg) for seg in segments]
    if any(p.length is None for p in phases[:-1]):
        return None
    return phases


def _length_text(length: timedelta) -> str:
    if length >= timedelta(days=1):
        return f"x{length.days} days"
    if length >= timedelta(hours=1):
        return f"x{int(length.total_seconds() // 3600)}h"
    return f"over {int(length.total_seconds() // 60)}min"


def remaining_phase_text(dose_str: str, days_taken: int) -> str:
    """The dose text of what is left of a phased regimen after ``days_taken`` whole days of it ("15mg PO
    BID x21 days, then 20mg PO daily" after 3 days: "15mg PO BID x18 days, then 20mg PO daily"; after 21
    days: "20mg PO daily"; "" once a course of a stated end is over); any other text unchanged."""
    phases = split_phases(dose_str)
    if phases is None:
        return dose_str
    left = timedelta(days=max(0, days_taken))
    for i, phase in enumerate(phases):
        if phase.length is None:
            return phase.text
        if phase.length > left:
            kept = [Phase(phase.text, phase.length - left), *phases[i + 1 :]]
            return ", then ".join(f"{p.text} {_length_text(p.length)}" if p.length else p.text for p in kept)
        left -= phase.length
    return ""  # every phase is over


def phased_dose_on(dose_str: str, regimen_start: str, day: date) -> str:
    """The dose text of a (possibly phased) regimen begun on the ISO date ``regimen_start`` as it stands on
    ``day`` (``remaining_phase_text`` after the days since the start); the text itself when it is not phased,
    no start is known, or the regimen is over."""
    if not regimen_start or split_phases(dose_str) is None:
        return dose_str
    started = date.fromisoformat(regimen_start)
    return remaining_phase_text(dose_str, (day - started).days) or dose_str
