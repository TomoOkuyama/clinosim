"""Whether a visit's specific diagnosis refines a problem-list disease or is an episode of it.

A visit coded more specifically than the general entry of its disease family on the problem list
(J44.1 beside J44, Issue #4891) is a Condition of its own, linked to the stay. The table
``reference_data/visit_diagnosis_refinement.yaml`` says per code prefix whether that Condition is
the ongoing disease stated more precisely (it stays active after the stay) or an episode of it
(resolved at discharge, the default). This module only reads the table.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_validated_yaml

_PATH = Path(__file__).resolve().parent / "reference_data" / "visit_diagnosis_refinement.yaml"


class _RefinementTable(BaseModel):
    """Shape of ``visit_diagnosis_refinement.yaml``."""

    model_config = ConfigDict(extra="forbid")
    metadata: dict[str, str] = Field(default_factory=dict)
    refines_problem: list[str] = Field(min_length=1)


@lru_cache(maxsize=1)
def _load_prefixes() -> tuple[str, ...]:
    return tuple(str(p) for p in load_validated_yaml(_PATH, _RefinementTable)["refines_problem"])


def visit_code_refines_problem(code: str) -> bool:
    """True when the visit code states an ongoing disease more precisely; False for an episode."""
    return bool(code) and code.startswith(_load_prefixes())
