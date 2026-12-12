"""Triage module: for each emergency department encounter it samples the triage level (JTAS in Japan,
ESI in the US), the arrival mode and an acuity score and stores them in the encounter's triage
data. It runs after each encounter, before the nursing step and the document step.
"""

from __future__ import annotations

from clinosim.types.triage import TriageData

__all__ = ["TriageData"]
