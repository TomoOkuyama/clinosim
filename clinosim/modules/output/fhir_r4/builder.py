"""FHIR R4 adapter — Stage 3: convert CIF structural data to FHIR R4 Bundles.

Generates one FHIR Bundle (JSON) per patient containing:
  Patient, Encounter, Observation (labs + vitals), MedicationRequest, Practitioner references.

Promoted from the former ``fhir_r4_adapter.py`` (Issue #555 PR1); that
backward-compat shim has since been removed, so import from
``clinosim.modules.output.fhir_r4``.
"""

from __future__ import annotations

import heapq
import json
import os
import re
import tempfile
import uuid
from collections.abc import Callable, Collection, Iterable, Iterator
from datetime import date, datetime
from typing import Any

from clinosim import log as sim_log
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.newborn.fhir_emit import (
    _bb_newborn_apgar,
    _bb_newborn_bilirubin,
    _bb_newborn_cchd_pulse_ox,
    _bb_newborn_metabolic_screen_diagnostic_report,
    _bb_newborn_metabolic_screen_observation,
    _bb_newborn_metabolic_screen_service_request,
    _bb_newborn_metabolic_screen_specimen,
    _bb_newborn_screening_laboratory,
)
from clinosim.modules.output.cif_reader import CIFReader
from clinosim.modules.output.fhir_r4.assessments.pregnancy import _bb_pregnancy_assessments
from clinosim.modules.output.fhir_r4.assessments.screening import _bb_screening_assessments
from clinosim.modules.output.fhir_r4.conditions.advance_directive import DirectiveFacts, directive_facts_by_patient
from clinosim.modules.output.fhir_r4.conditions.advance_directive_resources import (
    _bb_advance_directives,
    _bb_portable_medical_orders,
)
from clinosim.modules.output.fhir_r4.conditions.allergy_intolerance import _bb_allergy_intolerances
from clinosim.modules.output.fhir_r4.conditions.clinical_impression import _bb_clinical_impressions
from clinosim.modules.output.fhir_r4.conditions.code_status import _bb_code_status
from clinosim.modules.output.fhir_r4.conditions.goal import _bb_goals
from clinosim.modules.output.fhir_r4.conditions.hai import _bb_hai_conditions
from clinosim.modules.output.fhir_r4.demographics.family_history import _bb_family_history
from clinosim.modules.output.fhir_r4.demographics.related_person import _bb_related_person
from clinosim.modules.output.fhir_r4.demographics.sexual_orientation import _bb_sexual_orientation
from clinosim.modules.output.fhir_r4.demographics.smoking_alcohol import (
    _bb_alcohol_use,
    _bb_smoking_status,
)
from clinosim.modules.output.fhir_r4.documents.composition import (
    _bb_compositions,
    _build_encounter_resource_index,
    home_medication_request_ids,
)
from clinosim.modules.output.fhir_r4.documents.document_reference_checkup import _bb_document_references_checkup
from clinosim.modules.output.fhir_r4.documents.documents import _bb_document_references
from clinosim.modules.output.fhir_r4.documents.imaging_report import _bb_imaging_report_compositions
from clinosim.modules.output.fhir_r4.encounters.care_level import _bb_care_level
from clinosim.modules.output.fhir_r4.encounters.care_plan import _bb_care_plans
from clinosim.modules.output.fhir_r4.encounters.care_team import _bb_care_teams
from clinosim.modules.output.fhir_r4.encounters.encounter import discharge_death_codes, discharge_disposition_concept
from clinosim.modules.output.fhir_r4.encounters.endpoint import _bb_endpoints
from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle
from clinosim.modules.output.fhir_r4.labs.anthropometrics import _bb_anthropometrics
from clinosim.modules.output.fhir_r4.labs.blood_type import _bb_blood_type
from clinosim.modules.output.fhir_r4.labs.checkup_questionnaire import _bb_checkup_questionnaire
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import _bb_diagnostic_reports
from clinosim.modules.output.fhir_r4.labs.imaging_study import _bb_imaging_studies
from clinosim.modules.output.fhir_r4.labs.microbiology import _bb_microbiology
from clinosim.modules.output.fhir_r4.labs.observations import _bb_labs
from clinosim.modules.output.fhir_r4.labs.service_request import _bb_service_requests
from clinosim.modules.output.fhir_r4.labs.stage_scale_observations import _bb_stage_scale_observations

# FA-1 (Phases 1-13) + (H/I/K/L/N) split this adapter's leaf data,
# shared fragment helpers, and per-theme resource builders into sibling
# `_fhir_*` modules. The imports below are exactly the symbols `_build_bundle`
# and `convert_cif_to_fhir` (this module's public surface) actually call —
# the historical facade re-export block (marked with `noqa` directives) was
# dropped once tests migrated to canonical imports.
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, entry
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    EncounterAttribution,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_deceased_datetime
from clinosim.modules.output.fhir_r4.lib.generator_metadata import write_generator_metadata as _write_generator_metadata
from clinosim.modules.output.fhir_r4.lib.inline_bb import (
    _bb_conditions,
    _bb_coverage,
    _bb_discharge_medication_requests,
    _bb_encounters,
    _bb_medication_admins,
    _bb_medication_requests,
    _bb_occupation,
    _bb_patient,
    _bb_practitioners,
    _bb_procedures,
    _bb_vitals,
)
from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog, catalog_path_for, register_in_cif_metadata
from clinosim.modules.output.fhir_r4.medications.dispense import build_medication_dispense_resources
from clinosim.modules.output.fhir_r4.medications.held_statement import _bb_held_medication_statements
from clinosim.modules.output.fhir_r4.medications.medications import align_ma_category_with_encounters
from clinosim.modules.output.fhir_r4.post_process import (
    _apply_jp_clins_profile,
    _apply_jp_core_profile,
    _apply_us_core_profile,
    _build_companion_specimen,
    _lab_observation_needs_specimen,
    _normalize_dt_and_fill_practitioner_display,
    _normalize_dt_fields,
    _normalize_jp_observation_category,
    _populate_condition_ai_mr_ecs_fields,
    _populate_jp_medication_dosage_ecs_fields,
    _populate_observation_identifier_and_last_updated,
    _populate_specimen_last_updated,
    _strip_forbidden_observation_reference_range_extensions,
    _strip_japanese_display_on_english_only_systems,
)
from clinosim.modules.output.fhir_r4.post_process.loinc_policy import apply_country_loinc_policy
from clinosim.modules.output.fhir_r4.post_process.narrative import add_generated_narrative, narrative_countries

# Post-emit helpers (fhir_r4/post_process/).
# Imported for use inside `_build_bundle` (see finalize pass).
from clinosim.modules.output.fhir_r4.post_process.populate import _conform_checkup_report_observation
from clinosim.modules.output.fhir_r4.post_process.profile import fill_ecs_department_from_encounters
from clinosim.modules.output.fhir_r4.post_process.snomed_policy import apply_country_snomed_policy
from clinosim.modules.output.fhir_r4.procedures.device import (
    _bb_device,
    _bb_device_use,
)
from clinosim.modules.output.fhir_r4.procedures.immunization import _bb_immunizations
from clinosim.modules.output.fhir_r4.procedures.implant_device import _bb_implantable_device
from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations
from clinosim.modules.output.fhir_r4.procedures.oxygen_therapy import _bb_oxygen_therapy
from clinosim.modules.output.fhir_r4.procedures.rehab_sessions import _bb_rehab_sessions
from clinosim.modules.output.fhir_r4.procedures.surgical_specimens import _bb_procedure_specimens
from clinosim.modules.output.fhir_r4.provenance import build_provenance_resources
from clinosim.next_change import report, writing_record

# FHIR R4 `Resource.id` type: `[A-Za-z0-9\-\.]{1,64}`. iris4h-ai P0 finding
# (2026-07-17): 812,606 ids across the export violated this spec — `_` in id
# and >64 char ids were rejected by IRIS FHIR endpoint with HTTP 400. HAPI
# validator is more lenient but the FHIR spec is strict. The regex here is the
# single source of truth for the pattern — every writer path routes ids
# through it, and any non-conforming id logs a warning (fail-soft: the write
# still succeeds so a bug in a single builder does not break the whole export,
# but the log lets the audit CI catch regressions).
_FHIR_ID_PATTERN = re.compile(r"^[A-Za-z0-9\-\.]{1,64}$")


def _fhir_id_is_spec_valid(rid: str) -> bool:
    """True if ``rid`` conforms to FHIR R4 `Resource.id` = `[A-Za-z0-9\\-\\.]{1,64}`."""
    return bool(_FHIR_ID_PATTERN.match(rid))


