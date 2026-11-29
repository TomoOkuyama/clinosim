"""Inline bundle builders registered by ``fhir_r4/builder.py``.

Each `_bb_*` function takes a `BundleContext` and returns a list of FHIR
resource dicts. They sit beside the per-theme builders under
``clinosim/modules/output/fhir_r4/`` (labs, medications, encounters, ...).

Contains:
  - _bb_patient
  - _bb_coverage
  - _bb_encounters
  - _bb_conditions
  - _bb_occupation
  - _bb_vitals
  - _bb_medication_requests
  - _bb_discharge_medication_requests
  - _bb_medication_admins (+ helper build_order_in_rp_map)
  - _bb_procedures
  - _bb_practitioners
"""

from __future__ import annotations

import functools

from clinosim.codes.hl7_encounter import ActPriority
from clinosim.codes.snomed import snomed_for_phrase
from clinosim.countries import lang_for
from clinosim.fired_counters import count
from clinosim.locale.free_text import localize_procedure_name
from clinosim.locale.i18n import t
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.immunization.visits import IMMUNIZATION_VISIT_DX, vaccination_visit_reason_codes
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions
from clinosim.modules.output.fhir_r4.conditions.hai import hai_condition_ids_by_encounter
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    carrying_condition_ids,
    encounter_diagnosis_condition_ids,
)
from clinosim.modules.output.fhir_r4.demographics.patient import (
    _build_coverage_resources,
    _build_occupation_observation,
    _build_patient,
    patient_ref,
)
from clinosim.modules.output.fhir_r4.demographics.practitioner import (
    _build_practitioner,
    _build_practitioner_role,
)
from clinosim.modules.output.fhir_r4.encounters.encounter import (
    _build_encounter,
    encounter_ref,
)
from clinosim.modules.output.fhir_r4.labs.observations import (
    _build_vital_observations,
)
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept, system_coding
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import vital_sign_encounter_end, vital_sign_encounter_id
from clinosim.modules.output.fhir_r4.lib.ids import wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.modules.output.fhir_r4.medications.medications import (
    _build_discharge_medication_request,
    _build_medication_admin,
    _build_medication_request,
    _dedup_same_class_orders,
    _resolve_mr_id,
)
from clinosim.modules.output.fhir_r4.procedures.procedures import (
    PROCEDURE_KEY_SYSTEM,
    _build_procedure,
    _resolve_procedure_id,
    procedure_reason_codes,
)
from clinosim.modules.resuscitation import is_resuscitation_order
from clinosim.modules.triage.engine import admitted_ed_stay
from clinosim.types.encounter import ED_DEPARTMENT_ID, ED_WARD_ID


# Issue #546: synth-ED bridge Encounter now delegates to canonical
# `_build_encounter`. `_make_synth_ed_enc_dict` builds a minimal CIF-shape
# enc dict; the caller pops the canonical `dischargeDisposition` fallback
# because the ED→IMP transition is expressed via `partOf` on the primary
# IMP encounter (spec DD2 / DD4).
def _make_synth_ed_enc_dict(
    ctx: BundleContext,
    imp_enc: dict,
    partof_id: str,
) -> dict:
    """Build a minimal CIF-shape enc dict for the synth-ED bridge Encounter.

    Fed to `_build_encounter` so the synth-ED path emits through the
    single canonical builder (Issue #546, spec DD1). Preserves the
    ValueError/TypeError-tolerant admission_datetime derivation of the
    pre-refactor inline block: if the IMP encounter's admission_datetime
    is missing or non-ISO, admission_datetime is left empty and the
    canonical builder skips the period block (encounter.py:179).
    """
    _imp_adm = (
        imp_enc.get("admission_datetime", "")
        if isinstance(imp_enc, dict)
        else getattr(imp_enc, "admission_datetime", "")
    )
    _imp_adm_str = str(_imp_adm) if _imp_adm else ""
    # The ED phase is [admission - admitted_ed_stay(), admission] (Issue #3243).
    _ed_end_str = _imp_adm_str
    _ed_start_str = ""
    try:
        from datetime import datetime as _dt

        if _imp_adm_str and "T" in _imp_adm_str:
            _dt0 = _dt.fromisoformat(_imp_adm_str.replace("Z", "+00:00"))
            _ed_start_str = (_dt0 - admitted_ed_stay()).isoformat()
    except (ValueError, TypeError):
        pass
    # Issue #3874: the ED phase is attended by the ED physician of the stay;
    # a record written before the field existed falls back to the stay's attending.
    _att = (
        imp_enc.get("ed_physician_id", "") if isinstance(imp_enc, dict) else getattr(imp_enc, "ed_physician_id", "")
    ) or (
        imp_enc.get("attending_physician_id", "")
        if isinstance(imp_enc, dict)
        else getattr(imp_enc, "attending_physician_id", "")
    )
    _chief = (
        imp_enc.get("chief_complaint", "") if isinstance(imp_enc, dict) else getattr(imp_enc, "chief_complaint", "")
    )
    # Issue #776: also propagate `chief_complaint_ja` so the JP `reasonCode.text`
    # fallback (encounter.py:307) renders in Japanese. `inpatient.py:246`
    # populates the JA field on IMP encounters from the disease protocol,
    # but the synth-ED bridge previously dropped it and every EMER
    # reasonCode.text fell back to English on JP output (14/54 in
    # JP p=500 seed 42 baseline).
    _chief_ja = (
        imp_enc.get("chief_complaint_ja", "")
        if isinstance(imp_enc, dict)
        else getattr(imp_enc, "chief_complaint_ja", "")
    )
    count("fhir.ed_bridge_encounter")
    return {
        "encounter_id": partof_id,
        "encounter_type": "emergency",
        "status": "completed",
        "priority": ActPriority.EM.value,
        "admit_source": "",  # an ED visit is not an admission (Issue #2878)
        "admission_datetime": _ed_start_str,
        "discharge_datetime": _ed_end_str,
        "attending_physician_id": _att,
        "chief_complaint": _chief,
        "chief_complaint_ja": _chief_ja,
        # Issue #2998: the ED phase takes place in the ED, like a standalone
        # ED visit (Issue #2623), not in the admitting department.
        "department_id": ED_DEPARTMENT_ID,
        "ward_id": ED_WARD_ID,
    }


def _bb_patient(ctx: BundleContext) -> list[dict]:
    # Issue #3149: the same encounters / snapshot as _bb_coverage, so the
    # Patient's insured-person identifier is that of the current Coverage.
    _rec = ctx.record if isinstance(ctx.record, dict) else {}
    encounters = _rec.get("encounters") or ctx.patient_data.get("encounters") or []
    return [_build_patient(ctx.patient_data, ctx.country, encounters, ctx.snapshot_date)]


def _bb_coverage(ctx: BundleContext) -> list[dict]:
    # Issue #923: pass the record's encounter list so Coverage.period spans
    # the full encounter window (one Coverage row per fiscal year). Fall
    # back to patient_data.encounters when the record doesn't carry them
    # (identity-only tests, non-JP smoke callers).
    _rec = ctx.record if isinstance(ctx.record, dict) else {}
    encounters = _rec.get("encounters") or ctx.patient_data.get("encounters") or []
    # Issue #944: pass ctx.snapshot_date so Coverage.status is derived from
    # period.end vs the simulation cutoff (active for current FY, cancelled
    # for expired FY rows).
    return _build_coverage_resources(ctx.patient_data, ctx.country, encounters, ctx.snapshot_date)


