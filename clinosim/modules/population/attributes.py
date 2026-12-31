"""Drawing a declared person attribute whose numbers are a table by sex in the country file
(`distribution.form: by_sex` of `clinical_course/reference_data/person_attributes/<id>.yaml`): smoking
status and alcohol use. Such an attribute needs no drawing code of its own.

See Issue #5362.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from clinosim.modules._shared import normalize_probabilities
from clinosim.modules.clinical_course.person_attributes import PersonAttribute, person_attribute

__all__ = ["category_probabilities", "declared_levels", "sample_category"]


def _table_of_sex(attribute: PersonAttribute, demo: Mapping[str, Any], sex: str) -> Mapping[str, Any]:
    node: Any = demo
    for part in attribute.distribution.key.split("."):
        node = (node.get(part) if isinstance(node, Mapping) else None) or {}
    return node.get("M" if sex == "M" else "F") or {}


def sample_category(attribute_id: str, demo: Mapping[str, Any], sex: str, age: int, rng: np.random.Generator) -> str:
    """The level of a person for a by-sex attribute. One draw from `rng`; none for a person younger than
    the `min_age` of the declaration, who gets its `level_below_min_age`."""
    attribute = person_attribute(attribute_id)
    distribution = attribute.distribution
    if distribution.min_age is not None and age < distribution.min_age:
        return distribution.level_below_min_age
    table = _table_of_sex(attribute, demo, sex)
    if table:
        levels = list(table.keys())
        weights = normalize_probabilities([table[level] for level in levels], fallback="raise")
        return str(rng.choice(levels, p=weights))
    return str(rng.choice(list(distribution.fallback), p=list(distribution.fallback.values())))


def category_probabilities(attribute_id: str, demo: Mapping[str, Any], sex: str, age: int) -> dict[str, float]:
    """The probability of each level for a person of `sex` and `age`, as :func:`sample_category` draws it
    (the country table normalized; the fallback of the declaration without a table)."""
    attribute = person_attribute(attribute_id)
    distribution = attribute.distribution
    if distribution.min_age is not None and age < distribution.min_age:
        return {level: 1.0 if level == distribution.level_below_min_age else 0.0 for level in attribute.levels}
    table = _table_of_sex(attribute, demo, sex)
    total = sum(float(weight) for weight in table.values()) if table else 0.0
    if total <= 0:
        return dict(distribution.fallback)
    return {str(level): float(weight) / total for level, weight in table.items()}


def declared_levels(attribute_id: str) -> frozenset[str]:
    """The levels the declaration of `attribute_id` lists."""
    return frozenset(person_attribute(attribute_id).levels)
