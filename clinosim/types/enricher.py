"""The context every enricher receives (AD-56)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EnricherContext:
    config: Any
    master_seed: int
    population: Any = None
    records: list[Any] = field(default_factory=list)
    roster: Any = None  # StaffRoster | None — passed by inpatient simulator for nursing_enricher
