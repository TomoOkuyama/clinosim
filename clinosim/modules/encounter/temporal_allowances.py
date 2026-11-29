"""Timed item classes that may follow the end of their encounter (Issue #3983).

The record invariants (``tests/invariants/``) check that every timed CIF item
of an encounter lies in the encounter's window. ``reference_data/rules/
temporal_allowances.yaml`` names the item classes that may follow the end of
the encounter, each with a bound in hours and its reason; a class that is not
listed gets no allowance. The file is in a subdirectory because every
``*.yaml`` directly in ``reference_data/`` is loaded as an encounter condition
(``protocol.load_all_encounter_conditions``).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.types.encounter import EncounterType

_HERE = Path(__file__).resolve().parent
_REF_DIR = _HERE / "reference_data"
ALLOWANCES_FILE = _REF_DIR / "rules" / "temporal_allowances.yaml"

TIMED_ITEM_CLASSES: tuple[str, ...] = (
    "order.lab",
    "order.imaging",
    "order.medication",
    "order.procedure",
    "order.consultation",
    "order.diet",
    "order.therapy",
    "order.infection_control",
    "lab_result",
    "newborn_screening_result",
    "administration",
    "vital_sign",
    "document",
    "procedure",
    "specimen",
    "microbiology_report",
    "imaging_study",
    "imaging_report",
    "rehab_session",
)
"""The timed CIF item classes the record invariants check. ``document`` also
stands for ``document.<task_type>`` (one document type), which an allowance may
name on its own."""

_DOCUMENT_TYPE = re.compile(r"^document\.[a-z0-9_]+$")


def is_timed_item_class(name: str) -> bool:
    return name in TIMED_ITEM_CLASSES or bool(_DOCUMENT_TYPE.match(name))


class TemporalAllowance(BaseModel):
    """One item class that may follow the end of its encounter by at most ``after_end_hours``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    item_class: str
    after_end_hours: float = Field(gt=0)
    basis: Literal["modelling", "source"]
    """``modelling``: the bound states the simulator's own behaviour (no clinical
    source read); ``source``: the bound is taken from ``source``."""
    reason: str = Field(min_length=1)
    source: str = ""
    encounter_types: tuple[str, ...] = ()
    """The encounter types the allowance applies to (``EncounterType`` values); empty: every type."""

    @field_validator("encounter_types")
    @classmethod
    def _known_types(cls, types: tuple[str, ...]) -> tuple[str, ...]:
        unknown = sorted(set(types) - {t.value for t in EncounterType})
        if unknown:
            raise ValueError(f"unknown encounter types {unknown}")
        return types

    def hours_for(self, encounter_type: str) -> float:
        """The bound for an item of an encounter of ``encounter_type`` (0: the allowance does not apply)."""
        return (
            float(self.after_end_hours) if not self.encounter_types or encounter_type in self.encounter_types else 0.0
        )

    @field_validator("item_class")
    @classmethod
    def _known_class(cls, name: str) -> str:
        if not is_timed_item_class(name):
            raise ValueError(f"unknown item class {name!r}; known: {', '.join(TIMED_ITEM_CLASSES)}")
        return name

    @model_validator(mode="after")
    def _sourced(self) -> TemporalAllowance:
        if self.basis == "source" and not self.source.strip():
            raise ValueError(f"{self.item_class}: an allowance of basis 'source' names its source")
        return self


class TemporalAllowanceTable(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowances: list[TemporalAllowance]

    @model_validator(mode="after")
    def _one_per_class(self) -> TemporalAllowanceTable:
        names = [a.item_class for a in self.allowances]
        doubled = sorted({n for n in names if names.count(n) > 1})
        if doubled:
            raise ValueError(f"more than one allowance for {doubled}")
        return self


@lru_cache(maxsize=1)
def load_temporal_allowances() -> dict[str, TemporalAllowance]:
    """Item class -> its allowance (validated at load). A shared instance: do not mutate."""
    data = load_validated_yaml(ALLOWANCES_FILE, TemporalAllowanceTable)
    return {a.item_class: a for a in TemporalAllowanceTable.model_validate(data).allowances}
