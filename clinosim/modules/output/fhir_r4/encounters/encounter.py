"""FHIR R4 Encounter resource builder (FA-1 Phase 5).

Extracted verbatim from ``fhir_r4_adapter``. Self-contained: depends only on
:mod:`clinosim.codes`, the leaf reference/localization dicts, and the shared
fragment helpers in :mod:`_fhir_common` — never importing back through the
adapter facade.
"""

from __future__ import annotations

import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.codes import get_system_uri, system_key_for, tho
from clinosim.codes import lookup as code_lookup
from clinosim.codes.hl7_encounter import ActPriority
from clinosim.codes.snomed import snomed_for
from clinosim.codes.ucum import ucum_quantity
from clinosim.countries import lang_for
from clinosim.datafiles import load_validated_yaml
from clinosim.locale.i18n import t
from clinosim.locale.loader import map_diagnosis_code, vocab_display
from clinosim.locale.localized import localized_field
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.diagnosis.nonspecific_codes import is_never_principal_dx, is_visit_reason_zcode
from clinosim.modules.output.fhir_r4.conditions.primary_ref import (
    chronic_condition_ids,
    encounter_admission_condition_id,
    end_stage_aware_codes,
    generalises,
    needs_admission_diagnosis_condition,
    primary_condition_ref_from_codes,
    primary_merges_into_chronic,
    specific_problem_code,
)
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.lib.common import (
    dual_slot_concept,
    make_participant,
    map_encounter_status,
    system_coding,
)
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.localization import _dept_display
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.modules.pediatric.calendar import is_acute_illness_condition
from clinosim.modules.population.condition_mutex import redundant_uncomplicated_diabetes_indices

# === Issue #854 Bucket B (PR-encounter): opaque Encounter.id ===
# LEAK ROOT of the compound-id anti-pattern — the pre-#854 shape
# `ENC-POP-{patient}-{encounter}` (plus optional EMER / OP / etc.
# suffixes) is what every downstream resource string-templated into its
# `*.encounter.reference` slot. Structural key = the CIF
# `encounter_id` field verbatim; post-#854 every `.id` becomes
# `enc-<12hex>` (16 chars, fixed). Every cross-referencer must route
# through `encounter_ref` / `resolve_encounter_id` — never
# string-format the CIF value directly.
ENCOUNTER_ID_PREFIX = "enc-"
ENCOUNTER_KEY_SYSTEM = structural_key_system("encounter-key")


def resolve_encounter_id(cif_encounter_id: str) -> str:
    """Return the opaque FHIR Encounter.id for a CIF ``encounter_id``.

    Shape: ``enc-{sha256(cif_encounter_id)[:12]}`` = 16 chars, fixed.
    Deterministic — same CIF id always maps to the same opaque id
    within and across runs.
    """
    return derive_opaque_id(ENCOUNTER_ID_PREFIX, cif_encounter_id)


def encounter_ref(cif_encounter_id: str) -> dict[str, str]:
    """Return a FHIR ``Reference`` dict pointing at the opaque Encounter id.

    All emit sites that need ``{"reference": f"Encounter/{...}"}`` must
    route through this helper — never string-format the CIF
    ``encounter_id`` directly into the reference slot.
    """
    return {"reference": f"Encounter/{resolve_encounter_id(cif_encounter_id)}"}


def _encounter_disposition_defaults() -> dict[str, Any]:
    """Return the Issue #941 fallback config (lazy import to avoid the
    output-layer → locale-layer import cost at module load).
    """
    from clinosim.locale.loader import load_encounter_disposition_defaults

    return load_encounter_disposition_defaults()


def _discharge_disposition_table(class_code: str, country: str) -> dict[str, Any]:
    """The country's dischargeDisposition coding for an encounter class
    (``locale/<cc>/code_mapping_discharge_disposition.yaml``, Issue #3150)."""
    from clinosim.locale.loader import load_code_mapping

    table: dict[str, Any] = dict(load_code_mapping("discharge_disposition", country))
    entry = table.get(class_code) or table.get("default") or {}
    return entry if isinstance(entry, dict) else {}


def discharge_disposition_concept(
    enc: dict, class_code: str, country: str, *, deceased: bool = False, death_other: bool = False
) -> dict[str, Any] | None:
    """``Encounter.hospitalization.dischargeDisposition`` of an encounter in
    ``country`` (Issue #3150), coded as the country's table says:

    - ``outcome``: the DPC discharge outcome of the stay
      (``modules.encounter.discharge_outcome``); ``death_other`` for a death
      the simulated course does not explain.
    - ``destination``: the HL7 discharge-disposition of the destination — the
      CIF value, else the yaml default (``deceased_code`` / ``fallback_code``).

    None when the table has no code for the encounter."""
    entry = _discharge_disposition_table(class_code, country)
    if not entry:
        return None
    if entry.get("concept") == "outcome":
        from clinosim.modules.encounter.discharge_outcome import discharge_outcome

        key = "death_other" if death_other else discharge_outcome(enc, deceased=deceased)
        code = str((entry.get("codes") or {}).get(key) or "")
    else:
        defaults = _encounter_disposition_defaults()["discharge_disposition"]
        if death_other:
            code = str(defaults["deceased_code"])
        else:
            code = str(enc.get("discharge_disposition") or "") or str(
                defaults["deceased_code"] if deceased else defaults["fallback_code"]
            )
    if not code:
        return None
    return dual_slot_concept(str(entry["system_key"]), code, lang_for(country))


