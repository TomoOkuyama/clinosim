"""Severity sampling + the canonical category<->score boundary (FP-SEV-MODEL, c2).

The disease module owns the severity distribution (disease-YAML ``severity.distribution``
+ ``modifiers``), so it owns severity sampling. This module is the SINGLE definition of
the mild/moderate/severe category boundary and the continuous score each category maps
to (used by the population-time hospitalization gate).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from clinosim.fired_counters import count
from clinosim.modules._shared import normalize_probabilities
from clinosim.modules.clinical_course.modifier_conditions import (
    PERSON_CONDITIONS,
    SEVERITY_MODIFIER_PREDICATES,
    evaluate_person_condition,
)
from clinosim.modules.clinical_course.predicates import PLANNED
from clinosim.modules.disease.reference_ids import disease_yaml_path

SEVERITY_CATEGORIES: tuple[str, str, str] = ("mild", "moderate", "severe")

# Half-open ranges (upper-inclusive on severe). category_from_score is exactly
# consistent with these so a uniform draw inside a range re-derives its category.
SEVERITY_SCORE_RANGES: dict[str, tuple[float, float]] = {
    "mild": (0.0, 0.3),
    "moderate": (0.3, 0.7),
    "severe": (0.7, 1.0),
}


def category_from_score(score: float) -> str:
    """Map a continuous severity score in [0, 1] to its category."""
    if score >= 0.7:
        return "severe"
    if score >= 0.3:
        return "moderate"
    return "mild"


# --- Modifier-condition vocabulary (Issue #4489) ---
# The names are entries of the severity-modifier registry of the clinical-course
# module (``clinical_course/modifier_conditions.py``), shared with the archetype
# modifiers and the complication risk factors. The sets below are derived from it
# and kept for their importers.
EVALUABLE_CONDITIONS: frozenset[str] = PERSON_CONDITIONS
"""Modifier conditions evaluated on the person record (patient value sets, age, BMI, smoking, comorbidity count)."""

RESERVED_INTRINSIC_CONDITIONS: frozenset[str] = SEVERITY_MODIFIER_PREDICATES.names_of_kind(PLANNED)
"""Disease sub-type / scenario conditions not derivable from the person record:
known (validation does not raise) but always False (``planned`` registry entries)."""

KNOWN_MODIFIER_CONDITIONS: frozenset[str] = EVALUABLE_CONDITIONS | RESERVED_INTRINSIC_CONDITIONS


def evaluate_condition(condition: str, person: object) -> bool:
    """True iff a modifier condition is active for this person.

    A lookup in ``SEVERITY_MODIFIER_PREDICATES``; ``planned`` and unknown
    conditions return False.
    """
    return evaluate_person_condition(condition, person)


def _modifier_holds(condition: str, person: object) -> bool:
    """``evaluate_condition`` for a modifier of a disease's severity block, with the
    fired counters ``severity.modifier.<kind>`` (evaluated) and ``.<kind>.holds`` (True)."""
    predicate = SEVERITY_MODIFIER_PREDICATES.resolve(condition)
    if predicate is None:
        return False
    holds = bool(predicate.evaluate(person))
    count(f"severity.modifier.{predicate.kind}")
    count(f"severity.modifier.{predicate.kind}.holds", when=holds)
    return holds


def _apply_modifiers(dist: dict[str, float], modifiers: list[dict[str, Any]], person: object) -> dict[str, float]:
    """Multiply named-category probabilities for each active modifier condition."""
    out = dict(dist)
    for mod in modifiers or []:
        cond = mod.get("condition", "")
        if not _modifier_holds(cond, person):
            continue
        for cat in SEVERITY_CATEGORIES:
            mult = mod.get(f"{cat}_multiplier")
            if mult is not None:
                out[cat] = out.get(cat, 0.0) * float(mult)
    return out


def _clamp_minimum(dist: dict[str, float], minimum: str | None) -> dict[str, float]:
    """Zero out categories below ``minimum`` so sampling never returns them."""
    if not minimum:
        return dict(dist)
    min_idx = SEVERITY_CATEGORIES.index(minimum)
    return {c: (dist.get(c, 0.0) if i >= min_idx else 0.0) for i, c in enumerate(SEVERITY_CATEGORIES)}


def sample_severity_category(
    distribution: dict[str, float],
    modifiers: list[dict[str, Any]],
    person: object,
    rng: np.random.Generator,
    minimum: str | None,
) -> str:
    """Sample a severity category from a categorical distribution × modifiers.

    Shared primitive for both the inpatient (disease YAML) and ED (encounter YAML)
    paths. The ED path passes no modifiers / minimum.
    """
    dist = _apply_modifiers(dict(distribution), modifiers or [], person)
    dist = _clamp_minimum(dist, minimum)
    weights = normalize_probabilities([max(0.0, dist.get(c, 0.0)) for c in SEVERITY_CATEGORIES], fallback="raise")
    return str(rng.choice(SEVERITY_CATEGORIES, p=weights))


def sample_severity(protocol: object, person: object, rng: np.random.Generator) -> tuple[str, float]:
    """Draw (category, continuous score) from a disease protocol's severity block.

    The score is a uniform draw inside the sampled category's range, giving the
    population-time hospitalization gate a continuous value that re-derives the
    same category via ``category_from_score``.
    """
    sev = getattr(protocol, "severity", {}) or {}
    distribution = sev.get("distribution", {})
    modifiers = sev.get("modifiers", [])
    minimum = getattr(protocol, "minimum_severity", None)
    category = sample_severity_category(distribution, modifiers, person, rng, minimum)
    lo, hi = SEVERITY_SCORE_RANGES[category]
    return category, float(rng.uniform(lo, hi))


def _validate_severity_block(
    disease_id: str, severity: dict[str, Any], minimum_severity: str | None, *, source: str = ""
) -> None:
    """Fail-loud validation of a disease-YAML severity block at load time.

    Guards the silent-no-op class: a malformed distribution, a typo'd modifier
    condition, a bad minimum, or a non-positive multiplier all raise rather than
    silently degrading to a wrong-but-plausible severity draw. An unknown
    condition names the file (``source``, default the disease's reference YAML)
    and the key path ``severity.modifiers[i].condition``.
    """
    dist = (severity or {}).get("distribution", {})
    missing = [c for c in SEVERITY_CATEGORIES if c not in dist]
    if missing:
        raise ValueError(f"{disease_id}: severity.distribution missing {missing}")
    vals = [float(dist[c]) for c in SEVERITY_CATEGORIES]
    if any(v < 0 for v in vals):
        raise ValueError(f"{disease_id}: negative severity.distribution weight {vals}")
    if sum(vals) <= 0:
        raise ValueError(f"{disease_id}: severity.distribution sums to 0")
    if minimum_severity is not None and minimum_severity not in SEVERITY_CATEGORIES:
        raise ValueError(f"{disease_id}: minimum_severity {minimum_severity!r} not a category")
    for i, mod in enumerate(severity.get("modifiers", []) or []):
        cond = mod.get("condition", "")
        if SEVERITY_MODIFIER_PREDICATES.resolve(cond) is None:
            where = source or disease_yaml_path(disease_id).name
            raise ValueError(
                f"{where}: severity.modifiers[{i}].condition: unknown severity modifier condition {cond!r} "
                f"(register it in clinical_course/modifier_conditions.py, as planned when it cannot be "
                f"evaluated yet)"
            )
        for cat in SEVERITY_CATEGORIES:
            mult = mod.get(f"{cat}_multiplier")
            if mult is not None and float(mult) <= 0:
                raise ValueError(f"{disease_id}: non-positive {cat}_multiplier for {cond!r}")
