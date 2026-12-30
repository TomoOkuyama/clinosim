"""Clinical axis: cohort baseline + acceptance verification.

Phase 1 surface:
- For each entry in spec.clinical_acceptance (key = lowercase
  hai_type, value = {icd10_code, WBC_delta_p50, CRP_delta_p50}):
    1. Identify the cohort encounters via Condition.ndjson rows
       whose code.coding[].code == icd10_code.
    2. Split observations into cohort (those linked to a cohort
       encounter) and baseline (other inpatient-class encounters).
    3. Compute cohort_p50 - baseline_p50 for WBC and CRP.
    4. Compare against the WBC_delta_p50 / CRP_delta_p50 thresholds.
    5. Fewer than MIN_EVENTS events (encounters with the infection that
       have the analyte) → an INFO finding only: one stay, however many
       results it has, says nothing about the cohort. The silent_no_op
       axis lift-firing proof covers the wiring.
    6. Cohort meets acceptance → PASS; misses → FAIL.

The rate gates (resistance, empty susceptibilities, narrowing) count events
the same way before they warn or fail. An entry without a delta threshold
runs no delta comparison.

Per-event observed-vs-theoretical verification is deferred to Phase 2
(requires CIF state_history walk; the silent_no_op axis already
provides the load-bearing per-event check via lift_firing_proof).
"""

from __future__ import annotations

import statistics

from clinosim.audit.registry import ModuleAuditSpec
from clinosim.audit.types import AuditFinding, AxisResult, Cohort, Severity
from clinosim.codes import get_system_uri
from clinosim.codes.snomed_concepts import NO_GROWTH
from clinosim.locale.icd10_form import mhlw_icd10_code
from clinosim.locale.loader import lab_codes
from clinosim.modules.antibiotic.engine import ABX_ORDER_ID_PREFIX
from clinosim.modules.hai import HAI_EVENT_ID_PREFIX
from clinosim.modules.output.fhir_r4.labs.microbiology import (
    HAI_EVENT_ID_SYSTEM,
    MB_ORG_ID_PREFIX,
)
from clinosim.modules.output.fhir_r4.labs.service_request import (
    LAB_CATEGORY_V2_0074,
    NON_ORDER_DRIVEN_LAB_OBS_ID_PREFIXES,
)
from clinosim.modules.output.fhir_r4.medications.medications import MEDICATION_REQUEST_KEY_SYSTEM

# Cohort-level gates judge a rate or a median over events (encounters with the
# infection), not over their results. Below this many events a gate reports
# that it did not evaluate and raises neither WARN nor FAIL (Issue #4764).
MIN_EVENTS = 5


def _not_evaluated(result: AxisResult, what: str, events: int) -> None:
    """Record that a gate had too few events to judge, without changing the axis status."""
    result.findings.append(
        AuditFinding(
            Severity.INFO,
            f"{what}: {events} event(s), fewer than {MIN_EVENTS}; not evaluated (silent_no_op axis covers the wiring)",
        )
    )


def _medication_request_structural_key(row: dict) -> str:
    """Return the antibiotic MedicationRequest structural key from a FHIR row.

    Issue #349 Phase 1b: antibiotic MR.id is opaque (``mr-{hash}``). The
    original compound key (``req-abx-hai-...-{drug}-{intent}``) is preserved
    in ``identifier[]`` under system ``MEDICATION_REQUEST_KEY_SYSTEM``.
    The narrow-rate gate reads it from there instead of the (opaque) ``id``.

    Returns ``""`` when the identifier is absent (non-antibiotic MRs, or
    resources emitted before Phase 1b was wired) so upstream ``continue``
    logic naturally excludes them.
    """
    for ident in row.get("identifier", []) or []:
        if ident.get("system") == MEDICATION_REQUEST_KEY_SYSTEM:
            return str(ident.get("value") or "")
    return ""


# Canonical SNOMED CT URI (PR3b-3 stage-1 adversarial finding C3): substring
# match against "snomed" silently broke on OID form
# (urn:oid:2.16.840.1.113883.6.96) or uppercase variants — same class as
# PR-90's hai_type case-mismatch silent-no-op. Use canonical equality.
_SNOMED_URI = get_system_uri("snomed-ct")

# Issue #2301: the WBC / CRP codes come from the lab code mapping the
# generator emits, not restated here.
_WBC_CODES = lab_codes("WBC")
_CRP_CODES = lab_codes("CRP")


def _is_wbc(coding: list[dict]) -> bool:
    return any(c.get("code") in _WBC_CODES for c in coding)


def _is_crp(coding: list[dict]) -> bool:
    return any(c.get("code") in _CRP_CODES for c in coding)


def _enc_id(row: dict) -> str:
    ref = (row.get("encounter") or {}).get("reference", "")
    return ref.split("/")[-1] if ref else ""


def _condition_code_set(row: dict) -> set[str]:
    return {c.get("code", "") for c in (row.get("code") or {}).get("coding", [])}


