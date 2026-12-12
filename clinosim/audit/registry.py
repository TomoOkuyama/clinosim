"""Audit-framework module registry + discovery.

ModuleAuditSpec is the per-Module contract; modules/<name>/audit.py
side-effect-imports register_audit_module(spec) at import time. The
audit engine calls discover() before iterating registered modules.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModuleAuditSpec:
    """What one module declares to the audit framework: its canonical constants, the YAML keys that must agree with
    them,
    an optional cohort filter, per-event checks and the lift-firing proof (see `audit/axes/silent_no_op.py`)."""

    name: str
    canonical_constants: dict[str, tuple[str, ...]] = field(default_factory=dict)
    yaml_keys_to_validate: dict[str, tuple[str, ...]] = field(default_factory=dict)
    cohort_filter: Callable | None = None
    per_event_check: dict[str, Callable] = field(default_factory=dict)
    lift_firing_proof: Callable | None = None
    structural_obs_codes: dict[str, tuple[str, ...]] = field(default_factory=dict)
    clinical_acceptance: dict[str, Any] = field(default_factory=dict)


_MODULES: dict[str, ModuleAuditSpec] = {}


def register_audit_module(spec: ModuleAuditSpec) -> None:
    """Register a per-Module audit. Last-wins on duplicate name."""
    _MODULES[spec.name] = spec


def get_registered() -> dict[str, ModuleAuditSpec]:
    """Return a shallow copy of the registry."""
    return dict(_MODULES)


def _reset_for_test() -> None:
    """Test-only: clear the registry between cases."""
    _MODULES.clear()


def discover() -> None:
    """Import every clinosim/modules/<name>/audit.py that exists.

    Each import side-effects register_audit_module(...). Modules with
    no audit.py are silently skipped. Repeated calls are idempotent
    (register_audit_module is last-wins).

    Implementation: uses importlib.reload() when a module is already in
    sys.modules so that register_audit_module() fires again after
    _reset_for_test() clears _MODULES. First-time imports use
    import_module() (same net effect, avoids the no-op pitfall).
    """
    import sys
    from importlib import import_module, reload
    from pathlib import Path

    modules_root = Path(__file__).parent.parent / "modules"
    for audit_file in sorted(modules_root.glob("*/audit.py")):
        module_name = audit_file.parent.name
        full_name = f"clinosim.modules.{module_name}.audit"
        if full_name in sys.modules:
            reload(sys.modules[full_name])
        else:
            import_module(full_name)