def convert_cif_to_fhir(
    cif_dir: str,
    output_dir: str,
    country: str,
    narrative_version: str = "current",
    patients: Collection[str] | None = None,
    records: Collection[str] | None = None,
    on_resource: Callable[[str, str, str, str], None] | None = None,
) -> None:
    """Read CIF structural data and write FHIR R4 Bulk Data Export NDJSON files.

    Output follows the HL7 FHIR Bulk Data Access spec:
    one NDJSON file per resource type (Patient.ndjson, Encounter.ndjson, etc.).
    Each line is a single FHIR resource (no Bundle wrapping).

    DocumentReference / Composition resources are emitted from
    record.documents, merged with narrative content by CIFReader (AD-65 Task
    4): structural stubs are created by document_enricher at POST_ENCOUNTER
    (Task 8); narrative text/sections are populated by a separate Stage 2
    NarrativePass (Task 3) and merged in at read time here.

    Args:
        cif_dir: path to a cif/ directory containing structural/.
        output_dir: directory to write the FHIR NDJSON files.
        country: "US" or "JP" — selects display language and code systems.
        narrative_version: narrative layer to merge in — "current" (default,
            resolved via cif/narratives/current_version.txt, falling back to
            "template") or an explicit version_id.
        records: export the records of these keys only, whatever their patient (Issue #5275).
        patients: export these patients only (their resources are those of a
            full export, plus the facility, staff and payer resources their
            records refer to); None exports everyone.
        on_resource: called once per written resource with (resourceType, id,
            patient id of the record that emitted it and the key of that record;
            both "" for the facility and its staff).
    """
    os.makedirs(output_dir, exist_ok=True)

    # Perf (2026-10-17): reset the module-level cross-patient Practitioner
    # emit tracker so a second export in the same process rebuilds the
    # roster from scratch instead of returning empty bundles.
    from clinosim.modules.output.fhir_r4.lib.inline_bb import reset_practitioner_cache

    reset_practitioner_cache()

    reader = CIFReader(cif_dir, narrative_version=narrative_version, patients=patients, records=records)
    # A pass that decides a fact of the whole patient reads every record of that patient. With ``records`` the
    # export builds some of them (Issue #5275), and the record a patient-level fact is recorded at (Issue #5281),
    # the supply a prescription is closed by and the directives of a patient must not move with that choice.
    whole = reader if records is None else CIFReader(cif_dir, narrative_version=narrative_version, patients=patients)

    # Load hospital data (Practitioner roster + Organization/Location config)
    roster_map: dict[str, dict] = {}
    hospital_config: dict = {}
    hospital_path = os.path.join(cif_dir, "hospital.json")
    if os.path.exists(hospital_path):
        with open(hospital_path, encoding="utf-8") as f:
            hospital_data = json.load(f)
        for staff in hospital_data.get("staff", []):
            roster_map[staff.get("staff_id", "")] = staff
        hospital_config = hospital_data.get("config", {}) or {}

    # Issue #944: read the simulation snapshot date from cif/metadata.json
    # so per-FY Coverage.status can be derived from period.end vs snapshot
    # (expired FYs → "cancelled", current FY → "active"). Soft-failure:
    # missing / malformed metadata just leaves snapshot_date=None and
    # builders fall back to their pre-#944 default (identity-only tests /
    # legacy CIF fixtures rely on this).
    snapshot_date: str | None = None
    _meta_path = os.path.join(cif_dir, "metadata.json")
    if os.path.exists(_meta_path):
        try:
            with open(_meta_path, encoding="utf-8") as _f:
                _meta = json.load(_f)
            _snap = _meta.get("snapshot_date") if isinstance(_meta, dict) else None
            # CIFMetadata stores YYYY-MM-DD strings; guard against a raw
            # datetime slipping through and normalize to the first 10 chars.
            if isinstance(_snap, str) and len(_snap) >= 10:
                snapshot_date = _snap[:10]
        except (OSError, json.JSONDecodeError):
            snapshot_date = None

    # Open NDJSON file handles for each resource type
    # Use a writer cache to lazy-create files only for types we encounter
    writers: dict[str, Any] = {}
    written_ids: dict[str, set[str]] = {}  # de-dup Patient and Practitioner
    invalid_id_counts: dict[str, int] = {}  # per-resource-type spec-violation tally
    used_codes = UsedCodesCatalog()  # Issue #3762: codes of the emitted resources
    with_narrative = country.upper() in narrative_countries()  # Issue #4836: dom-6

    owner = ""  # the patient whose record is being exported
    record_key = ""  # the CIF record being exported ("": the facility and its staff)

    def write(resource: dict) -> None:
        rt = resource.get("resourceType", "")
        if not rt:
            return
        # Enforce global Resource.id uniqueness within each type (FHIR requirement).
        # Patient-level resources (Patient, AllergyIntolerance, Coverage, occupation
        # Observation, ...) recur across a patient's per-encounter bundles; keep the
        # first write only. Per-encounter resources have unique ids → never dropped.
        rid = resource.get("id", "")
        # FHIR R4 `Resource.id` spec check (iris4h-ai P0 finding, 2026-07-17).
        # Fail-soft: increment the per-type counter and log a warning at
        # export end. The write itself proceeds — a spec-invalid id from a
        # regressed builder should surface loudly but not break the whole
        # export.
        if rid and not _fhir_id_is_spec_valid(rid):
            invalid_id_counts[rt] = invalid_id_counts.get(rt, 0) + 1
        if rid:
            ids = written_ids.setdefault(rt, set())
            if rid in ids:
                return
            ids.add(rid)
            if on_resource is not None:
                on_resource(rt, rid, owner, record_key)
        used_codes.observe(resource)
        if with_narrative:
            add_generated_narrative(resource)
        if rt not in writers:
            path = os.path.join(output_dir, f"{rt}.ndjson")
            writers[rt] = open(path, "w", encoding="utf-8")
        writers[rt].write(json.dumps(resource, ensure_ascii=False) + "\n")

    # Issue #175: bracket the whole export with `sim_log` so `tail -f
    # simulator.log` sees a clear ``fhir_export_start`` / ``fhir_export_end``
    # boundary with elapsed_s + resources count for the p=10000 blind
    # window that used to sit between ``run_beta_done`` and manifest write.
    import time as _time

    t0_export = _time.perf_counter()
    sim_log.info(
        "fhir_r4_adapter",
        "fhir_export_start",
        country=country,
        output_dir=output_dir,
        narrative_version=narrative_version,
    )
    n_resources = 0
    n_patients = 0
    # Issue #945: per-resource-type tally of entries dropped by the
    # `_drop_entries_after_snapshot` gate. Accumulated across every
    # patient bundle in this export; logged once at export end for
    # maintainer visibility (mirrors the after-death filter's fail-soft
    # visibility pattern).
    snapshot_drop_counter: dict[str, int] = {}
    try:
        # Master resources (Organization + Location + Device) — written once.
        # Facility resources bypass `_build_bundle`, so they go through the
        # same `_finalize_resource` passes here (otherwise Japanese display /
        # raw HL7 URIs leak into the facility subset; iris4h-ai feedback
        # V4/V5 P2 A).
        facility_bundle = _build_facility_bundle(hospital_config, country)
        for facility_entry in facility_bundle.get("entry", []):
            resource = facility_entry["resource"]
            specimen = _finalize_resource(resource, country, roster_map)
            if specimen is not None:
                write(specimen)
                n_resources += 1
            write(resource)
            n_resources += 1

        # Walk patient records (structural + merged narrative), build per-record
        # FHIR resources, write each line. Patient-scoped resources
        # (chronic problem-list-item Condition, Coverage, AllergyIntolerance,
        # FamilyMemberHistory, Immunization) use patient-scoped IDs so the
        # `write()` helper's `written_ids` dedup keeps them at one per patient
        # (root-cause fix for cycle 3 RM-7 problem-list-item excess = per-
        # encounter re-emission with encounter-scoped IDs, C4-02).
        # Issue: a long p=10000 5-year export spends 15-30+ minutes
        # inside this loop with no visibility — the pre-fix FHIR phase
        # had no progress log, so an operator could not distinguish
        # "silently working" from "wedged". Mirror the engine's
        # inpatient-loop cadence: a stdout print + sim_log event every
        # 1000 patients so `tail -f simulator.log` + the terminal both
        # see steady progress.
        # Issue #2610: renewals and run-out supplies close take-home
        # prescriptions across a patient's records, as of the snapshot.
        from clinosim.modules.order.prescription_supersede import prescription_closures
        from clinosim.modules.output.fhir_r4.medications.dispense import authorized_refills

        rx_closures = prescription_closures(
            whole.iter_patients(),
            date.fromisoformat(snapshot_date) if snapshot_date else None,
            authorized_refills(),
        )
        # Issue #3694: a problem-list Condition is emitted once per patient and
        # dated at the patient's first recording, so the earliest Encounter
        # start across the patient's records is known before any bundle is built.
        # The record each patient-scoped resource is recorded at, fixed to the patient's earliest contact so that
        # adding a later record does not move it (Issue #5281).
        anchors: dict[str, str] = {}
        first_seen_by_patient = _first_seen_by_patient(_record_anchors(whole.iter_records(), anchors))
        # Issue #4834: a US patient's advance directives agree with the code status of
        # every stay and depend on age and illness, so they are decided from all the
        # patient's records before any bundle is built.
        directive_facts = (
            directive_facts_by_patient(whole.iter_patients()) if country_profile(country).uses("us_core") else {}
        )
        for record_key, record in reader.iter_records(first=sorted(anchors.values())):
            n_patients += 1
            owner = str((record.get("patient") or {}).get("patient_id", ""))
            with writing_record(record_key):
                bundle = _build_bundle(
                    record,
                    country,
                    roster_map,
                    hospital_config,
                    snapshot_date,
                    snapshot_drop_counter=snapshot_drop_counter,
                    rx_closures=rx_closures,
                    first_seen=first_seen_by_patient.get(str((record.get("patient") or {}).get("patient_id", "")), {}),
                    directive_facts=directive_facts.get(str((record.get("patient") or {}).get("patient_id", ""))),
                )
                for bundle_entry in bundle.get("entry", []):
                    write(bundle_entry["resource"])
                    n_resources += 1
                used_codes.end_bundle()
            if n_patients % 1000 == 0:
                print(
                    f"  FHIR export: {n_patients} patients, {n_resources} resources "
                    f"({round(_time.perf_counter() - t0_export, 1)}s elapsed)...",
                    flush=True,
                )
                sim_log.info(
                    "fhir_r4_adapter",
                    "fhir_export_progress",
                    patients=n_patients,
                    resources=n_resources,
                    elapsed_s=round(_time.perf_counter() - t0_export, 3),
                )

        # Manifest (FHIR Bulk Data spec)
        manifest = {
            "transactionTime": datetime.now().isoformat(),
            "request": f"clinosim generate (country={country})",
            "requiresAccessToken": False,
            "output": [{"type": rt, "url": f"{rt}.ndjson"} for rt in sorted(writers.keys())],
            "error": [],
        }
        with open(os.path.join(output_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, ensure_ascii=False)

        # Sidecar `_generator_metadata.json` (issue #206): validators and
        # downstream ingestion pipelines want to know which clinosim revision
        # generated a given export so they can correlate observed validation
        # results with the fix-PRs already applied. The leading underscore
        # keeps the file out of the FHIR resource-type namespace, so tools
        # iterating `manifest.json.output[*]` never see it as a resource file.
        # Soft-failure: any error is logged and swallowed inside
        # `write_generator_metadata` — the export loop continues.
        _write_generator_metadata(output_dir, cif_dir, country, reader.narrative_version)

        # Issue #3762: the used-codes catalog, written once from the
        # accumulator fed by `write()`; it lives next to `fhir_r4/`, never in it.
        _catalog_path = catalog_path_for(output_dir)
        used_codes.write(_catalog_path)
        register_in_cif_metadata(cif_dir, _catalog_path)
    finally:
        # F2: close writers, then rewrite each NDJSON file with
        # its resources sorted by id ascending. Row order is otherwise
        # cursor-dependent (patient_records iteration order), so a line diff
        # between two snapshots (cursor A / cursor B) would surface spurious
        # "line moved" noise. Sorting by id makes the diff reflect only
        # genuine new / changed / removed resources.
        for w in writers.values():
            w.close()
        # The sort pass is O(seconds) per NDJSON file on p=10000 — bracket
        # it separately so profile tooling can attribute the fraction of
        # export wall-clock spent here vs the per-resource write loop.
        t0_sort = _time.perf_counter()
        sim_log.info(
            "fhir_r4_adapter",
            "ndjson_sort_start",
            files=len(writers),
        )
        for rt in writers:
            path = os.path.join(output_dir, f"{rt}.ndjson")
            _sort_ndjson_by_id_inplace(path)
        sim_log.info(
            "fhir_r4_adapter",
            "ndjson_sort_end",
            files=len(writers),
            elapsed_s=round(_time.perf_counter() - t0_sort, 3),
        )
    # Surface FHIR-id spec violations tallied inside `write()`. Empty when
    # every emitted id conforms to `[A-Za-z0-9\-\.]{1,64}`; a non-empty dict
    # indicates a regressed builder and shows up in `simulator.log` for the
    # audit CI to flag (iris4h-ai P0 finding, 2026-07-17).
    if invalid_id_counts:
        sim_log.info(
            "fhir_r4_adapter",
            "invalid_fhir_ids",
            counts=dict(invalid_id_counts),
            total=sum(invalid_id_counts.values()),
        )
    # Issue #945: surface per-type snapshot-cutoff drops so a maintainer
    # can see (a) the filter fired, and (b) which builders were emitting
    # post-snapshot entries. Empty dict → the filter was a no-op (either
    # `snapshot_date` was absent, or nothing crossed the cutoff).
    if snapshot_drop_counter:
        # Split the sentinel scrub tally from the per-type drop counts
        # so the "counts" and "total" fields reflect only actual
        # resource drops (mirrors the death-filter log shape).
        _scrubbed_refs_total = snapshot_drop_counter.get("__scrubbed_refs__", 0)
        _drop_counts_only = {k: v for k, v in snapshot_drop_counter.items() if not k.startswith("__")}
        sim_log.info(
            "fhir_r4_adapter",
            "snapshot_filter_dropped",
            snapshot_date=snapshot_date,
            counts=_drop_counts_only,
            total=sum(_drop_counts_only.values()),
            scrubbed_refs=_scrubbed_refs_total,
        )
    sim_log.info(
        "fhir_r4_adapter",
        "fhir_export_end",
        country=country,
        patients=n_patients,
        resources=n_resources,
        files=len(writers),
        elapsed_s=round(_time.perf_counter() - t0_export, 3),
    )


# Pre-compiled regex for extracting the FHIR Resource.id without
# parsing the whole JSON line. FHIR R4 ``Resource.id`` is a 1-64 char
# string of ``[A-Za-z0-9\-.]`` and is always serialized as a top-level
# field. json.dumps writes it with the key quoted and no space before
# the colon (``"id":"<value>"``), so a simple regex captures it in
# ~1µs vs ~50µs for ``json.loads(line).get("id","")`` — the dominant
# cost of ``_sort_ndjson_by_id_inplace`` on p=10k runs (193s pre-fix).
_RE_FHIR_ID_FIELD = re.compile(r'"id"\s*:\s*"([A-Za-z0-9\-.]{1,64})"')


def _extract_fhir_id(line: str) -> str:
    """Fast ``Resource.id`` extractor for ndjson sort keys.

    Falls back to ``json.loads`` on regex miss so a one-off emit path
    that quoted ``id`` differently (whitespace / escape) still sorts
    correctly. The fast path handles every normal emit; the fallback
    is defensive and essentially never fires on canonical dumps output.
    """
    m = _RE_FHIR_ID_FIELD.search(line)
    if m is not None:
        return m.group(1)
    try:
        return str(json.loads(line).get("id", ""))
    except json.JSONDecodeError:
        return ""


# Lines-per-chunk for the external merge sort path. Each chunk is read,
# sorted in RAM, and spilled to a temp file; the final merge is a
# bounded-memory ``heapq.merge`` across all chunk files. 200_000 lines
# at ~1KB/line keeps per-chunk RAM near 200MB, which fits on a dev
# laptop even while the rest of the simulator is still live.
# Override via ``CLINOSIM_NDJSON_SORT_CHUNK_LINES`` for perf tuning.
_NDJSON_SORT_CHUNK_LINES = int(os.environ.get("CLINOSIM_NDJSON_SORT_CHUNK_LINES", "200000"))


def _sort_ndjson_by_id_inplace(path: str) -> None:
    """Rewrite an NDJSON file in place with lines sorted by resource id ascending.

    F2: sorting removes cursor-dependent (patient_records iteration
    order) row ordering so that a line diff between two snapshots
    surfaces only genuine new / changed / removed resources, not
    spurious "line moved" noise.

    **Streaming external merge sort** (2026-10-27): reads at most
    ``_NDJSON_SORT_CHUNK_LINES`` lines into RAM at a time, spills
    each sorted chunk to a tempfile alongside ``path``, then merges
    chunks with ``heapq.merge``. Peak RAM is bounded by one chunk
    (default ~200MB) regardless of input file size, so p=10k × 5-year
    cohorts with multi-GB ``Observation.ndjson`` no longer OOM on Mac
    dev machines. Files that fit in a single chunk take the historical
    read-all-into-memory fast path so small cohorts carry zero temp-
    file overhead.

    Perf (2026-10-17): sort key extraction via regex instead of
    ``json.loads(line).get("id","")`` — the FHIR Resource.id regex
    path is ~50× faster per line, which drops the p=10k single-chunk
    sort pass from 194s to the file-IO-bound floor.

    Byte-identical fingerprint is preserved: a sort is a sort,
    regardless of whether it happens in RAM or across chunk files.
    """
    chunk_limit = max(1, _NDJSON_SORT_CHUNK_LINES)

    with open(path, encoding="utf-8") as f:
        first_chunk: list[str] = []
        for _ in range(chunk_limit):
            line = f.readline()
            if not line:
                break
            stripped = line.rstrip("\n")
            if stripped:
                first_chunk.append(stripped)

        peek = f.readline()
        if not peek:
            # Whole file fit in one chunk — in-memory fast path, no temp files.
            first_chunk.sort(key=_extract_fhir_id)
            with open(path, "w", encoding="utf-8") as out:
                for line in first_chunk:
                    out.write(line + "\n")
            return

        # External merge sort: spill first_chunk, then stream the rest
        # into further sorted chunks.
        tmp_dir = os.path.dirname(path) or None
        tmp_files: list[str] = []
        try:
            first_chunk.sort(key=_extract_fhir_id)
            tmp_files.append(_spill_sorted_chunk(first_chunk, tmp_dir))
            first_chunk.clear()

            # The peeked line is the first line of the next chunk.
            next_chunk: list[str] = []
            stripped_peek = peek.rstrip("\n")
            if stripped_peek:
                next_chunk.append(stripped_peek)

            while True:
                while len(next_chunk) < chunk_limit:
                    line = f.readline()
                    if not line:
                        break
                    stripped = line.rstrip("\n")
                    if stripped:
                        next_chunk.append(stripped)
                if not next_chunk:
                    break
                next_chunk.sort(key=_extract_fhir_id)
                tmp_files.append(_spill_sorted_chunk(next_chunk, tmp_dir))
                if len(next_chunk) < chunk_limit:
                    # Reader hit EOF mid-chunk; nothing left to batch.
                    next_chunk = []
                    break
                next_chunk = []

            _merge_sorted_chunks(tmp_files, path)
        finally:
            for name in tmp_files:
                try:
                    os.unlink(name)
                except OSError:
                    pass


def _spill_sorted_chunk(sorted_lines: list[str], tmp_dir: str | None) -> str:
    """Spill a sorted chunk to a temp NDJSON file next to the target output.

    Co-locating temp files with the output keeps the merge rename cheap
    (same filesystem). Caller owns the returned path.
    """
    tmp = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        suffix=".ndjson",
        prefix="._sort_chunk_",
        delete=False,
        dir=tmp_dir,
    )
    try:
        for line in sorted_lines:
            tmp.write(line + "\n")
    finally:
        tmp.close()
    return tmp.name