def _is_susceptibility_observation(row: dict) -> tuple[str, str] | None:
    """PR3b-3: if this Observation is an antibiotic susceptibility, return
    (antibiotic_loinc, interpretation_code) else None. Susceptibility
    Observations encode the antibiotic LOINC in code.coding[0].code and the
    S/I/R interpretation in valueCodeableConcept.coding[0].code."""
    codings = (row.get("code") or {}).get("coding", []) or []
    if not codings:
        return None
    abx_loinc = codings[0].get("code", "")
    vcc = row.get("valueCodeableConcept") or {}
    vcc_codings = vcc.get("coding", []) or []
    if not vcc_codings:
        return None
    interp = vcc_codings[0].get("code", "")
    if interp not in ("S", "I", "R"):
        return None
    return (abx_loinc, interp)


def _organism_per_encounter(cohort: Cohort, country: str) -> dict[str, set[str]]:
    """Return {encounter_id: {organism_snomed, ...}} from microbiology Observations.

    Walks Observation.ndjson once, filters to mb-org-* organism observations
    that carry a valueCodeableConcept SNOMED code (growth observations).
    No-growth observations (SNOMED CT 264868006, Issue #2660), non-mb
    Observations, missing encounter refs, and non-SNOMED valueCodeableConcept
    codings are skipped.

    Used by the PR3b-5 D2 empty-rate gate (panel-eligible denominator
    filter via _panel_eligible_organisms). The PR3b-5 D1 R-rate gate uses
    _organism_per_specimen + _hai_specimens for specimen-based per-organism
    attribution that resolves the PR3b-3 encounter-level approximation.
    """
    out: dict[str, set[str]] = {}
    for row in cohort.ndjson(country, "Observation"):
        rid = row.get("id", "")
        if not rid.startswith(MB_ORG_ID_PREFIX):
            continue
        eid = _enc_id(row)
        if not eid:
            continue
        vcc = row.get("valueCodeableConcept") or {}
        codings = vcc.get("coding", []) or []
        for c in codings:
            sys_uri = c.get("system", "") or ""
            if sys_uri == _SNOMED_URI:
                code = c.get("code", "") or ""
                if code and code != NO_GROWTH:  # Issue #2660: a negative culture is coded too
                    out.setdefault(eid, set()).add(code)
    return out


def _panel_eligible_organisms() -> dict[str, set[str]]:
    """Per-hai_type set of organisms with antibiogram entries (panel-eligible).

    Derived from load_hai_antibiogram() keys. Organisms without an antibiogram
    entry (E.faecalis 78065002, C.albicans 53326005, future no-panel additions)
    are automatically excluded — no hard-coded exclusion list. Used by the D2
    empty-rate gate to restrict the denominator to encounters whose culture
    organism actually has a S/I/R panel.
    """
    from clinosim.modules.hai import load_hai_antibiogram  # local: avoids any potential cycle

    abg = load_hai_antibiogram()
    return {hai_type: set(organism_map.keys()) for hai_type, organism_map in abg.items()}


def _organism_per_specimen(cohort: Cohort, country: str) -> dict[str, str]:
    """Return {specimen_id: organism_snomed} from microbiology Observations.

    PR3b-5: walks Observation.ndjson, filters to mb-org-* with both a
    Specimen reference AND a valueCodeableConcept SNOMED coding (growth).
    Used by the PR3b-5 D1 R-rate gate for true per-organism susc
    attribution (replaces the encounter-level approximation from
    PR3b-3 / _organism_per_encounter).

    No-growth observations, missing specimen ref, missing encounter,
    non-mb-org ids, and non-canonical SNOMED URIs are skipped.

    Invariant (pr117-adv-2 Minor): 1 specimen → 1 organism. The PR3b-2
    `append_hai_culture` writer produces exactly one mb-org-* per
    Specimen. If a future writer change produces multiple SNOMED
    organisms per specimen, the last-wins overwrite below would silently
    drop the earlier organism. Today's writer guarantees this never
    happens; a future divergence should add either an assertion or a
    set-valued return type.
    """
    out: dict[str, str] = {}
    for row in cohort.ndjson(country, "Observation"):
        rid = row.get("id", "")
        if not rid.startswith(MB_ORG_ID_PREFIX):
            continue
        spec_ref = (row.get("specimen") or {}).get("reference", "") or ""
        spec_id = spec_ref.split("/")[-1] if spec_ref else ""
        if not spec_id:
            continue
        vcc = row.get("valueCodeableConcept") or {}
        codings = vcc.get("coding", []) or []
        for c in codings:
            sys_uri = c.get("system", "") or ""
            if sys_uri == _SNOMED_URI:
                code = c.get("code", "") or ""
                if code and code != NO_GROWTH:
                    out[spec_id] = code
                    break
    return out


