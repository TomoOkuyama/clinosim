"""Named-predicate registry for the condition vocabularies of disease protocols (Issue #4488).

A disease YAML names conditions as strings (``dementia``, ``age_over_75``,
``renal_function < 0.5``, ``sepsis``). Each vocabulary that reads such strings
is one :class:`PredicateRegistry`: an ordered list of steps, each either a table
of exact names or a *family* that recognizes a whole form of names (a prefix, a
comparison). A name resolves to the :class:`Predicate` of the first step that
knows it, the same first-match order as the ``if`` chain the registry replaced.

A name the vocabulary accepts but cannot evaluate yet is registered with kind
:data:`PLANNED`: it evaluates False, is listed by the vocabulary's report, and
is distinct from an unknown name, which the loader rejects naming the file and
the key.

The comparison form ``<variable> <operator> <number>`` has one parser,
:func:`parse_comparison`; each vocabulary passes the variable-name pattern and
the operators it accepts, so the vocabularies keep the syntax they accept.

This module holds the mechanism only. The vocabularies register themselves in
their owner module (the complication risk factors in
``complication_risk_conditions.py``); nothing here imports a domain module.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Generic, NamedTuple, TypeVar

__all__ = [
    "PLANNED",
    "Comparison",
    "Predicate",
    "PredicateRegistry",
    "compare",
    "parse_comparison",
]

F = TypeVar("F")
"""The facts a vocabulary's predicates read (state, patient, day, ...)."""

PLANNED = "planned"
"""Kind of a name the vocabulary accepts but does not evaluate yet: always False, reported."""

_OPERATORS: dict[str, Callable[[float, float], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}


class Comparison(NamedTuple):
    """A parsed ``<variable> <operator> <number>`` condition."""

    var: str
    op: str
    value: float


def compare(op: str, left: float, right: float) -> bool:
    """``left <op> right`` for one of ``<``, ``<=``, ``>``, ``>=``, ``==``."""
    return bool(_OPERATORS[op](left, right))


@lru_cache(maxsize=8)
def _comparison_pattern(allowed_vars: str, allowed_ops: tuple[str, ...]) -> re.Pattern[str]:
    ops = "|".join(re.escape(op) for op in allowed_ops)
    return re.compile(rf"^\s*({allowed_vars})\s*({ops})\s*(-?\d+(?:\.\d+)?)\s*$")


def parse_comparison(text: str, *, allowed_vars: str, allowed_ops: tuple[str, ...]) -> Comparison | None:
    """Parse ``<variable> <operator> <number>``; None when ``text`` is not of that form.

    ``allowed_vars`` is the regular expression a variable name must match in
    full and ``allowed_ops`` the accepted operators (tried in the given order;
    each must be a key of :func:`compare`). Surrounding and inner blanks are
    allowed; the number is an optionally negative integer or decimal.
    """
    unknown = set(allowed_ops) - set(_OPERATORS)
    if unknown:
        raise ValueError(f"unknown comparison operators {sorted(unknown)}")
    m = _comparison_pattern(allowed_vars, tuple(allowed_ops)).match(text)
    if m is None:
        return None
    return Comparison(m.group(1), m.group(2), float(m.group(3)))


@dataclass(frozen=True)
class Predicate(Generic[F]):
    """One resolved condition name: its kind and how it evaluates on the facts."""

    name: str
    kind: str
    evaluate: Callable[[F], bool]


def _never(_facts: object) -> bool:
    return False


@dataclass(frozen=True)
class _Names(Generic[F]):
    kind: str
    predicates: dict[str, Predicate[F]]


@dataclass(frozen=True)
class _Family(Generic[F]):
    label: str
    resolve: Callable[[str], Predicate[F] | None]


class PredicateRegistry(Generic[F]):
    """An ordered list of named-predicate steps; the first step that knows a name wins."""

    def __init__(self, vocabulary: str) -> None:
        self.vocabulary = vocabulary
        self._steps: list[_Names[F] | _Family[F]] = []
        self._resolved: dict[str, Predicate[F] | None] = {}

    def add_names(self, kind: str, names: Iterable[str], evaluator: Callable[[str], Callable[[F], bool]]) -> None:
        """Register exact ``names`` of one ``kind``; ``evaluator(name)`` returns the
        evaluate function of a name. For :data:`PLANNED` the evaluator is ignored
        and every name evaluates False."""
        table = {
            name: Predicate(name, kind, _never if kind == PLANNED else evaluator(name)) for name in sorted(set(names))
        }
        self._steps.append(_Names(kind, table))
        self._resolved.clear()

    def add_family(self, label: str, kind: str, resolve: Callable[[str], Callable[[F], bool] | None]) -> None:
        """Register a form of names (``label`` documents it, e.g. ``age_over_<N>``);
        ``resolve(name)`` returns the evaluate function of a name of the form, or
        None when the name is not of it."""

        def _resolve(name: str) -> Predicate[F] | None:
            evaluate = resolve(name)
            return None if evaluate is None else Predicate(name, kind, evaluate)

        self._steps.append(_Family(label, _resolve))
        self._resolved.clear()

    def resolve(self, name: str) -> Predicate[F] | None:
        """The predicate of ``name`` (first matching step), or None for an unknown name."""
        if name in self._resolved:
            return self._resolved[name]
        found: Predicate[F] | None = None
        for step in self._steps:
            found = step.predicates.get(name) if isinstance(step, _Names) else step.resolve(name)
            if found is not None:
                break
        self._resolved[name] = found
        return found

    def exact_names(self) -> frozenset[str]:
        """Every name registered by an exact-name step (shadowed duplicates included)."""
        return frozenset(name for step in self._steps if isinstance(step, _Names) for name in step.predicates)

    def names_of_kind(self, kind: str) -> frozenset[str]:
        """The exact names that resolve to ``kind`` (a name shadowed by an earlier step is not counted)."""
        return frozenset(
            name for name in self.exact_names() if (p := self.resolve(name)) is not None and p.kind == kind
        )
