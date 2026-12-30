"""Loads the reference data of a module: thresholds, keyword lists and other content that is neither a
code nor a display, kept in the owning module's reference_data directory as YAML. The shared code
systems and maps live in clinosim/codes/data instead. It lets modules set their rules from data.

Module reference data was moved out of the shared codes data so each module owns its rules (Issue
#2466).

Reference data — thresholds, keyword lists, content that is not code or
display data — lives with the module that owns the rule, in
``<package>/reference_data/<name>.yaml``. ``clinosim/codes/data`` holds only
code systems, maps, crosswalks, catalogs and value sets.
"""

from __future__ import annotations

import copy
from functools import cache
from pathlib import Path
from typing import Any

from clinosim.datafiles import load_data_yaml

__all__ = ["load_reference_yaml"]


@cache
def _load_parsed(path: Path) -> dict[str, Any]:
    return load_data_yaml(path)


def load_reference_yaml(path: Path) -> dict[str, Any]:
    """Parsed reference-data YAML at ``path`` (a copy, so callers may reshape
    it); ``FileNotFoundError`` when it does not exist."""
    return copy.deepcopy(_load_parsed(path))