def _merge_sorted_chunks(chunk_paths: list[str], out_path: str) -> None:
    """``heapq.merge`` chunk files by FHIR id into ``out_path`` (overwrite).

    Each chunk file is a NDJSON already sorted by ``_extract_fhir_id``;
    ``heapq.merge`` streams a global sorted order with bounded memory.
    """
    openers = [open(p, encoding="utf-8") for p in chunk_paths]
    try:
        merged = heapq.merge(
            *openers,
            key=lambda line: _extract_fhir_id(line.rstrip("\n")),
        )
        with open(out_path, "w", encoding="utf-8") as out:
            for line in merged:
                stripped = line.rstrip("\n")
                if stripped:
                    out.write(stripped + "\n")
    finally:
        for fh in openers:
            fh.close()


# --- Resource builders: (ctx) -> list[resource]. Order here == emission order. ---


# Registry: emission order == list order. New Base/Module resources append a builder
# here (or via register_bundle_builder) instead of editing _build_bundle (AD-56).
_BUNDLE_BUILDERS: list[Callable[[BundleContext], list[dict]]] = [
    _bb_patient,
    _bb_related_person,  # Issue #3182: emergency contact (was Patient.contact)
    _bb_coverage,
    _bb_encounters,
    _bb_care_teams,  # α-min-2 Task 11: 1 CareTeam per encounter (attending + nurse)
    _bb_conditions,
    _bb_goals,  # Issue #4830: US Core Goal, written by the record that establishes it
    _bb_care_plans,  # Issue #4830: US Core CarePlan (assessment and plan) per chronic visit / discharge
    _bb_allergy_intolerances,  # Task 9 / Task 15: 8-field SNOMED-coded schema (sole emit path)
    _bb_clinical_impressions,  # Task 9: ClinicalImpression (daily working diagnosis)
    _bb_occupation,
    _bb_sexual_orientation,  # Issue #4829: US Core sexual-orientation Observation
    _bb_service_requests,
    _bb_endpoints,  # Imaging: emit after SR, before ImagingStudy (reference resolve order)
    _bb_imaging_studies,  # Imaging: emit after Endpoint (endpoint[] ref resolve)
    _bb_labs,
    _bb_vitals,
    _bb_anthropometrics,  # Issue #946: height / weight / BMI / head-circ per encounter
    _bb_stage_scale_observations,  # Chronic-disease stage scales (mRS / H&Y / EDSS / CDR)
    _bb_newborn_apgar,  # Issue #1252 N4: Apgar score at 1 min / 5 min for newborns
    _bb_newborn_bilirubin,  # Issue #1252 N7: transcutaneous bilirubin daily readings
    _bb_newborn_cchd_pulse_ox,  # Issue #1252 N7: CCHD pulse-ox screen (RH + foot)
    _bb_newborn_screening_laboratory,  # Issue #3357: performer Organization of the screen
    _bb_newborn_metabolic_screen_service_request,  # Issue #1252 N6b: metabolic screen SR
    _bb_newborn_metabolic_screen_specimen,  # Issue #1252 N6b: heel-stick capillary Specimen
    _bb_newborn_metabolic_screen_observation,  # 57130-7 overall interpretation, DR.result[] target
    _bb_newborn_metabolic_screen_diagnostic_report,  # Issue #1252 N6b: aggregate DR
    _bb_microbiology,
    _bb_diagnostic_reports,
    _bb_medication_requests,
    _bb_discharge_medication_requests,  # Issue #445: discharge / outpatient-renewal prescriptions
    _bb_held_medication_statements,  # Issue #4352: a held home medication as an on-hold statement
    _bb_medication_admins,
    _bb_procedures,
    _bb_procedure_specimens,  # Issue #3284: resected tissue sent to pathology
    _bb_oxygen_therapy,
    _bb_rehab_sessions,  # Issue #3319: one Procedure per rehabilitation session, with its therapist
    _bb_practitioners,
    _bb_nursing_observations,
    _bb_immunizations,
    _bb_family_history,
    _bb_code_status,
    _bb_advance_directives,  # Issue #4834: US Core ADI DocumentReference, ADI / preference Observations
    _bb_portable_medical_orders,  # Issue #4834: US Core portable-medical-order ServiceRequest (POLST / DNR)
    _bb_smoking_status,
    _bb_alcohol_use,
    _bb_screening_assessments,  # Issue #4831: SDOH, PHQ-9, exercise and disability screening (US Core)
    _bb_pregnancy_assessments,  # Issue #4831: pregnancy status and intention (US Core)
    _bb_checkup_questionnaire,  # Issue #3163: health-checkup questionnaire answers (JP-eCheckup)
    _bb_blood_type,
    _bb_care_level,
    _bb_device,
    _bb_device_use,
    _bb_implantable_device,  # Issue #4832: US Core implantable Devices (UDI) of an operation's implants
    _bb_hai_conditions,
    _bb_document_references,  # Task 10: DocumentReference from record.documents (free_text, §2.2)
    _bb_compositions,  # Task 9: Composition (section-structured H&P / Discharge)
    _bb_document_references_checkup,  # P2-13 PR3 sub-PR-E: DocumentReference wrapper for HEALTH_CHECKUP_REPORT  # noqa: E501
    _bb_imaging_report_compositions,  # Issue #818 (N-4): section-structured 画像検査報告書 per RadiologyReport
]


