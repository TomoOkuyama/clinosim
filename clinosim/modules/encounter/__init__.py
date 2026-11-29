"""Encounter (ED / outpatient) protocols and the encounter-window allowance table."""

from clinosim.modules.encounter.reference_ids import encounter_yaml_path, known_condition_ids
from clinosim.modules.encounter.temporal_allowances import (
    TIMED_ITEM_CLASSES,
    ItemClassAllowances,
    TemporalAllowance,
    TemporalAllowanceTable,
    load_temporal_allowances,
)

__all__ = [
    "TIMED_ITEM_CLASSES",
    "ItemClassAllowances",
    "TemporalAllowance",
    "TemporalAllowanceTable",
    "encounter_yaml_path",
    "known_condition_ids",
    "load_temporal_allowances",
]
