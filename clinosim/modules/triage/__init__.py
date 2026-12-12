"""Triage module: for each emergency department encounter it samples the triage level (JTAS in Japan,
ESI in the US) and the arrival mode and stores them in the encounter's triage data (the numeric
acuity score is left empty). It runs after the encounter's imaging step and before the nurse
assignment and the document step.
"""

from __future__ import annotations

from clinosim.types.triage import TriageData

__all__ = ["TriageData"]