# Import-time contract (Issue #558): every registry entry MUST use the `_bb_`
# prefix. `_build_X` is reserved for single-resource helpers (returning a
# `dict`); `_bb_X` marks a bundle-builder (returning `list[dict]`). Mixing the
# two on this list would silently break grep-by-role and let a stray
# single-resource builder slip in without a type error. See
# `modules/output/fhir_r4/README.md` for the full convention.
assert all(cb.__name__.startswith("_bb_") for cb in _BUNDLE_BUILDERS), (
    "Bundle builders must use the _bb_ prefix. Offenders: "
    f"{[cb.__name__ for cb in _BUNDLE_BUILDERS if not cb.__name__.startswith('_bb_')]}. "
    "See modules/output/fhir_r4/README.md."
)


def register_bundle_builder(builder: Callable[[BundleContext], list[dict]]) -> None:
    """Register a FHIR resource builder appended after the built-ins (AD-56).

    Deduplicated by function name (first registration wins), so a second builder with
    the same name — e.g. a re-import of the same module — is not double-registered.

    Enforces the `_bb_` prefix contract (Issue #558) so external registrations
    honour the same convention as the built-in registry above.
    """
    if not builder.__name__.startswith("_bb_"):
        raise ValueError(
            f"Bundle builder {builder.__name__!r} must use the _bb_ prefix. See modules/output/fhir_r4/README.md."
        )
    if builder.__name__ not in {b.__name__ for b in _BUNDLE_BUILDERS}:
        _BUNDLE_BUILDERS.append(builder)


def available_builders() -> list[str]:
    """Names of the registered bundle builders, in execution order (introspection)."""
    return [b.__name__ for b in _BUNDLE_BUILDERS]


def _finalize_resource(resource: dict, country: str, roster_map: dict[str, dict]) -> dict | None:
    """Apply the per-resource finishing passes shared by the facility bundle
    and every patient bundle, in order (Issue #2515).

    Returns the companion Specimen built for a lab Observation (already
    finished), for the caller to emit before the resource, or None.
    """
    # Issue #3203: each pass runs where the country profile applies the FHIR
    # profile it serves (country-profile spec §5), in the order below.
    profile = country_profile(country)
    jp_core = profile.uses("jp_core")
    jp_clins = profile.uses("jp_clins")
    # C3-11..18: JP Core / JP-CLINS profile URLs at the adapter level so
    # every resource type gains conformance declarations without touching
    # each builder; idempotent (skips when meta.profile is populated).
    if jp_core:
        _apply_jp_core_profile(resource)
        # Issue #3836: JP_Specimen_Common's Must Support meta.lastUpdated.
        _populate_specimen_last_updated(resource)
    if jp_clins:
        _apply_jp_clins_profile(resource, country)
    if jp_core:
        # JP Core は Observation.category:first slice に
        # JP_SimpleObservationCategory_CS を、HL7 base Vital Signs
        # profile(bp / heartrate / oxygensat / bodytemp / resprate)は
        # VSCat slice に HL7 category coding を要求する。両方を
        # 満たしつつ display 誤り error(V5 発見 A')も同時に解消
        # する single seam(builders 個別修正回避)。
        _normalize_jp_observation_category(resource)
        # iris4h-ai feedback V4/V5 P2 A: LOINC / SNOMED / HL7
        # terminology / DICOM / FHIR sid など英語 display のみ定義
        # されている「standard CodeSystem」に対し、clinosim が
        # 日本語 display を emit していると HAPI Validator が
        # 「Wrong Display Name」error を出す(~635k 件)。feedback
        # Option 1「display 省略、tx server が英語を補完」を採用し、
        # builders 個別修正の代わりに単一 walker で strip する。
        # CodeableConcept 側の text は保持されるため人間可読性は
        # (text 未設定な Coding-direct field を除いて)維持。
        _strip_japanese_display_on_english_only_systems(resource)
    if jp_clins:
        # PR-I (2026-07-17): populate JP-CLINS MedicationDosage_eCS
        # required fields on MedicationRequest.dosageInstruction[]
        # (extension:periodOfUse + timing.code with the uncoded dummy usage
        # code that satisfies R5020).
        _populate_jp_medication_dosage_ecs_fields(resource)
    if profile.uses("us_core"):
        # Issue #2203: only US output declares US Core; a third country gets
        # base FHIR rather than a foreign profile. Issue #1768 Cluster E T8a:
        # US Core v9 profile URL on every resource type for which US Core
        # publishes a single, unambiguous profile.
        _apply_us_core_profile(resource)
    # PR-D (2026-07-17): Observation.identifier + meta.lastUpdated (JP eCS
    # min=1). Universal — base-FHIR-optional, safe on US output.
    _populate_observation_identifier_and_last_updated(resource, country)
    # Issue #3154: a health-checkup result declaring the report Observation
    # profile keeps only what that profile allows (identifier system,
    # forbidden elements; data in checkup_report_items.yaml).
    _conform_checkup_report_observation(resource, country)
    # #202 (2026-07-17): scrub `Observation.referenceRange[*].extension`
    # (and low/high/component mirrors). LabResult_eCS forbids them (max=0)
    # and the previously-emitted `referenceRangeSource` URL was not
    # registered anywhere in JP-CLINS 1.13.0. Universal — no-op on US output.
    _strip_forbidden_observation_reference_range_extensions(resource)
    # PR-E (2026-07-17): companion Specimen for lab Observations
    # (JP_Observation_LabResult_eCS.specimen min=1); the Observation carries
    # a `specimen` reference pointing at it.
    specimen = None
    if _lab_observation_needs_specimen(resource):
        specimen = _build_companion_specimen(resource, country)
        resource["specimen"] = {"reference": f"Specimen/{specimen['id']}"}
        if jp_core:
            _apply_jp_core_profile(specimen)
            _populate_specimen_last_updated(specimen)
            # SNOMED `display` on Specimen.type is English-only; the JP text
            # stays in `type.text`.
            _strip_japanese_display_on_english_only_systems(specimen)
        if profile.uses("us_core"):
            # Issue #4827: the companion Specimen declares the US Core profile too.
            _apply_us_core_profile(specimen)
        _normalize_dt_fields(specimen, country)
    # PR-G (2026-07-17): JP-CLINS eCS-required fields on Condition /
    # AllergyIntolerance / MedicationRequest. Universal.
    _populate_condition_ai_mr_ecs_fields(resource, country)
    # Issue #1178 + feedback FB-F1: fill Reference.display for Practitioner
    # refs and normalise dateTime / instant TZ in one walk (no-op display
    # fill when roster_map is empty). Runs after every builder and eCS
    # populator so late-added references get the same treatment; see
    # ``datetime_normalize._normalize_dt_and_fill_practitioner_display``.
    _normalize_dt_and_fill_practitioner_display(resource, country, roster_map)
    # Issue #4946: SNOMED CT is required for US generation only; every other country emits the codes of its own
    # code systems or text (locale/<cc>/code_mapping_snomed.yaml). Last, so a coding any pass above added is covered.
    apply_country_snomed_policy(resource, country)
    if specimen is not None:
        apply_country_snomed_policy(specimen, country)
    # Issue #4981: LOINC stays out of the elements a country codes with its own system
    # (locale/<cc>/code_mapping_loinc.yaml).
    apply_country_loinc_policy(resource, country)
    return specimen


def _record_anchors(records: Iterable[tuple[str, dict[str, Any]]], anchors: dict[str, str]) -> Iterator[dict[str, Any]]:
    """Yield each record, filling ``anchors`` with the key of the earliest record of each patient.

    A resource the patient has one of -- their blood type, their allergy, a problem-list entry -- is built in every
    bundle of that patient and kept from the first one written (:func:`write`), so it is recorded at the contact the
    export reaches first. In file order that is whichever record key sorts first, which moves when another record is
    added and rewrites a fact of a day long past (Issue #5281). The earliest record is the contact at which the
    patient was really first seen; ties go to the smaller key.
    """
    from clinosim.modules.output.fhir_r4.conditions.conditions import record_first_start

    earliest: dict[str, tuple[str, str]] = {}
    for key, record in records:
        patient_id = str((record.get("patient") or {}).get("patient_id", ""))
        if patient_id:
            mark = (str(record_first_start(record) or "9999-12-31"), key)
            if patient_id not in earliest or mark < earliest[patient_id]:
                earliest[patient_id] = mark
                anchors[patient_id] = key
        yield record