def _bb_encounters(ctx: BundleContext) -> list[dict]:
    # C5-22: record-level fields propagated to Encounter builder
    # so classHistory (ward→ICU transition) + statusHistory (planned→in-progress→finished)
    # can be emitted.
    _record = ctx.record
    _icu_day = (
        _record.get("icu_transferred_day", -1)
        if isinstance(_record, dict)
        else getattr(_record, "icu_transferred_day", -1)
    )
    _icu_out = (
        _record.get("icu_discharge_day", None)
        if isinstance(_record, dict)
        else getattr(_record, "icu_discharge_day", None)
    )
    _deceased = _record.get("deceased", False) if isinstance(_record, dict) else getattr(_record, "deceased", False)
    # C5-12 (history chain): extract chronic condition codes
    # from record.patient.chronic_conditions for secondary diagnosis emit.
    _chronic_codes: list[str] = []
    _patient_dict = ctx.patient_data or {}
    for _c in _patient_dict.get("chronic_conditions", []) or []:
        if isinstance(_c, str):
            _chronic_codes.append(_c)
        elif isinstance(_c, dict):
            _chronic_codes.append(_c.get("code", ""))
        else:
            _chronic_codes.append(getattr(_c, "code", ""))
    # CY7-05 (structural fix, 2026-07-11): ED→IMP partOf linkage. The
    # inpatient simulator sets `admit_source_encounter_id` on IMP encounters
    # admitted from ED (admit_source == "emd"). At emit time we ALSO
    # synthesize a lightweight ED Encounter FHIR resource for that ID so
    # the partOf reference resolves. The synthesis is FHIR-emit only —
    # the ED encounter does NOT appear in CIF nor generate additional
    # doc stubs / orders — avoiding downstream contract breakage.
    _resources = []
    # Issue #3597: the Condition builder decides which encounter-diagnosis
    # Conditions exist; every one of them is referenced from its Encounter.
    _emitted_conditions = _build_conditions(ctx.record, ctx.patient_id, ctx.country, ctx.first_seen)
    # Issue #3761: the in-stay HAI Conditions are built after the Encounters, so
    # their ids come from the HAI builder's own guard, ranked after the rest.
    _hai_ids_by_encounter = hai_condition_ids_by_encounter(ctx)
    _cond_event = ctx.record.get("condition_event") if isinstance(ctx.record, dict) else None

    def _event_field(name: str) -> str:
        return str(
            (_cond_event.get(name, "") if isinstance(_cond_event, dict) else getattr(_cond_event, name, "")) or ""
        )

    _primary_visit_condition = _event_field("visit_condition_id") if _cond_event else ""
    _primary_visit_type = _event_field("visit_type") if _cond_event else ""
    for enc in ctx.record.get("encounters", []) or []:
        _enc_key = enc.get("encounter_id", "") if isinstance(enc, dict) else getattr(enc, "encounter_id", "")
        _partof_id = (
            enc.get("admit_source_encounter_id", "")
            if isinstance(enc, dict)
            else getattr(enc, "admit_source_encounter_id", "")
        )  # noqa: E501
        # Issue #1215: prefer encounter-scoped admission dx when set (e.g.
        # ENC-VAX-* companion encounter stamps Z23). Falls back to the
        # record-level admit_dx_code so existing IMP / ED / chronic-fu
        # encounters keep the primary admission diagnosis they inherit
        # from ``clinical_diagnosis.admission_diagnosis_code``.
        _enc_admit_code = (
            enc.get("admission_diagnosis_code", "")
            if isinstance(enc, dict)
            else getattr(enc, "admission_diagnosis_code", "")
        ) or ""
        _enc_admit_system = (
            enc.get("admission_diagnosis_system", "")
            if isinstance(enc, dict)
            else getattr(enc, "admission_diagnosis_system", "")
        ) or ""
        # Issue #3008: a vaccination visit's reason in the country's system
        # (JP: the WHO need-for-immunization code of each vaccine given there).
        _visit_reasons: list[str] | None = None
        if (_enc_admit_code or ctx.admit_dx_code) == IMMUNIZATION_VISIT_DX:
            _enc_id = enc.get("encounter_id", "") if isinstance(enc, dict) else getattr(enc, "encounter_id", "")
            _visit_reasons = vaccination_visit_reason_codes(
                ctx.country,
                [
                    (imm.get("vaccine_cvx") if isinstance(imm, dict) else getattr(imm, "vaccine_cvx", ""))
                    for imm in ctx.record.get("immunizations", []) or []
                    if _enc_id
                    and (imm.get("encounter_id") if isinstance(imm, dict) else getattr(imm, "encounter_id", ""))
                    == _enc_id
                ],
            )
        _resource = _build_encounter(
            enc,
            ctx.patient_id,
            ctx.is_readmission,
            ctx.prior_encounter_id,
            primary_dx_code=_enc_admit_code or ctx.primary_dx_code,
            visit_reason_codes=_visit_reasons,
            country=ctx.country,
            admit_dx_code=_enc_admit_code or ctx.admit_dx_code,
            admit_dx_system=_enc_admit_system or ctx.admit_dx_system,
            icu_transferred_day=_icu_day,
            icu_discharge_day=_icu_out,
            deceased=_deceased,
            chronic_condition_codes=_chronic_codes,
            record_orders=ctx.record.get("orders", []),
            patient_sex=str((ctx.patient_data or {}).get("sex", "") or ""),
            diagnosis_condition_ids=[
                *encounter_diagnosis_condition_ids(_emitted_conditions, encounter_ref(_enc_key)["reference"]),
                *_hai_ids_by_encounter.get(encounter_ref(_enc_key)["reference"], []),
                # Issue #3905: the Condition that carries a complication of
                # the stay (the record's own encounter).
                *(
                    carrying_condition_ids(
                        _emitted_conditions,
                        list((ctx.record.get("clinical_diagnosis") or {}).get("carried_complications") or []),
                        country=ctx.country,
                        patient_sex=str((ctx.patient_data or {}).get("sex", "") or ""),
                        encounter_reference=encounter_ref(_enc_key)["reference"],
                    )
                    if _enc_key == ctx.primary_enc_id
                    else []
                ),
            ]
            if _enc_key
            else None,
            # Issue #3657: only the record's own (primary) encounter is the visit
            # its condition event describes.
            visit_condition_id=_primary_visit_condition if _enc_key == ctx.primary_enc_id else "",
            visit_type=_primary_visit_type if _enc_key == ctx.primary_enc_id else "",
        )
        # ED bridge Encounter emit (CY7-05 + N-3 refinement):
        # - Always emit the synth `-ED` companion Encounter when the IMP
        #   carries an `admit_source_encounter_id`, so Phase B document
        #   stubs (ED_NOTE / ED_TRIAGE_NOTE with encounter_id=`{IMP}-ED`)
        #   never reference a nonexistent Encounter.
        # - Only set the ED→IMP partOf on the IMP resource itself if
        #   `_build_encounter` did NOT already set one for readmission
        #   linkage (readmission takes precedence — same field, different
        #   semantics). This preserves the readmission chain while still
        #   materializing the bridge Encounter (fixes the readmission×EMD
        #   dangling-reference case, ~13% of via-ED IMPs in p=10000).
        _admit_source = str(
            (enc.get("admit_source", "") if isinstance(enc, dict) else getattr(enc, "admit_source", "")) or ""
        )
        if _partof_id:
            if "partOf" not in _resource:
                _resource["partOf"] = encounter_ref(_partof_id)
        # Issue #2194: only an ED-origin admission gets the synth-ED bridge.
        # A newborn's link to the mother's delivery encounter uses the same
        # field, and bridging it emitted an EMER Encounter that reused the
        # mother's encounter id (one of the two was then dropped).
        if _partof_id and _admit_source == "emd":
            # CY7-05 synth-ED bridge Encounter: delegate to canonical
            # `_build_encounter` so localization / CS-registry lookups
            # are single-source-of-truth (Issue #546, spec DD1).
            synth_enc = _make_synth_ed_enc_dict(ctx, enc, _partof_id)
            _ed_resource = _build_encounter(
                synth_enc,
                ctx.patient_id,
                country=ctx.country,
                patient_sex=str((ctx.patient_data or {}).get("sex", "") or ""),
            )
            # synth-ED conveys the discharge-to-IMP transition via partOf,
            # not dischargeDisposition; the canonical "home" fallback
            # (encounter.py:487) does not fit the bridge-encounter
            # context (spec DD2 / DD4). Issue #3179: drop `hospitalization`
            # too when that leaves it empty (FHIR forbids empty elements).
            _ed_hosp = _ed_resource.get("hospitalization")
            if isinstance(_ed_hosp, dict):
                _ed_hosp.pop("dischargeDisposition", None)
                if not _ed_hosp:
                    del _ed_resource["hospitalization"]
            _resources.append(_ed_resource)
        _resources.append(_resource)
    return _resources


