"""The one reader of clinosim data YAML (code-mapping spec §3.1, Issue #2465).

Every data file starts with a ``metadata`` block naming its ``kind``. The
block describes the file; it is not one of its sections, so
``load_data_yaml`` returns the content without it and ``data_metadata``
returns the block. The codes layer, the locale layer and module reference
data all read through these functions, so the header rule is applied the
same way everywhere. Callers keep their own caches.

A protocol may hold a ``planned:`` block: authored data for behavior that is
intended but not yet modelled (configuration spec §2). Its typed model accepts
the block, ``planned_keys`` / ``planned_keys_report`` list what it holds, and
no generator reads it; this module is the only one that names the key.

This module imports nothing from clinosim, so every layer may use it.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

__all__ = [
    "DATA_KINDS",
    "PLANNED_KEY",
    "data_metadata",
    "load_data_yaml",
    "load_validated_yaml",
    "planned_keys",
    "planned_keys_report",
    "without_planned",
]

# The kinds of data file (spec §3.2).
DATA_KINDS = frozenset(
    {
        "code-system",
        "map",
        "crosswalk",
        "catalog",
        "value-set",
        "country-mapping",
        "display-table",
        "translation-table",
        "phrase-catalog",
        "reference",
        "protocol",
    }
)


def _parse(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_data_yaml(path: Path) -> dict[str, Any]:
    """Content of the data YAML at ``path`` without its ``metadata`` header
    (``{}`` for an empty file); ``FileNotFoundError`` when it does not exist."""
    data = _parse(path) or {}
    if isinstance(data, dict) and "metadata" in data:
        return {k: v for k, v in data.items() if k != "metadata"}
    return data


def load_validated_yaml(path: Path, model: type[BaseModel]) -> dict[str, Any]:
    """``load_data_yaml(path)`` checked against ``model``; the content is
    returned as loaded, and a shape or cross-reference error raises
    ``pydantic.ValidationError`` (a ``ValueError``). The error carries the note
    ``in <path>`` so the traceback names the file; its type, message and
    ``errors()`` are unchanged (Issue #3987)."""
    data = load_data_yaml(path)
    try:
        model.model_validate(data)
    except ValidationError as exc:
        exc.add_note(f"in {path}")
        raise
    return data


def data_metadata(path: Path) -> dict[str, Any]:
    """The ``metadata`` header of the data YAML at ``path`` (``{}`` when absent)."""
    data = _parse(path) or {}
    meta = data.get("metadata") if isinstance(data, dict) else None
    return dict(meta) if isinstance(meta, dict) else {}


PLANNED_KEY = "planned"
"""Top-level key of the block that holds intended-but-unmodelled data (Issue #4482).
Its content mirrors the path the data will have once modelled, e.g.
``planned: {order_protocols: {trigger_orders: [...]}}``."""


def _leaf_paths(block: Mapping[Any, Any], prefix: str) -> Iterator[str]:
    for key, value in block.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping) and value:
            yield from _leaf_paths(value, path)
        else:
            yield path


def planned_keys(data: Mapping[str, Any]) -> list[str]:
    """Dotted paths of the leaves under the ``planned:`` block of loaded data, in
    document order (``[]`` without the block). A leaf is a value that is not a
    non-empty mapping: a list (e.g. ``order_protocols.trigger_orders``) is one
    leaf. ``TypeError`` when the block is not a mapping."""
    if PLANNED_KEY not in data:
        return []
    block = data[PLANNED_KEY]
    if not isinstance(block, Mapping):
        raise TypeError(f"{PLANNED_KEY}: expected a mapping, got {type(block).__name__}")
    return list(_leaf_paths(block, ""))


def planned_keys_report(paths: Iterable[Path]) -> dict[str, list[str]]:
    """``planned_keys`` of each data YAML in ``paths``, keyed by ``str(path)``;
    files without a ``planned:`` block are left out (Issue #4482)."""
    report: dict[str, list[str]] = {}
    for path in paths:
        keys = planned_keys(load_data_yaml(path))
        if keys:
            report[str(path)] = keys
    return report


def without_planned(data: dict[str, Any]) -> dict[str, Any]:
    """``data`` without its ``planned:`` block, for a loader that hands the raw
    content to generation (a copy; ``data`` itself when it has no block)."""
    if PLANNED_KEY not in data:
        return data
    return {k: v for k, v in data.items() if k != PLANNED_KEY}