def _first_seen_by_patient(records: Any) -> dict[str, dict[str, str]]:
    """Per patient, the earliest Encounter start across the patient's records
    under the key ``""`` (Issue #3694), and per chronic condition code the
    earliest start of the records whose patient snapshot carries that code
    (Issue #3826): a disease diagnosed later in the window is first recorded
    then, not at the patient's first visit. A delivered pregnancy ending on
    ``D`` gets the key ``birth:D``: the earliest record start on or after
    ``D``, the first visit at which the birth is history."""
    from datetime import datetime as _dt

    from clinosim.modules.output.fhir_r4.conditions.conditions import _chronic_fields, record_first_start
    from clinosim.modules.output.fhir_r4.conditions.primary_ref import end_stage_aware_codes

    first: dict[str, dict[str, tuple[Any, str]]] = {}
    starts: dict[str, list[tuple[Any, str]]] = {}
    births: dict[str, set[str]] = {}
    for rec in records:
        pid = str((rec.get("patient") or {}).get("patient_id", ""))
        start = record_first_start(rec)
        if not pid or not start:
            continue
        parsed = _dt.fromisoformat(start.replace("Z", "+00:00")).replace(tzinfo=None)
        codes = end_stage_aware_codes(
            [_chronic_fields(c)[0] for c in (rec.get("patient") or {}).get("chronic_conditions") or []]
        )
        seen = first.setdefault(pid, {})
        for key in ["", *(c for c in codes if c)]:
            if key not in seen or parsed < seen[key][0]:
                seen[key] = (parsed, start)
        starts.setdefault(pid, []).append((parsed, start))
        for period in (rec.get("patient") or {}).get("state_periods") or []:
            if (
                period.get("state_type") == "pregnancy"
                and period.get("outcome") == "delivered"
                and period.get("end_date")
            ):
                births.setdefault(pid, set()).add(str(period["end_date"])[:10])
    for pid, ends in births.items():
        for end in ends:
            after = [s for s in starts[pid] if s[0].date().isoformat() >= end]
            if after:
                first[pid][f"birth:{end}"] = min(after)
    return {pid: {key: v[1] for key, v in seen.items()} for pid, seen in first.items()}


def _build_bundle(
    record: dict,
    country: str,
    roster_map: dict[str, dict] | None = None,
    hospital_config: dict | None = None,
    snapshot_date: str | None = None,
    snapshot_drop_counter: dict[str, int] | None = None,
    rx_closures: dict[tuple[str, int], dict] | None = None,
    first_seen: dict[str, str] | None = None,
    directive_facts: DirectiveFacts | None = None,
) -> dict:
    """Build a FHIR R4 Bundle from a CIF patient record by running the builder registry."""
    if roster_map is None:
        roster_map = {}
    if hospital_config is None:
        hospital_config = {}
    patient_data = record.get("patient", {})
    dx = record.get("clinical_diagnosis", {})
    encounters = record.get("encounters") or []
    # seed=400 verification finding: record.deceased was set by
    # `_evaluate_mortality` in the inpatient simulator (74 expired IMP
    # encounters at seed=400 v2) but never propagated to `patient_data`, so
    # `_build_patient` always emitted `deceasedBoolean=False`. Copy the flag
    # + death timestamp into patient_data so the FHIR Patient carries a
    # `deceasedDateTime` matching the Encounter.dischargeDisposition="expired".
    _record_deceased = get_attr_or_key(record, "deceased", False)
    if _record_deceased and not patient_data.get("date_of_death") and not patient_data.get("dod"):
        _dod = None
        for _enc in encounters:
            _dis = get_attr_or_key(_enc, "discharge_datetime")
            if _dis:
                _dod = _dis
                break
        if _dod:
            # Issue #2984: the discharge is the time of death; the date
            # part is the death date the after-death gate compares.
            patient_data = dict(patient_data)
            patient_data["death_datetime"] = str(_dod)
            patient_data["date_of_death"] = str(_dod)[:10]
    ctx = BundleContext(
        record=record,
        country=country,
        roster_map=roster_map,
        hospital_config=hospital_config,
        patient_data=patient_data,
        patient_id=patient_data.get("patient_id", "unknown"),
        is_readmission=record.get("is_readmission", False),
        prior_encounter_id=record.get("prior_encounter_id"),
        primary_dx_code=dx.get("discharge_diagnosis_code") or dx.get("admission_diagnosis_code", ""),
        admit_dx_code=dx.get("admission_diagnosis_code", ""),
        admit_dx_system=dx.get("admission_diagnosis_system", "icd-10-cm"),
        # CY7-05 (structural fix): CIFPatientRecord contract — primary
        # (IMP) encounter is always at encounters[0]; synthesized ED
        # encounter (when present) is appended at [1].
        primary_enc_id=encounters[0].get("encounter_id", "") if encounters else "",
        patient_sex=patient_data.get("sex", ""),
        snapshot_date=snapshot_date,
        rx_closures=rx_closures or {},
        first_seen=first_seen or {},
        directive_facts=directive_facts,
        # Issue #4192: the encounter attribution is decided once per record,
        # before any builder runs.
        encounter_attribution=EncounterAttribution.of_record(record),
    )

    entries: list[dict] = []
    # Issue #925: the Composition builders populate `section.entry[]` by
    # looking up the current encounter in an `encounter_id → resourceType
    # → [Reference]` index built from the entries already accumulated by
    # earlier builders. The index is refreshed once, immediately before
    # the first Composition builder runs — subsequent Composition
    # builders (imaging report) reuse the same view. Refreshing here
    # (rather than on every builder) keeps the index O(N_entries), not
    # O(N_entries * N_builders).
    _composition_builder_names = {"_bb_compositions", "_bb_imaging_report_compositions"}
    for builder in _BUNDLE_BUILDERS:
        if builder.__name__ in _composition_builder_names and ctx.encounter_resource_index is None:
            ctx.encounter_resource_index = _build_encounter_resource_index(
                entries, home_medication_ids=home_medication_request_ids(record.get("orders") or [])
            )
        # Issue #1217: populate the post-dedup MR id set right before the
        # MA builder runs so it can gate `MedicationAdministration.request
        # .reference` on the actual emitted MR surface (not the pre-dedup
        # order set). Dedup helpers drop byte-identical + same-class MRs,
        # so a raw order-based gate lets 357 dangling refs slip through
        # in p=10k (audit finding #B).
        if builder.__name__ == "_bb_medication_admins" and ctx.emitted_mr_ids is None:
            ctx.emitted_mr_ids = {
                _e.get("resource", {}).get("id", "")
                for _e in entries
                if isinstance(_e, dict) and _e.get("resource", {}).get("resourceType") == "MedicationRequest"
            }
            ctx.emitted_mr_ids.discard("")
        for resource in builder(ctx):
            specimen = _finalize_resource(resource, country, roster_map)
            if specimen is not None:
                entries.append(entry(specimen))
            # Issue #3672 / #4193 / #4234: a resource of the ED phase of a
            # via-ED admission is on the ``-ED`` bridge Encounter; its builder
            # sets that encounter (and an order's ED requester) from
            # ``ctx.encounter_attribution`` before the display fill above.
            entries.append(entry(resource))

    # Issue #3690: the MAR category follows the final Encounter class.
    align_ma_category_with_encounters(entries)
    # Issue #3692: JP_eCS_Department names the department of the referenced
    # Encounter; needs the final Encounter refs (after the ED routing above).
    fill_ecs_department_from_encounters(entries, country)

    # Issue #926 (2026-08-29): after-death event gate. At v0.5.0 (p=10000)
    # 1,869 clinical events were emitted with a timestamp after the
    # subject Patient's deceasedDateTime — 1,859 of them for a single
    # patient (a full 12-day inpatient episode 7 months post-mortem),
    # plus 9 post-mortem Immunizations and one Procedure. The immunization
    # scheduler was patched at source (immunization/enricher._as_of caps
    # `as_of` at date_of_death), but the giant-case root cause is in a
    # slow / rare path the p=1000 regression cannot see, so this filter
    # is the belt-and-braces gate: no bundle entry survives if its own
    # timestamp is after the patient's death, regardless of what the
    # generator did. Runs per-record so the patient's own
    # deceasedDateTime is the local ceiling; the Patient resource itself
    # (deceasedDateTime is the death event) and administrative post-mortem
    # resources without any date field are kept unchanged.
    # Issue #2984: the gate compares the death DATE even when the time of
    # death is known — results of specimens drawn before death are issued
    # after it (``Observation.issued``) and stay in the record.
    _pat_dod_str = patient_data.get("date_of_death") or patient_data.get("dod")
    if _pat_dod_str:
        entries = _drop_entries_after_death(
            entries,
            str(_pat_dod_str)[:10],
            lang_for(country),
            country,
            death_iso=to_fhir_deceased_datetime(patient_data.get("death_datetime"), country) or None,
        )

    # Issue #945 (2026-08-30): post-snapshot event gate. Universal
    # bundle-finalize filter mirroring #928 death filter — for inpatients
    # whose admission is still open at CIF `snapshot_date`, the generator
    # pre-emits planned future events (nursing notes, vitals, MAR,
    # imaging, DR, MR, Composition) with `effectiveDateTime` / `date` /
    # `started` values AFTER snapshot. v0.5.0 p=10000 counted 4,798 such
    # entries across 7 resource types (furthest 2026-09-25, 28 days past
    # snapshot 2026-08-28). Single central cutoff at bundle finalize is
    # the principled fix — same shape as #928 death gate. Dimensional
    # resources (Patient, Encounter, Coverage, CareTeam, Practitioner,
    # PractitionerRole, Organization, Location, Endpoint, Device,
    # Medication) are always kept: Encounter.period.end and
    # Coverage.period.end for open admissions legitimately extend past
    # snapshot; only CHILD event resources are gated. Runs after emit;
    # RNG-shape neutral (no draws). Falls back to a no-op when
    # `snapshot_date` is absent (test fixtures / legacy CIF without
    # metadata).
    if ctx.snapshot_date:
        # Session-98 F10: reconcile Encounter status/period with snapshot.
        # Pre-fix, an Encounter whose CIF-side `discharge_datetime` fell
        # AFTER snapshot was emitted with `status="finished"` +
        # `period.end` past the cutoff — while the downstream discharge
        # summary Composition (and any post-snapshot MedAdmin / lab /
        # nursing / death cert) was dropped by `_drop_entries_after_
        # snapshot`. Consumers saw a "completed" admission with no
        # discharge summary — semantically inconsistent (JP p=10000
        # seed=500: 3 IMPs, 2 with post-snapshot deceased patients
        # missing death cert). Truncate the Encounter to snapshot state:
        # at snapshot time the patient is STILL admitted, so status
        # reverts to "in-progress" and period.end / length / status-
        # History-past-snapshot are cleared.
        entries = _reconcile_encounters_at_snapshot(entries, ctx.snapshot_date, ctx.patient_id)
        entries = _reconcile_conditions_at_snapshot(entries, ctx.snapshot_date, lang_for(country), ctx.patient_id)
        entries, _snap_dropped, _snap_scrubbed = _drop_entries_after_snapshot(
            entries, ctx.snapshot_date, ctx.patient_id
        )
        if _snap_dropped and snapshot_drop_counter is not None:
            for _rt, _cnt in _snap_dropped.items():
                snapshot_drop_counter[_rt] = snapshot_drop_counter.get(_rt, 0) + _cnt
        # Issue #945 follow-up: aggregate the reference-scrub count on
        # the same counter dict under a sentinel key so the maintainer
        # log at export end can report "scrubbed N references" alongside
        # the per-type drop breakdown, without needing a second plumbed
        # counter. The sentinel key starts with "__" so a downstream
        # iterator that skips leading-underscore keys naturally ignores
        # it; the export-end log iterates by explicit key access.
        if _snap_scrubbed and snapshot_drop_counter is not None:
            snapshot_drop_counter["__scrubbed_refs__"] = (
                snapshot_drop_counter.get("__scrubbed_refs__", 0) + _snap_scrubbed
            )

    # Issue #4833: US Core MedicationDispense (the pharmacy fills of the take-home
    # prescriptions that survived the gates above) and the patient-reported adherence
    # of the renewed ones; pure derivation from the entries, no RNG.
    if country_profile(country).uses("us_core"):
        for dispense in build_medication_dispense_resources(
            entries,
            country=country,
            snapshot_date=ctx.snapshot_date,
            death_date=str(_pat_dod_str)[:10] if _pat_dod_str else None,
            patient_key=ctx.patient_id,
        ):
            entries.append(entry(dispense))

    # Issue #4828: US Core Provenance (author, author role, author time, author
    # organization) for the resources that survived the gates above, so it never
    # names a dropped resource. Pure derivation from the entries; no RNG.
    if country_profile(country).uses("us_core"):
        from clinosim.modules.output.fhir_r4.conditions.conditions import record_first_start

        first_contact = ctx.first_seen.get("") or record_first_start(record) or None
        for provenance in build_provenance_resources(
            entries,
            country=country,
            roster_map=roster_map,
            snapshot_date=ctx.snapshot_date,
            first_contact=first_contact,
            patient_key=ctx.patient_id,
        ):
            entries.append(entry(provenance))

    return {
        "resourceType": "Bundle",
        "id": str(uuid.uuid4()),
        "type": "collection",
        "entry": entries,
    }


