"""Inpatient low-sodium hold: a scheduled dose of a thiazide is held while the latest sodium resulted
before it is below the level of ``reference_data/low_sodium_hold.yaml``, with the sodium value as the
reason. It sets the held thiazide doses of generated stays and draws no random number.

A thiazide lowers the blood sodium and its label forbids it when the sodium is clearly low; the
level (mmol/L) is a modelling choice recorded in the data file. The hold follows each result: it
begins at the first sodium below the level and ends at a later sodium at or above it. A stay
whose sodium never falls below the level is unchanged.

See Issue #5346.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from clinosim.codes.drugs import drug_classes
from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.drug_safety._models import _check_class
from clinosim.types.encounter import OrderResult

__all__ = [
    "LowSodiumHoldFile",
    "SodiumCourse",
    "hold_doses_after_late_sodium",
    "holds_for_low_sodium",
    "load_low_sodium_rules",
    "sodium_course",
]

_RULES_YAML = Path(__file__).resolve().parent / "reference_data" / "low_sodium_hold.yaml"


class LowSodiumHoldFile(BaseModel):
    """Shape of ``low_sodium_hold.yaml``."""

    model_config = ConfigDict(extra="forbid")
    lab: str = Field(min_length=1)
    hold_below_mmol_l: float = Field(gt=0)
    classes: list[str] = Field(min_length=1)

    @field_validator("classes")
    @classmethod
    def _classes(cls, v: list[str]) -> list[str]:
        return [_check_class(c) for c in v]


@cache
def load_low_sodium_rules() -> LowSodiumHoldFile:
    """The validated low-sodium hold rule."""
    return LowSodiumHoldFile.model_validate(load_data_yaml(_RULES_YAML))


def holds_for_low_sodium(drug: str) -> bool:
    """True when the drug (catalog id, name or order string) is held while the sodium is low."""
    return bool(set(drug_classes(drug)) & set(load_low_sodium_rules().classes))


@dataclass(frozen=True)
class SodiumCourse:
    """The stay's sodium results ``(resulted at, mmol/L)`` in time order."""

    points: tuple[tuple[datetime, float], ...] = ()

    def reason_at(self, at: datetime) -> str | None:
        """The hold reason of a thiazide dose scheduled at ``at``: the latest sodium resulted at
        or before ``at`` when it is below the level ("Na 127 mmol/L", written the same way in both
        languages), ``None`` (given) otherwise or when no sodium has resulted."""
        latest: float | None = None
        for when, value in self.points:
            if when > at:
                break
            latest = value
        if latest is None or latest >= load_low_sodium_rules().hold_below_mmol_l:
            return None
        return f"Na {latest:.0f} mmol/L"

    @property
    def has_been_low(self) -> bool:
        """True when a sodium of the stay is below the level."""
        level = load_low_sodium_rules().hold_below_mmol_l
        return any(value < level for _, value in self.points)


def sodium_course(results: Iterable[OrderResult]) -> SodiumCourse:
    """The stay's sodium results as a ``SodiumCourse``."""
    lab = load_low_sodium_rules().lab
    return SodiumCourse(
        tuple(
            sorted(
                (r.result_datetime, float(r.value))
                for r in results
                if r.lab_name == lab and isinstance(r.value, (int, float))
            )
        )
    )


def hold_doses_after_late_sodium(mars: Iterable[Any], course: SodiumCourse | None) -> int:
    """Hold the given thiazide doses that a sodium resulted before them now stops. A lab drawn
    late in a hospital day is resulted with the next day's results, after that day's doses were
    charted; once it is in ``course``, a dose scheduled after it is judged again. A refused dose
    or one held for another reason is left as it is. Returns the number of doses held."""
    if course is None or not course.has_been_low:
        return 0
    held = 0
    for mar in mars:
        if mar.status != "given" or not holds_for_low_sodium(mar.drug_name):
            continue
        reason = course.reason_at(mar.scheduled_datetime)
        if reason is None:
            continue
        count("mar_hold.sodium.late_result")
        mar.status, mar.hold_reason, mar.actual_datetime = "held", reason, None
        held += 1
    return held
