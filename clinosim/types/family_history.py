"""Data types for the family history of disease: the records of first-degree relatives (mother, father, siblings).

They hold codes only (the relationship as an HL7 v3 role code, conditions as ICD base codes); the display text is
resolved when the output is written.

Codes only (AD-30): relationship is an HL7 v3-RoleCode (MTH/FTH/NSIB), conditions
are ICD base codes. Display is resolved at output time.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FamilyMemberHistoryRecord:
    """The history of one first-degree relative (mother, father or sibling): sex, whether deceased, and the ICD codes of
    their conditions."""

    relationship: str  # v3-RoleCode: MTH | FTH | NSIB
    sex: str  # "M" | "F", as PatientProfile.sex
    deceased: bool = False
    condition_codes: list[str] = field(default_factory=list)  # ICD base codes
