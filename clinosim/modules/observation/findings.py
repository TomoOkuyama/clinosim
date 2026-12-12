"""One table of cut-offs for the clinical findings of a vital sign (fever, tachycardia, low oxygen
saturation and so on): the vital, the side, the adult threshold, how a child is judged and the exit
margin. It decides when findings are flagged and described in the generated data.

The clinical findings of a vital sign: one table of cut-offs (Issue #4502).

``reference_data/clinical_findings.yaml`` defines each finding once (fever,
tachycardia, low SpO2, ...): the vital it judges, the side, the adult
threshold, whether a value at the threshold counts, how a child is judged and
the exit margin of a course statement. A reader names the finding it uses and
asks :func:`has_finding` (is this value the finding?), :func:`finding_threshold`
(the cut-off that applies to the patient) or :func:`exit_threshold` (the value
at which the finding is left). Where two readers used different numbers for
what looks like one finding, they are two named findings.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_validated_yaml
from clinosim.modules.observation.pediatric_ranges import (
    PEDIATRIC_VITAL_SIGNS,
    PediatricVitalRange,
    pediatric_vital_range,
)

__all__ = [
    "ClinicalFinding",
    "ClinicalFindings",
    "child_low_bound",
    "clinical_finding",
    "exit_threshold",
    "finding_threshold",
    "has_finding",
]

_PATH = Path(__file__).resolve().parent / "reference_data" / "clinical_findings.yaml"


class ClinicalFinding(BaseModel):
    """One finding of ``clinical_findings.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    vital: Literal["temperature_celsius", "heart_rate", "respiratory_rate", "spo2", "systolic_bp", "pain_score"]
    side: Literal["high", "low"]
    threshold: float
    inclusive: bool = False
    child_edge: Literal["none", "normal", "critical_low"] = "none"
    exit_margin: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _child_edge_applies(self) -> ClinicalFinding:
        if self.child_edge == "critical_low" and self.side != "low":
            raise ValueError("child_edge critical_low is a low-side rule")
        if self.child_edge != "none" and self.vital not in PEDIATRIC_VITAL_SIGNS:
            raise ValueError(f"child_edge {self.child_edge}: {self.vital} has no pediatric age band")
        return self


class ClinicalFindings(BaseModel):
    """Shape of ``clinical_findings.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    findings: dict[str, ClinicalFinding] = Field(min_length=1)


@lru_cache(maxsize=1)
def _table() -> ClinicalFindings:
    return ClinicalFindings.model_validate(load_validated_yaml(_PATH, ClinicalFindings))


def clinical_finding(name: str) -> ClinicalFinding:
    """The finding ``name`` of the table; ``KeyError`` naming it when unknown."""
    findings = _table().findings
    if name not in findings:
        raise KeyError(f"clinical_findings.yaml: unknown finding {name!r}")
    return findings[name]


def child_low_bound(child: Any, edge: str) -> float:
    """The value below which a child's reading is "low": the band's normal-range
    ``low``, or for ``critical_low`` the first value above it (the YAML flags a
    value at or below ``critical_low``, so a reading is low when strictly
    below ``critical_low + 1``). A band without a ``critical_low`` uses ``low``."""
    if edge == "critical_low" and child.critical_low is not None:
        return float(child.critical_low) + 1
    return float(child.low)


def _child_band(finding: ClinicalFinding, age_months: int | None) -> PediatricVitalRange | None:
    if finding.child_edge == "none":
        return None
    return pediatric_vital_range(finding.vital, age_months)


def finding_threshold(name: str, *, age_months: int | None = None) -> float:
    """The cut-off of finding ``name`` for a patient of ``age_months``: the
    child's age-band edge where the finding has a child rule and the band
    lists the vital, else the adult threshold. A child's edge is strict."""
    finding = clinical_finding(name)
    child = _child_band(finding, age_months)
    if child is None:
        return finding.threshold
    return _child_limit(finding, child)


def _child_limit(finding: ClinicalFinding, child: PediatricVitalRange) -> float:
    return child.high if finding.side == "high" else child_low_bound(child, finding.child_edge)


def has_finding(name: str, value: float, *, age_months: int | None = None) -> bool:
    """Whether ``value`` is the finding ``name`` for a patient of ``age_months``
    (``None``: judged against the adult threshold). A child's band edge is
    strict; the adult threshold counts with ``inclusive``."""
    finding = clinical_finding(name)
    child = _child_band(finding, age_months)
    if child is not None:
        limit, inclusive = _child_limit(finding, child), False
    else:
        limit, inclusive = finding.threshold, finding.inclusive
    if finding.side == "high":
        return value >= limit if inclusive else value > limit
    return value <= limit if inclusive else value < limit


def exit_threshold(name: str) -> float:
    """The adult value at which finding ``name`` is left: its threshold moved
    ``exit_margin`` inside the normal side. ``ValueError`` without a margin."""
    finding = clinical_finding(name)
    if finding.exit_margin is None:
        raise ValueError(f"clinical_findings.yaml: {name} has no exit margin")
    if finding.side == "high":
        return finding.threshold - finding.exit_margin
    return finding.threshold + finding.exit_margin
