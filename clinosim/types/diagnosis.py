"""Diagnosis types — Bayesian differential diagnosis candidates."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

_UNSET_DATETIME = datetime(1970, 1, 1)


@dataclass
class DiagnosisCandidate:
    """One disease the clinician considers: its disease code, ICD-10 code, display name, probability (0 to 1) and the
    evidence for it."""

    disease_code: str
    icd_code: str
    display_name: str
    probability: float
    evidence: list[str] = field(default_factory=list)


@dataclass
class DifferentialDiagnosis:
    """The differential diagnosis at one time: the candidate diseases with their probabilities, the working diagnosis,
    whether it is confirmed, and the findings already counted."""

    candidates: list[DiagnosisCandidate] = field(default_factory=list)
    working_diagnosis: str | None = None
    confirmed: bool = False
    assessment_datetime: datetime = field(default_factory=lambda: _UNSET_DATETIME)
    # Findings whose likelihood ratio has been applied; each counts once
    # (Issue #3820, ``update_differential``).
    applied_findings: set[str] = field(default_factory=set)

    @property
    def top_candidate(self) -> DiagnosisCandidate | None:
        return self.candidates[0] if self.candidates else None
