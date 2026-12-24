"""Tests for ``tests.support.object_graph.assert_same_graph`` (Issue #5145)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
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