def discharge_death_codes(class_code: str, country: str) -> set[str]:
    """The dischargeDisposition codes of a death for an encounter class in
    ``country`` (Issue #3150)."""
    entry = _discharge_disposition_table(class_code, country)
    if entry.get("concept") == "outcome":
        codes = entry.get("codes") or {}
        return {str(codes[k]) for k in ("death_from_condition", "death_other") if k in codes}
    return {str(_encounter_disposition_defaults()["discharge_disposition"]["deceased_code"])}


def _compute_encounter_length(start_iso: str, end_iso: str) -> dict[str, Any] | None:
    """Compute FHIR ``Encounter.length`` from ISO-8601 period bounds.

    Returns ``None`` if either bound cannot be parsed or if the interval
    is non-positive. Emits UCUM ``d`` (days) for LOS ≥ 1 day, else ``min``.

    extracted from ``_build_encounter`` so the ED-encounter
    synthesis path in ``fhir_r4_adapter._bb_encounters`` can share the same
    computation instead of only IMP paths getting length.
    """
    if not start_iso or not end_iso:
        return None
    try:
        from datetime import datetime as _dt

        start = _dt.fromisoformat(str(start_iso).replace("Z", "+00:00").split("+")[0])
        end = _dt.fromisoformat(str(end_iso).replace("Z", "+00:00").split("+")[0])
    except (ValueError, TypeError):
        return None
    total_min = int((end - start).total_seconds() / 60)
    if total_min <= 0:
        return None
    if total_min >= 1440:  # 1 day
        return ucum_quantity(round(total_min / 1440, 2), "d")
    return ucum_quantity(total_min, "min")


class _VisitTypes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generic: str
    check_up: str
    consultation: str


class _TypeText(BaseModel):
    model_config = ConfigDict(extra="forbid")

    en: str
    ja: str


class _TypeTextTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default: _TypeText
    by_visit_type: dict[str, _TypeText]