def _bb_conditions(ctx: BundleContext) -> list[dict]:
    return list(_build_conditions(ctx.record, ctx.patient_id, ctx.country, ctx.first_seen))


def _bb_occupation(ctx: BundleContext) -> list[dict]:
    # US Core Patient Occupation (LOINC 11341-5). Patient-level, not encounter-scoped.
    occupation = ctx.patient_data.get("occupation", "")
    if occupation:
        occ_obs = _build_occupation_observation(occupation, ctx.patient_id, ctx.country)
        if occ_obs:
            # C1-12: US Core / JP Core social-history
            # profile lists effective[x] as MUST-SUPPORT. Use earliest encounter
            # admission as the SDOH-as-of proxy (same helper as smoking / alcohol).
            from clinosim.modules.output.fhir_r4.demographics.smoking_alcohol import (
                _sdoh_effective_datetime,
                _sdoh_performer_ref,
            )

            eff = _sdoh_effective_datetime(ctx)
            if eff:
                occ_obs["effectiveDateTime"] = eff
            perf = _sdoh_performer_ref(ctx)
            if perf:
                occ_obs["performer"] = [{"reference": perf}]
            return [occ_obs]
    return []


def _bb_vitals(ctx: BundleContext) -> list[dict]:
    # _build_vital_observations returns already-wrapped Bundle entries; unwrap to raw
    # resources so the registry's single entry() wrap applies uniformly.
    out: list[dict] = []
    patient = ctx.patient_data or {}
    for i, vs in enumerate(ctx.record.get("vital_signs", [])):
        for bundle_entry in _build_vital_observations(
            vs,
            ctx.patient_id,
            i,
            ctx.country,
            vital_sign_encounter_id(vs, ctx),
            birth_date=patient.get("date_of_birth"),
            age_years=patient.get("age"),
            encounter_end=vital_sign_encounter_end(vs, ctx),
        ):
            out.append(bundle_entry["resource"])
    return out


def _bb_medication_requests(ctx: BundleContext) -> list[dict]:
    out: list[dict] = []
    # CO-7: propagate encounter_type for MR.intent
    # inference. The primary encounter type is a reliable proxy when
    # CIF Order.clinical_intent is not populated.
    encounters = ctx.record.get("encounters", []) or []
    primary_enc_type = encounters[0].get("encounter_type", "") if encounters else ""
    # C4-22: MR.requester fallback to encounter attending
    # (was 3% missing requester). Same pattern as C4-17 for Procedure.performer.
    _attending_by_enc: dict[str, str] = {}
    for _enc in encounters:
        _eid = (_enc.get("encounter_id", "") if isinstance(_enc, dict) else getattr(_enc, "encounter_id", "")) or ""
        _att = (
            _enc.get("attending_physician_id", "")
            if isinstance(_enc, dict)
            else getattr(_enc, "attending_physician_id", "")
        ) or ""
        if _eid and _att:
            _attending_by_enc[_eid] = _att
    # clinosim_feedback P1-4: JP_MedicationRequest.identifier slice
    # rpNumber + orderInRp を assign。1 encounter = 1 Rp グループとして扱い、
    # encounter 内の medication order 出現順を orderInRp (1-based) にする。
    # 同一 order の MedicationRequest / MedicationAdministration は同じ
    # order_id → order_in_rp map を使うため両者の紐付けが取れる。
    _order_in_rp_by_oid = build_order_in_rp_map(ctx.record.get("orders", []) or [])
    # Chronic codes for primary-condition-ref resolution (chronic-primary
    # encounters resolve reasonReference to the patient-scoped chronic).
    _chronic_codes = _extract_chronic_codes(ctx.patient_data or {})
    # Issue #967: per-order earliest MA effectiveDateTime lookup. Used by
    # `_build_medication_request` to clamp `authoredOn` back to
    # `min(admin) − 1 min` when a day-N add-on order was authored later than
    # the day-N MAR admin grid (see `_clamp_authored_to_earliest_admin`).
    _earliest_admin_by_oid = _build_earliest_admin_map(ctx.record.get("medication_administrations", []) or [])
    for order in ctx.record.get("orders", []):
        if order.get("order_type") == "medication":
            if not (order.get("display_name") or "").strip():
                continue  # skip blank drug names (CIF data quality)
            # Session-98 F4/F5 fix: DISCONTINUE stop-orders (emitted by
            # daily_loop._apply_treatment_modifier as `Order(display_name=
            # "DISCONTINUE: X")`) describe a treatment stop event, not a
            # prescription. Emitting them as MedicationRequest produces
            # phantom Rx (the "DISCONTINUE:" prefix is stripped by
            # strip_protocol_prefix so they land in the FHIR output as if
            # they were fresh prescriptions of the drug the clinician
            # actually stopped). Mirror the MAR-side filter in
            # medication_pipeline._generate_mar so the FHIR view is
            # consistent — no phantom MR, no phantom MA.
            if is_stop_marker(order):
                count("stop_marker.inline_bb.marker_skipped")
                continue
            if not order.get("ordered_by"):
                _eid = order.get("encounter_id", "") or ctx.primary_enc_id
                _att = _attending_by_enc.get(_eid, "")
                if _att:
                    order = dict(order)
                    order["ordered_by"] = _att
            _oid = order.get("order_id", "") or ""
            out.append(
                _build_medication_request(
                    order,
                    ctx.patient_id,
                    ctx.country,
                    ctx.primary_enc_id,
                    ctx.primary_dx_code,
                    encounter_type=primary_enc_type,
                    rp_number="1",
                    order_in_rp=str(_order_in_rp_by_oid.get(_oid, 1)),
                    chronic_condition_codes=_chronic_codes,
                    earliest_admin_dt=_earliest_admin_by_oid.get(_oid, ""),
                    body=_encounter_body(ctx, order.get("encounter_id", "") or ctx.primary_enc_id),
                )
            )
    # Chain the two guards:
    #   Issue #1177: `_dedup_medication_requests` drops byte-identical MRs
    #     on (drug text, authoredOn date, first-dosage text, first-route
    #     code).
    #   Issue #1176 / #1179: `_dedup_same_class_orders` drops later MRs
    #     whose (patient, day, therapeutic class) key already appears
    #     (ACE-I + ARB, PPI + PPI, NSAID + NSAID, Anticoagulant +
    #     Anticoagulant). Runs after exact-duplicate dedup because a same-
    #     class collision may include an exact duplicate; running exact
    #     first keeps the class guard's key stable.
    # Issue #2608: a request whose order was administered is never dropped as a
    # same-class duplicate (the drug was given), and an exact duplicate
    # hands its administrations to the request kept in its place.
    _administered = {
        _resolve_mr_id(str(m.get("order_id", "") or ""))
        for m in ctx.record.get("medication_administrations", []) or []
        if m.get("order_id")
    }
    _unique = _dedup_medication_requests(out, aliases=ctx.mr_aliases)
    # The request kept in place of an administered duplicate carries those
    # administrations, so it is protected too.
    _administered |= {ctx.mr_aliases[i] for i in list(_administered) if i in ctx.mr_aliases}
    _kept = _dedup_same_class_orders(_unique, protected=_administered)
    # A priorPrescription (Issue #2615) to a request dropped as an exact
    # duplicate points at the kept one; to a request not emitted, it is dropped.
    _kept_ids = {m.get("id") for m in _kept}
    for _mr in _kept:
        _prior = str((_mr.get("priorPrescription") or {}).get("reference", "")).split("/")[-1]
        if not _prior:
            continue
        _prior = ctx.mr_aliases.get(_prior, _prior)
        if _prior in _kept_ids and _prior != _mr.get("id"):
            _mr["priorPrescription"] = {"reference": f"MedicationRequest/{_prior}"}
        else:
            _mr.pop("priorPrescription", None)
    return _kept