def _hai_specimens(cohort: Cohort, country: str) -> set[str]:
    """Return set of specimen_ids that are HAI-derived.

    PR3b-5: walks Observation.ndjson, filters to mb-org-* with a
    well-formed identifier carrying the canonical HAI_EVENT_ID_SYSTEM
    URI. Used by the PR3b-5 D1 R-rate gate to exclude community-acquired
    culture susceptibilities that share an encounter with a HAI event
    (C2 resolution).

    pr117-adv-1 fix (Agent 1 IMPORTANT #3): value must match the
    `HAIEvent.hai_id` convention (starts with "hai-"). Truthy-only check
    accepted whitespace / arbitrary placeholders, which would silently
    inflate hai_specs in a misconfigured fixture or writer regression.
    Format check is the second layer beyond the canonical SYSTEM gate.
    """
    hai_specs: set[str] = set()
    for row in cohort.ndjson(country, "Observation"):
        rid = row.get("id", "")
        if not rid.startswith(MB_ORG_ID_PREFIX):
            continue
        identifiers = row.get("identifier") or []
        is_hai = any(
            i.get("system") == HAI_EVENT_ID_SYSTEM and (i.get("value") or "").startswith(HAI_EVENT_ID_PREFIX)
            for i in identifiers
        )
        if not is_hai:
            continue
        spec_ref = (row.get("specimen") or {}).get("reference", "") or ""
        spec_id = spec_ref.split("/")[-1] if spec_ref else ""
        if spec_id:
            hai_specs.add(spec_id)
    return hai_specs


def _check_care_team_coverage(cohort: Cohort, country: str, result: AxisResult) -> None:
    """Clinical gate: CareTeam reference integrity.

    Walks CareTeam.ndjson for one country. Verifies:
    - each CareTeam.subject.reference resolves to a Patient id in Patient.ndjson
    - each CareTeam.encounter.reference resolves to an Encounter id in Encounter.ndjson
    - each CareTeam.participant[].member.reference resolves to a Practitioner id
      in Practitioner.ndjson (or is the ``Practitioner/UNKNOWN`` placeholder
      emitted when attending_physician_id is absent — surfaces as WARN, not FAIL,
      since UNKNOWN is an intentional proxy).

    n < 30 CareTeam resources → WARN (rare-event tolerated; care teams are
    per-encounter so small cohorts may have few records).
    Dangling refs on cohort >= 30 → FAIL (PR-90 class silent-no-op).
    """
    n_warn_threshold = 30

    # Collect anchor id sets.
    patient_ids: set[str] = {row["id"] for row in cohort.ndjson(country, "Patient") if row.get("id")}
    encounter_ids: set[str] = {row["id"] for row in cohort.ndjson(country, "Encounter") if row.get("id")}
    practitioner_ids: set[str] = {row["id"] for row in cohort.ndjson(country, "Practitioner") if row.get("id")}

    care_team_count = 0
    dangling_patient: list[str] = []
    dangling_encounter: list[str] = []
    dangling_practitioner: list[str] = []
    unknown_attending_count = 0

    for row in cohort.ndjson(country, "CareTeam"):
        care_team_count += 1

        # subject → Patient
        subj_ref = (row.get("subject") or {}).get("reference", "")
        if subj_ref.startswith("Patient/"):
            pt_id = subj_ref.removeprefix("Patient/")
            if pt_id not in patient_ids:
                dangling_patient.append(pt_id)

        # encounter → Encounter
        enc_ref = (row.get("encounter") or {}).get("reference", "")
        if enc_ref.startswith("Encounter/"):
            enc_id = enc_ref.removeprefix("Encounter/")
            if enc_id not in encounter_ids:
                dangling_encounter.append(enc_id)

        # participant[].member → Practitioner
        for participant in row.get("participant") or []:
            member_ref = (participant.get("member") or {}).get("reference", "")
            if not member_ref.startswith("Practitioner/"):
                continue
            prac_id = member_ref.removeprefix("Practitioner/")
            if prac_id == "UNKNOWN":
                unknown_attending_count += 1
                continue
            if prac_id not in practitioner_ids:
                dangling_practitioner.append(prac_id)

    result.info[f"care_team_count_{country}"] = care_team_count
    if unknown_attending_count:
        result.info[f"care_team_unknown_attending_{country}"] = unknown_attending_count

    if care_team_count < n_warn_threshold:
        result.info[f"care_team_coverage_{country}"] = (
            f"n={care_team_count} CareTeam < {n_warn_threshold}; rare-event WARN"
        )
        result.findings.append(
            AuditFinding(
                Severity.WARN,
                f"{country}: CareTeam count={care_team_count} < {n_warn_threshold} "
                f"(rare-event tolerated; ref integrity not enforced); "
                f"dangling_pt={len(dangling_patient)}, "
                f"dangling_enc={len(dangling_encounter)}, "
                f"dangling_prac={len(dangling_practitioner)}",
            )
        )
        return

    if dangling_patient:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {len(dangling_patient)} CareTeam.subject dangling Patient refs "
                f"(not in Patient.ndjson); sample={dangling_patient[:5]}",
            )
        )
    if dangling_encounter:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {len(dangling_encounter)} CareTeam.encounter dangling Encounter refs "
                f"(not in Encounter.ndjson); sample={dangling_encounter[:5]}",
            )
        )
    if dangling_practitioner:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {len(dangling_practitioner)} CareTeam.participant.member dangling "
                f"Practitioner refs (not in Practitioner.ndjson and not UNKNOWN placeholder); "
                f"sample={dangling_practitioner[:5]}",
            )
        )
    if not dangling_patient and not dangling_encounter and not dangling_practitioner:
        result.info[f"care_team_coverage_{country}"] = (
            f"{care_team_count}/{care_team_count} CareTeam subject/encounter/participant refs resolve "
            f"(unknown_attending={unknown_attending_count})"
        )


