"""Adds the standard-of-care monitoring labs that a patient's chronic medications require (for example
INR checks for warfarin) to chronic follow-up visits, from a medication-to-lab table. It adds lab
orders and results to the generated visits.

Chronic-medication-driven monitoring pipeline (Issue #757).

Injects standard-of-care monitoring labs into chronic follow-up visits based
on the patient's ``current_medications`` list. Complements the disease-YAML
``labs`` path — a warfarin-treated DVT patient whose only chronic
follow-up is for hypertension still needs INR checks that the HTN visit
schedule doesn't specify.

Data-driven from ``reference_data/medication_monitoring.yaml`` (medication name
patterns → monitoring labs + per-visit probability). Consumers call
:func:`monitoring_labs_for_patient` from the visit-schedule dispatch.
"""

from __future__ import annotations

from clinosim.modules.monitoring.engine import (
    load_medication_lab_mapping,
    monitoring_labs_for_patient,
)

__all__ = [
    "load_medication_lab_mapping",
    "monitoring_labs_for_patient",
]