def _dedup_medication_requests(mrs: list[dict], aliases: dict[str, str] | None = None) -> list[dict]:
    """Drop MedicationRequests that are byte-identical duplicates on
    (drug text, authoredOn date, first-dosage text, first-route code).

    Issue #1177: 247 (patient, authoredOn) buckets in the JP p=10000
    sample emit ≥2 MedicationRequests whose drug + dose + route are
    literally the same. Downstream med-reconciliation fires a false
    duplicate-order alert on all 247, cumulative-dose calculators
    double-count, and current-meds panels double-list. Multiple CIF
    order sources (chronic list + episode-specific + inpatient
    add-on) can converge on the same effective order — the CIF layer
    could dedup at source, but a final-emit dedup here also protects
    against future new order sources landing without their own guard.

    Keeps the first occurrence per key; drops later duplicates. Never
    coalesces different-formulation entries (different dose OR route
    OR authoredOn day = distinct key, retained). No RNG involvement.
    """
    seen: dict[tuple[str, str, str, str], str] = {}
    out: list[dict] = []
    for mr in mrs:
        med_text = ""
        med = mr.get("medicationCodeableConcept")
        if isinstance(med, dict):
            med_text = str(med.get("text", "") or "").strip().lower()
        authored = str(mr.get("authoredOn", ""))[:10]  # date-precision, ignore TZ
        dose_text = ""
        route_code = ""
        di = mr.get("dosageInstruction") or []
        if di and isinstance(di[0], dict):
            di0 = di[0]
            dose_text = str(di0.get("text", "") or "").strip().lower()
            route = di0.get("route")
            if isinstance(route, dict):
                coding = route.get("coding") or []
                if coding and isinstance(coding[0], dict):
                    route_code = str(coding[0].get("code", "") or "").strip().lower()
        key = (med_text, authored, dose_text, route_code)
        # Empty-drug-text rows fall through unchanged — we cannot decide
        # equality without a drug identity, and the earlier filter already
        # drops empty-display orders.
        if not med_text:
            out.append(mr)
            continue
        if key in seen:
            if aliases is not None and mr.get("id"):
                aliases[str(mr["id"])] = seen[key]
            continue
        seen[key] = str(mr.get("id", "") or "")
        out.append(mr)
    return out


def _build_earliest_admin_map(mars: list) -> dict[str, str]:
    """Return ``{order_id: earliest MA effectiveDateTime}`` as ISO strings.

    Issue #967 helper. Mirrors `_build_medication_admin`'s field selection —
    ``effectiveDateTime = actual_datetime or scheduled_datetime`` — so the
    clamp compares like-for-like with what will actually be emitted. Blank /
    missing MA entries contribute nothing; ``min`` over an empty group yields
    no key (caller reads via `.get(oid, "")`).

    Naive ISO-8601 lexical `min` == chronological `min` because every value has
    the same `YYYY-MM-DDTHH:MM:SS[.ffffff]` shape (TZ is appended downstream by
    `_normalize_dt_fields`, not by the builders).
    """
    out: dict[str, str] = {}
    for mar in mars:
        oid = mar.get("order_id", "") if isinstance(mar, dict) else getattr(mar, "order_id", "")
        if not oid:
            continue
        eff = ""
        if isinstance(mar, dict):
            eff = mar.get("actual_datetime") or mar.get("scheduled_datetime") or ""
        else:
            eff = getattr(mar, "actual_datetime", None) or getattr(mar, "scheduled_datetime", None) or ""
        eff = str(eff or "")
        if not eff:
            continue
        prev = out.get(oid)
        if prev is None or eff < prev:
            out[oid] = eff
    return out


def _extract_chronic_codes(patient_data: dict) -> list[str]:
    """Return the ordered list of chronic-condition ICD codes for a patient.

    Order matters — `primary_condition_ref_from_codes` uses the list index
    as the chronic Condition's suffix (`cond-chronic-{pat}-{i:02d}`), which
    must line up with `_build_conditions`' own iteration.
    """
    out: list[str] = []
    for _c in (patient_data or {}).get("chronic_conditions", []) or []:
        if isinstance(_c, str):
            out.append(_c)
        elif isinstance(_c, dict):
            out.append(_c.get("code", ""))
        else:
            out.append(getattr(_c, "code", ""))
    return out