class _VisitTypeTable(BaseModel):
    """Shape of ``reference_data/encounter_visit_type.yaml``."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any] = Field(default_factory=dict)
    types: _VisitTypes
    generic_keywords: list[str]
    generic_reason_prefixes: list[str]
    check_up_prefixes: list[str]
    type_text: _TypeTextTable


_VISIT_TYPE_PATH = Path(__file__).resolve().parents[1] / "reference_data" / "encounter_visit_type.yaml"


@lru_cache(maxsize=1)
def _load_visit_type_table() -> dict[str, Any]:
    return load_validated_yaml(_VISIT_TYPE_PATH, _VisitTypeTable)


def _outpatient_type_code(enc: dict, primary_dx_code: str, visit_condition_id: str) -> str:
    """SNOMED type of an outpatient visit by its reason (Issue #3657), from
    ``encounter_visit_type.yaml``; ``""`` keeps the generic encounter-type code."""
    table = _load_visit_type_table()
    types = table["types"]
    texts = [str(enc.get(k, "") or "") for k in ("chief_complaint", "chief_complaint_ja")]
    codes = [str(c or "").split(".", 1)[0] for c in (primary_dx_code, enc.get("admission_diagnosis_code", ""))]
    if any(kw in text.lower() for text in texts for kw in table["generic_keywords"]) or any(
        c in table["generic_reason_prefixes"] for c in codes
    ):
        return str(types["generic"])
    if is_acute_illness_condition(visit_condition_id):
        return str(types["consultation"])
    if any(text.startswith(prefix) for text in texts for prefix in table["check_up_prefixes"]) or primary_dx_code:
        return str(types["check_up"])
    return ""


def _check_up_type_text(visit_type: str, lang: str) -> str:
    """``Encounter.type.text`` of a visit typed check-up, named by the
    simulator's visit type (Issue #3875; ``type_text`` of
    ``encounter_visit_type.yaml``; a language without text falls back to English)."""
    table = _load_visit_type_table()["type_text"]
    entry = table["by_visit_type"].get(visit_type) or table["default"]
    return str(entry.get(lang) or entry["en"])


def _set_type(
    resource: dict[str, Any],
    enc: dict,
    enc_type: str,
    primary_dx_code: str,
    country: str,
    visit_condition_id: str = "",
    visit_type: str = "",
) -> None:
    """Encounter.type (SNOMED), specific for outpatient visits."""
    # Type (SNOMED). C1-05: outpatient AMB no longer
    # uniformly "Patient-initiated encounter". Use existing context to pick a
    # more specific SNOMED code — JP EHR reality: 再診 (follow-up check-up) is
    # the vast majority of outpatient visits, 初診 (first-visit consultation)
    # is a small minority, and screening/immunization visits keep the generic
    # patient-initiated code.
    type_code = snomed_for("encounter_type", enc_type)
    if enc_type == "outpatient":
        type_code = _outpatient_type_code(enc, primary_dx_code, visit_condition_id) or type_code
    if type_code:
        # C2-01: use dual_slot_concept so codes lacking a
        # codes/data entry emit without display=code fallback (FHIR interop).
        lang = lang_for(country)
        text = None
        if enc_type == "outpatient" and type_code == str(_load_visit_type_table()["types"]["check_up"]):
            # Issue #3875: the coding stays the SNOMED check-up term; the text names the visit.
            text = _check_up_type_text(visit_type, lang)
        resource["type"] = [dual_slot_concept("snomed-ct", type_code, lang, text=text)]


def _set_priority(resource: dict[str, Any], enc: dict, country: str) -> None:
    """Encounter.priority."""
    # Priority (Encounter.priority)
    priority = enc.get("priority", "")
    # CY7-06 (Chain-7): default priority "R" (routine) when unset. Real EHR
    # systems always carry a priority — an empty priority is a data-model
    # completeness gap. 8 IMP encounters in cycle 7 baseline had priority
    # empty (all `type == 32485007`).
    if not priority:
        priority = ActPriority.R.value
    if priority:
        resource["priority"] = dual_slot_concept("hl7-v3-actpriority", priority, lang_for(country))


def _set_period(resource: dict[str, Any], enc: dict) -> None:
    """Encounter.period and length."""
    if enc.get("admission_datetime"):
        resource["period"] = {"start": enc["admission_datetime"]}
        if enc.get("discharge_datetime"):
            resource["period"]["end"] = enc["discharge_datetime"]
            # Length — C5-11: use days for LOS ≥ 1 day
            # (typical IMP encounters run to 20+ days = large minute counts;
            # UCUM `d` is more natural for chart LOS displays).
            length = _compute_encounter_length(enc["admission_datetime"], enc["discharge_datetime"])
            if length is not None:
                resource["length"] = length


def _set_inpatient_histories(
    resource: dict[str, Any],
    enc: dict,
    icu_transferred_day: int,
    country: str,
    icu_discharge_day: int | None = None,
) -> None:
    """Encounter.classHistory (ward → ICU, and back to the ward after the
    step-down, Issue #3555) and statusHistory of an inpatient stay."""
    from datetime import datetime as _dt
    from datetime import timedelta as _td

    try:
        _adm = _dt.fromisoformat(str(enc["admission_datetime"]).replace("Z", "+00:00").split("+")[0])
    except (ValueError, TypeError):
        _adm = None
    _dis = None
    if enc.get("discharge_datetime"):
        try:
            _dis = _dt.fromisoformat(str(enc["discharge_datetime"]).replace("Z", "+00:00").split("+")[0])
        except (ValueError, TypeError):
            pass
    # classHistory: ward IMP → ICU IMP transition
    if icu_transferred_day is not None and icu_transferred_day >= 0 and _adm:
        _icu_transfer_dt = _adm + _td(days=icu_transferred_day)
        _icu_end_dt = (
            _adm + _td(days=icu_discharge_day)
            if isinstance(icu_discharge_day, int) and icu_discharge_day > icu_transferred_day
            else None
        )
        class_history: list[dict[str, Any]] = [
            {
                "class": system_coding("hl7-v3-actcode", "IMP", lang_for(country)),
                "period": {
                    "start": enc["admission_datetime"],
                    "end": _icu_transfer_dt.isoformat(),
                },
            },
            {
                "class": system_coding("hl7-v3-actcode", "ACUTE", lang_for(country)),
                "period": {
                    "start": _icu_transfer_dt.isoformat(),
                    **(
                        {"end": _icu_end_dt.isoformat()}
                        if _icu_end_dt is not None
                        else {"end": enc["discharge_datetime"]}
                        if enc.get("discharge_datetime")
                        else {}
                    ),
                },
            },
        ]
        if _icu_end_dt is not None:
            class_history.append(
                {
                    "class": system_coding("hl7-v3-actcode", "IMP", lang_for(country)),
                    "period": {
                        "start": _icu_end_dt.isoformat(),
                        **({"end": enc["discharge_datetime"]} if enc.get("discharge_datetime") else {}),
                    },
                }
            )
        resource["classHistory"] = class_history
    # statusHistory: planned → in-progress → finished (deterministic
    # timeline: planned = admission-1h, in-progress = admission,
    # finished = discharge). Only emit when we have both timestamps.
    if _adm:
        _planned_start = (_adm - _td(hours=1)).isoformat()
        status_history: list[dict[str, Any]] = [
            {
                "status": "planned",
                "period": {
                    "start": _planned_start,
                    "end": enc["admission_datetime"],
                },
            },
        ]
        _cur_status = map_encounter_status(enc.get("status", ""))
        if _cur_status == "finished" and _dis:
            status_history.append(
                {
                    "status": "in-progress",
                    "period": {
                        "start": enc["admission_datetime"],
                        "end": enc["discharge_datetime"],
                    },
                }
            )
            status_history.append(
                {
                    "status": "finished",
                    "period": {"start": enc["discharge_datetime"]},
                }
            )
        else:
            status_history.append(
                {
                    "status": "in-progress",
                    "period": {"start": enc["admission_datetime"]},
                }
            )
        resource["statusHistory"] = status_history


def _set_reason(
    resource: dict[str, Any],
    enc: dict,
    country: str,
    admit_dx_code: str,
    patient_sex: str,
    primary_dx_code: str,
    chronic_condition_codes: list[str] | None,
    patient_id: str,
    encounter_id: str,
    visit_reason_codes: list[str] | None = None,
    problem_codes: list[str] | None = None,
) -> None:
    """Encounter.reasonCode (admission dx, else the chief complaint) and reasonReference.

    ``visit_reason_codes`` (Issue #3008): a vaccination visit's codes in the
    country's diagnosis system, one reasonCode each (JP: the WHO Z23-Z27 code
    of every vaccine given)."""
    # reasonCode: use diagnosis display in target language (codes module)
    # Falls back to JP-stashed chief_complaint_ja on JP output, or
    # English chief_complaint text otherwise, if no code available.
    lang = lang_for(country)
    # C4-24: route the admission dx system + code
    # through the country's diagnosis code system so JP output never
    # emits icd-10-cm under an icd-10 semantic surface (was 4 encounters
    # in baseline where CIF stored icd-10-cm CM-granular codes as-is).
    # `system_key_for("diagnosis", ...)` yields `icd-10-cm` for US and
    # `icd-10` for JP; `map_diagnosis_code` folds CM-granular to WHO
    # roots via code_mapping_diagnosis.
    _reason_system = system_key_for("diagnosis", country)
    # Issue #4879: a generic visit code stands for the specific problem of its family (N18.6 on the
    # problem list of a dialysis patient), so ``reasonCode`` names the problem the visit's Condition has.
    _reason_raw = specific_problem_code(admit_dx_code, end_stage_aware_codes(list(chronic_condition_codes or [])))
    _reason_code = (
        map_diagnosis_code(
            _reason_raw, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes
        )
        if _reason_raw
        else ""
    )
    # Issue #360 G1 (iris4h-ai 2026-07-22): the fallback path (used when
    # admit_dx_code is empty or code_lookup returns the raw code) must
    # prefer the JP chief_complaint stashed by the simulator on JP
    # output — CIF stores English canonical (AD-30), so the plain
    # ``enc["chief_complaint"]`` is English and would reach the JP
    # Clinical Cockpit as English protocol text (feedback G1).
    _fallback_text = localized_field(enc, "chief_complaint", lang)
    if _reason_code:
        reason_text = code_lookup(_reason_system, _reason_code, lang)
        if not reason_text:
            reason_text = _fallback_text
    else:
        reason_text = _fallback_text
    # C2-29: also emit reasonCode.coding pointing at
    # the admission diagnosis code (ICD-10 or ICD-10-CM), not just text.
    # This gives every Encounter a machine-processable reason.
    rc: dict[str, Any] = {"text": reason_text}
    if _reason_code:
        rc["coding"] = [system_coding(_reason_system, _reason_code, lang)]
    resource["reasonCode"] = [rc]
    if visit_reason_codes:
        resource["reasonCode"] = [
            {
                "coding": [system_coding(_reason_system, code, lang)],
                # Every visit-reason code is in the code table (unit-tested).
                "text": code_lookup(_reason_system, code, lang),
            }
            for code in visit_reason_codes
        ]
    # reasonReference: link to primary Condition (if dx exists).
    # Chronic-primary encounters resolve to the patient-scoped chronic
    # Condition; acute-primary encounters keep the encounter-scoped id.
    # Issue #916: skip the reference when the primary dx is a Z-chapter
    # visit-reason code — conditions.py no longer emits a Condition for
    # these, so the reference would dangle. The reasonCode text/coding
    # above already carries the Z-code semantic.
    if primary_dx_code and not is_visit_reason_zcode(primary_dx_code):
        _primary_ref = primary_condition_ref_from_codes(
            primary_dx_code, chronic_condition_codes, patient_id, encounter_id
        )
        resource["reasonReference"] = [{"reference": f"Condition/{_primary_ref}"}]


def _set_participants(resource: dict[str, Any], enc: dict, class_code: str, country: str) -> None:
    """Encounter.participant: attending; admitter and discharger for an
    inpatient stay or ED visit only (Issue #3691)."""
    # Participant: attending, admitter, discharger
    participants: list[dict[str, Any]] = []
    attending = enc.get("attending_physician_id", "")
    admitter = enc.get("admitting_physician_id", "")
    discharger = enc.get("discharging_physician_id", "")

    if attending:
        participants.append(make_participant("ATND", attending, country))
    # C4-30: emit ADM / DIS for IMP encounters even
    # when the practitioner is the same as attending — FHIR R4 allows the
    # same Practitioner across multiple participant.type entries, and JP
    # Core Encounter recommends admitter / discharger tracking for inpatient
    # workflows. Previously only 4 IMP encounters emitted ADM/DIS because
    # attending == admitter suppressed the elif fallback.
    # Issue #3691: nobody admits or discharges an ambulatory visit, so ADM /
    # DIS are gated on the class for explicit ids too.
    _is_ip = class_code in ("IMP", "EMER")
    _admitter_effective = (admitter or attending) if _is_ip else ""
    _discharger_effective = (discharger or (attending if enc.get("discharge_datetime") else "")) if _is_ip else ""
    if _admitter_effective:
        participants.append(make_participant("ADM", _admitter_effective, country))
    if _discharger_effective:
        participants.append(make_participant("DIS", _discharger_effective, country))

    if participants:
        resource["participant"] = participants


def _set_diagnoses(
    resource: dict[str, Any],
    primary_dx_code: str,
    admit_dx_code: str,
    chronic_condition_codes: list[str] | None,
    patient_id: str,
    encounter_id: str,
    country: str,
    patient_sex: str,
    diagnosis_condition_ids: list[str] | None = None,
    problem_codes: list[str] | None = None,
) -> None:
    """Encounter.diagnosis: the primary dx, comorbidities, the admission dx and
    every other encounter-diagnosis Condition of the encounter."""
    # Diagnosis reference (link to Condition)
    # Issue #916: when the primary dx is a Z-chapter visit-reason code,
    # conditions.py does not emit a Condition for it — so ``diagnosis[]``
    # must not link to one either (dangling ref otherwise). Comorbidities
    # remain populated when other chronic Conditions exist. The
    # ``reasonCode`` slot above already carries the Z-code semantic.
    _primary_dx_is_visit_reason = bool(primary_dx_code) and is_visit_reason_zcode(primary_dx_code)
    diagnosis_list: list[dict[str, Any]] = []
    if primary_dx_code and not _primary_dx_is_visit_reason:
        _dd_ref = primary_condition_ref_from_codes(primary_dx_code, chronic_condition_codes, patient_id, encounter_id)
        diagnosis_list = [
            {
                "condition": {"reference": f"Condition/{_dd_ref}"},
                "use": dual_slot_concept("hl7-diagnosis-role", "DD", lang_for(country)),
                "rank": 1,
            }
        ]
        # C5-12 (history-chain continuation): add secondary
        # diagnoses for polymorbid encounters. Chronic conditions carried
        # by the patient at encounter time contribute Encounter.diagnosis[]
        # with `use=CM` (Comorbidity, from HL7 diagnosis-role valueset) and
        # rank 2..N. References the patient-scoped chronic Condition ids
        # emitted by _fhir_conditions (`cond-chronic-{patient}-{ICD code}`).
        # De-dupe when the chronic Condition is the one the primary dx already
        # resolved to (rank=1), and when an earlier chronic emits the same
        # code (the builder keeps one Condition per emitted code).
        if chronic_condition_codes:
            # Issue #4911: one entry per code and role. The discharge diagnosis's own code is
            # listed once, and a generic comorbidity (F32.9, J44.9, J45.909) is not listed beside
            # the more specific code of its family that the stay carries (F32.2, J44.1, J45.901).
            _mapped_dd = (
                map_diagnosis_code(
                    primary_dx_code, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes
                )
                or primary_dx_code
            )
            _emitted_codes: set[str] = {_mapped_dd}
            _stating_codes = [
                map_diagnosis_code(_c, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes)
                or _c
                for _c in chronic_condition_codes
                if _c
            ] + [_mapped_dd]
            _rank = 2
            # Issue #3873: a redundant E11.9 is not an emitted Condition.
            _redundant_e119 = redundant_uncomplicated_diabetes_indices(chronic_condition_codes)
            _chronic_ids = chronic_condition_ids(patient_id, [str(c or "") for c in chronic_condition_codes])
            for _i, _ccode in enumerate(chronic_condition_codes):
                if not _ccode or _i in _redundant_e119:
                    continue
                _emitted_code = (
                    map_diagnosis_code(
                        _ccode, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes
                    )
                    or _ccode
                )
                if _chronic_ids[_i] == _dd_ref:
                    _emitted_codes.add(_emitted_code)
                    continue  # already emitted as primary rank=1
                if any(generalises(_emitted_code, _other) for _other in _stating_codes):
                    continue
                # Issue #3333: chronic codes that share an ICD-10 category
                # (E11.311 / E11.42 / E11.65) are distinct problem-list
                # Conditions, so only an identical emitted code is skipped to
                # avoid a duplicate diagnosis[] entry for one Condition.
                if _emitted_code in _emitted_codes:
                    continue
                _emitted_codes.add(_emitted_code)
                # Issue #854 Bucket B (PR-condition): route through the
                # shared resolver so this reference stays byte-consistent
                # with the chronic Condition emit.
                diagnosis_list.append(
                    {
                        "condition": {
                            "reference": f"Condition/{_chronic_ids[_i]}",
                        },
                        "use": dual_slot_concept("hl7-diagnosis-role", "CM", lang_for(country)),
                        "rank": _rank,
                    }
                )
                _rank += 1
        else:
            _rank = 2
        # Issue #912: enforce the invariant
        # ``reasonCode ⊆ diagnosis[].condition.code``. When the admission dx
        # differs from the discharge dx AND from every chronic Condition,
        # emit a diagnosis[] entry pointing at the admission-diagnosis
        # Condition (emitted by the sibling conditions builder — same helper
        # gates both sides so ids stay consistent). Pre-fix 45.4% of IMP
        # encounters at seed=500 p=1000 had reasonCode text with no matching
        # Condition in the patient record.
        _mapped_admit = (
            map_diagnosis_code(
                admit_dx_code, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes
            )
            if admit_dx_code
            else ""
        )
        _mapped_primary = (
            map_diagnosis_code(
                primary_dx_code, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes
            )
            if primary_dx_code
            else ""
        )
        _mapped_chronics = [
            map_diagnosis_code(_c, country, sex=patient_sex, chronic_codes=problem_codes or chronic_condition_codes)
            for _c in (chronic_condition_codes or [])
            if _c
        ]
        # Issue #916: skip the AD entry when the admission dx is a Z-chapter
        # visit-reason code (no matching admission Condition emitted).
        _admit_dx_is_visit_reason = bool(admit_dx_code) and is_visit_reason_zcode(admit_dx_code)
        # Issue #1341: mirror the ``raw AND mapped`` combining used by the
        # sibling conditions builder. The two sides MUST agree on whether
        # the admission Condition is emitted — if they disagree, the
        # encounter's ``diagnosis[].condition.reference`` would point at a
        # Condition that does not exist (dangling ref caught by the
        # ``reference_integrity`` eval axis on the jp-100 preset). Prior
        # ``OR`` combining fired the AD reference on mapping-collapse cases
        # even after the conditions builder learned to suppress the actual
        # admission Condition, causing a dangling reference.
        if not _admit_dx_is_visit_reason and (
            needs_admission_diagnosis_condition(admit_dx_code, primary_dx_code, chronic_condition_codes)
            and needs_admission_diagnosis_condition(
                _mapped_admit,
                _mapped_primary,
                _mapped_chronics,
                primary_merged=primary_merges_into_chronic(primary_dx_code, chronic_condition_codes),
            )
        ):
            diagnosis_list.append(
                {
                    "condition": {
                        "reference": (f"Condition/{encounter_admission_condition_id(patient_id, encounter_id)}"),
                    },
                    "use": dual_slot_concept("hl7-diagnosis-role", "AD", lang_for(country)),
                    "rank": _rank,
                }
            )
            # Issue #2157: the discharge dx of delivery (Z37.0) and septic
            # shock (R65.21) stays may not be principal; the admission dx
            # (O80 / A41.9) is, so it takes rank 1.
            if is_never_principal_dx(primary_dx_code):
                diagnosis_list.insert(0, diagnosis_list.pop())
                for _r, _entry in enumerate(diagnosis_list, start=1):
                    _entry["rank"] = _r
    # Issue #3597: every other encounter-diagnosis Condition the builder emitted
    # for this encounter (secondary diagnoses, in-stay complications, the
    # external cause) is a comorbidity / complication entry ranked after the
    # principal diagnosis; the HL7 diagnosis-role set has no closer code.
    _listed = {_e["condition"]["reference"] for _e in diagnosis_list}
    for _cond_id in diagnosis_condition_ids or []:
        if f"Condition/{_cond_id}" in _listed:
            continue
        _listed.add(f"Condition/{_cond_id}")
        diagnosis_list.append(
            {
                "condition": {"reference": f"Condition/{_cond_id}"},
                "use": dual_slot_concept("hl7-diagnosis-role", "CM", lang_for(country)),
                "rank": len(diagnosis_list) + 1,
            }
        )
    if diagnosis_list:
        resource["diagnosis"] = diagnosis_list


def _set_hospitalization(
    resource: dict[str, Any],
    enc: dict,
    class_code: str,
    country: str,
    is_readmission: bool,
    deceased: bool,
    record_orders: list | None,
    encounter_id: str,
) -> None:
    """Encounter.hospitalization of an inpatient or emergency encounter."""
    # Hospitalization (admit source / discharge disposition / re-admission).
    # C1-02/C1-03: resolve display via authoritative
    # hl7-admit-source / hl7-discharge-disposition code data.
    # C1-01: FHIR R4 Encounter.hospitalization models
    # inpatient/emergency admission context (admission/discharge, re-admission
    # flag, etc.); skip for AMB (ambulatory) so we don't emit outp→home rings
    # on every 30-minute outpatient visit.
    #
    # Issue #941 (2026-08-30) — dual-slot fix. Pre-fix the CodeableConcept
    # only had `coding.code` populated; `coding.display` (when set) was in
    # the JP locale, and the `_strip_japanese_display_on_english_only_systems`
    # post-processor removed it because the HL7 admit-source /
    # discharge-disposition CodeSystems are on the English-only prefix
    # allowlist. Consumers scanning `.text` OR `.coding[0].display` for
    # populated-ness (a reasonable heuristic) saw 0/703 IMP encounters as
    # populated. Fix pairs an EN-canonical `coding[0].display` (survives
    # HAPI validation on the HL7 CS) with a locale-appropriate `.text`
    # slot per the dual-slot pattern (AGENTS.md), set here at the emit
    # site rather than in a post-process walker.
    hosp: dict[str, Any] = {}
    _emit_hospitalization = class_code != "AMB"
    _lang = lang_for(country)
    if _emit_hospitalization and enc.get("admit_source"):
        hosp["admitSource"] = dual_slot_concept("hl7-admit-source", enc["admit_source"], _lang)
    # Issue #3760: an encounter that has not ended has no discharge destination
    # or outcome yet, whatever the CIF disposition says.
    _cif_status = enc.get("status", "")
    _is_finished = _cif_status in ("completed", "finished")
    if _emit_hospitalization and enc.get("discharge_disposition") and _is_finished:
        # Issue #3150: the country's table decides what the element codes —
        # the destination (HL7) or the DPC discharge outcome of a JP stay.
        _dd = discharge_disposition_concept(enc, class_code, country, deceased=deceased)
        if _dd:
            hosp["dischargeDisposition"] = _dd
    # Re-admission flag (FHIR standard: hospitalization.reAdmission CodeableConcept)
    # Using HL7 v2 table 0092 "Re-admission Indicator" — the canonical source.
    if _emit_hospitalization and is_readmission:
        hosp["reAdmission"] = {
            "coding": [
                {
                    "system": get_system_uri("hl7-v2-0092"),
                    "code": "R",
                    "display": tho.display("v2-0092", "R"),
                }
            ],
            "text": t("fhir_emit_text.re_admission", lang_for(country)),
        }
    # C2-18: IMP encounters must carry a hospitalization block. When
    # admit_source is missing, fall back to the yaml-configured default
    # ("other" — unspecified catch-all). Issue #332 chose "other" over
    # "hosp-trans" (which has the specific meaning of transfer-from-another-
    # hospital and would misinform DPC consumers).
    _defaults = _encounter_disposition_defaults()
    # Only an admission needs an admit source; an ED visit has none (Issue #2878).
    if _emit_hospitalization and class_code == "IMP" and not hosp.get("admitSource"):
        _admit_defaults = _defaults["admit_source"]
        hosp["admitSource"] = dual_slot_concept(_admit_defaults["system_key"], _admit_defaults["fallback_code"], _lang)
    # C4-20: CIF encounter status is "completed" (mapped to FHIR
    # "finished" by map_encounter_status). Prior comparison to raw
    # "finished" never matched, so 4 IMP encounters retained no
    # dischargeDisposition. Use both CIF and FHIR values so future
    # refactors (e.g. status stored in FHIR form) still trigger the
    # fallback. Issue #941: also honour `deceased=True` — a deceased
    # patient's final finished encounter is marked with the
    # yaml-configured "expired" code so hospital-mortality analytics do
    # not require a LEFT-JOIN with Patient.deceasedDateTime.
    if _emit_hospitalization and not hosp.get("dischargeDisposition") and _is_finished:
        _dd = discharge_disposition_concept(enc, class_code, country, deceased=deceased)
        if _dd:
            hosp["dischargeDisposition"] = _dd

    # CY8-03 fix:Encounter.hospitalization.dietPreference
    # を CIF の DIET Order から derive。IMP/EMER encounter で diet order あれば
    # 一意の diet 種別を text-only CodeableConcept として emit。
    # (SNOMED diet codes は正典未確定、no-fabrication policy per text-only)
    if _emit_hospitalization:
        _rord = record_orders or []
        diet_orders = [
            o
            for o in _rord
            if str(get_attr_or_key(o, "order_type")) in ("diet", "OrderType.DIET")
            and (get_attr_or_key(o, "encounter_id")) == encounter_id
        ]
        if diet_orders:
            from clinosim.locale.loader import load_diet_type_display

            lang = lang_for(country)
            _diet_labels = {slug: row.get(lang, slug) for slug, row in load_diet_type_display().items()}
            seen = []
            for o in diet_orders:
                name = str(get_attr_or_key(o, "display_name"))
                label = _diet_labels.get(name, name)
                if label and label not in seen:
                    seen.append(label)
            if seen:
                hosp["dietPreference"] = [{"text": lb} for lb in seen]

    if hosp:
        resource["hospitalization"] = hosp


def _set_locations(resource: dict[str, Any], enc: dict, country: str, department: str, dept_display: str) -> None:
    """Encounter.location: bed, ward, else the department."""
    # Location (bed → ward hierarchy via partOf in facility bundle)
    ward_id = enc.get("ward_id", "")
    bed_number = enc.get("bed_number", "")
    locations: list[dict[str, Any]] = []
    # Primary: Bed Location (most specific), if we have a bed assignment
    if bed_number and "-" in bed_number and ward_id not in ("ER", "OPD"):
        locations.append(
            {
                "location": {
                    "reference": f"Location/loc-bed-{bed_number}",
                    "display": t("fhir_emit_text.bed", lang_for(country), n=bed_number),
                },
                "status": "completed" if enc.get("discharge_datetime") else "active",
            }
        )
    # Secondary: Ward Location (the ER / OPD care areas are named, not numbered)
    if ward_id:
        locations.append(
            {
                "location": {
                    "reference": f"Location/loc-ward-{ward_id}",
                    "display": vocab_display("care_location", ward_id, lang_for(country))
                    if ward_id in ("ER", "OPD")
                    else t("fhir_emit_text.ward", lang_for(country), n=ward_id),
                },
                "status": "completed" if enc.get("discharge_datetime") else "active",
            }
        )
    # CO-5: fallback Encounter.location for AMB/EMER.
    # If ward_id is empty (typical for outpatient / ED), attach the
    # department Organization as a location surrogate. Not a physical bed but
    # gives Encounter.location non-empty per JP EHR practice.
    if not locations and department:
        loc_ref = f"loc-dept-{department.replace('_', '-')}"
        loc_display = dept_display or department
        locations.append(
            {
                "location": {
                    "reference": f"Location/{loc_ref}",
                    "display": loc_display,
                },
                "status": "completed" if enc.get("discharge_datetime") else "active",
            }
        )
    # Issue #2623: the patient was at each location for the stay.
    if enc.get("admission_datetime"):
        period = {"start": enc["admission_datetime"]}
        if enc.get("discharge_datetime"):
            period["end"] = enc["discharge_datetime"]
        for loc in locations:
            loc["period"] = dict(period)
    if locations:
        resource["location"] = locations


def _build_encounter(
    enc: dict,
    patient_id: str,
    is_readmission: bool = False,
    prior_encounter_id: str | None = None,
    primary_dx_code: str = "",
    *,
    country: str,
    admit_dx_code: str = "",
    admit_dx_system: str = "icd-10-cm",
    icu_transferred_day: int = -1,
    icu_discharge_day: int | None = None,
    deceased: bool = False,
    chronic_condition_codes: list[str] | None = None,
    record_orders: list | None = None,  # CY8-03: DIET Order source for dietPreference
    patient_sex: str = "",  # Issue #957: threads sex to sex-conditional ICD-10-CM mapping (C50)
    visit_reason_codes: list[str] | None = None,  # Issue #3008: vaccination-visit reason codes
    diagnosis_condition_ids: list[str] | None = None,  # Issue #3597: emitted encounter-diagnosis Condition ids
    problem_codes: list[str] | None = None,  # Issue #5089: the patient's problem list over all records
    visit_condition_id: str = "",  # Issue #3657: the outpatient visit's condition (types an acute-illness visit)
    visit_type: str = "",  # Issue #3875: the outpatient visit's kind (names a check-up typed visit)
) -> dict:
    """Build FHIR Encounter resource."""
    encounter_id = enc.get("encounter_id", str(uuid.uuid4()))
    enc_type = enc.get("encounter_type", "")

    # Map class
    if enc_type == "inpatient":
        class_code = "IMP"
    elif enc_type == "emergency":
        class_code = "EMER"
    else:
        class_code = "AMB"

    resource: dict[str, Any] = {
        "resourceType": "Encounter",
        # Issue #854 Bucket B (PR-encounter): opaque `enc-<12hex>` id.
        # Pre-#854 shape (CIF `encounter_id`) is preserved on
        # `.identifier[]` via ENCOUNTER_KEY_SYSTEM for round-trip.
        "id": resolve_encounter_id(encounter_id),
        "identifier": [wrap_as_identifier(encounter_id, ENCOUNTER_KEY_SYSTEM)],
        # C2-20: JP Core Encounter profile.
        **profile_meta("Encounter", country),
        "status": map_encounter_status(enc.get("status", "")),
        "class": system_coding("hl7-v3-actcode", class_code, lang_for(country)),
        "subject": patient_ref(patient_id),
    }

    _set_type(resource, enc, enc_type, primary_dx_code, country, visit_condition_id, visit_type)
    _set_priority(resource, enc, country)
    # Service type (department)
    # feedback FB-F7: hl7-service-type CodeSystem は診療科 code の canonical
    # source ではない(numeric code 系のみ)。department 名(internal_medicine /
    # health_checkup 等)を直接 code として使うと validator が "code 未定義" と
    # reject する。JP-authoritative 診療科 CodeSystem が確立するまで text-only
    # CodeableConcept で emit(Coverage.type と同じ no-fabrication policy)。
    department = enc.get("department_id", "") or "internal_medicine"
    dept_display = _dept_display(department, country)
    resource["serviceType"] = {"text": dept_display}
    _set_period(resource, enc)
    # C5-22: classHistory / statusHistory for inpatient stays.
    if class_code == "IMP" and enc.get("admission_datetime"):
        _set_inpatient_histories(resource, enc, icu_transferred_day, country, icu_discharge_day)
    if enc.get("chief_complaint"):
        _set_reason(
            resource,
            enc,
            country,
            admit_dx_code,
            patient_sex,
            primary_dx_code,
            chronic_condition_codes,
            patient_id,
            encounter_id,
            visit_reason_codes,
            problem_codes,
        )
    _set_participants(resource, enc, class_code, country)
    _set_diagnoses(
        resource,
        primary_dx_code,
        admit_dx_code,
        chronic_condition_codes,
        patient_id,
        encounter_id,
        country,
        patient_sex,
        diagnosis_condition_ids,
        problem_codes,
    )
    # Issue #3150: the discharge outcome reads the stay's admission diagnosis,
    # which the CIF records on the clinical diagnosis rather than the encounter.
    _hosp_enc = enc if enc.get("admission_diagnosis_code") else {**enc, "admission_diagnosis_code": admit_dx_code}
    _set_hospitalization(
        resource, _hosp_enc, class_code, country, is_readmission, deceased, record_orders, encounter_id
    )

    # Service provider (department Organization ``dept-<department>``, emitted
    # by facility.py's _build_facility_bundle into Organization.ndjson)
    # CY8-04 fix:department 未設定 encounter は
    # hospital-main を fallback として serviceProvider に emit。従来 79.6% →
    # 100% 化。department 名の "_" は "-" に normalize(既存 pattern)。
    if department:
        resource["serviceProvider"] = {
            "reference": f"Organization/dept-{department.replace('_', '-')}",
        }
    else:
        resource["serviceProvider"] = {
            "reference": "Organization/hospital-main",
        }

    _set_locations(resource, enc, country, department, dept_display)

    # Readmission: link to prior encounter via partOf.
    # #299:従来 `Encounter.type[]` に v3-ActCode "READM" を
    # 追加していたが、READM は v3-ActCode に存在しない code(v5 で 24 件
    # error)。FHIR 正式には `Encounter.hospitalization.reAdmission`
    # (v2-0092 "R" = Re-admission)で表現、上の line 435-444 で既に emit
    # 済み。type[] への重複追加は無効な CS binding を生むので撤廃。
    if is_readmission and prior_encounter_id:
        resource["partOf"] = encounter_ref(prior_encounter_id)

    _apply_encounter_type_profile(resource, enc_type, country)
    return resource


def _apply_encounter_type_profile(resource: dict[str, Any], enc_type: str, country: str) -> None:
    """The Encounter structure the country's profile mandates for this
    encounter type (``locale/<cc>/encounter_type_profiles.yaml``, Issue
    #3155): the ``class`` coding, the ``serviceProvider`` Organization and
    the declared profile, with ``meta.lastUpdated`` at the end of the visit.
    A JP health-checkup encounter thereby meets JP_Encounter_eCheckupGeneral."""
    from clinosim.locale.loader import load_encounter_type_profiles
    from clinosim.modules.output.fhir_r4.lib.fhir_time import derive_meta_last_updated

    rule = load_encounter_type_profiles(country).get(enc_type)
    if not rule:
        return
    cls = rule.get("class") or {}
    if cls:
        resource["class"] = system_coding(str(cls["system_key"]), str(cls["code"]), lang_for(country))
    if rule.get("service_provider"):
        resource["serviceProvider"] = {"reference": f"Organization/{rule['service_provider']}"}
    if rule.get("profile"):
        meta = resource.setdefault("meta", {})
        profiles = meta.setdefault("profile", [])
        if rule["profile"] not in profiles:
            profiles.append(str(rule["profile"]))
        ts = derive_meta_last_updated(resource, ("period.end", "period.start"))
        if ts and not meta.get("lastUpdated"):
            meta["lastUpdated"] = ts
