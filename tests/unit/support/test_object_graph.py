"""Tests for ``tests.support.object_graph.assert_same_graph`` (Issue #5145)."""

from __future__ import annotations

import datetime
import enum
import pickle
import random
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pydantic
import pytest

from tests.support.object_graph import assert_same_graph


@dataclass
class Item:
    """A small value holder."""

    value: int


@dataclass
class Root:
    """A holder of a list of items."""

    items: list[Item] = field(default_factory=list)


@dataclass
class Node:
    """A linked-list node."""

    next: Node | None = None


def test_equal_graphs_pass() -> None:
    """Two separately built equal structures compare equal."""

    def build() -> dict[str, Any]:
        return {"root": Root([Item(1), Item(2)]), "m": {"k": [1, (2, 3)]}}

    assert_same_graph(build(), build())


def test_value_difference_names_path() -> None:
    """A differing leaf deep inside is reported with its path."""
    a = {"root": Root([Item(1), Item(2)])}
    b = {"root": Root([Item(1), Item(3)])}
    with pytest.raises(AssertionError, match=r"root\.items\[1\]\.value"):
        assert_same_graph(a, b)


def test_lost_sharing_fails() -> None:
    """A reference shared in the original but split in the loaded copy fails."""
    shared = [1]
    with pytest.raises(AssertionError) as exc:
        assert_same_graph({"x": shared, "y": shared}, {"x": [1], "y": [1]})
    assert "x" in str(exc.value) and "y" in str(exc.value)


def test_new_sharing_fails() -> None:
    """A reference shared only in the loaded copy fails."""
    shared = [1]
    with pytest.raises(AssertionError) as exc:
        assert_same_graph({"x": [1], "y": [1]}, {"x": shared, "y": shared})
    assert "x" in str(exc.value) and "y" in str(exc.value)


def test_dict_order_matters() -> None:
    """The same keys in a different order fail."""
    with pytest.raises(AssertionError):
        assert_same_graph({"r": {"a": 1, "b": 2}}, {"r": {"b": 2, "a": 1}})


def test_generator_state_compared() -> None:
    """Generators compare by bit-generator state."""
    assert_same_graph({"g": np.random.default_rng(1)}, {"g": np.random.default_rng(1)})
    used = np.random.default_rng(1)
    used.random()
    with pytest.raises(AssertionError):
        assert_same_graph({"g": np.random.default_rng(1)}, {"g": used})


def test_deep_graph_no_recursion_error() -> None:
    """A 20,000-deep linked list does not hit the recursion limit."""

    def build() -> Node:
        head = Node()
        for _ in range(20_000):
            head = Node(head)
        return head

    assert_same_graph({"head": build()}, {"head": build()})


class Color(enum.Enum):
    """A small enum."""

    RED = 1
    BLUE = 2


@dataclass(slots=True)
class Slotted:
    """A slots dataclass."""

    a: int
    b: Any = None


class Model(pydantic.BaseModel):
    """A pydantic v2 model with a private attribute."""

    x: int
    _secret: int = pydantic.PrivateAttr(default=0)


def _fails(a: Any, b: Any) -> None:
    """Assert that the two single-entry graphs differ."""
    with pytest.raises(AssertionError):
        assert_same_graph({"v": a}, {"v": b})


def _passes(a: Any, b: Any) -> None:
    """Assert that the two single-entry graphs match."""
    assert_same_graph({"v": a}, {"v": b})


def test_sets_and_tuples() -> None:
    """Sets compare as sets, tuples element-wise, key types matter."""
    _passes({1, (2, 3)}, {(2, 3), 1})
    _fails({1, 2}, {1, 3})
    _fails((1, 2), (1, 3))
    _fails((1, 2), (1, 2, 3))
    _fails({1: "x"}, {True: "x"})
    _fails({1}, {True})


def test_dict_with_tuple_keys() -> None:
    """Tuple keys compare, including their element types."""
    _passes({(1, "a"): [1]}, {(1, "a"): [1]})
    _fails({(1, "a"): [1]}, {(2, "a"): [1]})


def test_pydantic_model_with_private() -> None:
    """Pydantic fields and private attributes are compared."""
    _passes(Model(x=1), Model(x=1))
    _fails(Model(x=1), Model(x=2))
    m = Model(x=1)
    m._secret = 5
    _fails(Model(x=1), m)


def test_slots_dataclass() -> None:
    """Slot values are compared."""
    _passes(Slotted(1, [2]), Slotted(1, [2]))
    _fails(Slotted(1, [2]), Slotted(1, [3]))


def test_arrays_dtype_and_nan() -> None:
    """Arrays must match in dtype and value; NaN equals NaN."""
    _passes(np.array([1.0, np.nan]), np.array([1.0, np.nan]))
    _fails(np.array([1, 2], dtype=np.int32), np.array([1, 2], dtype=np.int64))
    _fails(np.array([1, 2]), np.array([1, 3]))


def test_enum_and_float_nan() -> None:
    """Enums compare by member; NaN floats (python and numpy) match."""
    _passes(Color.RED, Color.RED)
    _fails(Color.RED, Color.BLUE)
    _passes(float("nan"), float("nan"))
    _passes(np.float64("nan"), np.float64("nan"))
    _passes(np.float32("nan"), np.float32("nan"))
    _fails(1.0, 2.0)


def test_cycles() -> None:
    """Cyclic graphs compare without looping."""

    def build() -> Node:
        n = Node()
        n.next = n
        return n

    _passes(build(), build())


def test_random_state_compared() -> None:
    """The stdlib Random state is compared."""
    _passes(random.Random(1), random.Random(1))
    used = random.Random(1)
    used.random()
    _fails(random.Random(1), used)


def test_pickle_round_trip_keeps_sharing() -> None:
    """A pickle round trip of a mixed graph with shared references passes."""
    shared = Item(7)
    graph = {
        "a": [shared, shared, {"k": shared}],
        "m": Model(x=2),
        "s": Slotted(1, shared),
        "g": np.random.default_rng(3),
        "r": random.Random(4),
        "arr": np.array([1.0, np.nan]),
        "t": ({1, 2}, Color.BLUE, datetime.date(2020, 1, 2)),
    }
    assert_same_graph(graph, pickle.loads(pickle.dumps(graph)))