def _bb_discharge_medication_requests(ctx: BundleContext) -> list[dict]:
    """Emit `discharge_prescription.items[]` as MedicationRequest (Issue #445).

    `CIFPatientRecord.discharge_prescription` reached the CSV adapter and the discharge
    summary narrative but no FHIR builder, so take-home and outpatient-renewal
    prescriptions were dropped from the FHIR export — a CIF→FHIR no-drop violation.
    This builder closes that path; it reads only existing CIF and draws no randomness, so
    every other resource type stays byte-identical.

    One prescription belongs to one encounter (CIF records carry exactly one), so the
    sequence numbers restart per record and feed both the id suffix and `orderInRp`.
    """
    out: list[dict] = []
    rx = ctx.record.get("discharge_prescription")
    if not rx:
        return out
    items = get_attr_or_key(rx, "items", None) or []
    if not items:
        return out

    encounters = ctx.record.get("encounters") or []
    if not encounters:
        return out
    enc = encounters[0]
    enc_id = get_attr_or_key(enc, "encounter_id", "") or ctx.primary_enc_id
    enc_type = str(get_attr_or_key(enc, "encounter_type", "") or "")

    issue_date = str(get_attr_or_key(rx, "issue_date", "") or "")
    discharge_dt = str(get_attr_or_key(enc, "discharge_datetime", "") or "")
    # `authoredOn` is min=1 in JP_MedicationRequest (JP Core 1.2.0). Before the
    # Issue #466 fix in `_simulate_patient`, the inpatient CIF `issue_date`
    # held the admission timestamp (7-15 days early) and needed to be replaced
    # here with `discharge_datetime`. That defect is fixed at the source, so
    # `issue_date` is now correct for both inpatient (= planned_discharge) and
    # outpatient (= visit start). `discharge_dt` remains as a fallback so a
    # future snapshot-truncation change cannot produce an empty cardinality.
    authored_on = issue_date or discharge_dt

    prescriber_id = str(get_attr_or_key(rx, "prescriber_id", "") or "")

    seq = 0
    for item in items:
        if not str(get_attr_or_key(item, "drug_name", "") or "").strip():
            continue  # blank drug name (CIF data quality) — same skip as _bb_medication_requests
        seq += 1
        # Issue #2610: a renewed / run-out prescription is closed as of the snapshot.
        _closure = ctx.rx_closures.get((str(enc_id), seq))
        if _closure and isinstance(item, dict):
            item = {**item, **_closure}
        out.append(
            _build_discharge_medication_request(
                item,
                ctx.patient_id,
                ctx.country,
                enc_id,
                enc_type,
                seq,
                authored_on,
                prescriber_id=prescriber_id,
                body=_encounter_body(ctx, str(enc_id)),
            )
        )
    # #1176 / #1179 follow-up (S104 verify): the discharge-Rx builder
    # bypassed the same-day same-class dedup guard applied to
    # `_bb_medication_requests`, so RAAS (ACE-I + ARB) pairs still
    # emerged when both drugs were on the take-home list. Chain both
    # dedups here too — exact-duplicate first, then class-collision.
    return _dedup_same_class_orders(_dedup_medication_requests(out))


def _patient_body(patient_data: dict | None) -> tuple[float, float] | None:
    """The patient's ``(height_cm, weight_kg)`` (the profile values the
    administrations are dosed from), or ``None`` without a weight (Issue #2991)."""
    data = patient_data or {}
    try:
        weight = float(data.get("weight_kg") or 0.0)
        height = float(data.get("height_cm") or 0.0)
    except (TypeError, ValueError):
        return None
    return (height, weight) if weight > 0 else None


def _encounter_body(ctx: BundleContext, encounter_id: str) -> tuple[float, float] | None:
    """The ``(height_cm, weight_kg)`` a weight-based dose is written for
    (Issue #3636): a child's body charted on the prescribing encounter (the
    weight Observation of that encounter), otherwise the profile body."""
    from clinosim.modules.population.encounter_anthropometry import child_encounter_body

    for enc in ctx.record.get("encounters") or []:
        if str(get_attr_or_key(enc, "encounter_id", "") or "") == str(encounter_id):
            charted = child_encounter_body(
                ctx.patient_data, str(encounter_id), get_attr_or_key(enc, "admission_datetime", None), ctx.country
            )
            if charted is not None:
                return charted
            break
    return _patient_body(ctx.patient_data)


def build_order_in_rp_map(orders: list) -> dict[str, int]:
    """Per-encounter medication order 出現順 → orderInRp 番号(1-based)map を返す。

    JP Core JP_MedicationRequest / JP_MedicationAdministration の
    identifier:orderInRp slice に使う。同一 order_id で MR / MA 双方が
    同じ番号を得るため、両 builder が同 map を再計算しても結果が一致する
    ことを前提にしている(deterministic な iteration 順)。
    """
    result: dict[str, int] = {}
    per_enc: dict[str, int] = {}
    for order in orders:
        if order.get("order_type") != "medication":
            continue
        if not (order.get("display_name") or "").strip():
            continue
        eid = order.get("encounter_id", "") or ""
        per_enc[eid] = per_enc.get(eid, 0) + 1
        oid = order.get("order_id", "") or ""
        if oid:
            result[oid] = per_enc[eid]
    return result