def _reconcile_encounters_at_snapshot(entries: list[dict], snapshot_iso: str, patient_id: str = "") -> list[dict]:
    """Truncate Encounter.status + period.end for admissions crossing snapshot.

    Session-98 F10 fix. Called before `_drop_entries_after_snapshot`.
    For every Encounter whose ``period.end > snapshot`` (both dates
    compared at day precision, mirroring the drop-filter):

      * ``status`` reverts to ``"in-progress"`` — at snapshot the
        patient is still admitted.
      * ``period.end`` and ``length`` are removed — end date isn't
        known as of snapshot.
      * ``hospitalization.dischargeDisposition`` is removed — the
        destination or outcome of a stay that has not ended is not known
        either (Issue #3760).
      * ``statusHistory`` entries whose ``period.start > snapshot`` are
        stripped and any surviving entry's ``period.end`` past snapshot
        is cleared, so the audit trail reflects the snapshot view.

    This runs on the entry list in-place. Encounter is a dimensional
    resource that survives ``_drop_entries_after_snapshot``; the
    reconciliation just corrects its shape so downstream Composition /
    death-cert drops don't leave a "completed but no discharge summary"
    inconsistency.
    """
    for e in entries:
        if not isinstance(e, dict):
            continue
        res = e.get("resource") or {}
        if res.get("resourceType") != "Encounter":
            continue
        per = res.get("period") or {}
        end = per.get("end")
        if not isinstance(end, str) or end[:10] <= snapshot_iso:
            continue
        report(patient_id, end)
        res["status"] = "in-progress"
        per.pop("end", None)
        res.pop("length", None)
        _hosp = res.get("hospitalization")
        if isinstance(_hosp, dict):
            _hosp.pop("dischargeDisposition", None)
            if not _hosp:
                res.pop("hospitalization")
        sh = res.get("statusHistory")
        if isinstance(sh, list):
            kept: list[dict] = []
            for sh_entry in sh:
                if not isinstance(sh_entry, dict):
                    kept.append(sh_entry)
                    continue
                sh_per = sh_entry.get("period") or {}
                sh_start = sh_per.get("start", "")
                if isinstance(sh_start, str) and sh_start[:10] > snapshot_iso:
                    continue  # future status transition not observed yet
                sh_end = sh_per.get("end")
                if isinstance(sh_end, str) and sh_end[:10] > snapshot_iso:
                    sh_per.pop("end", None)
                kept.append(sh_entry)
            if len(kept) != len(sh):
                res["statusHistory"] = kept
    return entries


def _reconcile_conditions_at_snapshot(
    entries: list[dict], snapshot_iso: str, lang: str, patient_id: str = ""
) -> list[dict]:
    """Show a Condition that abates after the snapshot as it stood at the snapshot.

    Issue #4477. A Condition's ``abatementDateTime`` is the end of the
    diagnosis (an encounter diagnosis abates at the discharge), not an event
    of its own. For a stay still open at the snapshot that end lies in the
    future: at the snapshot the diagnosis has not abated, so the Condition
    is ``active`` with no ``abatementDateTime``, like the Encounter that
    :func:`_reconcile_encounters_at_snapshot` reverts to ``in-progress``.
    Without this, ``_drop_entries_after_snapshot`` read the future end as a
    future event and dropped the whole Condition, leaving the stay's
    ClinicalImpression ``problem`` (and Encounter ``diagnosis``) pointing at
    a diagnosis the export no longer held. A Condition whose onset or
    recording is after the snapshot is still dropped by that filter.
    Runs in place; called before ``_drop_entries_after_snapshot``.
    """
    for e in entries:
        res = e.get("resource") if isinstance(e, dict) else None
        if not isinstance(res, dict) or res.get("resourceType") != "Condition":
            continue
        end = res.get("abatementDateTime")
        if not isinstance(end, str) or end[:10] <= snapshot_iso:
            continue
        report(patient_id, end)
        res.pop("abatementDateTime")
        res["clinicalStatus"] = dual_slot_concept("hl7-condition-clinical", "active", lang)
    return entries


# Patient + purely dimensional resources are unconditionally kept
# regardless of any date field they carry. Patient's ``deceasedDateTime``
# IS the death event; the others (Practitioner / Organization / Location
# / Device / Medication / Endpoint / PractitionerRole) carry no gating
# dateTime today but are listed for defense-in-depth.
_AFTER_DEATH_ALLOWED_RESOURCE_TYPES = frozenset(
    {
        "Patient",
        "Practitioner",
        "PractitionerRole",
        "Organization",
        "Location",
        "Endpoint",
        "Device",
        "Medication",
    }
)

# Issue #1219 (2026-09-10, JP p=10000 audit): lifecycle resources whose
# ``period.end`` legitimately extends past ``date_of_death`` for an
# in-hospital death. Encounter.period.end is the hospital's body-out
# timestamp (discharge_datetime), Coverage.period.end tracks insurance-
# card validity (Issue #944 already flips ``status`` when it passes
# snapshot), CareTeam.period mirrors the encounter's caregiving window.
# For these resources the ``period.start`` is the correct gate: emit
# when the resource STARTED at or before dod; drop only when it starts
# after dod (impossible for real clinical data — indicates fabrication).
#
# Concrete failure this guards: 5 IMP encounters in p=10k where the
# patient died before the ``discharge_datetime``. The universal
# `_dt_fields` gate saw ``period.end`` after dod and dropped the whole
# Encounter, while its per-timestamp children (Composition / DR / SR /
# MR / MA / Procedure / DocRef / ClinImp with per-event timestamps
# ≤ dod) survived → 41 dangling child-to-Encounter references. The
# synth-ED bridge always survived (its period.end = IMP admission,
# before dod), producing the asymmetric "bridge present, IMP dropped"
# shape observed in audit. This new gate keeps the earlier invariant
# (an Encounter that STARTS after death is bogus data → still dropped;
# see ``test_drops_encounter_starting_after_death``).
_AFTER_DEATH_START_GATED_RESOURCE_TYPES = frozenset({"Encounter", "Coverage", "CareTeam"})


def _dt_fields(resource: dict):
    """Yield every ISO datetime string on a FHIR resource that gates 'is this event after death?'."""
    for k in (
        "effectiveDateTime",
        "issued",
        "authoredOn",
        "authored",  # QuestionnaireResponse (Issue #4831)
        "occurrenceDateTime",
        "recorded",
        # Condition / AllergyIntolerance / Immunization use `recordedDate`
        # (not the shorter `recorded`). Missing this field caused Encounter
        # for a post-mortem CIF record to be dropped while the sibling
        # Condition and AllergyIntolerance survived with dangling
        # `.encounter` refs (Issue #926 follow-up: symmetric field coverage).
        "recordedDate",
        # Condition uses onsetDateTime / abatementDateTime as its primary
        # event timestamps; without them a Condition emitted post-mortem
        # slips past the gate and leaves dangling refs to a dropped Encounter.
        "onsetDateTime",
        "abatementDateTime",
        "collectedDateTime",
        "date",
        "performedDateTime",
        "started",
    ):
        v = resource.get(k)
        if isinstance(v, str):
            yield v
    for pkey in ("period", "effectivePeriod", "performedPeriod", "occurrencePeriod"):
        p = resource.get(pkey)
        if isinstance(p, dict):
            for k in ("start", "end"):
                v = p.get(k)
                if isinstance(v, str):
                    yield v


