"""Issue #4027: the attribution files ship in the sdist.

The edition check of every code file and snapshot moved to
``test_terminology_sources_4813.py``, which reads the editions from the
terminology manifest ``clinosim/codes/sources.yaml`` (Issue #4813).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]


def test_notice_and_inventory_ship_in_the_sdist() -> None:
    include = tomllib.loads((_REPO / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"]["build"][
        "targets"
    ]["sdist"]["include"]
    for name in ("NOTICE", "THIRD_PARTY_TERMINOLOGIES.md", "THIRD_PARTY_TERMINOLOGIES.ja.md"):
        assert (_REPO / name).is_file(), name
        assert name in include, f"{name} is not in the sdist include list"