def _bb_medication_admins(ctx: BundleContext) -> list[dict]:
    out: list[dict] = []
    # C5-07 (history chain): build the set of MedicationRequest ids
    # that WILL be emitted so we can drop MAR.request references that would
    # otherwise dangle (was 4 orphan refs in baseline — CIF corner case where
    # a supportive Order is created but not persisted into record.orders while
    # the corresponding MAR is). Reference integrity > preserving a broken link.
    _mr_ids: set[str] = set()
    _primary_enc_id = ctx.primary_enc_id
    # CY6-04 / CY6-25 (Chain-6, 2026-07-11): build order_id → order_code map so
    # MAR builder can inherit the parent Order's authoritative YJ / RxNorm code
    # (previously the MAR builder re-derived code via English code_mapping,
    # missing JP-text drug names like "エルカトニン" / "乳酸リンゲル液" that
    # bypass the English keys). CO-8 fixed the MR-side; MAR-side
    # requires this join because MAR records don't carry code_yj directly.
    _order_code_by_id: dict[str, str] = {}
    for order in ctx.record.get("orders", []) or []:
        if order.get("order_type") == "medication":
            if not (order.get("display_name") or "").strip():
                continue
            _base_oid = order.get("order_id", "") or ""
            # Issue #738 + #853: mirror the MR builder's exact id construction
            # (`resource_id = _resolve_mr_id(order.get("order_id"))` at
            # medications.py:_build_medication_request). The pre-#738 code
            # prepended `{encounter_id}-` to build `_mr_id`, matching a stale
            # double-prefix format the MR builder had already dropped. The
            # mismatch made 100% of MAR.request.reference look "dangling" to
            # the strip check below, so the walker popped every reference and
            # the shipped MAR-MR audit-trail link went from deterministic-but-
            # scoped to completely missing. Post-#853: `_resolve_mr_id` is the
            # widened, unconditional-opaque form (was `_resolve_antibiotic_mr_id`).
            _mr_id = _resolve_mr_id(_base_oid) if _base_oid else ""
            if _mr_id:
                _mr_ids.add(_mr_id)
            _oc = order.get("order_code", "") or ""
            if _base_oid and _oc:
                _order_code_by_id[_base_oid] = _oc
    # clinosim_feedback P1-4: JP_MedicationAdministration.identifier
    # slice orderInRp。同 order_id を参照する MedicationRequest と同じ
    # 番号にするため、`build_order_in_rp_map` の同一ロジックで再構築。
    _order_in_rp_by_oid = build_order_in_rp_map(ctx.record.get("orders", []) or [])
    _chronic_codes = _extract_chronic_codes(ctx.patient_data or {})
    # Issue #851: build order_id → parent Order lookup once so the MAR
    # builder can backfill dosage.text / dosage.route from the parent
    # Order's structured fields when the MA record itself carries only
    # a drug-name fallback in `dose` (continue-home-med / sliding-scale
    # / PRN paths where MA generation had no explicit dose to record).
    _order_by_oid = {o.get("order_id"): o for o in (ctx.record.get("orders") or []) if o.get("order_id")}
    # Issue #3483: the epinephrine doses of a resuscitation attempt are minutes
    # apart on purpose and are not scheduling duplicates.
    _resuscitation_doses: set[int] = set()
    # Issue #3690: the category follows the class of the Encounter the doses
    # are given in (doses dated in the ED phase of a via-ED admission are
    # moved to the ED bridge later and re-categorised there).
    _ma_enc = (ctx.record.get("encounters") or [{}])[0]
    _ma_encounter_type = str(
        (_ma_enc.get("encounter_type", "") if isinstance(_ma_enc, dict) else getattr(_ma_enc, "encounter_type", ""))
        or "inpatient"
    )
    for i, mar in enumerate(ctx.record.get("medication_administrations", [])):
        if not (mar.get("drug_name") or "").strip():
            continue
        # Inject the parent Order's code_yj so MAR emits authoritative coding.
        _oid = mar.get("order_id", "") or ""
        _parent_code = _order_code_by_id.get(_oid, "")
        if _parent_code and not mar.get("code_yj"):
            mar = dict(mar)
            mar["code_yj"] = _parent_code
        _resource = _build_medication_admin(
            mar,
            ctx.patient_id,
            i,
            ctx.country,
            encounter_id=ctx.primary_enc_id,
            primary_dx_code=ctx.primary_dx_code,
            rp_number="1",
            order_in_rp=str(_order_in_rp_by_oid.get(_oid, 1)),
            chronic_condition_codes=_chronic_codes,
            parent_order=_order_by_oid.get(_oid),
            patient_sex=str((ctx.patient_data or {}).get("sex", "") or ""),
            encounter_type=_ma_encounter_type,
        )
        _req = _resource.get("request") if isinstance(_resource, dict) else None
        if _req and isinstance(_req, dict):
            _ref = _req.get("reference", "")
            if _ref.startswith("MedicationRequest/"):
                _target = _ref[len("MedicationRequest/") :]
                # Issue #1217: prefer the post-dedup MR id set threaded
                # through by `_build_bundle`. Falls back to the pre-#1217
                # order-based `_mr_ids` when the caller has not populated
                # it (unit tests exercising this builder in isolation) so
                # the pre-fix baseline is preserved for those callers.
                _gate = ctx.emitted_mr_ids if ctx.emitted_mr_ids is not None else _mr_ids
                _alias = ctx.mr_aliases.get(_target, "")
                if _target not in _gate and _alias in _gate:
                    # Issue #2608: the order was emitted as an exact duplicate
                    # of another request; this administration carries that one.
                    _resource["request"] = {"reference": f"MedicationRequest/{_alias}"}
                elif _target not in _gate:
                    _resource.pop("request", None)  # drop the dangling ref
        out.append(_resource)
        if is_resuscitation_order(_oid):
            _resuscitation_doses.add(id(_resource))
    return _dedup_medication_admins(out, keep=_resuscitation_doses)


def _dedup_medication_admins(mas: list[dict], keep: set[int] | None = None) -> list[dict]:
    """Drop MedicationAdministration duplicates within the same hour bucket.

    Issue #1187 F5: a 25-day inpatient stay recorded 33 MedicationAdministration
    entries for a daily drug (atorvastatin) and 28 for another daily drug
    (amlodipine) — 33/25 = 1.32 doses/day for a 1/day prescription, and
    28/25 = 1.12 doses/day. The MAR-generator schedule for a `daily_drugs`
    entry emits only one dose per day (`admin_hours=[8]`), so the surplus
    comes from:

      * Duplicate CIF Orders for the same chronic drug both emitting MARs
        (before the #1177 MR dedup landed, and now for any surviving
        near-duplicate that eluded that guard's strict tuple key).
      * The STAT/day-0 ad-hoc first-dose path landing within the same hour
        as the scheduled-grid dose (the 90-min duplicate-avoidance window
        does not cover a chronic drug whose STAT flag is false).
      * Home-medication continuation orders that fire in parallel with an
        episode-specific order for the same drug.

    Key: (drug_name lower, hour-bucketed scheduled_datetime, patient
    reference). The hour bucket collapses jitter within the same slot.
    Empty `drug_name` or missing `effectiveDateTime` rows pass through
    unchanged (cannot key). First occurrence wins. A resource whose ``id()``
    is in ``keep`` is never dropped (Issue #3483: the epinephrine doses of a
    resuscitation attempt, a few minutes apart by design).
    """
    seen: set[tuple[str, str, str]] = set()
    out: list[dict] = []
    for ma in mas:
        med = ma.get("medicationCodeableConcept")
        drug = ""
        if isinstance(med, dict):
            drug = str(med.get("text", "") or "").strip().lower()
        # Look for effectiveDateTime or effectivePeriod.start.
        eff = ""
        raw_eff = ma.get("effectiveDateTime")
        if raw_eff:
            eff = str(raw_eff)
        else:
            per = ma.get("effectivePeriod")
            if isinstance(per, dict):
                eff = str(per.get("start", "") or "")
        subject = ""
        subj = ma.get("subject")
        if isinstance(subj, dict):
            subject = str(subj.get("reference", "") or "").strip()
        # Hour-bucket: `YYYY-MM-DDTHH` — a MAR is a discrete dose, not a
        # period. Two MARs in the same hour for the same drug on the same
        # patient are, at best, a scheduling artifact.
        hour_bucket = eff[:13] if len(eff) >= 13 else eff
        if not drug or not hour_bucket or (keep and id(ma) in keep):
            out.append(ma)
            continue
        key = (drug, hour_bucket, subject)
        if key in seen:
            continue
        seen.add(key)
        out.append(ma)
    return out


