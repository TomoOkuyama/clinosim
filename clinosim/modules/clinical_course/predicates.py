"""A registry of named conditions: a disease protocol names a condition as a string (dementia,
age_over_75, renal_function < 0.5) and the registry turns it into a test, with the first matching
entry winning. It decides which patients a protocol rule applies to in the generated data.

A disease YAML names conditions as strings (``dementia``, ``age >= 75``,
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
``complication_risk_conditions.py``, the severity and archetype modifiers in
``modifier_conditions.py``); nothing here imports a domain module.

Two small vocabularies outside the disease protocols are evaluated by the
module that owns their inputs (the device placement criteria in ``device``, the
review-of-systems contradiction rules in ``document``). Their names are listed
here as :data:`NAMED_CONDITIONS` with the owner module, the kind and the
file/key that may write them (Issue #4490), so one registry holds every
condition name a reference YAML may write; the owner's load-time check reads
its allowed names through :func:`named_conditions`. The normative rules are
``docs/design-guides/condition-vocabulary-spec.md``.

See Issue #4488.
"""

from __future__ import annotations

import operator
import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from typing import Generic, NamedTuple, TypeVar

from pydantic import BaseModel, ConfigDict

from clinosim.datafiles import load_validated_yaml

__all__ = [
    "DEVICE_PLACEMENT",
    "NAMED_CONDITIONS",
    "PLANNED",
    "ROS_CONTRADICTION",
    "Comparison",
    "NamedCondition",
    "Predicate",
    "PredicateRegistry",
    "compare",
    "load_retired_condition_names",
    "named_conditions",
    "parse_comparison",
    "retired_name_hint",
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
    return re.compile(rf"^[ \t]*({allowed_vars})[ \t]*({ops})[ \t]*(-?[0-9]+(?:\.[0-9]+)?)[ \t]*$")


def parse_comparison(text: str, *, allowed_vars: str, allowed_ops: tuple[str, ...]) -> Comparison | None:
    """Parse ``<variable> <operator> <number>``; None when ``text`` is not of that form.

    ``allowed_vars`` is the regular expression a variable name must match in
    full and ``allowed_ops`` the accepted operators (tried in the given order;
    each must be a key of :func:`compare`). Surrounding and inner blanks are
    allowed; the number is an optionally negative integer or decimal. The
    operator, the digits and the blanks are ASCII (half-width) characters:
    a full-width or one-character form (``＞＝``, ``≥``, ``７５``) is not a
    comparison (:func:`retired_name_hint` words what to write instead).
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


def _holds_never(_facts: object) -> bool:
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
            name: Predicate(name, kind, _holds_never if kind == PLANNED else evaluator(name))
            for name in sorted(set(names))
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


# --- Condition names evaluated by their owner module (Issue #4490) ---


@dataclass(frozen=True)
class NamedCondition:
    """A condition name a reference YAML outside the disease protocols may write.

    ``owner`` is the module that evaluates it (and owns its inputs), ``kind``
    what it reads, ``used_in`` the file and key path that may name it.
    """

    name: str
    owner: str
    kind: str
    used_in: str


DEVICE_PLACEMENT = "device/reference_data/devices.yaml: devices.<device>.placement_criteria[].any[]"
"""The device placement criteria: a device is placed when one named condition of an ``any`` list holds."""

ROS_CONTRADICTION = "document/reference_data/hpi_pertinent_negatives.yaml: <disease>[].contradicted_by[]"
"""The review-of-systems contradiction rules: a pertinent negative is left out when one of its rules holds."""

_DEVICE_OWNER = "clinosim.modules.device.engine"
_ROS_OWNER = "clinosim.modules.document.narrative._ros_contradictions"

NAMED_CONDITIONS: tuple[NamedCondition, ...] = (
    NamedCondition("severity_moderate_plus", _DEVICE_OWNER, "severity", DEVICE_PLACEMENT),
    NamedCondition("altered_consciousness", _DEVICE_OWNER, "vital_sign", DEVICE_PLACEMENT),
    NamedCondition("hypoxia", _DEVICE_OWNER, "state_threshold", DEVICE_PLACEMENT),
    NamedCondition("intubated", _DEVICE_OWNER, "procedure", DEVICE_PLACEMENT),
    NamedCondition("high_respiratory_demand", _DEVICE_OWNER, "state_threshold", DEVICE_PLACEMENT),
    NamedCondition("head_imaging_abnormal", _ROS_OWNER, "imaging", ROS_CONTRADICTION),
    NamedCondition("consciousness_impaired", _ROS_OWNER, "vital_sign", ROS_CONTRADICTION),
    NamedCondition("fever_present", _ROS_OWNER, "clinical_finding", ROS_CONTRADICTION),
)
"""Every condition name of the vocabularies that their owner module evaluates (Issue #4490)."""


def named_conditions(used_in: str) -> frozenset[str]:
    """The names :data:`NAMED_CONDITIONS` allows at ``used_in`` (:data:`DEVICE_PLACEMENT`,
    :data:`ROS_CONTRADICTION`); a key no entry names raises ``KeyError``."""
    names = frozenset(c.name for c in NAMED_CONDITIONS if c.used_in == used_in)
    if not names:
        raise KeyError(used_in)
    return names


# --- Retired names (Issue #5359, naming-spec section 4) ---

_RETIRED_YAML = Path(__file__).resolve().parent / "reference_data" / "retired_condition_names.yaml"
_RETIRED_AGE = re.compile(r"age_(over|under)_([0-9]+)")


class _RetiredNames(BaseModel):
    """Shape of ``reference_data/retired_condition_names.yaml``."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    retired: dict[str, str]


@cache
def load_retired_condition_names() -> dict[str, str]:
    """Retired condition name -> the name that replaced it (``retired_condition_names.yaml``)."""
    return dict(_RetiredNames.model_validate(load_validated_yaml(_RETIRED_YAML, _RetiredNames)).retired)


# How an operator is sometimes typed -> how a comparison writes it (docs/design-guides/naming-spec.md §4).
_OPERATOR_SPELLINGS = {"≧": ">=", "≥": ">=", "≦": "<=", "≤": "<=", "=>": ">=", "=<": "<="}
_COMPARISON_SHAPE = re.compile(r"[a-z_][a-z0-9_]* ?(<=|>=|==|<|>) ?-?[0-9]+(\.[0-9]+)?")


def _half_width_spelling(name: str) -> str:
    """``name`` with full-width characters, one-character operators and reversed operators written the
    canonical way (``age ≧ ７５`` -> ``age >= 75``), and a comparison's variable in lower case."""
    text = unicodedata.normalize("NFKC", name)
    for written, canonical in _OPERATOR_SPELLINGS.items():
        text = text.replace(written, canonical)
    text = " ".join(text.split())
    return text.lower() if _COMPARISON_SHAPE.fullmatch(text.lower()) else text


def retired_name_hint(name: str) -> str:
    """For an unknown condition ``name``, the sentence that names what to write instead, or ``""``.

    A replacement is known for a name of the retired table, for an age written as ``age_over_<N>`` /
    ``age_under_<N>`` (now ``age >= <N>`` / ``age < <N>``), for a name with upper-case letters (now lower
    case), and for a comparison typed with full-width characters, a one-character operator or a reversed
    operator (``＞＝``, ``≥``, ``≧``, ``=>``; now the half-width ``>=``). The caller decides that the name is
    unknown; this only words the hint, in text that can be copied into the file.
    """
    text = _half_width_spelling(name)
    replacement = load_retired_condition_names().get(text)
    age = _RETIRED_AGE.fullmatch(text)
    if replacement is None and age is not None:
        replacement = f"age {'>=' if age.group(1) == 'over' else '<'} {age.group(2)}"
    if replacement is None and text != text.lower() and " " not in text:
        replacement = text.lower()
    if replacement is None and text != name:
        replacement = text
    return "" if replacement is None else f"; write {replacement!r} (docs/design-guides/naming-spec.md section 4)"
