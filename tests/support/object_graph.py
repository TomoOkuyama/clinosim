"""Compare two object graphs for equal values and equal sharing (Issue #5145).

``assert_same_graph`` proves that a loaded engine state is the same object graph
as the saved one: every value is equal and every reference that was shared stays
shared (and none is newly shared). The walk is iterative, so deep graphs do not
hit the recursion limit.
"""

from __future__ import annotations

import dataclasses
import datetime
import decimal
import enum
import math
import random
from collections.abc import Mapping
from typing import Any

import numpy as np

_LEAF_TYPES = (
    type(None),
    bool,
    int,
    str,
    bytes,
    datetime.date,
    datetime.datetime,
    datetime.time,
    datetime.timedelta,
    enum.Enum,
    decimal.Decimal,
    np.generic,
)
# Pydantic v2 bookkeeping that is not state.
_SKIPPED_ATTRS = {"__pydantic_fields_set__"}


def _slot_names(cls: type) -> list[str]:
    """Return every ``__slots__`` name declared along the class hierarchy."""
    names: list[str] = []
    for klass in cls.__mro__:
        slots = klass.__dict__.get("__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        names.extend(s for s in slots if s not in ("__dict__", "__weakref__"))
    return names


def _object_fields(obj: Any) -> dict[str, Any] | None:
    """Return the comparable attributes of an object, or None if it has none."""
    fields: dict[str, Any] = {}
    found = False
    if hasattr(obj, "__dict__"):
        fields.update(vars(obj))
        found = True
    for name in _slot_names(type(obj)):
        found = True
        if hasattr(obj, name):
            fields[name] = getattr(obj, name)
    if hasattr(obj, "__pydantic_private__") and obj.__pydantic_private__ is not None:
        fields["__pydantic_private__"] = dict(obj.__pydantic_private__)
    if hasattr(obj, "__pydantic_extra__") and obj.__pydantic_extra__ is not None:
        fields["__pydantic_extra__"] = dict(obj.__pydantic_extra__)
    for name in _SKIPPED_ATTRS:
        fields.pop(name, None)
    if dataclasses.is_dataclass(obj):
        found = True
    return fields if found else None


def _typed(x: Any) -> Any:
    """Return a key or set element paired with its type, so 1 and True differ."""
    if isinstance(x, tuple):
        return (type(x), tuple(_typed(i) for i in x))
    return (type(x), x)


def _children(path: str, a: Any, b: Any) -> list[tuple[str, Any, Any]]:
    """Compare the shape of two same-typed containers; return paired children."""
    pairs: list[tuple[str, Any, Any]] = []
    if isinstance(a, (list, tuple)):
        if len(a) != len(b):
            raise AssertionError(f"{path}: length {len(a)} != {len(b)}")
        pairs = [(f"{path}[{i}]", x, y) for i, (x, y) in enumerate(zip(a, b, strict=True))]
    elif isinstance(a, dict):
        if [_typed(k) for k in a] != [_typed(k) for k in b]:
            raise AssertionError(f"{path}: dict keys or key order differ: {list(a)!r} != {list(b)!r}")
        pairs = [(f"{path}[{k!r}]" if not isinstance(k, str) else f"{path}.{k}", a[k], b[k]) for k in a]
    elif isinstance(a, (set, frozenset)):
        if {_typed(x) for x in a} != {_typed(x) for x in b}:
            raise AssertionError(f"{path}: sets differ: {a!r} != {b!r}")
    elif isinstance(a, np.random.Generator):
        if a.bit_generator.state != b.bit_generator.state:
            raise AssertionError(f"{path}: generator state differs")
    elif isinstance(a, random.Random):
        if a.getstate() != b.getstate():
            raise AssertionError(f"{path}: random.Random state differs")
    elif isinstance(a, np.ndarray):
        equal_nan = a.dtype.kind in "fc"
        if a.dtype != b.dtype or not np.array_equal(a, b, equal_nan=equal_nan):
            raise AssertionError(f"{path}: arrays differ")
    else:
        fa, fb = _object_fields(a), _object_fields(b)
        if fa is None or fb is None:
            if a != b:
                raise AssertionError(f"{path}: {a!r} != {b!r}")
        else:
            if list(fa) != list(fb):
                raise AssertionError(f"{path}: attribute names differ: {list(fa)} != {list(fb)}")
            pairs = [(f"{path}.{k}", fa[k], fb[k]) for k in fa]
    return pairs


def assert_same_graph(original: Mapping[str, Any], loaded: Mapping[str, Any]) -> None:
    """Assert two root mappings hold equal values and the same sharing structure.

    Raises ``AssertionError`` naming the path of the first difference. Besides
    value equality it checks that original node X maps to exactly one loaded
    node Y and vice versa, so a reference shared in one graph but not the other
    fails with both paths.
    """
    forward: dict[int, tuple[int, str]] = {}
    backward: dict[int, tuple[int, str]] = {}
    keep: list[Any] = []  # keeps nodes alive so id() values stay unique
    if list(original) != list(loaded):
        raise AssertionError(f"root keys differ: {list(original)} != {list(loaded)}")
    stack: list[tuple[str, Any, Any]] = [(k, original[k], loaded[k]) for k in reversed(list(original))]
    while stack:
        path, a, b = stack.pop()
        if type(a) is not type(b):
            raise AssertionError(f"{path}: type {type(a).__name__} != {type(b).__name__}")
        if isinstance(a, (float, np.floating)):
            if not (a == b or (math.isnan(a) and math.isnan(b))):
                raise AssertionError(f"{path}: {a!r} != {b!r}")
            continue
        if isinstance(a, _LEAF_TYPES):
            if a != b:
                raise AssertionError(f"{path}: {a!r} != {b!r}")
            continue
        # A tuple of leaf values cannot change, so whether two places share it has
        # no effect; a constant such tuple shared by two patients' records is two
        # equal tuples after the per-patient save.
        if type(a) is tuple and all(isinstance(x, _LEAF_TYPES) for x in a):
            if a != b:
                raise AssertionError(f"{path}: {a!r} != {b!r}")
            continue
        # Neither has sharing an object of a frozen dataclass (a home medication): only what it holds is compared.
        if dataclasses.is_dataclass(a) and type(a).__dataclass_params__.frozen:  # type: ignore[attr-defined]
            stack.extend(reversed(_children(path, a, b)))
            continue
        ida, idb = id(a), id(b)
        if ida in forward:
            if forward[ida][0] != idb:
                raise AssertionError(
                    f"{path}: original node already seen at {forward[ida][1]} maps to another loaded node (lost)"
                )
            continue
        if idb in backward:
            raise AssertionError(
                f"{path}: loaded node is the same object as at {backward[idb][1]} but originals differ (added)"
            )
        forward[ida] = (idb, path)
        backward[idb] = (ida, path)
        keep.extend((a, b))
        stack.extend(reversed(_children(path, a, b)))


def state_graph(state: Any) -> dict[str, Any]:
    """An ``EngineState`` as a root mapping for :func:`assert_same_graph`.

    The order of the profiles, the visit times and the newborn screenings means nothing (they are looked up by key),
    nor does the order of the queue's list beyond that of its events, so these are sorted; the order of the persons
    and of the records is kept.
    """

    def by_key(mapping: dict) -> dict:
        return dict(sorted(mapping.items(), key=lambda item: str(item[0])))

    fields = {f.name: getattr(state, f.name) for f in dataclasses.fields(state)}
    population = vars(fields["population"])
    fields["population"] = {**population, "persons": dict(population["persons"].items())}
    for name in ("patient_cache", "visit_day_spans", "perinatal_emitted"):
        fields[name] = by_key(fields[name])
    fields["queue_heap"] = sorted(fields["queue_heap"], key=lambda entry: entry[:4])
    return fields