def _bb_procedures(ctx: BundleContext) -> list[dict]:
    # C4-17: Procedure.performer fallback to encounter
    # attending physician when the CIF procedure record has no
    # primary_surgeon_id (was 59% missing performer in baseline). Look up by
    # encounter_id; falls through to _build_procedure's own no-performer path
    # if no attending is available.
    _attending_by_enc: dict[str, str] = {}
    for _enc in ctx.record.get("encounters", []) or []:
        _eid = (_enc.get("encounter_id", "") if isinstance(_enc, dict) else getattr(_enc, "encounter_id", "")) or ""
        _att = (
            _enc.get("attending_physician_id", "")
            if isinstance(_enc, dict)
            else getattr(_enc, "attending_physician_id", "")
        ) or ""
        if _eid and _att:
            _attending_by_enc[_eid] = _att
    _procs = ctx.record.get("procedures", []) or []
    _enriched = []
    for proc in _procs:
        if not proc.get("primary_surgeon_id"):
            _eid = proc.get("encounter_id", "")
            _att = _attending_by_enc.get(_eid, "")
            if _att:
                proc = dict(proc)
                proc["primary_surgeon_id"] = _att
        _enriched.append(proc)
    out = [
        _build_procedure(proc, ctx.patient_id, i, ctx.country, record=ctx.record) for i, proc in enumerate(_enriched)
    ]
    # RM-6c: emit Procedure resources from PROCEDURE-type Orders
    # too. These are procedure/device items (compression device, splint, etc.)
    # that used to leak through the MedicationRequest path — RM-6a/b routed
    # them here at CIF creation. Emit a light-weight Procedure per Order.
    from clinosim.modules.output.fhir_r4.procedures.oxygen_therapy import is_oxygen_order

    proc_seq = len(out) + 1
    for order in ctx.record.get("orders", []) or []:
        ot = order.get("order_type", "") if isinstance(order, dict) else getattr(order, "order_type", "")
        # OrderType enum stringifies to its value
        if str(ot) not in ("procedure", "OrderType.PROCEDURE"):
            continue
        # Oxygen-therapy orders are emitted by `_bb_oxygen_therapy` with a
        # session-derived performedPeriod, SNOMED coding, and no misleading
        # bodySite placeholder — skip them here so we do not emit a duplicate
        # point-in-time Procedure with the generic order-derived shape.
        if is_oxygen_order(order):
            continue
        display = order.get("display_name", "") if isinstance(order, dict) else getattr(order, "display_name", "")
        enc_id = order.get("encounter_id", "") if isinstance(order, dict) else getattr(order, "encounter_id", "")
        order_id = order.get("order_id", "") if isinstance(order, dict) else getattr(order, "order_id", "")
        ordered_by = order.get("ordered_by", "") if isinstance(order, dict) else getattr(order, "ordered_by", "")
        ordered_dt = (
            order.get("ordered_datetime", "") if isinstance(order, dict) else getattr(order, "ordered_datetime", "")
        )  # noqa: E501
        _lang = lang_for(ctx.country)
        _profile = profile_meta("Procedure", ctx.country)
        # C4-03/18: PROCEDURE-Order path lacked
        # Procedure.category. Bind SNOMED 277132007 (Therapeutic procedure,
        # SNOMED CT) — these are treatment-side procedures (splint / bandage /
        # wound care / etc.) routed to PROCEDURE by emergency.py's _procedure_kw
        # filter. category is a Procedure.category coding, well-known SNOMED
        # concept from https://build.fhir.org/valueset-procedure-category.html.
        _cat_lang = lang_for(ctx.country)
        # Issue #474 / #2408: treatment-side procedures (splint / bandage /
        # wound care / O2 …) take their JP name from the procedure-name
        # resolver, so English does not leak into JP `Procedure.code.text`.
        _code_text = localize_procedure_name(display, lang_for(ctx.country)) if display else "Procedure"
        # Issue #854 Bucket A: opaque Procedure.id via the shared resolver.
        # Structural key = pre-#854 id body (``proc-order-{order_id}`` or
        # ``proc-order-{patient_id}-{seq:04d}``) so consumers can recover it
        # verbatim from identifier[] under PROCEDURE_KEY_SYSTEM.
        _proc_structural_key = f"proc-order-{order_id}" if order_id else f"proc-order-{ctx.patient_id}-{proc_seq:04d}"
        # Issue #1282 Sub-B: consult the display-name → SNOMED CT
        # crosswalk. When a common clinical procedure (hemodialysis,
        # CRRT, wound care, triage, oxygen therapy, etc.) is
        # recognised by keyword in the free-text Order display name,
        # attach the verified SNOMED coding so downstream analytics
        # filtering by `Procedure.code.coding[*].code` can find it.
        # Unmatched entries fall through to text-only emit (pre-#1282
        # behaviour), and `code.text` still carries the localised
        # display so consumers doing free-text keyword search remain
        # unaffected.
        _code_field: dict = {"text": _code_text}
        _snomed_code = snomed_for_phrase(display)
        if _snomed_code is not None:
            # Registry code and English preferred term (dual slot, Issue #2363);
            # the localized name stays in code.text.
            _code_field["coding"] = [system_coding("snomed-ct", _snomed_code, lang_for(ctx.country))]
        procedure_res: dict = {
            "resourceType": "Procedure",
            "id": _resolve_procedure_id(_proc_structural_key),
            "identifier": [wrap_as_identifier(_proc_structural_key, PROCEDURE_KEY_SYSTEM)],
            **_profile,
            "status": "completed",
            "category": dual_slot_concept("snomed-ct", "277132007", _cat_lang),
            "code": _code_field,
            "subject": patient_ref(ctx.patient_id),
        }
        if enc_id:
            procedure_res["encounter"] = encounter_ref(enc_id)
            # CY7-17 (Chain-7): reasonReference to encounter primary Condition.
            # Chronic-primary encounters resolve to the patient-scoped chronic
            # Condition; acute-primary encounters keep the encounter-scoped id.
            # Issue #1222: skip reasonReference when the encounter's primary
            # dx is a Z-chapter visit-reason code — no Condition was emitted
            # for it (Issue #916), so the reference would dangle. Prefer the
            # per-encounter admission dx (Issue #1215) so VAX companion
            # encounters correctly gate on Z23.
            from clinosim.modules.diagnosis.nonspecific_codes import (
                encounter_primary_dx_code,
                is_visit_reason_zcode,
            )
            from clinosim.modules.output.fhir_r4.conditions.primary_ref import primary_condition_ref

            _primary_dx_pr = encounter_primary_dx_code(ctx.record, enc_id)
            if not (_primary_dx_pr and is_visit_reason_zcode(_primary_dx_pr)):
                _primary_ref = primary_condition_ref(ctx.record, ctx.patient_id, enc_id)
                procedure_res["reasonReference"] = [{"reference": f"Condition/{_primary_ref}"}]
        if ordered_dt:
            procedure_res["performedDateTime"] = str(ordered_dt)
        if ordered_by:
            procedure_res["performer"] = [{"actor": {"reference": f"Practitioner/{ordered_by}"}}]
        # Issue #816 (P2-5): populate reasonCode with real ICD-10 coding
        # from encounter's clinical_diagnosis (same treatment session-88j P2-5a
        # gave to the CIF-procedures path in procedures.py). Order-derived
        # Procedures (splint/bandage/wound-care/O2/etc.) previously
        # emitted a hardcoded generic text — 48% of all Procedures fell
        # here and consumer views could not distinguish the indication.
        procedure_res["reasonCode"] = procedure_reason_codes(ctx.record, ctx.country)
        # CY7-18 (Chain-7): text-only bodySite fallback for order-derived
        # Procedures — the Order carries display_name but not a SNOMED site
        # code, so text is defensible.
        # Issue #3680: a wound-care Procedure of an ED visit whose protocol
        # codes the wound site (a laceration) carries that site.
        _wound_site = _visit_wound_site(ctx.record, enc_id)
        procedure_res["bodySite"] = (
            [dual_slot_concept("snomed-ct", _wound_site, _lang)]
            if _wound_site
            else [
                {
                    "text": t("fhir_text.body_site_unspecified", _lang),
                }
            ]
        )
        # CY7-19 (Chain-7): outcome default = Successful for completed status.
        procedure_res["outcome"] = dual_slot_concept("snomed-ct", "385669000", _cat_lang, fallback_display="Successful")
        out.append(procedure_res)
        proc_seq += 1
    return out


