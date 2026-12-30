"""FHIR R4 Condition resource builder (FA-1 conditions).

Extracted verbatim from ``fhir_r4_adapter``. Self-contained: imports only
leaf data, shared helpers, and stdlib/first-party deps — never the adapter.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from typing import Any

from clinosim.codes import data_table, get_system_uri, system_key_for, tho
from clinosim.codes import lookup as code_lookup
from clinosim.codes.snomed import snomed_for
from clinosim.countries import country_code as _country_code
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.loader import condition_stage_display, map_diagnosis_code
from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules._shared import get_attr_or_key, is_admitted_via_ed
from clinosim.modules.diagnosis.nonspecific_codes import is_visit_reason_zcode
from clinosim.modules.diagnosis.visit_diagnosis_refinement import visit_code_refines_problem
from clinosim.modules.disease.protocol import working_diagnosis_code
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    CONDITION_KEY_SYSTEM,
    DIALYSIS_CKD_CODE,
    DIALYSIS_CKD_SOURCE_CODE,
    DIALYSIS_STATUS_CODE,
    chronic_condition_id,
    chronic_condition_key,
    chronic_condition_ranks,
    encounter_admission_condition_id,
    encounter_admission_condition_key,
    encounter_primary_condition_id,
    encounter_primary_condition_key,
    encounter_secondary_condition_id,
    encounter_secondary_condition_key,
    needs_admission_diagnosis_condition,
    primary_merges_into_chronic,
    problem_codes_for_coding,
)
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    is_chronic_primary as _encounter_primary_is_chronic,
)
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import (
    build_diagnosis_codeable_concept,
    display_entry,
    dual_slot_concept,
    infer_severity,
    severity_coding,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_date, to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import wrap_as_identifier
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.modules.population.condition_mutex import (
    E11_UNCOMPLICATED_CODE,
    is_complicated_diabetes_code,
    redundant_uncomplicated_diabetes_indices,
)
from clinosim.modules.triage.engine import ed_arrival

# Condition.stage.summary SNOMED coding for staging systems with an unambiguous,
# authoritatively-verified (tx.fhir.org $lookup) SNOMED CT concept. Keys are the
# exact stage strings produced by patient.activator._generate_stage — the drift
# guard test_every_generated_stage_is_mapped fails loud if activator adds a value
# without a code here (whitelist-drift bug class).
#
# Post-CO-6 (Chain 4, 2026-07-11): every stage system used by _generate_stage now
# has a verified SNOMED coding. Previously-text-only entries (GOLD 4, asthma
# severity 4-tier, hypertension stage 1-2, CCS angina I-III). Phase 3.β.6
# (#1808 follow-up): the 24-entry stage → SNOMED mapping now lives in
# `clinosim/codes/data/snomed-maps.yaml` (`stage`) and resolves via
# `clinosim.codes.snomed.snomed_for("stage", label)`. The
# authority SNOMED display stays in snomed-ct.yaml and is still fetched
# via `snomed_text(code, lang)` at emit time.

# CY8-23 fix:Condition.bodySite mapping。
# 特定の解剖学的部位を持つ疾患について SNOMED body structure コードを付与。
# 非部位性(高血圧・糖尿病等)は bodySite emit しない = 100% 化はせず
# 臨床的に意味のある約 17 疾患に絞る。ICD prefix で match、no fabrication。
# Crosswalk + display SoT moved under META #1849 post-review:
#   `clinosim/codes/data/icd10-condition-bodysite-crosswalk.yaml` holds
#   the 17 ICD-10 prefix → SNOMED body-site mapping; displays resolve
#   via `snomed_text(code, lang)` against snomed-ct.yaml.
#   (hardcoded-audit Finding 9).


@cache
def _icd10_condition_bodysite_map() -> dict[str, str]:
    """Load the ICD-10 prefix → SNOMED body-site crosswalk."""

    raw = data_table("icd10-condition-bodysite-crosswalk")
    return {str(k).upper(): str(v) for k, v in (raw.get("crosswalk", {}) or {}).items()}


# Issue #744: JP-CLINS eCS DiagnosisType extension family.
#
# Spec: `StructureDefinition-jp-ecs-diagnosisType.json`
# - URL: http://jpfhir.jp/fhir/eCS/Extension/StructureDefinition/JP_eCS_DiagnosisType
# - Context: Condition only
# - value[x]: CodeableConcept, binding = http://hl7.org/fhir/ValueSet/ex-diagnosistype|4.0.1
#
# The value-set is the FHIR-standard ex-diagnosistype (Diagnosis Type) — code
# system `http://terminology.hl7.org/CodeSystem/ex-diagnosistype`. JP publishes a
# display overlay CS at
# `http://jpfhir.jp/core/terminology/CodeSystemJPDisplay/ex-diagnosistype`
# which reuses the FHIR codes verbatim, so only the FHIR system URI needs to
# be emitted for terminology conformance.
#
# clinosim maps its two Condition emit paths as follows:
# - encounter-diagnosis (per-encounter reason for visit) → `principal`
# - chronic (problem-list-item, patient-level)         → `clinical`
_JP_ECS_DIAGNOSIS_TYPE_EXT_URL = "http://jpfhir.jp/fhir/eCS/Extension/StructureDefinition/JP_eCS_DiagnosisType"
_EX_DIAGNOSISTYPE_SYSTEM = get_system_uri("hl7-ex-diagnosistype")

# Kept minimal: only the two codes clinosim currently emits. Adding more
# (differential / admitting / discharge / laboratory / radiology / …) is a
# targeted extension, not fabrication — every value in `ex-diagnosistype` is
# spec-defined.
_DIAGNOSIS_TYPE_DISPLAY_EN = {
    # the displays are HL7's own, read from its ex-diagnosistype CodeSystem file (clinosim.codes.tho)
    "principal": tho.display("ex-diagnosistype", "principal"),
    "clinical": tho.display("ex-diagnosistype", "clinical"),
    # Issue #912: admitting-diagnosis Condition emitted alongside the
    # principal (discharge) Condition when the admission dx differs from the
    # discharge dx and from every chronic Condition — carries the
    # ``Encounter.reasonCode`` code so the invariant
    # ``reasonCode ⊆ diagnosis[].condition.code`` holds.
    "admitting": tho.display("ex-diagnosistype", "admitting"),
    # Issue #1307: working_diagnoses secondary Condition — pregnancy
    # complications carried onto the delivery encounter and in-hospital
    # complications recorded during an active admission.
    "differential": tho.display("ex-diagnosistype", "differential"),
}


def _ecs_diagnosis_type_extension(code: str) -> dict:
    """Return the `JP_eCS_DiagnosisType` extension for a Condition (Issue #744).

    `code` is one of the FHIR standard `ex-diagnosistype` codes
    (see `_DIAGNOSIS_TYPE_DISPLAY_EN`). Caller gates on JP.
    """
    display = _DIAGNOSIS_TYPE_DISPLAY_EN.get(code, code)
    return {
        "url": _JP_ECS_DIAGNOSIS_TYPE_EXT_URL,
        "valueCodeableConcept": {
            "coding": [
                {
                    "system": _EX_DIAGNOSISTYPE_SYSTEM,
                    "code": code,
                    "display": display,
                }
            ]
        },
    }


def _bodysite_for(code: str, country: str) -> dict | None:
    """CY8-23 helper:ICD code prefix から SNOMED bodySite CodeableConcept を返す。"""
    if not code:
        return None
    key3 = code.split(".")[0].upper()
    snomed_code = _icd10_condition_bodysite_map().get(key3)
    if not snomed_code:
        return None
    lang = lang_for(country)
    disp = snomed_text(snomed_code, lang)
    return {
        "coding": [
            {
                "system": get_system_uri("snomed-ct"),
                "code": snomed_code,
                # Issue #3026: English SNOMED display; the label is text.
                **display_entry(code_lookup("snomed-ct", snomed_code, "en")),
            }
        ],
        **({"text": disp} if disp else {}),
    }


# Recorder / asserter for a problem-list Condition when the record has no encounter.
_FALLBACK_RECORDER_ID = "DR-IM-001"


@dataclass(frozen=True)
class _ConditionContext:
    """What every Condition of one CIF record shares."""

    patient_id: str
    country: str
    encounters: list[dict]
    deceased: bool
    patient_sex: str
    # The record has at least one resulted laboratory order (Issue #3693):
    # the principal diagnosis cites laboratory results only then.
    has_labs: bool = False
    # Earliest Encounter start of the patient across all records under the key
    # "" (Issue #3694) and per chronic condition code (Issue #3826); empty when
    # the caller did not compute it (single-record callers).
    first_seen: Mapping[str, str] = field(default_factory=dict)
    # The patient's problem-list codes, so a code ICD-10-CM combines with another of them is emitted as the
    # combination code (US hypertension with CKD, Issue #5089).
    chronic_codes: tuple[str, ...] = ()

    @property
    def country_code(self) -> str:
        return _country_code(self.country)

    @property
    def lang(self) -> str:
        return lang_for(self.country_code)

    @property
    def encounter(self) -> dict:
        return self.encounters[0] if self.encounters else {}

    @property
    def encounter_id(self) -> str:
        return self.encounter.get("encounter_id", "")

    @property
    def is_inpatient(self) -> bool:
        return self.encounter.get("encounter_type", "") == "inpatient"

    @property
    def admission_dt(self) -> str:
        return self.encounter.get("admission_datetime", "")

    @property
    def onset_dt(self) -> str:
        """Start of the encounter diagnosis of this stay: the ED arrival for a stay admitted through the
        ED (the patient presented, and the ED orders were written, before the admission time), else the
        admission time (Issue #4909)."""
        admission = self.admission_dt
        if not admission or not is_admitted_via_ed(self.encounter):
            return admission
        parsed = _parse_naive(admission)
        return ed_arrival(parsed).isoformat() if parsed is not None else admission

    def recorded_dt(self, code: str = "") -> str:
        """``recordedDate`` of a problem-list Condition: when it was first
        entered in the record, i.e. the earliest Encounter start of the
        records that carry ``code`` (Issue #3826), or of all the patient's
        records when no code is given (Issue #3694); never later than this
        record's own start."""
        own = self.admission_dt
        first = self.first_seen.get(code, "") if code else self.first_seen.get("", "")
        if first and code.startswith("birth:"):
            # A record dated before the delivery still lists the birth from
            # the patient's periods; it is history from the first later visit.
            return first
        if not first or not own:
            return own
        a, b = _parse_naive(first), _parse_naive(own)
        return first if a is not None and b is not None and a < b else own

    @property
    def discharge_dt(self) -> str:
        return self.encounter.get("discharge_datetime", "")

    @property
    def is_resolved_at_discharge(self) -> bool:
        """An inpatient stay that ended with the patient alive."""
        return bool(self.is_inpatient and self.discharge_dt and not self.deceased)

    def mapped(self, code: str) -> str:
        return map_diagnosis_code(code, self.country, sex=self.patient_sex, chronic_codes=self.chronic_codes)


def _condition_skeleton(
    ctx: _ConditionContext,
    *,
    condition_id: str,
    structural_key: str,
    diagnosis_type: str | None,
    clinical_status: str,
    category: str,
    mapped_code: str,
) -> dict[str, Any]:
    """The elements every Condition starts with, in emit order. ``diagnosis_type``
    adds the JP eCS DiagnosisType extension after ``meta`` (``None``: no extension)
    when the country applies JP-CLINS (Issue #3145)."""
    ecs = country_profile(ctx.country_code).uses("jp_clins")
    return {
        "resourceType": "Condition",
        "id": condition_id,
        "identifier": [wrap_as_identifier(structural_key, CONDITION_KEY_SYSTEM)],
        # C2-20: JP Core Condition profile.
        **profile_meta("Condition", ctx.country_code),
        **({"extension": [_ecs_diagnosis_type_extension(diagnosis_type)]} if ecs and diagnosis_type else {}),
        "clinicalStatus": dual_slot_concept("hl7-condition-clinical", clinical_status, ctx.lang),
        "verificationStatus": dual_slot_concept("hl7-condition-ver-status", "confirmed", ctx.lang),
        "category": [dual_slot_concept("hl7-condition-category", category, lang_for(ctx.country))],
        "code": build_diagnosis_codeable_concept(
            mapped_code, system_key_for("diagnosis", ctx.country_code), ctx.country
        ),
        "subject": patient_ref(ctx.patient_id),
    }


def _parse_naive(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def record_first_start(record: dict) -> str:
    """Earliest Encounter start of one CIF record (ISO string, "" if none).

    A via-ED stay starts at the ED arrival (the bridge Encounter's start),
    ``ed_arrival(admission)`` (Issue #3694)."""
    best: tuple[datetime, str] | None = None
    for enc in record.get("encounters") or []:
        raw = str(get_attr_or_key(enc, "admission_datetime", "") or "")
        parsed = _parse_naive(raw) if raw else None
        if parsed is None:
            continue
        if is_admitted_via_ed(enc):
            parsed = ed_arrival(parsed)
            raw = parsed.isoformat()
        if best is None or parsed < best[0]:
            best = (parsed, raw)
    return best[1] if best else ""


def _record_has_lab_results(record: dict) -> bool:
    """Whether the record carries a resulted laboratory order (the source of
    the lab Observations of the stay; blood-bank typing is emitted separately
    and does not count)."""
    for order in record.get("orders") or []:
        order_type = get_attr_or_key(order, "order_type", "")
        if str(getattr(order_type, "value", order_type)).lower() != "lab":
            continue
        if get_attr_or_key(order, "result") and get_attr_or_key(order, "display_name", "") != "Type_and_screen":
            return True
    return False


def _evidence(ctx: _ConditionContext, label_key: str) -> list[dict]:
    """CY6-19: text-only ``Condition.evidence`` naming what supported the
    diagnosis (R4 allows a text-only code; no fabricated coding)."""
    return [{"code": [{"text": t(label_key, ctx.lang)}]}]


def _set_recorder(cond: dict, practitioner_id: str) -> None:
    """C2-31 / CY8-22: the diagnosing physician both records and asserts."""
    cond["recorder"] = {"reference": f"Practitioner/{practitioner_id}"}
    cond["asserter"] = {"reference": f"Practitioner/{practitioner_id}"}


def _stage(stage: str, country: str) -> list[dict]:
    """``Condition.stage`` for a non-cancer clinical stage (NYHA class, CKD G,
    GOLD, hypertension stage, CCS, …): the value in ``summary.text``, plus a
    SNOMED coding when the staging system has a verified concept. ``type`` is a
    plain-text label — the former SNOMED 385356007 "Tumor stage finding" coding
    was clinically wrong for these stages and is intentionally not emitted."""
    # Issue #3032: the label and the stage type in the output language; the
    # SNOMED coding keeps its English display (code-mapping spec 5.3).
    summary: dict[str, Any] = {"text": condition_stage_display(stage, lang_for(country))}
    stage_snomed = snomed_for("stage", stage)
    if stage_snomed:
        summary["coding"] = [
            {
                "system": get_system_uri("snomed-ct"),
                "code": stage_snomed,
                **display_entry(code_lookup("snomed-ct", stage_snomed, "en")),
            }
        ]
    return [{"summary": summary, "type": {"text": t("condition_fhir.stage_type", lang_for(country))}}]


def _set_bodysite(cond: dict, code: str, country: str) -> None:
    """CY8-23: SNOMED ``bodySite`` for anatomically localisable diagnoses."""
    bodysite = _bodysite_for(code, country)
    if bodysite:
        cond["bodySite"] = [bodysite]


def _chronic_fields(chronic: Any) -> tuple[str, str, str, str]:
    """``(code, onset_date, severity, stage)`` of a chronic condition given as
    a bare code, a dict (production JSON path) or a ``ChronicCondition``
    dataclass (in-memory path)."""
    if isinstance(chronic, str):
        return chronic, "", "", ""
    return (
        get_attr_or_key(chronic, "code", ""),
        get_attr_or_key(chronic, "onset_date", ""),
        get_attr_or_key(chronic, "severity", ""),
        get_attr_or_key(chronic, "stage", ""),
    )


def _end_stage_problem_list(chronic_list: list) -> list:
    """The record's problem list with the CKD problem as the end-stage problem
    from the record that lists ``Z99.2`` on (Issues #4644, #4648): the ``N18``
    entry becomes ``N18.6`` (JP folds it to ``N18.5`` on emit), a Condition of
    its own that begins when the dialysis dependence does (the onset of the
    ``Z99.2`` entry). A record before it keeps the staged ``N18`` problem."""
    fields = [_chronic_fields(c) for c in chronic_list]
    dialysis = next((f for f in fields if f[0] == DIALYSIS_STATUS_CODE), None)
    if dialysis is None:
        return chronic_list
    out: list = []
    for chronic, (code, onset, severity, stage) in zip(chronic_list, fields, strict=True):
        if code == DIALYSIS_CKD_SOURCE_CODE:
            chronic = {
                "code": DIALYSIS_CKD_CODE,
                "onset_date": dialysis[1] or onset,
                "severity": severity,
                "stage": stage,
            }
        out.append(chronic)
    return out


def _build_conditions(
    record: dict, patient_id: str, country: str, first_seen: Mapping[str, str] | None = None
) -> list[dict]:
    """Build FHIR Condition resources from diagnosis and chronic conditions.

    Generates, in order: the primary encounter diagnosis, the admission
    diagnosis, secondary (working) diagnoses, the patient's chronic
    conditions and past births. Deduplicates by the full emitted diagnosis code
    (Issue #3333): distinct codes that share a 3-character ICD-10 category
    (E11.311 / E11.42 / E11.65) are distinct diagnoses and each keeps its own
    Condition, except that E11.9 (diabetes without complications) is not
    emitted beside a complication code (Issue #3873); two source codes that map to the same emitted code (JP maps
    several ICD-10-CM codes onto one MHLW code) are the same diagnosis.
    """
    chronic_list = _end_stage_problem_list(record.get("patient", {}).get("chronic_conditions", []))
    ctx = _ConditionContext(
        patient_id=patient_id,
        country=country,
        encounters=record.get("encounters", []),
        deceased=record.get("deceased", False),
        # Issue #957: US ICD-10-CM C50 splits into female (C50.919) / male
        # (C50.929) billable leaves, so every ``map_diagnosis_code`` call is
        # per-person. JP C50 is identity-mapped, so the sex is a no-op there.
        patient_sex=str(record.get("patient", {}).get("sex", "") or ""),
        has_labs=_record_has_lab_results(record),
        first_seen=first_seen or {},
        chronic_codes=tuple(
            problem_codes_for_coding([c for c in (_chronic_fields(x)[0] for x in chronic_list) if c], first_seen or {})
        ),
    )
    dx = record.get("clinical_diagnosis", {})
    seen_codes: set[str] = set()

    conditions: list[dict] = []
    primary = _primary_condition(ctx, record, dx, chronic_list, seen_codes)
    if primary is not None:
        conditions.append(primary)
    admission = _admission_condition(ctx, dx, chronic_list)
    if admission is not None:
        conditions.append(admission)
    # Issue #3597: a secondary diagnosis never repeats a code the encounter
    # already carries (the principal, the admission dx or a problem-list
    # entry), whether or not that Condition is emitted as its own resource.
    reserved = set(seen_codes)
    if admission is not None:
        reserved.add(admission["code"]["coding"][0].get("code", ""))
    reserved.update(ctx.mapped(code) for code in (_chronic_fields(c)[0] for c in chronic_list) if code)
    primary_raw = dx.get("discharge_diagnosis_code") or dx.get("admission_diagnosis_code", "")
    if primary_raw and not is_visit_reason_zcode(primary_raw):
        reserved.add(ctx.mapped(primary_raw))
    conditions.extend(_secondary_conditions(ctx, dx, seen_codes, reserved))
    conditions.extend(_chronic_conditions(ctx, chronic_list, seen_codes))
    conditions.extend(_past_birth_conditions(ctx, record, seen_codes))
    return conditions


def _apply_last_known_well(cond: dict, ctx: _ConditionContext) -> None:
    """Issue #3558: an acute stroke admission's Condition begins when the
    patient was last known well (``Encounter.last_known_well_datetime``), before the
    arrival; ``recordedDate`` stays the admission time. No-op otherwise."""
    lkw = ctx.encounter.get("last_known_well_datetime") if ctx.encounter else None
    if lkw:
        cond["onsetDateTime"] = to_fhir_datetime(lkw)


def _primary_condition(
    ctx: _ConditionContext, record: dict, dx: dict, chronic_list: list, seen_codes: set[str]
) -> dict | None:
    """The encounter's primary (discharge, else admission) diagnosis."""
    dx_code = dx.get("discharge_diagnosis_code") or dx.get("admission_diagnosis_code", "")
    # Issue #916: Z-chapter visit-reason codes (Z00.0 general medical,
    # Z09 follow-up, Z23 immunization, Z12/Z13 screening, …) are not
    # clinical Conditions — they describe *reasons for encountering the
    # health system*. They already appear on ``Encounter.reasonCode``
    # (encounter.py) and ``Immunization`` (self-describing resource);
    # emitting a duplicate resolved same-day ``Condition`` for them
    # pollutes the problem list. 43.3 % of Conditions at v0.5.0 were
    # Z-code pseudo-diagnoses; the fix here is to skip the Condition
    # emission (encounter.py mirror in the ``diagnosis[]`` /
    # ``reasonReference`` slots so no dangling refs remain).
    if not dx_code or is_visit_reason_zcode(dx_code) or _encounter_primary_is_chronic(record):
        return None
    base_code = dx_code.split(".")[0]
    seen_codes.add(ctx.mapped(dx_code) or dx_code)

    # Determine severity from physiological states
    severity = infer_severity(record)

    # CY6-21 (Chain-6): acute encounter-diagnosis severity fallback.
    # ED visits sampled from encounter YAMLs carry a severity category
    # ("mild"/"moderate"/"severe") on Encounter (AD-65 Bug C
    # fix stored it as Encounter.severity). Use it when neither the
    # physiological-state inference nor chronic inheritance produced a
    # severity, so acute non-chronic Z00 / R07 / T14 / etc. no longer
    # emit without severity. Only fires for non-Z encounter dx (Z-codes
    # denote health-check / preventive care where severity is absent
    # by design).
    if not severity and not base_code.startswith("Z"):
        enc_severity = ctx.encounter.get("severity", "") or ""
        if enc_severity:
            severity = enc_severity

    # clinicalStatus: resolved if discharged alive, active if deceased (didn't
    # resolve). A primary that is one of the patient's chronic conditions never
    # reaches here: it is carried by the chronic Condition (early return above).
    if ctx.is_inpatient:
        clinical_status = "active" if ctx.deceased or not ctx.discharge_dt else "resolved"
    else:
        clinical_status = "resolved"
    # Issue #4891: a specific visit code that states a problem-list disease of its family more
    # precisely (a CKD stage, a chronic diabetic complication) is the ongoing disease, not an
    # episode: it stays active after the stay (``visit_diagnosis_refinement.yaml``).
    refines_problem = visit_code_refines_problem(dx_code) and any(
        c and c.split(".")[0] == base_code for c in (_chronic_fields(x)[0] for x in chronic_list)
    )
    if refines_problem:
        clinical_status = "active"

    # Issue #854 Bucket B (PR-condition): opaque Condition.id.
    # Structural key = pre-#854 id body (without ``cond-`` prefix).
    cond = _condition_skeleton(
        ctx,
        condition_id=encounter_primary_condition_id(ctx.patient_id, ctx.encounter_id),
        structural_key=encounter_primary_condition_key(ctx.patient_id, ctx.encounter_id),
        diagnosis_type=None,
        clinical_status=clinical_status,
        category="encounter-diagnosis",
        mapped_code=ctx.mapped(dx_code),
    )
    # Issue #744: JP_Condition_eCS must-support `extension:eCS_DiagnosisType`
    # (spec binding: http://hl7.org/fhir/ValueSet/ex-diagnosistype|4.0.1).
    # Encounter-diagnosis Condition is the reason-for-visit → `principal`
    # (matches the FHIR-standard code and the JP display CS
    # `http://jpfhir.jp/core/terminology/CodeSystemJPDisplay/ex-diagnosistype`).
    # Placed after `subject`, unlike the other kinds.
    if country_profile(ctx.country_code).uses("jp_clins"):
        cond.setdefault("extension", []).append(_ecs_diagnosis_type_extension("principal"))

    if severity:
        cond["severity"] = severity_coding(severity, ctx.country)

    # Clinical presentation + supporting labs (a chronic primary is carried by
    # the chronic Condition and never reaches here).
    cond["evidence"] = _evidence(
        ctx,
        "condition_evidence.clinical_and_labs" if ctx.has_labs else "condition_evidence.clinical_presentation",
    )

    if ctx.admission_dt:
        # Encounter-diagnosis onset = admission time (full datetime). Issue #821
        # (N-7): consumer time-series UIs sort by these fields and were
        # broken by date-only precision.
        cond["onsetDateTime"] = to_fhir_datetime(ctx.onset_dt)
        cond["recordedDate"] = to_fhir_datetime(ctx.admission_dt)
        _apply_last_known_well(cond, ctx)

    if ctx.encounters:
        cond["encounter"] = encounter_ref(ctx.encounter_id)
        attending = ctx.encounter.get("attending_physician_id", "")
        if attending:
            _set_recorder(cond, attending)

    # CY8-24: abatementDateTime = discharge for an acute episode (cellulitis,
    # pneumonia, …) whose encounter has completed. Chain F: never for a
    # deceased patient (the diagnosis did not resolve).
    if ctx.encounters and not ctx.deceased and not refines_problem:
        discharge = ctx.encounter.get("discharge_datetime", "")
        if discharge and ctx.encounter.get("status", "") in ("completed", "finished"):
            # Issue #821 (N-7): abatement is the discharge time (full datetime).
            cond["abatementDateTime"] = to_fhir_datetime(discharge)

    _set_bodysite(cond, dx_code, ctx.country)
    return cond


def _admission_condition(ctx: _ConditionContext, dx: dict, chronic_list: list) -> dict | None:
    """Issue #912: an admitting-diagnosis Condition when the admission dx differs
    from the primary dx and from every chronic Condition, so the invariant
    ``Encounter.reasonCode ⊆ diagnosis[].condition.code`` holds (45.4% of IMP
    encounters had an orphaned admission dx before). The encounter builder
    mirrors this decision (same helper) for its ``diagnosis[].use=AD`` entry.

    Its ICD base is deliberately not added to ``seen_codes``: e.g. a COPD
    exacerbation admission keeps three rows (primary J44.0 / admission J44.1 /
    chronic J44) as the audit trail."""
    admit_raw = dx.get("admission_diagnosis_code", "") or ""
    primary_raw = dx.get("discharge_diagnosis_code") or admit_raw
    # Issue #916: skip Z-chapter visit-reason codes (mirrors the primary path).
    if admit_raw and is_visit_reason_zcode(admit_raw):
        admit_raw = ""
    chronic_raw = [code for code in (_chronic_fields(c)[0] or "" for c in chronic_list) if code]
    admit_mapped = ctx.mapped(admit_raw) if admit_raw else ""
    primary_mapped = ctx.mapped(primary_raw) if primary_raw else ""
    chronic_mapped = [ctx.mapped(c) for c in chronic_raw]
    # Issue #1341: the raw AND the mapped codes must both say "admission dx is
    # orphaned". With OR, a JP hip fracture (admit S72.0, discharge S72.00 →
    # both S72.0 after mapping) emitted two S72.0 Conditions on one encounter.
    if not (
        ctx.encounter_id
        and needs_admission_diagnosis_condition(admit_raw, primary_raw, chronic_raw)
        and needs_admission_diagnosis_condition(
            admit_mapped,
            primary_mapped,
            chronic_mapped,
            primary_merged=primary_merges_into_chronic(primary_raw, chronic_raw),
        )
    ):
        return None
    cond = _condition_skeleton(
        ctx,
        condition_id=encounter_admission_condition_id(ctx.patient_id, ctx.encounter_id),
        structural_key=encounter_admission_condition_key(ctx.patient_id, ctx.encounter_id),
        diagnosis_type="admitting",
        # The working diagnosis at admission: resolved at a live discharge
        # (same rule as the primary path), active otherwise.
        clinical_status="resolved" if ctx.is_resolved_at_discharge else "active",
        category="encounter-diagnosis",
        mapped_code=admit_mapped,
    )
    # ``code.text`` takes the leaf display so it equals ``Encounter.reasonCode.text``
    # (the short name folds J44.1 to "COPD", not "COPD急性増悪"). Only when a
    # distinct leaf display exists.
    icd_system_key = system_key_for("diagnosis", ctx.country_code)
    leaf_display = code_lookup(icd_system_key, admit_mapped, ctx.lang) if admit_mapped else ""
    if leaf_display and leaf_display != admit_mapped:
        cond["code"]["text"] = leaf_display
    if ctx.encounters:
        cond["encounter"] = encounter_ref(ctx.encounter_id)
        attending = ctx.encounter.get("attending_physician_id", "") or ctx.encounter.get("admitting_physician_id", "")
        if attending:
            _set_recorder(cond, attending)
    if ctx.admission_dt:
        cond["onsetDateTime"] = to_fhir_datetime(ctx.onset_dt)
        cond["recordedDate"] = to_fhir_datetime(ctx.admission_dt)
        _apply_last_known_well(cond, ctx)
    if ctx.is_resolved_at_discharge:
        cond["abatementDateTime"] = to_fhir_datetime(ctx.discharge_dt)
    _set_bodysite(cond, admit_raw, ctx.country)
    cond["evidence"] = _evidence(ctx, "condition_evidence.admission_assessment")
    return cond


def _secondary_conditions(
    ctx: _ConditionContext, dx: dict, seen_codes: set[str], reserved: set[str] | None = None
) -> list[dict]:
    """Issue #1307: one encounter-diagnosis Condition per
    ``clinical_diagnosis.working_diagnoses`` entry — pregnancy complications
    carried onto the delivery encounter (``simulator/perinatal.py``) and
    in-hospital complications (``simulator/engine.py::
    _record_complication_on_active_encounter``)."""
    conditions: list[dict] = []
    entries = list(dx.get("working_diagnoses") or [])
    # Issue #3258: the external cause of an injury admission is one more
    # secondary encounter-diagnosis Condition.
    if dx.get("external_cause_code"):
        entries.append({"disease_id": dx["external_cause_code"], "source": "external_cause"})
    entries.extend({"disease_id": c, "source": "secondary_code"} for c in dx.get("secondary_diagnosis_codes") or [])
    for idx, wd in enumerate(entries):
        code_raw = working_diagnosis_code(str((wd.get("disease_id") or "") if isinstance(wd, dict) else ""))
        if not code_raw:
            continue
        mapped = ctx.mapped(code_raw)
        if not mapped:
            continue
        # The primary / a chronic Condition already owns this exact code.
        if mapped in seen_codes or mapped in (reserved or ()):
            continue
        seen_codes.add(mapped)
        if reserved is not None:
            reserved.add(mapped)
        onset_dt = str(wd.get("onset_datetime") or "") if isinstance(wd, dict) else ""
        source = str(wd.get("source") or "") if isinstance(wd, dict) else ""
        cond = _condition_skeleton(
            ctx,
            condition_id=encounter_secondary_condition_id(ctx.patient_id, ctx.encounter_id, idx),
            structural_key=encounter_secondary_condition_key(ctx.patient_id, ctx.encounter_id, idx),
            # "differential" is the closest ``ex-diagnosistype`` code for an
            # entry under active consideration; "secondary" is not in that value set.
            diagnosis_type="clinical" if source in ("external_cause", "secondary_code") else "differential",
            clinical_status="resolved" if ctx.is_resolved_at_discharge else "active",
            category="encounter-diagnosis",
            mapped_code=mapped,
        )
        if ctx.encounters:
            cond["encounter"] = encounter_ref(ctx.encounter_id)
            attending = ctx.encounter.get("attending_physician_id", "")
            if attending:
                _set_recorder(cond, attending)
        if onset_dt:
            cond["onsetDateTime"] = to_fhir_datetime(onset_dt)
            cond["recordedDate"] = cond["onsetDateTime"]
        elif ctx.admission_dt:
            cond["onsetDateTime"] = to_fhir_datetime(ctx.admission_dt)
            cond["recordedDate"] = cond["onsetDateTime"]
        if ctx.is_resolved_at_discharge:
            cond["abatementDateTime"] = to_fhir_datetime(ctx.discharge_dt)
        # Tell an in-hospital complication from a carried-over pregnancy
        # complication without parsing ICD chapters.
        cond["evidence"] = _evidence(
            ctx,
            "condition_evidence.in_hospital_complication"
            if source == "in_hospital_complication"
            else "condition_evidence.secondary_diagnosis",
        )
        _set_bodysite(cond, code_raw, ctx.country)
        conditions.append(cond)
    return conditions


def _chronic_conditions(ctx: _ConditionContext, chronic_list: list, seen_codes: set[str]) -> list[dict]:
    """One problem-list-item Condition per chronic condition the patient carries."""
    conditions: list[dict] = []
    # Issue #3873: E11.9 ("without complications") is not listed beside a
    # complication code; indices are kept so the other ids do not move.
    redundant = redundant_uncomplicated_diabetes_indices(chronic_list)
    # A record written before the complication was first recorded still lists
    # E11.9 (its own snapshot has no complication): that entry is superseded
    # from the day the patient's records first carry a complication code.
    superseded_from = min((ctx.first_seen[c] for c in ctx.first_seen if is_complicated_diabetes_code(c)), default="")
    # Issue #4392: an id follows the entry's ICD code, not its list position.
    ranks = chronic_condition_ranks([_chronic_fields(c)[0] for c in chronic_list])
    for i, chronic in enumerate(chronic_list):
        code, onset, severity, stage = _chronic_fields(chronic)
        if not code or i in redundant:
            continue
        superseded = bool(superseded_from) and code.startswith(E11_UNCOMPLICATED_CODE)
        # The staged CKD problem is superseded by the end-stage problem from the
        # patient's first record that carries it (Issue #4648).
        ckd_superseded_from = ctx.first_seen.get(DIALYSIS_CKD_CODE, "") if code == DIALYSIS_CKD_SOURCE_CODE else ""
        superseded = superseded or bool(ckd_superseded_from)
        mapped_code = ctx.mapped(code)
        if (mapped_code or code) in seen_codes:
            continue
        seen_codes.add(mapped_code or code)
        cond = _condition_skeleton(
            ctx,
            # C4-02: patient-scoped id so the per-encounter re-emissions collapse
            # in the adapter's dedup (was 10x the realistic problem-list count).
            condition_id=chronic_condition_id(ctx.patient_id, code, ranks[i]),
            structural_key=chronic_condition_key(ctx.patient_id, code, ranks[i]),
            # Issue #744: a general clinical finding, not the encounter's reason.
            diagnosis_type="clinical",
            clinical_status="inactive" if superseded else "active",
            category="problem-list-item",
            mapped_code=mapped_code,
        )
        if severity:
            cond["severity"] = severity_coding(severity, ctx.country)
        cond["evidence"] = _evidence(ctx, "condition_evidence.problem_list_prior")
        if stage:
            cond["stage"] = _stage(stage, ctx.country)
        if onset:
            cond["onsetDateTime"] = to_fhir_date(onset)
        if superseded:
            cond["abatementDateTime"] = to_fhir_datetime(ckd_superseded_from or superseded_from)
        # CY8-21: a patient with no encounter in the record falls back to the
        # hospital's primary-care physician as recorder / asserter.
        _set_recorder(cond, ctx.encounter.get("attending_physician_id", "") or _FALLBACK_RECORDER_ID)
        # recordedDate: when the condition was first entered in the record =
        # the patient's earliest Encounter start (full time so time-series UIs
        # sort correctly, Issue #821 / N-7; first recording, Issue #3694).
        recorded = ctx.recorded_dt(code)
        if recorded:
            cond["recordedDate"] = to_fhir_datetime(recorded)
        _set_bodysite(cond, code, ctx.country)
        conditions.append(cond)
    return conditions


# SNOMED CT 271903000 (checked 2026-11-06).
_HISTORY_OF_PREGNANCY_SNOMED = "271903000"


def _history_of_pregnancy_code(lang: str) -> dict[str, Any]:
    """Issue #2788: the code of a past birth with no recorded complication."""
    display = snomed_text(_HISTORY_OF_PREGNANCY_SNOMED, lang)
    return {
        "coding": [
            {
                "system": get_system_uri("snomed-ct"),
                "code": _HISTORY_OF_PREGNANCY_SNOMED,
                **display_entry(code_lookup("snomed-ct", _HISTORY_OF_PREGNANCY_SNOMED, "en")),
            }
        ],
        **({"text": display} if display else {}),
    }


def _past_birth_conditions(ctx: _ConditionContext, record: dict, seen_codes: set[str]) -> list[dict]:
    """META #957 / #1092: one problem-list-item per delivered pregnancy,
    anchored at the delivery date: Z87.59 (personal history of complications
    of pregnancy, childbirth and the puerperium) when the pregnancy recorded a
    complication, otherwise SNOMED CT 271903000 History of pregnancy (Issue #2788). Z37.x belongs only on the
    delivery encounter's own Condition."""
    conditions: list[dict] = []
    # A dict on the FHIR emit path; a live TemporalStatePeriod in tests.
    for period in record.get("patient", {}).get("state_periods", []) or []:
        if get_attr_or_key(period, "state_type", "") != "pregnancy":
            continue
        if get_attr_or_key(period, "outcome", "") != "delivered":
            continue
        end_date = get_attr_or_key(period, "end_date", "") or ""
        if not end_date:
            continue
        # Issue #3826: with the cross-record pre-pass, a birth no visit of the
        # window follows is not yet history in any record (the delivery stay
        # carries its own Z37 Condition).
        if ctx.first_seen and f"birth:{str(end_date)[:10]}" not in ctx.first_seen:
            continue
        # Defensive: Z87 is not a chronic code, so this is not an expected path.
        if any(c.startswith("Z87") for c in seen_codes):
            break
        seq = len(conditions)
        cond = _condition_skeleton(
            ctx,
            condition_id=f"cond-past-birth-{ctx.patient_id}-{seq}",
            structural_key=f"pregnancy-past-birth|{ctx.patient_id}|{seq}",
            diagnosis_type="clinical",
            clinical_status="active",
            category="problem-list-item",
            mapped_code=ctx.mapped("Z87.59"),
        )
        # Issue #2788: Z87.59 asserts a complication; a birth without a
        # recorded pregnancy complication is a history of pregnancy.
        metadata = get_attr_or_key(period, "metadata", {}) or {}
        if not (metadata.get("complications") or []):
            cond["code"] = _history_of_pregnancy_code(ctx.lang)
        cond["onsetDateTime"] = to_fhir_date(end_date)
        cond["evidence"] = _evidence(ctx, "condition_evidence.problem_list_prior")
        _set_recorder(cond, ctx.encounter.get("attending_physician_id", "") or _FALLBACK_RECORDER_ID)
        # Issue #3826: recorded at the first visit on or after the delivery.
        recorded = ctx.recorded_dt(f"birth:{str(end_date)[:10]}")
        if recorded:
            cond["recordedDate"] = to_fhir_datetime(recorded)
        conditions.append(cond)
    return conditions