# Issue #945: dimensional resources whose timestamps can legitimately
# extend past `snapshot_date`. Encounter.period.end (open admission) and
# Coverage.period.end (active insurance card) intentionally reach beyond
# the cutoff — the #944 fix already flips Coverage.status to reflect
# this. CareTeam.period tracks the caregiving window and mirrors the
# encounter. Practitioner / PractitionerRole / Organization / Location /
# Endpoint / Device / Medication carry no gating timestamp fields but are
# listed for defense-in-depth against future emitter changes. Patient is
# kept for parity with #928 (its `deceasedDateTime` / birthDate must
# survive any date-based gate).
_POST_SNAPSHOT_ALLOWED_RESOURCE_TYPES = frozenset(
    {
        "Patient",
        "Encounter",
        "Coverage",
        "CareTeam",
        "Practitioner",
        "PractitionerRole",
        "Organization",
        "Location",
        "Endpoint",
        "Device",
        "Medication",
    }
)


def _snapshot_ts_iter(resource: dict):
    """Yield timestamps used to gate 'is this event after snapshot?'.

    Uses only ``Period.start`` for period fields (an event that STARTED
    before snapshot is a real historical event whose projected end may
    legitimately extend into future — see MedicationAdministration
    effectivePeriod on ongoing infusions). Also walks
    ``DocumentReference.context.period.start`` because ``date`` may
    legitimately trail the encounter window.
    """
    for k in (
        "effectiveDateTime",
        "issued",
        "authoredOn",
        "authored",  # QuestionnaireResponse (Issue #4831)
        "occurrenceDateTime",
        "recorded",
        # Symmetric with `_dt_fields` — Condition / AllergyIntolerance /
        # Immunization use `recordedDate` (not `recorded`), and Condition
        # additionally uses `onsetDateTime` / `abatementDateTime`.
        # Missing these left orphan-reference-generating events unchecked.
        "recordedDate",
        "onsetDateTime",
        "abatementDateTime",
        "collectedDateTime",
        "date",
        "performedDateTime",
        "started",
    ):
        v = resource.get(k)
        if isinstance(v, str):
            yield v
    # Issue #1273: Specimen puts its collection timestamp one level deeper
    # at `Specimen.collection.collectedDateTime` (or
    # `.collection.collectedPeriod.start` — Period.start policy per this
    # function's docstring). The top-level walk above misses it, so a
    # past-snapshot Specimen silently survived the filter while sibling
    # ServiceRequest / DiagnosticReport / Procedure (top-level timestamp
    # fields) were dropped — a #1252 N6b metabolic-screen orphan showed
    # up on JP s=352 p=10k when the newborn's LOS extended past the sim
    # window. This nested walk is deliberately scoped to Specimen (the
    # only R4 resource with a nested date-of-event) — a generic recursive
    # dict walk would over-filter (see the docstring's note on Period
    # .start policy vs. the projected-end policy for ongoing infusions).
    coll = resource.get("collection")
    if isinstance(coll, dict):
        v = coll.get("collectedDateTime")
        if isinstance(v, str):
            yield v
        per = coll.get("collectedPeriod")
        if isinstance(per, dict):
            v = per.get("start")
            if isinstance(v, str):
                yield v
    for pkey in ("period", "effectivePeriod", "performedPeriod", "occurrencePeriod"):
        p = resource.get(pkey)
        if isinstance(p, dict):
            s = p.get("start")
            if isinstance(s, str):
                yield s
    # DocumentReference.context.period.start (the encounter window the
    # document belongs to). The reproduction script in Issue #945 walks
    # this exact field.
    context = resource.get("context")
    if isinstance(context, dict):
        p = context.get("period")
        if isinstance(p, dict):
            s = p.get("start")
            if isinstance(s, str):
                yield s


# Issue #945 (follow-up): fields on SURVIVING resources that carry
# References to potentially-dropped entries. When a snapshot-gated
# resource is removed, every reference pointing at its id must be
# scrubbed off the survivors or `reference_integrity` will FAIL with
# "dangling reference" for e.g. ``Observation/lab-…`` still cited by a
# ``DiagnosticReport.result[]`` entry. Two shapes:
#
#  1. ``_SCRUB_LIST_REF_FIELDS_BY_TYPE`` — a list of References; we drop
#     the offending items, keep the container even if it becomes empty
#     (structural minimum-cardinality validation is a separate concern
#     handled by profile validators, not this filter).
#  2. ``_CASCADE_SINGLE_REF_BY_TYPE`` — a single Reference whose target
#     is required for the resource to make sense; if the referent is
#     dropped, the parent is dropped as well and its id is added to the
#     drop set so a subsequent pass can scrub any references to IT.
#
# Nested Reference lists (``Composition.section[*].entry[]`` and its
# recursive ``section[*].section[…]``, ``DocumentReference.context.related[]``)
# are handled by dedicated walkers below.
_SCRUB_LIST_REF_FIELDS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "DiagnosticReport": ("result",),
    "Observation": ("hasMember", "derivedFrom"),
    # Issue #1235: MR/MA/Procedure also carry `reasonReference` list to
    # Condition. In-hospital-death case (Issue #1219) can drop the target
    # Condition (per-event recordedDate > dod), leaving dangling refs on
    # surviving parent resources. Symmetric with the Encounter scrub below.
    "MedicationRequest": ("basedOn", "reasonReference"),
    "MedicationAdministration": ("reasonReference",),
    "ServiceRequest": ("basedOn",),
    "Procedure": ("report", "reasonReference"),
    # Issue #1231: Encounter.reasonReference[] — list of Reference to
    # Condition / Observation. In-hospital-death case (Issue #1219) keeps
    # the Encounter (start-gated allowlist) but its per-event referents
    # may drop via `_dt_fields` gate, leaving dangling refs. Symmetric
    # scrub with the diagnosis[] walker below.
    "Encounter": ("reasonReference",),
    # Issue #4477: the problem a ClinicalImpression assesses is a Condition;
    # one dropped at the cutoff leaves the impression without that item.
    "ClinicalImpression": ("problem",),
}
_CASCADE_SINGLE_REF_BY_TYPE: dict[str, str] = {
    # Dropping the referenced MedicationRequest orphans the
    # MedicationAdministration (``.request`` is 1..1 in R4). Cascade the
    # drop so the MAR does not dangle.
    "MedicationAdministration": "request",
}


def _scrub_section_entries_recursive(section: dict, dropped_ids: set[str]) -> int:
    """Walk ``Composition.section[*].entry[]`` (recursively through
    nested ``section``) and drop Reference items pointing at
    ``dropped_ids``. Returns the count of references removed."""
    scrubbed = 0
    entry_list = section.get("entry")
    if isinstance(entry_list, list):
        new_list: list = []
        for item in entry_list:
            if isinstance(item, dict):
                tgt = item.get("reference")
                if isinstance(tgt, str) and tgt in dropped_ids:
                    scrubbed += 1
                    continue
            new_list.append(item)
        if len(new_list) != len(entry_list):
            section["entry"] = new_list
    for sub in section.get("section", []) or []:
        if isinstance(sub, dict):
            scrubbed += _scrub_section_entries_recursive(sub, dropped_ids)
    return scrubbed


def _scrub_refs_one_pass(entries: list[dict], dropped_ids: set[str]) -> tuple[list[dict], int, set[str]]:
    """One scrubber pass over surviving entries.

    Returns ``(kept, scrubbed_ref_count, cascade_dropped_ids)`` where
    ``cascade_dropped_ids`` is the set of ``"Type/id"`` strings for
    resources dropped in this pass because a required single Reference
    pointed at an already-dropped id. Fixed-point iteration is the
    caller's responsibility.
    """
    scrubbed = 0
    cascade_dropped: set[str] = set()
    new_kept: list[dict] = []
    for e in entries:
        res = e.get("resource", {}) if isinstance(e, dict) else {}
        rtype = res.get("resourceType", "")
        rid = res.get("id", "")
        # (1) Cascade drop: single Reference whose target is dropped ⇒
        # parent resource is orphaned and dropped as well.
        cascade_field = _CASCADE_SINGLE_REF_BY_TYPE.get(rtype)
        if cascade_field:
            ref = res.get(cascade_field)
            if isinstance(ref, dict):
                tgt = ref.get("reference")
                if isinstance(tgt, str) and tgt in dropped_ids:
                    if rid:
                        cascade_dropped.add(f"{rtype}/{rid}")
                    continue
        # (2) List-of-Reference fields on this resource type.
        for field in _SCRUB_LIST_REF_FIELDS_BY_TYPE.get(rtype, ()):
            lst = res.get(field)
            if isinstance(lst, list):
                new_list: list = []
                for item in lst:
                    if isinstance(item, dict):
                        tgt = item.get("reference")
                        if isinstance(tgt, str) and tgt in dropped_ids:
                            scrubbed += 1
                            continue
                    new_list.append(item)
                if len(new_list) != len(lst):
                    res[field] = new_list
        # (3) Composition sections (recursive).
        if rtype == "Composition":
            for section in res.get("section", []) or []:
                if isinstance(section, dict):
                    scrubbed += _scrub_section_entries_recursive(section, dropped_ids)
        # (4a) Encounter.diagnosis[*].condition.reference — nested single
        # Reference inside a BackboneElement list (Issue #1231, S105 final
        # audit residual). Structure:
        #   Encounter.diagnosis: [{"condition": {"reference": "Condition/..."},
        #                          "use": {...}, "rank": int}, ...]
        # Drop the whole diagnosis[] entry when its condition target is
        # dropped — the entry loses meaning without a resolvable ref, and
        # Encounter.diagnosis is 0..* (empty list is spec-clean).
        if rtype == "Encounter":
            diags = res.get("diagnosis")
            if isinstance(diags, list):
                new_diags: list = []
                for d in diags:
                    if isinstance(d, dict):
                        cond = d.get("condition")
                        if isinstance(cond, dict):
                            tgt = cond.get("reference")
                            if isinstance(tgt, str) and tgt in dropped_ids:
                                scrubbed += 1
                                continue
                    new_diags.append(d)
                if len(new_diags) != len(diags):
                    res["diagnosis"] = new_diags
        # (4b) DocumentReference.context.related[]
        if rtype == "DocumentReference":
            context = res.get("context")
            if isinstance(context, dict):
                related = context.get("related")
                if isinstance(related, list):
                    new_list = []
                    for item in related:
                        if isinstance(item, dict):
                            tgt = item.get("reference")
                            if isinstance(tgt, str) and tgt in dropped_ids:
                                scrubbed += 1
                                continue
                        new_list.append(item)
                    if len(new_list) != len(related):
                        context["related"] = new_list
        new_kept.append(e)
    return new_kept, scrubbed, cascade_dropped


