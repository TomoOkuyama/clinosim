"""clinosim.modules.newborn — birth-admission clinical workup.

Emits the clinical events every real neonatal chart carries during the
birth admission that no other module owns:

* Vitamin K prophylaxis (JP oral, US IM) — MAR entries.
* Shift-cadence vital signs across the birth admission.
* Apgar score at 1 min / 5 min (#1252 N4).
* AABR hearing screen (#1252 N5) — Procedure.
* Tandem-MS metabolic mass screen (#1252 N6) — Procedure plus the
  ServiceRequest / Specimen / DiagnosticReport workflow data.
* Transcutaneous bilirubin, CCHD SpO2 screen (#1252 N7) — Observations.
* Erythromycin ophthalmic prophylaxis (#1252 N7, US only) — MAR entry.

Vitamin K, shift vitals and ophthalmic prophylaxis follow a fixed schedule
from ``reference_data/newborn_screening.yaml``. Apgar scores, screen
outcomes, bilirubin and SpO2 values are sampled from that yaml's
distributions with per-newborn sub-RNGs seeded by
``sha256(<salt>|patient_id|…)``, so the newborn's draws are its own.

Firing gate: `condition_event.condition_type == "newborn_birth"`,
stamped by `simulator/perinatal.py` on the baby-side CIF record. Non-
newborn records are a no-op.

Registered as POST_ENCOUNTER order 92 — after every encounter-level
enricher populates its own data and before the document enricher (95)
that may reference newborn events in narrative sections.

Design context: this module was carved out under Issue #1252 rather
than folded into `simulator/perinatal.py` (which stays focused on
Encounter + Patient shells) or `modules/pediatric/` (post-discharge
scope). See the #1252 issue comment for the module-boundary rationale.
"""

from clinosim.modules.newborn.engine import (
    PERINATAL_BASELINE_SNOMEDS,
    build_apgar_scores,
    build_bilirubin_observations,
    build_cchd_pulse_ox,
    build_hearing_screen_procedure,
    build_metabolic_screen_procedure,
    build_newborn_shift_vitals,
    build_ophthalmic_prophylaxis,
    build_vitamin_k_administrations,
    has_perinatal_baseline_emitted,
    is_newborn_birth_record,
    load_newborn_config,
    mark_perinatal_baseline_emitted,
    perinatal_baseline_snapshot,
    reset_perinatal_baseline_tracker,
    restore_perinatal_baseline,
)
from clinosim.modules.newborn.enricher import enrich_newborn

__all__ = [
    "PERINATAL_BASELINE_SNOMEDS",
    "build_apgar_scores",
    "build_bilirubin_observations",
    "build_cchd_pulse_ox",
    "build_hearing_screen_procedure",
    "build_metabolic_screen_procedure",
    "build_newborn_shift_vitals",
    "build_ophthalmic_prophylaxis",
    "build_vitamin_k_administrations",
    "enrich_newborn",
    "has_perinatal_baseline_emitted",
    "is_newborn_birth_record",
    "load_newborn_config",
    "mark_perinatal_baseline_emitted",
    "perinatal_baseline_snapshot",
    "reset_perinatal_baseline_tracker",
    "restore_perinatal_baseline",
]
