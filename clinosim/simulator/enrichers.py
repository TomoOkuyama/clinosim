"""Registry of enrichers: optional module passes that run around the core simulation (for example after each encounter
or after all records are built) and add their data to the patient record.

An enricher is registered with a name, a stage and an order, and runs when its `enabled` check on the configuration
is true.

Modules contribute a post-population or post-records pass by registering an
``Enricher`` instead of editing ``run_beta``. Enrichers run in ascending ``order``
within their stage; the order is fixed and deterministic (AD-16). Each enricher
derives its own RNG sub-stream from ``ctx.master_seed`` and must NOT touch the main
simulation random stream.

Stages:
  - ``post_population`` — runs after the population is generated, before simulation
    (mutates ``ctx.population``). Example: resident identifier / insurance numbering.
  - ``post_encounter`` — runs **per encounter, immediately after the daily loop
    completes** but **inside** the encounter simulator (before the final
    ``CIFPatientRecord`` is returned to the global ``patient_records`` list).
    The encounter's complete clinical course (lab_results, vital_signs, ICU
    transfer flag, full state history) is available, but no other patient's
    records are. Phase 3a (2026-06-25) uses this stage for the encounter-bound
    Module pair device/hai whose probabilistic sampling depends on the
    encounter's icu_transferred + state and whose output (HAI events) the
    physiology layer post-applies as a forward delta to existing WBC + CRP
    lab values (via state-history-derived recompute). ``EnricherContext.records``
    is passed with **exactly one** partial ``CIFPatientRecord`` for the
    encounter being generated.
  - ``post_records``    — runs after **all** patient records are simulated
    (reads/extends ``ctx.records``; modules write to
    ``CIFPatientRecord.extensions[<module>]``). Use for cross-record Modules
    (immunization / family_history / code_status / care_level / sdoh) and Base
    enrichers (nursing).

Module classification:
  - **encounter-bound Module** (device, hai): runs in ``POST_ENCOUNTER`` so
    physiology layer's ``derive_lab_values`` can consume the output at
    observation time.
  - **cross-record Module** (immunization, family_history, code_status,
    care_level): runs in ``POST_RECORDS`` after the full patient timeline
    is built (these read patient-wide history, not single-encounter context).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from clinosim.country_profile import country_profile
from clinosim.types.enricher import EnricherContext

logger = logging.getLogger(__name__)

POST_POPULATION = "post_population"
POST_ENCOUNTER = "post_encounter"
POST_RECORDS = "post_records"


@dataclass
class Enricher:
    """One registered enricher: a named pass that runs at a given stage around the core simulation, in `order` (lower
    first), when `enabled(config)` is true."""

    name: str
    stage: str
    run: Callable[[EnricherContext], None]
    order: int = 100
    enabled: Callable[[Any], bool] = lambda config: True


_ENRICHERS: dict[str, Enricher] = {}
_BUILTINS_REGISTERED = False


def register_enricher(enricher: Enricher) -> None:
    """Register an enricher by name. Last registration wins (enables test override);
    re-registering an existing name logs a warning."""
    if enricher.name in _ENRICHERS:
        logger.warning("Enricher %r re-registered — last-wins override", enricher.name)
    _ENRICHERS[enricher.name] = enricher


def run_stage(stage: str, ctx: EnricherContext) -> None:
    """Run all enabled enrichers for a stage, in deterministic (order, name) sequence.

    Framework-level unified logging (Issue #172): each enricher invocation is
    timed with ``time.perf_counter``; the elapsed is added to a per-(stage,
    enricher) accumulator in :mod:`clinosim.log` and emitted per
    invocation at DEBUG level. Aggregate INFO lines are emitted once via
    :func:`clinosim.log.flush_stage_totals` at the tail of
    ``run_beta``.
    """
    # Local import to keep sim_log optional at module load time (tests /
    # library-use case that never call configure() still work).
    from clinosim import log as sim_log

    for enricher in sorted(
        (e for e in _ENRICHERS.values() if e.stage == stage),
        key=lambda e: (e.order, e.name),
    ):
        if enricher.enabled(ctx.config):
            t0 = time.perf_counter()
            enricher.run(ctx)
            elapsed = time.perf_counter() - t0
            sim_log.record_stage_call(stage, enricher.name, elapsed)
            sim_log.debug(enricher.name, "enricher_run", stage=stage, elapsed_s=round(elapsed, 4))


def register_builtin_enrichers() -> None:
    """Register the built-in enrichers. Add new opt-in modules here (one line each)."""
    global _BUILTINS_REGISTERED
    if _BUILTINS_REGISTERED:
        return
    _BUILTINS_REGISTERED = True

    # Patient allergy sampling (Tier 1 #3 α-min-1, AD-55 Base). Always-on.
    # 15% patient-level overall gate + category-weighted single allergy.
    # POST_POPULATION order=10 so allergies are available to all downstream
    # enrichers and simulation stages.
    from clinosim.modules.allergy.engine import allergy_enricher

    register_enricher(
        Enricher(
            name="allergy",
            stage=POST_POPULATION,
            order=10,
            enabled=lambda c: True,
            run=allergy_enricher,
        )
    )

    # Resident identifier & insurance numbering (AD-54 + Issue #1107).
    # JP: opt-out via ``--no-jp-insurance`` (session 103: US also enrolls
    # now, so the gate is country-aware — JP respects its opt-out flag,
    # US is always on). ``assign_identities`` internally no-ops when
    # ``load_identity_config(country)`` returns empty, so future locales
    # that ship an ``identity.yaml`` (or don't) don't need this line
    # touched.
    from clinosim.modules.identity import assign_identities
    from clinosim.modules.identity.assign import identity_enabled

    register_enricher(
        Enricher(
            name="identity",
            stage=POST_POPULATION,
            order=10,
            enabled=identity_enabled,
            run=lambda ctx: assign_identities(ctx.population, ctx.config.country, ctx.master_seed),
        )
    )

    # Metabolic BMI-derived obesity codes (Issue #1137 cluster 2 axis
    # 1). POST_POPULATION order=15 — after allergy / identity (order
    # 10) so patient fundamentals are finalized, so an E66 code is on
    # ``chronic_conditions`` by the time any downstream pass reads it
    # (including the annual community-mortality SMR).
    # Pure deterministic (BMI → ICD lookup), no RNG consumption,
    # byte-identity preserved for cohorts without BMI thresholds
    # crossed.
    from clinosim.modules.metabolic import (
        e66_bmi_enricher,
        e88_81_syndrome_enricher,
        g47_30_osa_enricher,
        k76_0_nafld_enricher,
    )

    register_enricher(
        Enricher(
            name="e66_bmi",
            stage=POST_POPULATION,
            order=15,
            enabled=lambda c: True,
            run=e66_bmi_enricher,
        )
    )

    # Issue #1137 cluster 2 axis 2 — E88.81 metabolic syndrome AND
    # over BMI + HTN + Dyslipidemia + DM. POST_POPULATION order=16 so
    # it runs after e66_bmi (order=15) and after the chronic_prevalence
    # sampler at POP_GENERATION. Pure deterministic — zero RNG consumption, no
    # downstream probability draw perturbed.
    register_enricher(
        Enricher(
            name="e88_81_syndrome",
            stage=POST_POPULATION,
            order=16,
            enabled=lambda c: True,
            run=e88_81_syndrome_enricher,
        )
    )

    # Issue #1137 cluster 2 axis 3 — K76.0 NAFLD BMI + DM-weighted
    # SHA Bernoulli. POST_POPULATION order=17 so it runs after both
    # BMI-driven enrichers (E66, E88.81) and after chronic_prevalence
    # sampling. The per-person draw hashes a module
    # salt + person id (no random stream).
    register_enricher(
        Enricher(
            name="k76_0_nafld",
            stage=POST_POPULATION,
            order=17,
            enabled=lambda c: True,
            run=k76_0_nafld_enricher,
        )
    )

    # Issue #1137 cluster 2 axis 4 — G47.30 OSA BMI + sex-weighted
    # SHA Bernoulli. POST_POPULATION order=18 so the four
    # metabolic axes register in a predictable order (E66 → E88.81
    # → K76.0 → G47.30). Hash-based like axis 3.
    register_enricher(
        Enricher(
            name="g47_30_osa",
            stage=POST_POPULATION,
            order=18,
            enabled=lambda c: True,
            run=g47_30_osa_enricher,
        )
    )

    # Nursing flowsheet (AD-55 Base): NEWS2/GCS + Braden/Morse. Always-on.
    from clinosim.modules.observation.nursing_enricher import enrich_nursing

    register_enricher(
        Enricher(
            name="nursing",
            stage=POST_RECORDS,
            order=20,
            enabled=lambda c: True,
            run=enrich_nursing,
        )
    )

    # Immunization history (AD-55 Base): adult vaccine history. Always-on.
    from clinosim.modules.immunization.enricher import enrich_immunizations

    register_enricher(
        Enricher(
            name="immunization",
            stage=POST_RECORDS,
            order=30,
            enabled=lambda c: True,
            run=enrich_immunizations,
        )
    )

    # Family history (AD-55 Base): first-degree relative disease history. Always-on.
    from clinosim.modules.family_history.enricher import enrich_family_history

    register_enricher(
        Enricher(
            name="family_history",
            stage=POST_RECORDS,
            order=40,
            enabled=lambda c: True,
            run=enrich_family_history,
        )
    )

    # Code status (AD-55 Base): resuscitation status on serious encounters. Always-on.
    from clinosim.modules.code_status.enricher import enrich_code_status

    register_enricher(
        Enricher(
            name="code_status",
            stage=POST_RECORDS,
            order=50,
            enabled=lambda c: True,
            run=enrich_code_status,
        )
    )

    # Resuscitation attempt of a full-code in-hospital death (Issue #3483).
    # Runs right after code_status (50), whose tier it reads.
    from clinosim.modules.resuscitation.enricher import enrich_resuscitation

    register_enricher(
        Enricher(
            name="resuscitation",
            stage=POST_RECORDS,
            order=55,
            enabled=lambda c: True,
            run=enrich_resuscitation,
        )
    )

    # JP long-term-care need level (要介護度, AD-55 Base). JP only.
    from clinosim.modules.care_level.enricher import enrich_care_level

    register_enricher(
        Enricher(
            name="care_level",
            stage=POST_RECORDS,
            order=60,
            enabled=lambda c: country_profile(getattr(c, "country", "US")).feature("care_level"),
            run=enrich_care_level,
        )
    )

    # Chronic-medication-driven monitoring labs (Issue #757 pass 2).
    # Reads each patient's current_medications, matches against
    # medication_monitoring.yaml, and injects the standard-of-care
    # monitoring lab (Warfarin → PT-INR in this pass) into the first
    # outpatient encounter (else first encounter). Skips analytes the
    # record already has an order/result for so disease-YAML flows
    # (sepsis PT-INR, PE PT-INR) are not double-counted. Country-agnostic.
    # Order 65 runs after care_level (60) — no dependency, just sequenced
    # deterministically among the POST_RECORDS enrichers.
    from clinosim.modules.monitoring.enricher import enrich_medication_monitoring

    register_enricher(
        Enricher(
            name="medication_monitoring",
            stage=POST_RECORDS,
            order=65,
            enabled=lambda c: True,
            run=enrich_medication_monitoring,
        )
    )

    # ICU device placement (AD-55 Module, PR-A): CVC + indwelling catheter +
    # ventilator on inpatient encounters where the patient transferred to ICU.
    # Phase 2 hai enricher will consume extensions["device"]. Always-on.
    from clinosim.modules.device.enricher import enrich_device

    register_enricher(
        Enricher(
            name="device",
            stage=POST_ENCOUNTER,
            order=70,
            enabled=lambda c: True,
            run=enrich_device,
        )
    )

    # Hospital-acquired infection (AD-55 Module, PR-B): CLABSI/CAUTI/VAP
    # onset sampling from PR-A device line-days using CDC NHSN baseline
    # per-line-day risk rates. Reads extensions["device"], writes
    # extensions["hai"] + appends MicrobiologyResult to record.microbiology
    # (existing fhir_r4/labs/microbiology.py emits the culture chain). Always-on.
    # Order 80 ensures hai runs AFTER device (70) so extensions["device"]
    # is populated by the time hai walks it.
    from clinosim.modules.hai.enricher import enrich_hai

    register_enricher(
        Enricher(
            name="hai",
            stage=POST_ENCOUNTER,
            order=80,
            enabled=lambda c: True,
            run=enrich_hai,
        )
    )

    # DVT (VTE) chemoprophylaxis for inpatient stays ≥ 48 h (Issue #1071 B6).
    # Order 75 — after device (70) so device placement is visible, before
    # hai (80) so HAI antibiotics do not perturb the prophylaxis decision.
    # Pure rule-based, no RNG. See clinosim/modules/prophylaxis/README.md.
    from clinosim.modules.prophylaxis.enricher import enrich_prophylaxis

    register_enricher(
        Enricher(
            name="prophylaxis",
            stage=POST_ENCOUNTER,
            order=75,
            enabled=lambda c: True,
            run=enrich_prophylaxis,
        )
    )

    # Empirical antibiotic regimen for HAI events (AD-55 always-on
    # Module = near-essential clinical cascade, PR3b-1). Consumes
    # extensions["hai"] (PR-B output); no-op when no HAI events are present. Order 85.
    # ensures it runs AFTER hai (80) so extensions["hai"] is populated.
    from clinosim.modules.antibiotic.enricher import enrich_antibiotic

    register_enricher(
        Enricher(
            name="antibiotic",
            stage=POST_ENCOUNTER,
            order=85,
            enabled=lambda c: True,
            run=enrich_antibiotic,
        )
    )

    # Imaging study enricher (Tier 1 #2, AD-55 always-on Module). Consumes
    # Order(IMAGING) from record.orders; skips CANCELLED. Writes
    # extensions["imaging"] = list[ImagingStudyRecord]. Order 90 ensures
    # it runs after antibiotic (85) — imaging is independent of HAI cascade
    # but runs last in the POST_ENCOUNTER stage to avoid interfering with
    # WBC/CRP lab-lift logic.
    from clinosim.modules.imaging.engine import imaging_enricher

    register_enricher(
        Enricher(
            name="imaging",
            stage=POST_ENCOUNTER,
            order=90,
            enabled=lambda c: True,
            run=imaging_enricher,
        )
    )

    # Triage enricher (Tier 1 #3 α-min-2, AD-55 always-on Base Module).
    # Populates EncounterRecord.triage_data on ED (emergency) encounters.
    # Country-gated: JP→JTAS, US→ESI. Per-encounter sub-seed via
    # derive_sub_seed(master, TRIAGE_SEED, encounter_id). Order 93 ensures
    # it runs after imaging (90) and before document (95).
    from clinosim.modules.triage.engine import triage_enricher

    register_enricher(
        Enricher(
            name="triage",
            stage=POST_ENCOUNTER,
            order=93,
            enabled=lambda c: True,
            run=triage_enricher,
        )
    )

    # Nursing primary-nurse assignment (Tier 1 #3 α-min-2, AD-55 always-on Module).
    # Sets EncounterRecord.primary_nurse_id for inpatient/icu/rehab_inpatient encounters
    # by sampling uniformly from ctx.roster nurses. Falls back to "" when roster is None.
    # Order 94 ensures it runs after triage (93) and before document (95).
    from clinosim.modules.nursing.engine import nursing_enricher

    register_enricher(
        Enricher(
            name="nursing_assignment",
            stage=POST_ENCOUNTER,
            order=94,
            enabled=lambda c: True,
            run=nursing_enricher,
        )
    )

    # Newborn birth-admission clinical workup (#1252, always-on Module).
    # Fires only on records whose ``condition_event.condition_type ==
    # "newborn_birth"`` (perinatal.py stamp); non-newborn records no-op.
    # This PR's slice: Vitamin K prophylaxis (JP oral × 2 / US IM × 1).
    # Order 90 (after imaging by name) places it after device 70 →
    # prophylaxis 75 → hai 80 → antibiotic 85, and before supersede_orders
    # (91), which closes the orders of a finished stay: the vitamin K /
    # ophthalmic orders this enricher appends must exist by then (Issue
    # #2951). It also runs before the document enricher (95) so any
    # narrative that references Vitamin K has the MAR entry in hand. It
    # draws only per-newborn sha256 sub-RNGs, so moving it shifts no draw.
    from clinosim.modules.newborn import enrich_newborn

    register_enricher(
        Enricher(
            name="newborn",
            stage=POST_ENCOUNTER,
            order=90,
            enabled=lambda c: True,
            run=enrich_newborn,
        )
    )

    # De-escalation status flip (Issue #1346). Walks each inpatient
    # record's orders for ``DISCONTINUE: X`` MEDICATION markers and
    # flips the original matching X order's status to STOPPED. Runs
    # AFTER the daily loop's per-day MAR generation (POST_ENCOUNTER
    # stage) so the flipped status propagates only to the encounter-
    # final MedicationRequest emit, not to the per-day MAR iteration
    # (byte-preserving MARs). Fills the pre-existing gap where
    # antibiotic escalation (cellulitis treatment_resistant archetype,
    # etc.) left the original Cefazolin MR active alongside the
    # escalation drugs. Order 91 places it before triage / document /
    # nursing_assignment / lab_derived_dx / document so downstream
    # narratives / evidence text see the correct terminal status.
    from clinosim.modules.order.discontinue_flip import enrich_discontinue_flip

    register_enricher(
        Enricher(
            name="discontinue_flip",
            stage=POST_ENCOUNTER,
            order=91,
            enabled=lambda c: True,
            run=enrich_discontinue_flip,
        )
    )

    # Superseded medication orders (Issue #2615): a second order for the same
    # drug, or a listed class switch (beta-lactam -> carbapenem), stops the
    # earlier order at the new order's time and drops its later MAR entries.
    # POST_ENCOUNTER after discontinue_flip (same order 91, sorted by name),
    # so no per-day MAR draw moves. RNG-free.
    from clinosim.modules.order.supersede import enrich_supersede_orders

    register_enricher(
        Enricher(
            name="supersede_orders",
            stage=POST_ENCOUNTER,
            order=91,
            enabled=lambda c: True,
            run=enrich_supersede_orders,
        )
    )

    # Lab-derived complication diagnosis (Issue #1326). Scans an inpatient
    # encounter's Creatinine lab_results for KDIGO Stage 3 absolute crossings
    # (Cr >= 4.0 mg/dL) and appends a working_diagnoses N17.9 entry when the
    # encounter doesn't already carry an N17.x diagnosis and the patient
    # lacks CKD stage 4-5 / ESRD baseline. Reads-only into
    # ``record.lab_results`` and appends into
    # ``clinical_diagnosis.working_diagnoses``; the existing FHIR emit path
    # (conditions.py working_diagnoses walker added in Issue #1307) renders
    # the paired Condition without any new emit code. RNG-free. Order 94
    # (ties with nursing_assignment 94; the (order, name) sort runs
    # lab_derived_dx first) and before document 95, so downstream
    # narratives / diagnostic text can reference the derived Dx.
    from clinosim.modules.diagnosis.lab_derived_dx import enrich_lab_derived_dx

    register_enricher(
        Enricher(
            name="lab_derived_dx",
            stage=POST_ENCOUNTER,
            order=94,  # ties with nursing_assignment; sorted by (order, name) → lab_derived_dx first
            enabled=lambda c: True,
            run=enrich_lab_derived_dx,
        )
    )

    # Document module (Tier 1 #3 α-min-1, AD-55 always-on Module). Generates
    # ClinicalDocument stubs (Stage 1 template text) + ClinicalImpressionRecord
    # entries for each inpatient encounter. Locale-gated via specs_for_country().
    # Order 95 ensures it runs after imaging (90) — document enricher is
    # independent of the HAI / imaging cascades and runs last in POST_ENCOUNTER.
    from clinosim.modules.document.engine import document_enricher

    register_enricher(
        Enricher(
            name="document",
            stage=POST_ENCOUNTER,
            order=95,
            enabled=lambda c: True,
            run=document_enricher,
        )
    )

    # JP employer-provided health-checkup (事業者健診) opt-in module.
    # Only fires when SimulatorConfig.modules["health_checkup"] == True and
    # country == "JP". Registered as POST_RECORDS order=70 so it runs after
    # the other POST_RECORDS enrichers (nursing 20 / immunization 30 /
    # family_history 40 / code_status 50 / care_level 60). For a
    # deterministic 30 % subset of adults (age >= 40) it adds one CHECKUP
    # encounter plus the five statutorily required checkup measurements
    # (BMI / SBP / DBP / HbA1c / LDL) and a HEALTH_CHECKUP_REPORT stub.
    from clinosim.modules.health_checkup import enrich_health_checkup

    def _health_checkup_enabled(c: Any) -> bool:
        # None-safe (care_level pattern): use getattr fallback so that
        # test_registry_helpers.run_stage(ctx.config=None) still passes.
        country = getattr(c, "country", "") if c is not None else ""
        # Issue #3192: the country profile's health_checkup feature.
        if not country or not country_profile(country).feature("health_checkup"):
            return False
        module_enabled = getattr(c, "module_enabled", None)
        if module_enabled is None:
            return False
        return bool(module_enabled("health_checkup"))

    register_enricher(
        Enricher(
            name="health_checkup",
            stage=POST_RECORDS,
            order=70,
            enabled=_health_checkup_enabled,
            run=enrich_health_checkup,
        )
    )

    # Chronic stages restated from the latest labs (Issue #3273). Runs after
    # every other POST_RECORDS enricher (order 900) so the labs it reads are
    # final; draws no random number.
    from clinosim.modules.longitudinal.stage_refresh import refresh_stages_from_labs

    register_enricher(
        Enricher(
            name="stage_refresh",
            stage=POST_RECORDS,
            order=900,
            enabled=lambda c: True,
            run=refresh_stages_from_labs,
        )
    )
