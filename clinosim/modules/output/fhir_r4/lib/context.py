"""The per-bundle build context (record, country, ids, lookup tables) that the FHIR bundle builders share.

Background: see Issue #2530 for the discussion behind this module."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from clinosim.modules.output.fhir_r4.conditions.advance_directive import DirectiveFacts
    from clinosim.modules.output.fhir_r4.lib.ed_reattribution import EncounterAttribution

__all__ = [
    "BundleContext",
    "patient_death_date",
]


@dataclass
class BundleContext:
    """Shared inputs for FHIR resource builders (AD-56).

    Public API (``clinosim.api.BundleContext``). An out-of-tree builder registered with
    ``register_bundle_builder`` may read ``record`` (the patient record as the CIF dict),
    ``country``, ``patient_id``, ``patient_sex`` and ``primary_enc_id``; these are
    promised across MINOR releases. Every other field (``roster_map``,
    ``hospital_config``, ``patient_data``, the diagnosis and readmission fields and the
    optional ones the export fills in stages) is export plumbing: it may be renamed,
    retyped or removed in a MINOR release, so a plug-in does not read it.
    """

    record: dict
    country: str
    roster_map: dict
    hospital_config: dict
    patient_data: dict
    patient_id: str
    is_readmission: bool
    prior_encounter_id: Any
    primary_dx_code: str
    admit_dx_code: str
    admit_dx_system: str
    primary_enc_id: str
    patient_sex: str
    # Issue #925: populated by `_build_bundle` right before the Composition
    # builders run — index of already-emitted resources bucketed by encounter
    # id and resourceType. Consumers (`_bb_compositions` +
    # `_bb_imaging_report_compositions`) use it to populate
    # `Composition.section[].entry[]` with references to the encounter's
    # MedicationRequests / Observations / Procedures / Conditions / ServiceRequests
    # / DiagnosticReports. Shape:
    #   {encounter_id: {resourceType: [{"reference": "…/id", "display": "…"?}, …]}}
    # `None` when the caller has not run the pre-composition indexing pass
    # (unit-tests exercising a single builder in isolation).
    encounter_resource_index: dict[str, dict[str, list[dict[str, str]]]] | None = None
    # Issue #944: simulation snapshot date (YYYY-MM-DD) from cif/metadata.json,
    # read once by `convert_cif_to_fhir` and threaded through so
    # `_build_coverage_resources` can decide Coverage.status per FY row
    # (active vs cancelled). None when the CIF has no metadata.json
    # (identity-only tests, non-standard callers) — builders MUST fall
    # back to their pre-#944 defaults in that case.
    snapshot_date: str | None = None
    # Issue #1217 (2026-09-10, JP p=10000 audit): the set of
    # MedicationRequest.id values actually emitted for this bundle.
    # ``_build_bundle`` populates this from the entries accumulated by earlier
    # builders, right before ``_bb_medication_admins`` runs. The MA builder
    # consumes it to gate ``MedicationAdministration.request.reference`` — a
    # reference to a request that was not emitted is popped instead of
    # dangling. Since Issue #4083 every CIF medication order is its own
    # request (no request is folded into another at export).
    # ``None`` when the caller has not run the pre-MA index pass (unit
    # tests exercising a single builder in isolation) — the MA builder
    # falls back to the pre-#1217 order-set gate, matching the pre-fix
    # baseline for backwards compatibility.
    emitted_mr_ids: set[str] | None = None
    # Issue #2610: closure of each take-home prescription item as of the
    # snapshot ({(encounter_id, seq): {status, end_date, prior_rx}}), computed
    # across the patient's records before the per-record bundles are built.
    rx_closures: dict[tuple[str, int], dict[str, Any]] = field(default_factory=dict)
    # Issue #3694 / #3826: earliest Encounter start of the patient across all
    # records (key "") and per chronic condition code (problem-list Conditions
    # are dated at first recording); empty when unknown.
    first_seen: dict[str, str] = field(default_factory=dict)
    # Issue #4192: the record's encounter attribution (the IMP encounter of a
    # via-ED admission, its ED bridge encounter, the ED window and the ED
    # physician), built once by ``_build_bundle`` before the builders run; the
    # builders of ED-routed resources (Issues #4193, #4234) and the vital-sign
    # encounter helpers read it. ``None`` when the
    # caller did not fill it (unit tests, audit plug-ins): the first reader
    # builds it from ``record`` and stores it here.
    encounter_attribution: EncounterAttribution | None = None
    # Issue #4834: what the patient's advance directives are decided from (code
    # status, age, illness over all the patient's records); built once per export
    # for a US cohort. ``None`` when the caller did not fill it (unit tests,
    # audit plug-ins): the builders then read this record alone.
    directive_facts: DirectiveFacts | None = None


def patient_death_date(ctx: Any) -> str:
    """The patient's date of death (YYYY-MM-DD) as the export knows it, or ``""`` when alive.
    The export copies a death into ``patient_data`` when only the record flag carries it; a
    record built without that copy (a single-record caller) is read from its own patient."""
    from clinosim.modules._shared import get_attr_or_key

    for source in (getattr(ctx, "patient_data", None), get_attr_or_key(ctx.record, "patient", None)):
        for key in ("date_of_death", "dod"):
            value = get_attr_or_key(source, key, "") if source else ""
            if value:
                return str(value)[:10]
    return ""