# Perf (2026-10-17): export-scoped cross-patient dedup for Practitioner
# resources. Each export processes 36k+ patient bundles; the pre-fix
# ``_bb_practitioners`` built the full ~500-staff roster inside every
# single bundle (relying on the ``written_ids`` dedup at write time to
# emit each Practitioner / PractitionerRole once), paying ~4M wasted
# ``_build_practitioner`` + ``_build_practitioner_role`` calls per
# export. Track emitted staff_ids at module scope — reset by
# ``reset_practitioner_cache`` at the start of each export — so an
# already-emitted practitioner is BUILT once total instead of once per
# patient. The downstream write() dedup is unchanged; this just
# avoids the upstream build cost.
_PRACTITIONER_EMITTED: set[str] = set()


def reset_practitioner_cache() -> None:
    """Clear the cross-patient Practitioner emit tracker.

    Called by ``convert_cif_to_fhir`` at the start of each export so a
    second export in the same process rebuilds the roster from scratch.
    """
    _PRACTITIONER_EMITTED.clear()


@functools.cache
def _encounter_diagnosis_variants(condition_id: str) -> tuple[dict, ...]:
    """The ``diagnosis_variants`` of the encounter protocol ``condition_id``
    (empty for a disease id or a protocol without variants)."""
    from clinosim.modules.encounter.protocol import load_encounter_condition

    try:
        return tuple(load_encounter_condition(condition_id).get("diagnosis_variants") or ())
    except FileNotFoundError:
        return ()


def _visit_wound_site(record: dict, encounter_id: str) -> str:
    """SNOMED CT body structure of the wound of the ED visit ``encounter_id``
    (Issue #3680): the visit's encounter protocol (the record's ground-truth
    condition) lists ``diagnosis_variants`` with a ``body_site_snomed`` and the
    visit's primary diagnosis code names one of them. ``""`` otherwise."""
    from clinosim.modules.diagnosis.nonspecific_codes import encounter_primary_dx_code
    from clinosim.modules.encounter.protocol import visit_body_site

    names = ((record.get("condition_event") or {}).get("ground_truth_diseases")) or []
    if not names or not encounter_id:
        return ""
    variants = _encounter_diagnosis_variants(str(names[0]))
    return visit_body_site(variants, encounter_primary_dx_code(record, encounter_id)) if variants else ""


def _bb_practitioners(ctx: BundleContext) -> list[dict]:
    out: list[dict] = []
    emitted = _PRACTITIONER_EMITTED

    def add(staff_id: str) -> None:
        if not staff_id or staff_id in emitted:
            return
        emitted.add(staff_id)
        out.append(_build_practitioner(staff_id, ctx.roster_map, country=ctx.country))
        role = _build_practitioner_role(staff_id, ctx.roster_map, country=ctx.country)
        if role:
            out.append(role)

    for enc in ctx.record.get("encounters", []):
        add(enc.get("attending_physician_id", ""))
        add(enc.get("admitting_physician_id", ""))
        add(enc.get("discharging_physician_id", ""))
    for o in ctx.record.get("orders", []):
        add(o.get("ordered_by", ""))
        if o.get("result"):
            add(o["result"].get("performed_by", ""))
    for vs in ctx.record.get("vital_signs", []):
        add(vs.get("measured_by", ""))
    for mar in ctx.record.get("medication_administrations", []):
        add(mar.get("administered_by", ""))
    for proc in ctx.record.get("procedures", []):
        add(proc.get("primary_surgeon_id", ""))
        add(proc.get("anesthesiologist_id", ""))
    # RM-3: Immunization.performer.actor references (nurse admin).
    for imm in ctx.record.get("immunizations", []) or []:
        add(imm.get("administered_by", "") if isinstance(imm, dict) else getattr(imm, "administered_by", ""))
    # RM-1: nursing survey Observations use primary_nurse_id;
    # ensure the nurse is emitted even when not the primary_nurse of encounter.
    for enc in ctx.record.get("encounters", []) or []:
        add(enc.get("primary_nurse_id", "") if isinstance(enc, dict) else getattr(enc, "primary_nurse_id", ""))
        # Issue #3703: the ED nurse who authors the triage note.
        add(enc.get("triage_nurse_id", "") if isinstance(enc, dict) else getattr(enc, "triage_nurse_id", ""))
        # Issue #3874: the ED physician of a via-ED stay (the bridge Encounter's attender).
        add(enc.get("ed_physician_id", "") if isinstance(enc, dict) else getattr(enc, "ed_physician_id", ""))
    # C2-09: also emit every pharmacist in the roster so
    # CareTeam.participant refs to `Practitioner/PH-*` (C1-15 fix) resolve.
    # Pharmacists are assigned deterministically by encounter-id hash in
    # fhir_r4/encounters/care_team.py, so any pharmacist in the roster might be referenced.
    for sid, staff in (ctx.roster_map or {}).items():
        if (staff.get("role", "") or "") == "pharmacist":
            add(sid)
    # C5-25 (Chain 3): allied-health staff (PT/OT/ST/MSW/RD) are populated by
    # generate_roster but not yet referenced by CareTeam (2-name scope
    # invariant AD-64 until β-JP-1 multi-disciplinary expansion). Emit them
    # here so the hospital's Practitioner registry is complete — matches JP
    # EHR practice where staff master data lists all licensed clinicians
    # regardless of encounter participation.
    _allied_roles = {
        "physical_therapist",
        "occupational_therapist",
        "speech_therapist",
        "medical_social_worker",
        "dietitian",
    }
    for sid, staff in (ctx.roster_map or {}).items():
        if (staff.get("role", "") or "") in _allied_roles:
            add(sid)
    # Issue #915: emit the remaining roster (radiologists + specialty
    # physicians in departments that may see no encounters in a small
    # cohort — DR-EM in a cohort with no ED visits, DR-GS in a cohort
    # with no surgery admissions, DR-NU / DR-ME / DR-RE whose
    # encounters route through internal_medicine via
    # `hospital_operations.yaml::department_rollup`). Pre-fix, these
    # staff members existed in the in-memory roster but never entered
    # `Practitioner.ndjson`, breaking the "roster completeness"
    # invariant that JP hospital master data (医療機関スタッフマスタ) is
    # expected to satisfy — a consumer listing all clinicians for a
    # site sees fewer people than the hospital actually employs.
    # Mirrors the pharmacist / allied-health full-emit pattern above.
    for sid, staff in (ctx.roster_map or {}).items():
        add(sid)
    return out


# FHIR-standard antibiotic susceptibility interpretation labels
# (v3-ObservationInterpretation; standard 3-value enum, localized for display only).


# --- Nursing flowsheet Observations (NEWS2 / GCS / Braden / Morse / ADL / I&O) ---
