"""clinosim audit framework — unified verification gate.

See clinosim/audit/README.md for the framework as it is today (the original
design rationale is archived in
docs/history/specs-archive/2026-06-25-dqr-framework-strengthening-design.md).
Public exports:
- ModuleAuditSpec: the per-Module contract
- register_audit_module: invoked by modules/<name>/audit.py
- Severity, AuditFinding, AxisResult, AuditResult: result types
- Cohort: lazy NDJSON reader
"""

from clinosim.audit.registry import (
    ModuleAuditSpec,
    register_audit_module,
)
from clinosim.audit.types import (
    AuditFinding,
    AuditResult,
    AxisResult,
    Cohort,
    Severity,
)

__all__ = [
    "ModuleAuditSpec",
    "register_audit_module",
    "AuditFinding",
    "AuditResult",
    "AxisResult",
    "Cohort",
    "Severity",
]
