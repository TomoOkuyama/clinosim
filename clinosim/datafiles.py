"""The one reader of the clinosim data YAML files. Every file starts with a metadata block naming its
kind; this module returns the content without it and the metadata separately, so every layer reads
data files the same way. It changes no generated data.

Every data file carries a metadata block with its kind and source, which this reader validates
(Issue #2465).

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

import datetime
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

__all__ = [
    "DATA_KINDS",
    "PLANNED_KEY",
    "DataSource",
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
        "code_system",
        "map",
        "crosswalk",
        "catalog",
        "value_set",
        "country_mapping",
        "display_table",
        "translation_table",
        "phrase_catalog",
        "reference",
        "protocol",
    }
)


class DataSource(BaseModel):
    """One entry of a data file's optional ``metadata.sources`` list: where the
    file's values were read (file-level provenance, never a path to one value)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    #: ``modelling_choice``: no external source; the simulator's authors chose the values.
    kind: Literal["guideline", "label", "statistic", "paper", "terminology", "modelling_choice", "other"]
    title: str
    version: str | None = None
    read_date: datetime.date | None = None
    url: str | None = None


def _check_sources(meta: dict[str, Any], path: Path) -> None:
    """Validate ``metadata.sources`` when present: a list of ``DataSource`` with
    unique ids. A failure raises ``ValueError`` naming the file."""
    if "sources" not in meta:
        return
    sources = meta["sources"]
    try:
        if not isinstance(sources, list):
            raise ValueError("metadata.sources must be a list")
        ids = [DataSource.model_validate(entry).id for entry in sources]
        if len(set(ids)) != len(ids):
            raise ValueError("metadata.sources ids must be unique")
    except (ValidationError, ValueError) as exc:
        raise ValueError(f"invalid metadata.sources in {path}: {exc}") from exc


#: libyaml's safe loader where PyYAML was built with it: the same values as ``yaml.SafeLoader``, several times faster.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _parse(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=_SAFE_LOADER)  # noqa: S506 - a safe loader


def load_data_yaml(path: Path) -> dict[str, Any]:
    """Content of the data YAML at ``path`` without its ``metadata`` header
    (``{}`` for an empty file); ``FileNotFoundError`` when it does not exist."""
    data = _parse(path) or {}
    if isinstance(data, dict) and "metadata" in data:
        if isinstance(data["metadata"], dict):
            _check_sources(data["metadata"], path)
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
    """The ``metadata`` header of the data YAML at ``path`` (``{}`` when absent).
    An optional ``sources`` list is validated (``DataSource``); an invalid one
    raises ``ValueError`` naming the file."""
    data = _parse(path) or {}
    meta = data.get("metadata") if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        return {}
    _check_sources(meta, path)
    return dict(meta)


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