def _drop_entries_after_snapshot(
    entries: list[dict], snapshot_iso: str, patient_id: str = ""
) -> tuple[list[dict], dict[str, int], int]:
    """Filter out bundle entries whose timestamp is after the CIF snapshot_date.

    Issue #945: universal event-cutoff gate applied at bundle-finalize.
    Mirrors the #928 death filter. Compares only the calendar-date prefix
    (``YYYY-MM-DD``) so same-day activity survives (inclusive on
    snapshot). Dimensional resource types listed in
    :data:`_POST_SNAPSHOT_ALLOWED_RESOURCE_TYPES` bypass the filter.

    Issue #945 follow-up (CI shard 2/3 fail on ``test_eval_preset_end_to_end
    [us-100]`` → 51 dangling references): the first-pass drop leaves
    references to the removed ids on surviving parent resources
    (``DiagnosticReport.result[]``, ``Composition.section[*].entry[]``,
    ``Observation.hasMember/derivedFrom[]``, ``MedicationAdministration
    .request`` (cascade), ``MedicationRequest/ServiceRequest.basedOn[]``,
    ``Procedure.report[]``, ``DocumentReference.context.related[]``),
    breaking ``reference_integrity``. A second-pass scrubber walks every
    survivor and removes Reference items whose target is in the drop
    set; a MedicationAdministration whose ``.request`` points at a
    dropped MedicationRequest cascade-drops (and joins the drop set so
    the next iteration scrubs any references to IT). Bounded at 3
    passes; convergence is expected in ≤ 2 in practice because the
    generator only emits MedAdmin→MR one hop deep.

    Returns ``(kept_entries, {resource_type: drop_count},
    scrubbed_ref_count)`` where ``drop_count`` includes cascade drops
    (so the maintainer log reports the true final tally) and
    ``scrubbed_ref_count`` is the total number of dangling Reference
    items removed from survivors.
    """
    kept: list[dict] = []
    dropped: dict[str, int] = {}
    dropped_ids: set[str] = set()
    for e in entries:
        res = e.get("resource", {}) if isinstance(e, dict) else {}
        rtype = res.get("resourceType", "")
        rid = res.get("id", "")
        if rtype in _POST_SNAPSHOT_ALLOWED_RESOURCE_TYPES:
            kept.append(e)
            continue
        later = [v for v in _snapshot_ts_iter(res) if v[:10] > snapshot_iso]
        if later:
            report(patient_id, min(later))
            dropped[rtype] = dropped.get(rtype, 0) + 1
            if rid:
                dropped_ids.add(f"{rtype}/{rid}")
        else:
            kept.append(e)
    # Second-pass reference scrubber — fixed-point iteration bounded at
    # 3 passes. Each pass may cascade-drop resources whose single required
    # Reference points at an already-dropped id (MedAdmin.request → MR);
    # those cascade drops join the drop set so the next pass scrubs any
    # references to them. Log-and-continue if not converged (unlikely in
    # practice: the generator's Reference topology is shallow).
    total_scrubbed = 0
    for _ in range(3):
        kept, scrubbed_this_pass, cascade_dropped = _scrub_refs_one_pass(kept, dropped_ids)
        total_scrubbed += scrubbed_this_pass
        if not cascade_dropped:
            break
        for cid in cascade_dropped:
            ctype = cid.split("/", 1)[0]
            dropped[ctype] = dropped.get(ctype, 0) + 1
            dropped_ids.add(cid)
    return kept, dropped, total_scrubbed


def _clip_period_to_death(period: dict, death_end: str, dod_iso: str) -> bool:
    """Clip a ``period`` that ends after the death date to ``death_end`` (a full dateTime).

    Returns True when the period ended after the death date (Issue #3633).
    """
    end = period.get("end", "")
    if isinstance(end, str) and end and end[:10] > dod_iso:
        period["end"] = death_end
        return True
    return False


def _clip_encounter_history_to_death(res: dict, death_end: str, dod_iso: str) -> None:
    """Clip ``classHistory`` and ``location`` periods of an Encounter to the death.

    An entry that starts after the death date is dropped; one that ends after it
    ends at the death (Issue #3633: the Encounter's ``period`` and its history
    must tell one story).
    """
    for key in ("classHistory", "location"):
        items = res.get(key)
        if not isinstance(items, list):
            continue
        kept_items = []
        for item in items:
            per = item.get("period") if isinstance(item, dict) else None
            if isinstance(per, dict):
                start = per.get("start", "")
                if isinstance(start, str) and start and start[:10] > dod_iso:
                    continue
                _clip_period_to_death(per, death_end, dod_iso)
            kept_items.append(item)
        res[key] = kept_items


def _drop_entries_after_death(
    entries: list[dict], dod_iso: str, lang: str, country: str, death_iso: str | None = None
) -> list[dict]:
    """Filter out bundle entries whose timestamp is after the patient's date of death.

    Issue #926: universal safety gate applied per-record in `_build_bundle`.
    Compares only the calendar-date prefix (``YYYY-MM-DD``) so same-day
    activity (final labs, terminal medication administration, death
    certificate) survives.

    Issue #1218 (2026-09-10, JP p=10000 audit): first-pass drop leaves
    references to the removed ids on surviving parent resources
    (``Composition.section[*].entry[]``, ``DiagnosticReport.result[]``,
    ``Observation.hasMember/derivedFrom[]``, ``MedicationAdministration
    .request`` cascade, etc.), producing 1,866 dangling
    ``Composition.section.entry -> Observation/…`` refs (vs/news2/lab/
    gcs Observations recorded up until discharge, dropped when
    effectiveDateTime > dod, while the enclosing Composition's ``.date``
    was ≤ dod and survived). Fixed by mirroring the
    ``_drop_entries_after_snapshot`` reference-scrubber pass on
    survivors — same helper (`_scrub_refs_one_pass`), same 3-pass
    fixed-point bound.
    """
    kept: list[dict] = []
    dropped_ids: set[str] = set()
    # Issue #3633: a clipped Encounter end stays a full dateTime — the time of
    # death when known, otherwise the end of the death day (as the Patient's
    # deceasedDateTime does).
    death_end = to_fhir_deceased_datetime(death_iso or dod_iso, country)
    for e in entries:
        res = e.get("resource", {}) if isinstance(e, dict) else {}
        rtype = res.get("resourceType", "")
        rid = res.get("id", "")
        if rtype in _AFTER_DEATH_ALLOWED_RESOURCE_TYPES:
            kept.append(e)
            continue
        if rtype in _AFTER_DEATH_START_GATED_RESOURCE_TYPES:
            # Issue #1219: gate on ``period.start`` only — the lifecycle
            # end (Encounter.discharge, Coverage.card-expiry) legitimately
            # extends past dod for in-hospital deaths. An entry that
            # STARTS after dod is still bogus data and must drop.
            p = res.get("period", {}) or {}
            start = p.get("start", "")
            if isinstance(start, str) and start and start[:10] > dod_iso:
                if rid:
                    dropped_ids.add(f"{rtype}/{rid}")
                continue
            # Issue #1278: reconcile Coverage lifecycle with the DOD.
            # `_derive_coverage_status` (Issue #944) flips status based on
            # snapshot_date vs. period.end, but has no visibility into the
            # patient's death. p=10k s=354 audit found ~92 % of deceased
            # patients keep `period.end` past DOD and 36-60 % keep
            # `status="active"` — real payers cancel enrollment at DOD.
            # Clamp period.end down to DOD when it overshoots, and flip
            # status to "cancelled" (the FHIR R4 value already used for
            # expired FY rows in the same builder).
            if rtype == "Coverage":
                end = p.get("end", "")
                if isinstance(end, str) and end and end[:10] > dod_iso:
                    p["end"] = dod_iso
                    res["period"] = p
                if res.get("status") == "active":
                    res["status"] = "cancelled"
            # Issue #1442: same treatment for Encounter. The pre-1442
            # comment on this gate (#1219) reasoned that an in-hospital
            # death legitimately overshoots dod for `disp=exp`
            # encounters, which is true — but `disp=home` encounters
            # whose LOS-driven discharge date happens to land after the
            # actuarial death date encode a physical contradiction (the
            # patient was discharged home on a day they were already
            # dead). Mirror the Coverage branch: clamp `period.end` down
            # to dod, and flip a non-exp `dischargeDisposition` to `exp`
            # so the resource's active period ends at the death event.
            if rtype == "Encounter":
                if _clip_period_to_death(p, death_end, dod_iso):
                    res["period"] = p
                    hospitalization = res.get("hospitalization") or {}
                    disp = hospitalization.get("dischargeDisposition") or {}
                    coding_list = disp.get("coding") or []
                    disp_code = (coding_list[0] or {}).get("code", "") if coding_list else ""
                    _class = str((res.get("class") or {}).get("code") or "")
                    if disp_code not in discharge_death_codes(_class, country):
                        # Overwrite the disposition to the death-event code: a
                        # death outside the simulated course (Issue #3150: DPC
                        # 7 傷病以外による死亡 for a JP stay, HL7 exp elsewhere).
                        _death = discharge_disposition_concept({}, _class, country, death_other=True)
                        if _death:
                            hospitalization["dischargeDisposition"] = _death
                            res["hospitalization"] = hospitalization
                _clip_encounter_history_to_death(res, death_end, dod_iso)
            kept.append(e)
            continue
        after_death = False
        for v in _dt_fields(res):
            if v[:10] > dod_iso:
                after_death = True
                break
        if after_death:
            if rid:
                dropped_ids.add(f"{rtype}/{rid}")
            continue
        kept.append(e)
    # Issue #1218: second-pass reference scrubber — bounded fixed-point
    # iteration (3 passes), same shape as `_drop_entries_after_snapshot`.
    # Each pass may cascade-drop resources whose single required
    # Reference points at an already-dropped id (MedAdmin.request → MR);
    # those cascade drops join the drop set so the next pass scrubs any
    # references to them.
    for _ in range(3):
        kept, _scrubbed_this_pass, cascade_dropped = _scrub_refs_one_pass(kept, dropped_ids)
        if not cascade_dropped:
            break
        for cid in cascade_dropped:
            dropped_ids.add(cid)
    return kept


# ============================================================
# Resource builders
# ============================================================


# Clinical abbreviations / short names for common conditions.
# Keyed by ICD base code (before "."), with per-language short forms.
# coding[].display keeps the official ICD name; code.text uses these.


# JIS X 0401 prefecture codes

# US state abbreviation to FIPS code (common ones)


# SNOMED specialty codes