def _check_lab_obs_basedon(cohort: Cohort, country: str, result: AxisResult) -> None:
    """PR1 clinical gate: every LAB Observation must carry basedOn → ServiceRequest.

    Walks Observation.ndjson + ServiceRequest.ndjson for one country.
    Adds WARN findings when n < 30 (rare-event tolerated); adds FAIL
    findings when coverage < 100% on a cohort of 30+ LAB Observations.

    Silent-no-op guard (PR-90 lesson): a ServiceRequest builder that
    emits zero resources without raising would produce lab_obs_count=N
    with missing_basedon=N → FAIL on cohorts of 30+, surfacing the
    production gap that unit-test-only coverage missed.
    """
    # Collect ServiceRequest ids from NDJSON.
    sr_ids: set[str] = set()
    for row in cohort.ndjson(country, "ServiceRequest"):
        rid = row.get("id", "")
        if rid:
            sr_ids.add(rid)

    # Walk Observations, filter to LAB category, check basedOn.
    lab_obs_count = 0
    missing_basedon = 0
    dangling_refs: list[str] = []
    for row in cohort.ndjson(country, "Observation"):
        # Detect LAB category via v2-0074 code OR "laboratory" code.
        is_lab = any(
            c.get("code") in {"laboratory", LAB_CATEGORY_V2_0074}
            for cat_entry in row.get("category", [])
            for c in cat_entry.get("coding", [])
        )
        if not is_lab:
            continue
        # Skip non-order-driven lab Observations (blood-type demographic
        # facts, microbiology culture/susceptibility) whose ID prefixes
        # are declared in the canonical registry
        # ``labs/service_request.py::NON_ORDER_DRIVEN_LAB_OBS_ID_PREFIXES``.
        # Reads the registry so a new demographic / non-order lab family
        # only edits emit-side; the audit picks it up automatically.
        obs_id = row.get("id", "")
        if obs_id.startswith(NON_ORDER_DRIVEN_LAB_OBS_ID_PREFIXES):
            continue
        lab_obs_count += 1
        based_on = row.get("basedOn") or []
        if not based_on:
            missing_basedon += 1
            continue
        for ref in based_on:
            ref_str = ref.get("reference", "")
            if not ref_str.startswith("ServiceRequest/"):
                continue
            sr_id = ref_str.removeprefix("ServiceRequest/")
            if sr_id not in sr_ids:
                dangling_refs.append(sr_id)

    n_warn_threshold = 30
    if lab_obs_count < n_warn_threshold:
        result.info[f"basedon_coverage_{country}"] = (
            f"{lab_obs_count - missing_basedon}/{lab_obs_count} LAB Observations have basedOn "
            f"(n<{n_warn_threshold}; rare-event WARN; missing={missing_basedon})"
        )
        result.findings.append(
            AuditFinding(
                Severity.WARN,
                f"{country}: lab_obs_count={lab_obs_count} < {n_warn_threshold} "
                f"(rare-event tolerated; basedOn coverage not enforced); "
                f"missing_basedon={missing_basedon}",
            )
        )
        return

    if missing_basedon > 0:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {missing_basedon}/{lab_obs_count} LAB Observations "
                f"missing basedOn ServiceRequest reference",
            )
        )
    if dangling_refs:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {len(dangling_refs)} dangling basedOn refs "
                f"(SR id not in ServiceRequest.ndjson); sample={dangling_refs[:5]}",
            )
        )
    if missing_basedon == 0 and not dangling_refs:
        result.info[f"basedon_coverage_{country}"] = (
            f"{lab_obs_count}/{lab_obs_count} LAB Observations have valid basedOn"
        )


