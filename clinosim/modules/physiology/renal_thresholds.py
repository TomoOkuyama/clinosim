"""Renal-function thresholds for medication holds and dose adjustments (Issue #561).

``renal_function`` in clinosim's physiology state is a normalized 0.0–1.0
proxy (roughly a health-score / eGFR fraction) — 1.0 = healthy adult baseline,
0.0 = anuric. Threshold values below anchor the drug-holding logic across
the discharge and admission paths.

Clinical citations:

- ``DISCHARGE_RENAL_HOLD_THRESHOLD`` (0.3) — corresponds to KDIGO CKD stage
  3b+ (eGFR <45 mL/min/1.73m²) or an active AKI equivalent. Issue #4394: the
  renal hold of a drug of the renal list (``drug_safety``
  ``renal_medication_rules.yaml``; NSAIDs, metformin, alendronate, enoxaparin,
  ACE inhibitors, ARBs) at discharge and at the outpatient visit is decided by
  the drug's label (``drug_safety.admission_holds.renal_list_hold``): a label
  that names a creatinine clearance is read with the Cockcroft-Gault clearance
  of the charted creatinine, and this threshold decides only without a
  clearance (no creatinine resulted) or for a label that rules the drug out in
  severe renal impairment without naming one (the NSAIDs).
- ``METFORMIN_ADMISSION_HOLD_THRESHOLD`` (0.4) — slightly more conservative
  than the discharge threshold; on admission the medication pipeline holds
  metformin at initial_renal <0.4 to avoid lactic-acidosis risk during
  contrast studies or acute illness (FDA metformin label + JDS guideline).

The static renal reserve guard of the ``reduce`` home-drug annotation was
removed with that annotation (Issue #4307).

These two values are intentionally different — reconciling them into a
single canonical threshold would be a data-quality decision (not byte-neutral)
and is deferred to a follow-up Issue.
"""

from __future__ import annotations

__all__ = [
    "DISCHARGE_RENAL_HOLD_THRESHOLD",
    "METFORMIN_ADMISSION_HOLD_THRESHOLD",
]

DISCHARGE_RENAL_HOLD_THRESHOLD: float = 0.3
"""KDIGO stage 3b+ / active AKI proxy — discharge Rx withholds nephrotoxic drugs."""

METFORMIN_ADMISSION_HOLD_THRESHOLD: float = 0.4
"""On admission, metformin is held when ``initial_renal < 0.4`` (FDA label
guidance for reduced renal function during hospitalization)."""
