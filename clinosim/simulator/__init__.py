"""clinosim simulator — population-driven EHR data generation.

Public API:
  run_beta(config)       — population-driven simulation (main entry point)
  run_forced(scenario)   — generate specific disease/archetype (testing)
  run_alpha(config)      — backward-compatible single patient

CLI:
  clinosim simulate -p 10000 -o ./output --format cif csv fhir
  clinosim test-disease bacterial_pneumonia --archetype treatment_resistant -n 5
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from clinosim.simulator.cli import main
    from clinosim.simulator.engine import run_alpha, run_beta, run_forced
    from clinosim.simulator.helpers import load_all_disease_protocols

__all__ = [
    "run_alpha",
    "run_beta",
    "run_forced",
    "main",
    "load_all_disease_protocols",
]

# Public name -> the submodule that defines it. Resolved on first access
# (PEP 562) so that importing any submodule of this package does not load the
# entry points (the CLI, the engine and every pipeline behind it). Issue #3988.
_LAZY_EXPORTS = {
    "main": "clinosim.simulator.cli",
    "run_alpha": "clinosim.simulator.engine",
    "run_beta": "clinosim.simulator.engine",
    "run_forced": "clinosim.simulator.engine",
    "load_all_disease_protocols": "clinosim.simulator.helpers",
}


def __getattr__(name: str) -> Any:
    module = _LAZY_EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value  # cache: later accesses skip __getattr__
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *_LAZY_EXPORTS})