def _check_imaging_basedon(cohort: Cohort, country: str, result: AxisResult) -> None:
    """PR1 clinical gate: ImagingStudy basedOn + endpoint ref integrity.

    Walks ImagingStudy.ndjson for one country. Verifies:
    - every ImagingStudy.basedOn[].reference resolves to a ServiceRequest id
      in ServiceRequest.ndjson.
    - every ImagingStudy.endpoint[].reference resolves to an Endpoint id in
      Endpoint.ndjson.

    n < 30 ImagingStudy resources -> WARN (rare-event tolerated; imaging
    emission is disease-gated so small cohorts may have few studies).
    Dangling refs on cohort >= 30 -> FAIL (PR-90 class silent-no-op).
    """
    n_warn_threshold = 30

    # Collect ServiceRequest ids and Endpoint ids from NDJSON.
    sr_ids: set[str] = {row["id"] for row in cohort.ndjson(country, "ServiceRequest") if row.get("id")}
    endpoint_ids: set[str] = {row["id"] for row in cohort.ndjson(country, "Endpoint") if row.get("id")}

    # Walk ImagingStudy, verify basedOn and endpoint refs.
    study_count = 0
    dangling_sr: list[str] = []
    dangling_ep: list[str] = []
    for row in cohort.ndjson(country, "ImagingStudy"):
        study_count += 1
        for ref in row.get("basedOn", []):
            ref_str = ref.get("reference", "")
            if not ref_str.startswith("ServiceRequest/"):
                continue
            sr_id = ref_str.removeprefix("ServiceRequest/")
            if sr_id not in sr_ids:
                dangling_sr.append(sr_id)
        for ref in row.get("endpoint", []):
            ref_str = ref.get("reference", "")
            if not ref_str.startswith("Endpoint/"):
                continue
            ep_id = ref_str.removeprefix("Endpoint/")
            if ep_id not in endpoint_ids:
                dangling_ep.append(ep_id)

    if study_count < n_warn_threshold:
        result.info[f"imaging_basedon_{country}"] = (
            f"n={study_count} ImagingStudy < {n_warn_threshold}; "
            f"rare-event WARN (imaging is disease-gated); "
            f"dangling_sr={len(dangling_sr)}, dangling_ep={len(dangling_ep)}"
        )
        result.findings.append(
            AuditFinding(
                Severity.WARN,
                f"{country}: ImagingStudy count={study_count} < {n_warn_threshold} "
                f"(rare-event tolerated; basedOn/endpoint coverage not enforced)",
            )
        )
        return

    if dangling_sr:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {len(dangling_sr)} ImagingStudy.basedOn dangling SR refs "
                f"(not in ServiceRequest.ndjson); sample={dangling_sr[:5]}",
            )
        )
    if dangling_ep:
        result.findings.append(
            AuditFinding(
                Severity.FAIL,
                f"{country}: {len(dangling_ep)} ImagingStudy.endpoint dangling Endpoint refs "
                f"(not in Endpoint.ndjson); sample={dangling_ep[:5]}",
            )
        )
    if not dangling_sr and not dangling_ep:
        result.info[f"imaging_basedon_{country}"] = (
            f"{study_count}/{study_count} ImagingStudy basedOn + endpoint refs resolve"
        )


def run(spec: ModuleAuditSpec, cohort: Cohort) -> AxisResult:
    """Check the clinical-acceptance rules of one module against a generated cohort and return the findings.

    The module's `clinical_acceptance` entries (for example the share of lab Observations that reference their order)
    are evaluated per country; a module with no such entries returns an empty (not applicable) result.
    """
    result = AxisResult(axis="clinical", module=spec.name)
    if not spec.clinical_acceptance:
        return result  # N/A

    # PR1 basedOn coverage gate: run before HAI block so it fires even
    # for non-HAI modules (order_service_request has no "icd10_code" entry).
    if "basedon_coverage" in spec.clinical_acceptance:
        for country in cohort.countries():
            _check_lab_obs_basedon(cohort, country, result)

    # PR1 imaging basedOn + endpoint coverage gate.
    if "imaging_basedon_coverage" in spec.clinical_acceptance:
        for country in cohort.countries():
            _check_imaging_basedon(cohort, country, result)

    # CareTeam reference integrity gate.
    if "care_team_per_encounter" in spec.clinical_acceptance:
        for country in cohort.countries():
            _check_care_team_coverage(cohort, country, result)

    # Filter to HAI-type entries only (dict with "icd10_code").
    # Top-level metadata keys (e.g. "hai_resistance_bands",
    # "hai_empty_susceptibilities_max_rate", "narrow_rate_bands") are
    # consumed by the dedicated R-rate / empty-rate / narrow-rate gate blocks
    # below (PR3b-3 D1+D2 complete, 2026-06-29).
    hai_acceptance = {k: v for k, v in spec.clinical_acceptance.items() if isinstance(v, dict) and "icd10_code" in v}
    if not hai_acceptance:
        return result  # N/A — no HAI-type entries (basedon_coverage already handled above)

    icd_to_type = {v["icd10_code"]: k for k, v in hai_acceptance.items()}

    for country in cohort.countries():
        # PR3b-5 D1 (2026-06-29): per-country per-specimen organism map +
        # HAI-only specimen set. Built ONCE and reused by the R-rate gate
        # (susc → specimen → organism join, HAI-only filter). D2 empty-
        # rate gate continues to use _organism_per_encounter (encounter-
        # level panel-eligibility semantics unchanged).
        org_per_enc = _organism_per_encounter(cohort, country)
        org_per_specimen = _organism_per_specimen(cohort, country)
        hai_specimens = _hai_specimens(cohort, country)

        cohort_enc: dict[str, set[str]] = {k: set() for k in hai_acceptance}
        for row in cohort.ndjson(country, "Condition"):
            codes = _condition_code_set(row)
            for icd, hai_type in icd_to_type.items():
                # A Japanese export writes the code without its decimal point (Issue #4994): match both forms.
                if icd in codes or mhlw_icd10_code(icd) in codes:
                    eid = _enc_id(row)
                    if eid:
                        cohort_enc[hai_type].add(eid)

        all_cohort_enc = set().union(*cohort_enc.values()) if cohort_enc else set()
        baseline_enc: set[str] = set()
        for row in cohort.ndjson(country, "Encounter"):
            eid = row.get("id", "")
            cls = (row.get("class") or {}).get("code", "")
            if cls == "IMP" and eid not in all_cohort_enc:
                baseline_enc.add(eid)

        wbc_events: dict[str, set[str]] = {k: set() for k in hai_acceptance}
        crp_events: dict[str, set[str]] = {k: set() for k in hai_acceptance}
        cohort_wbc: dict[str, list[float]] = {k: [] for k in hai_acceptance}
        cohort_crp: dict[str, list[float]] = {k: [] for k in hai_acceptance}
        base_wbc: list[float] = []
        base_crp: list[float] = []
        for row in cohort.ndjson(country, "Observation"):
            codings = (row.get("code") or {}).get("coding", [])
            val = (row.get("valueQuantity") or {}).get("value")
            if val is None:
                continue
            eid = _enc_id(row)
            if not eid:
                continue
            is_w = _is_wbc(codings)
            is_c = _is_crp(codings)
            if not (is_w or is_c):
                continue
            assigned = False
            for hai_type, encs in cohort_enc.items():
                if eid in encs:
                    (cohort_wbc if is_w else cohort_crp)[hai_type].append(val)
                    (wbc_events if is_w else crp_events)[hai_type].add(eid)
                    assigned = True
                    break
            if not assigned and eid in baseline_enc:
                (base_wbc if is_w else base_crp).append(val)

        b_wbc_p50 = statistics.median(base_wbc) if base_wbc else None
        b_crp_p50 = statistics.median(base_crp) if base_crp else None
        result.info[f"{country}_baseline_WBC_p50"] = b_wbc_p50
        result.info[f"{country}_baseline_CRP_p50"] = b_crp_p50

        for hai_type, acceptance in hai_acceptance.items():
            need_wbc = acceptance.get("WBC_delta_p50")
            need_crp = acceptance.get("CRP_delta_p50")
            if need_wbc is None and need_crp is None:
                continue  # no delta threshold declared: nothing to compare
            for analyte, values_by_type, events_by_type, baseline, digits in (
                ("WBC", cohort_wbc, wbc_events, b_wbc_p50, 0),
                ("CRP", cohort_crp, crp_events, b_crp_p50, 1),
            ):
                values = values_by_type[hai_type]
                n_events = len(events_by_type[hai_type])
                result.info[f"{country}_{hai_type}_n_{analyte}"] = len(values)
                result.info[f"{country}_{hai_type}_events_{analyte}"] = n_events
                need = acceptance.get(f"{analyte}_delta_p50")
                if need is None:
                    continue
                if n_events < MIN_EVENTS:
                    _not_evaluated(result, f"{country}/{hai_type}: {analyte} delta", n_events)
                    continue
                if baseline is None:
                    continue
                delta = statistics.median(values) - baseline
                result.info[f"{country}_{hai_type}_{analyte}_delta_p50"] = round(delta, 1)
                if delta < need:
                    result.findings.append(
                        AuditFinding(
                            Severity.FAIL,
                            f"{country}/{hai_type}: {analyte} delta p50 = {delta:.{digits}f} < required {need}",
                        )
                    )

        # ---------------------------------------------------------------
        # PR3b-5 D1 (2026-06-29): NHSN R-rate gate per (hai_type, organism,
        # antibiotic) cohort. Resolves the PR3b-3 encounter-level
        # approximation by joining susc → specimen → organism via
        # Observation.specimen.reference, and filtering to HAI-derived
        # specimens via the new HAI_EVENT_ID_SYSTEM identifier.
        # - C1 fix: multi-organism encounter no longer double-counts.
        # - C2 fix: community-acquired culture susceptibilities are
        #   excluded from HAI bands.
        # n<30 → WARN guard retained for rare-event safety. Cohort
        # encounter pre-filter retained as defense in depth (re-verify
        # via _enc_id(row) in cohort_enc_set).
        # ---------------------------------------------------------------
        r_bands = spec.clinical_acceptance.get("hai_resistance_bands") or []
        if r_bands:
            # pr117-adv-1 fix MAJOR-1: D1 symmetric "expected HAI but got 0"
            # WARN guard (mirrors D2 I1 from PR #114). If any HAI cohort
            # encounter exists but _hai_specimens is empty, the writer-side
            # HAI_EVENT_ID_SYSTEM emit or the mb-org coverage has likely
            # regressed — silent-no-op defense signal.
            total_hai_encs = sum(len(encs) for encs in cohort_enc.values())
            if total_hai_encs >= MIN_EVENTS and not hai_specimens:
                result.findings.append(
                    AuditFinding(
                        Severity.WARN,
                        f"{country}: HAI specimen set empty "
                        f"(total_hai_encounters={total_hai_encs}) — verify "
                        f"HAI_EVENT_ID_SYSTEM identifier emit on Observation/"
                        f"Specimen + mb-org-* coverage",
                    )
                )
            if total_hai_encs >= MIN_EVENTS and not org_per_specimen:
                result.findings.append(
                    AuditFinding(
                        Severity.WARN,
                        f"{country}: specimen→organism map empty "
                        f"(total_hai_encounters={total_hai_encs}) — verify "
                        f"mb-org-* specimen.reference + SNOMED valueCodeableConcept",
                    )
                )
            from clinosim.modules.antibiotic import ANTIBIOTIC_LOINC_LOOKUP

            for band in r_bands:
                hai_type_b, organism_b = band["cohort"].split("/", maxsplit=1)
                abx_key = band["antibiotic"]
                abx_loinc = ANTIBIOTIC_LOINC_LOOKUP.get(abx_key)
                if abx_loinc is None:
                    continue
                cohort_enc_set = cohort_enc.get(hai_type_b, set())
                if not cohort_enc_set:
                    result.info[f"{country}_{band['cohort']}_{abx_key}_n"] = 0
                    continue
                r_count = 0
                total_count = 0
                events: set[str] = set()
                for row in cohort.ndjson(country, "Observation"):
                    s = _is_susceptibility_observation(row)
                    if s is None:
                        continue
                    if s[0] != abx_loinc:
                        continue
                    # PR3b-5: specimen-based join
                    spec_ref = (row.get("specimen") or {}).get("reference", "") or ""
                    spec_id = spec_ref.split("/")[-1] if spec_ref else ""
                    if not spec_id:
                        continue
                    # PR3b-5: HAI-only filter
                    if spec_id not in hai_specimens:
                        continue
                    # PR3b-5: per-organism match
                    if org_per_specimen.get(spec_id) != organism_b:
                        continue
                    # Defense in depth: re-verify encounter is in HAI cohort
                    eid = _enc_id(row)
                    if eid and eid not in cohort_enc_set:
                        continue
                    total_count += 1
                    events.add(eid or spec_id)
                    if s[1] == "R":
                        r_count += 1
                result.info[f"{country}_{band['cohort']}_{abx_key}_n"] = total_count
                if len(events) < MIN_EVENTS:
                    _not_evaluated(result, f"{country}/{band['cohort']}/{abx_key}: R-rate", len(events))
                    continue
                if total_count < 30:
                    result.findings.append(
                        AuditFinding(
                            Severity.WARN,
                            f"{country}/{band['cohort']}/{abx_key}: cohort too small "
                            f"(n={total_count}); R-rate band not enforced",
                        )
                    )
                    continue
                r_rate = r_count / total_count
                result.info[f"{country}_{band['cohort']}_{abx_key}_R_rate"] = round(r_rate, 3)
                if r_rate < band["expected_R_min"] or r_rate > band["expected_R_max"]:
                    result.findings.append(
                        AuditFinding(
                            Severity.FAIL,
                            f"{country}/{band['cohort']}/{abx_key}: R-rate "
                            f"{r_rate:.3f} outside band [{band['expected_R_min']}, "
                            f"{band['expected_R_max']}] (source: {band['source']})",
                        )
                    )

        # ---------------------------------------------------------------
        # PR3b-3 D2 complete (2026-06-29): empty-susceptibilities rate gate.
        # Denominator restricted to panel-eligible HAI cohort encounters —
        # those with at least one culture organism that has an antibiogram
        # entry (via _panel_eligible_organisms, derived from
        # load_hai_antibiogram() keys). No-panel organisms
        # (E.faecalis 78065002, C.albicans 53326005) are auto-excluded —
        # no hard-coded exclusion list. Restores NHSN denominator definition
        # the 5% threshold was calibrated against.
        # n<30 → WARN guard retained for rare-event safety.
        # ---------------------------------------------------------------
        empty_max = spec.clinical_acceptance.get("hai_empty_susceptibilities_max_rate")
        if empty_max is not None:
            panel_orgs = _panel_eligible_organisms()
            panel_eligible_encs: set[str] = set()
            for hai_type, encs in cohort_enc.items():
                eligible = panel_orgs.get(hai_type, set())
                for e in encs:
                    if any(org in eligible for org in org_per_enc.get(e, set())):
                        panel_eligible_encs.add(e)

            enc_has_susc: dict[str, bool] = {e: False for e in panel_eligible_encs}
            for row in cohort.ndjson(country, "Observation"):
                eid = _enc_id(row)
                if eid not in enc_has_susc:
                    continue
                if _is_susceptibility_observation(row) is not None:
                    enc_has_susc[eid] = True
            total = len(enc_has_susc)
            result.info[f"{country}_hai_empty_susc_n"] = total

            # PR3b-3 stage-1 adversarial finding I1: panel_eligible_encs=0 with
            # any HAI cohort encounter present signals antibiogram corruption /
            # mb-org prefix drift / canonical SNOMED URI drift. Silent skip here
            # masks the same silent-no-op class of bug the panel-eligible filter
            # is meant to surface. WARN explicitly (not FAIL — at rare-event
            # scale this can also be legitimate "all-no-panel cohort").
            total_hai_encs = sum(len(encs) for encs in cohort_enc.values())
            if total == 0 and total_hai_encs >= MIN_EVENTS:
                result.findings.append(
                    AuditFinding(
                        Severity.WARN,
                        f"{country}: panel-eligible cohort empty "
                        f"(total_hai_encounters={total_hai_encs}) — verify "
                        f"antibiogram + mb-org-* coverage + canonical SNOMED URI",
                    )
                )

            if total > 0:
                empty_count = sum(1 for v in enc_has_susc.values() if not v)
                empty_rate = empty_count / total
                result.info[f"{country}_hai_empty_susc_rate"] = round(empty_rate, 3)
                if total < MIN_EVENTS:
                    _not_evaluated(result, f"{country}: empty-susceptibility rate", total)
                elif total < 30:
                    result.findings.append(
                        AuditFinding(
                            Severity.WARN,
                            f"{country}: empty-susceptibility cohort too small "
                            f"(n={total}); rate gate not enforced "
                            f"(observed={empty_rate:.3f}, max={empty_max})",
                        )
                    )
                elif empty_rate > empty_max:
                    result.findings.append(
                        AuditFinding(
                            Severity.FAIL,
                            f"{country}: empty-susceptibility rate {empty_rate:.3f} "
                            f"exceeds max {empty_max} (panel-eligible HAI cohort)",
                        )
                    )

        # ---------------------------------------------------------------
        # PR3b-3: narrow-rate gate per hai_type (adversarial-1 C-1 fix:
        # cohort format is now just "<hai_type>", not "<hai_type>/<organism>";
        # the gate measures per-hai_type aggregate narrow rate, which matches
        # what bands are calibrated against). Brittle "stopped" filter narrowed
        # to require the abx-hai- id prefix so non-antibiotic stops don't
        # inflate narrow_count (adversarial-1 I-G2 fix).
        # ---------------------------------------------------------------
        narrow_bands = spec.clinical_acceptance.get("narrow_rate_bands") or []
        if narrow_bands:
            for band in narrow_bands:
                hai_type_b = band["cohort"]  # per-hai_type only (no organism)
                cohort_enc_set = cohort_enc.get(hai_type_b, set())
                if not cohort_enc_set:
                    result.info[f"{country}_{band['cohort']}_narrow_n"] = 0
                    continue
                enc_narrowed: dict[str, bool] = {e: False for e in cohort_enc_set}
                for row in cohort.ndjson(country, "MedicationRequest"):
                    eid = _enc_id(row)
                    if eid not in enc_narrowed:
                        continue
                    # pr112-adv-2 fix F3: antibiotic order ids are prefixed with
                    # the encounter id, then ABX_ORDER_ID_PREFIX + hai_id +
                    # ... (narrowed regimens carry no suffix). Filter to antibiotic
                    # origin so future non-abx stopped orders cannot inflate
                    # narrow_count. Constants imported from
                    # clinosim.modules.antibiotic.engine — a rename there
                    # triggers an ImportError downstream rather than a silent
                    # gate skip (same defense pattern as MB_ORG_ID_PREFIX, C4).
                    #
                    # Issue #349 Phase 1b: antibiotic MR.id is now
                    # opaque(`mr-{sha256[:12]}`)なので `id` 文字列 match は
                    # 全 antibiotic MR を silently drop する silent-no-op に
                    # なる。 structural key(compound `req-abx-...-{intent}`)は
                    # identifier[] に round-trip 保存されているので、そちらを
                    # 唯一の source of truth として prefix + suffix を判定する。
                    # `MEDICATION_REQUEST_KEY_SYSTEM` は writer / reader 共有
                    # constant(fhir_r4/medications/medications.py 由来)= rename で ImportError
                    # に落ちる same MB_ORG_ID_PREFIX 防御 pattern。
                    structural_key = _medication_request_structural_key(row)
                    if ABX_ORDER_ID_PREFIX not in structural_key:
                        continue
                    # Phase 2 (Issue #349): intent moved from id suffix to meta.tag[].
                    # Filter narrowed regimens by checking meta.tag[] for "narrowed" code.
                    has_narrowed_tag = False
                    for tag in row.get("meta", {}).get("tag", []):
                        if tag.get("system") == "urn:clinosim:regimen-intent" and tag.get("code") == "narrowed":
                            has_narrowed_tag = True
                            break
                    if row.get("status") == "stopped" or has_narrowed_tag:
                        enc_narrowed[eid] = True
                total = len(enc_narrowed)
                narrow_count = sum(1 for v in enc_narrowed.values() if v)
                rate = narrow_count / total if total else 0.0
                result.info[f"{country}_{band['cohort']}_narrow_rate"] = round(rate, 3)
                if total < MIN_EVENTS:
                    _not_evaluated(result, f"{country}/{band['cohort']}: narrow rate", total)
                    continue
                if total < 30:
                    result.findings.append(
                        AuditFinding(
                            Severity.WARN,
                            f"{country}/{band['cohort']}: narrow cohort too small (n={total}); rate band not enforced",
                        )
                    )
                    continue
                if rate < band["expected_narrow_rate_min"] or rate > band["expected_narrow_rate_max"]:
                    result.findings.append(
                        AuditFinding(
                            Severity.FAIL,
                            f"{country}/{band['cohort']}: narrow rate {rate:.3f} "
                            f"outside band [{band['expected_narrow_rate_min']}, "
                            f"{band['expected_narrow_rate_max']}]",
                        )
                    )

    return result
