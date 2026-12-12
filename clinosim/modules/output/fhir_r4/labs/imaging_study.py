"""Builds one FHIR ImagingStudy for each imaging study of the record.

Every populated CIF field has a FHIR target (the study id, the DICOM study UID, the encounter, the patient, the
ordering ServiceRequest, the status, the start time, the modality, the series and the Endpoint), so no recorded fact
is dropped.

Reads CIF extensions['imaging']: list[ImagingStudyRecord]. Emits one
ImagingStudy resource per Record. References ServiceRequest (via basedOn),
Endpoint (via endpoint[]), Encounter, Patient.

No-drop invariant: every populated CIF field maps to a FHIR target
(spec Section 3.4 matrix):
  study_id             -> ImagingStudy.id (imgst- prefix)
  study_instance_uid   -> ImagingStudy.identifier[0] (urn:dicom:uid)
  encounter_id         -> ImagingStudy.encounter
  patient_id           -> ImagingStudy.subject
  order_id             -> ImagingStudy.basedOn[ServiceRequest]
  status               -> ImagingStudy.status
  started_datetime     -> ImagingStudy.started
  modality_code        -> ImagingStudy.modality[0] (DCM system)
  series[*]            -> ImagingStudy.series[*]
  endpoint_id          -> ImagingStudy.endpoint[Endpoint]
  report               -> DiagnosticReport (radiology report builder)

Canonical constant ownership:
- IMAGING_STUDY_ID_PREFIX, ENDPOINT_ID_PREFIX: engine.py (writer-owner),
  imported here for use + re-export (silent-no-op defense Layer 2).
- SR_ID_PREFIX: fhir_r4/labs/service_request.py (writer-owner), imported for
  basedOn reference construction.
- DICOM_UID_SYSTEM: defined here (FHIR/DICOM standard constant).
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import get_system_uri
from clinosim.codes import lookup as code_lookup
from clinosim.codes.snomed import snomed_for
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.localized import localized_field
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.imaging.display import imaging_exam_display
from clinosim.modules.imaging.engine import (  # canonical owners; re-exported below
    ENDPOINT_ID_PREFIX,
    IMAGING_STUDY_ID_PREFIX,
    load_modalities,
    series_view_display,
)
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.labs.service_request import _resolve_service_request_id
from clinosim.modules.output.fhir_r4.lib.common import display_entry
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    EncounterAttribution,
    attributed_encounter_id,
    encounter_attribution,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)

# Writer-owned constant — DICOM/FHIR standard URI for DICOM Study UID.
DICOM_UID_SYSTEM = "urn:dicom:uid"


# === Issue #854 Bucket B (PR-imaging-study): opaque ImagingStudy.id ===
# Same pattern as PR #357 / #863 / #867 / #868 / #869 / #878 / #879 /
# #880 / #881 / #882 / #883 / #884. The CIF-side `study.study_id`
# retains the pre-#854 shape `imgst-{encounter_id}-{idx}` (referenced
# elsewhere via `f"ImagingStudy/{study_id}"`, and by the parallel
# `report.report_id = imgrpt-{encounter_id}-{idx}` for 1:1 pairing with
# radiology DR); the FHIR-side ImagingStudy.id becomes opaque per Issue
# #854. Structural key = pre-#854 body without the `imgst-` prefix,
# preserved on `identifier[]` for round-trip.
IMAGING_STUDY_KEY_SYSTEM = structural_key_system("imaging-study-key")


def _resolve_imaging_study_id(structural_key: str) -> str:
    """Return the opaque FHIR ImagingStudy.id from a structural key.

    Shape: ``imgst-{sha256(structural_key)[:12]}`` = 18 chars, fixed.

    Structural key = CIF-side ``study_id`` stripped of its ``imgst-``
    prefix (i.e. ``{encounter_id}-{idx}``). Every ImagingStudy
    reference site (``DR.imagingStudy[]``, ``DR.media[].link``) that
    used to inline ``f"ImagingStudy/{study_id}"`` now derives the id
    via this resolver so byte-consistency is preserved by construction.
    """
    return derive_opaque_id(IMAGING_STUDY_ID_PREFIX, structural_key)


def imaging_study_id_for_cif_study_id(cif_study_id: str) -> str:
    """Convenience wrapper: opaque ImagingStudy.id from CIF-side ``study_id``.

    Every consumer that has a CIF ``study_id`` (which is
    ``imgst-{enc}-{idx}``) can call this to obtain the FHIR
    ImagingStudy.id — the CIF prefix is stripped, then the body is
    hashed under the same ``imgst-`` prefix.
    """
    key = (
        cif_study_id.removeprefix(IMAGING_STUDY_ID_PREFIX)
        if cif_study_id.startswith(IMAGING_STUDY_ID_PREFIX)
        else cif_study_id
    )
    return _resolve_imaging_study_id(key)


# Re-export so readers can import from this module or the canonical owner.
__all__ = [
    "IMAGING_STUDY_ID_PREFIX",
    "IMAGING_STUDY_KEY_SYSTEM",
    "ENDPOINT_ID_PREFIX",
    "DICOM_UID_SYSTEM",
    "_bb_imaging_studies",
    "_resolve_imaging_study_id",
    "imaging_study_id_for_cif_study_id",
]


def _isoformat_or_str(dt: Any) -> str:
    """Convert datetime to ISO-8601 string; passthrough for str; empty for None.

    (FP-UNIFY-2 completion): delegates to the shared
    ``to_fhir_datetime`` helper in ``_fhir_common``. Kept as a thin alias so
    external callers importing this symbol continue to work; new code should
    import ``to_fhir_datetime`` directly.
    """
    return to_fhir_datetime(dt)


def _bb_imaging_studies(ctx: BundleContext) -> list[dict[str, Any]]:
    """Emit one ImagingStudy per ImagingStudyRecord in extensions['imaging']."""
    studies = (_o(ctx.record, "extensions", {}) or {}).get("imaging") or []
    if not studies:
        return []
    lang = lang_for(ctx.country)
    # CY7-03 (Chain-7): reasonCode inherits the encounter's primary reasonCode
    # (imaging is done to investigate the current diagnosis). Encounter → dx.
    _enc_reason_by_id: dict[str, list[dict]] = {}
    for _enc in ctx.record.get("encounters", []) or []:
        _eid = _o(_enc, "encounter_id", "")
        if _eid:
            _rc = _o(_enc, "reason_code", "")
            # Encounter carries reason via chief_complaint or disease_event_id;
            # simpler path: use the study's own order-encounter link and
            # look up the encounter's primary Condition.code at ImagingStudy
            # emit is out of scope here. Instead attach a chief-complaint text
            # from the Encounter which is already carried on Encounter model.
            # The chief complaint in the output language: the encounter's
            # `chief_complaint_<lang>` (filled from the protocol's own
            # language map), else the English `chief_complaint` (Issue #2461).
            _cc = localized_field(_enc, "chief_complaint", lang)
            if _cc:
                _enc_reason_by_id[_eid] = [{"text": _cc}]
    attribution = encounter_attribution(ctx)
    return [_build_imaging_study(s, lang, ctx.country, _enc_reason_by_id, attribution) for s in studies]


def _build_imaging_study(
    study: Any,
    lang: str,
    country: str,
    enc_reason_by_id: dict[str, list[dict]] | None = None,
    attribution: EncounterAttribution | None = None,
) -> dict[str, Any]:
    """Build one FHIR R4 ImagingStudy resource from an ImagingStudyRecord.

    cycle 8 拡張(案 D):stub-only ImagingStudy(modality/body_site
    が空)にも対応。stub は modality / series 0..* を空で emit、identifier +
    status + subject + basedOn 最小構成で spec-valid。SR がある限り「オーダー
    はあった」ことを FHIR consumer に伝達可能。
    """
    load_modalities()  # fail-loud validate; structural data not consumed here
    modality_code = _o(study, "modality_code", "")
    # META #1805 Phase C: DICOM modality display resolves against the
    # dicom-modality authority yaml (code_lookup) — the inline
    # display_en/ja on modalities.yaml were retired.
    modality_display = code_lookup("dicom-modality", modality_code, "en") if modality_code else modality_code

    series_list = _o(study, "series", []) or []
    series_resources = [_build_series(s, lang) for s in series_list]
    # Issue #2657: a study of a paired structure images one side.
    _side_code = snomed_for("laterality", str(_o(study, "laterality", "") or "")) or ""
    if _side_code:
        for _series in series_resources:
            _series["laterality"] = {
                "system": get_system_uri("snomed-ct"),
                "code": _side_code,
                **display_entry(code_lookup("snomed-ct", _side_code, "en")),
            }
    total_instances = sum(_o(s, "instance_count", 0) for s in series_list)

    # 案 D stub 対応: modality_code 空なら modality array 空 emit
    modality_field: list[dict] = []
    if modality_code:
        modality_field = [
            {
                "system": get_system_uri("dicom-modality"),
                "code": modality_code,
                **display_entry(modality_display),
            }
        ]

    # Issue #854 Bucket B (PR-imaging-study): opaque ImagingStudy.id.
    # Strip the CIF `imgst-` prefix from `study.study_id` to obtain the
    # structural key, then hash. The pre-existing DICOM_UID_SYSTEM
    # identifier stays first; the structural-key round-trip identifier
    # is appended so consumers can recover the CIF study_id verbatim.
    _cif_study_id = _o(study, "study_id", "") or ""
    _study_structural_key = (
        _cif_study_id.removeprefix(IMAGING_STUDY_ID_PREFIX)
        if _cif_study_id.startswith(IMAGING_STUDY_ID_PREFIX)
        else _cif_study_id
    )
    started = _isoformat_or_str(_o(study, "started_datetime", None))
    res: dict[str, Any] = {
        "resourceType": "ImagingStudy",
        "id": _resolve_imaging_study_id(_study_structural_key),
        "identifier": [
            {
                "system": DICOM_UID_SYSTEM,
                "value": f"urn:oid:{_o(study, 'study_instance_uid', '')}",
            },
            wrap_as_identifier(_study_structural_key, IMAGING_STUDY_KEY_SYSTEM),
        ],
        "status": _o(study, "status", "available"),
        "subject": patient_ref(_o(study, "patient_id", "")),
        # Issue #4193: the encounter of the study's start.
        "encounter": encounter_ref(
            attributed_encounter_id(attribution, _o(study, "encounter_id", ""), "ImagingStudy", started or None)
        ),
        # Issue #854 Bucket A: SR.id is now opaque, so basedOn goes through
        # the SAME resolver the SR builder uses (structural key = order_id
        # for imaging orders — 1 Order = 1 SR).
        "basedOn": [{"reference": f"ServiceRequest/{_resolve_service_request_id(_o(study, 'order_id', ''))}"}],
        "numberOfSeries": len(series_resources),
        "numberOfInstances": total_instances,
    }
    # #299:FHIR R4 "配列は空にできません" 制約 — modality / series
    # は 0..* だが FHIR 一般則で空 array の emit は禁止(v5 で 48 件 error)。
    # stub-only ImagingStudy(modality_code 空)では両 field を drop。
    if modality_field:
        res["modality"] = modality_field
    if series_resources:
        res["series"] = series_resources
    # endpoint は stub でない時のみ emit(PACS 参照)
    endpoint_id = _o(study, "endpoint_id", "")
    if endpoint_id:
        res["endpoint"] = [{"reference": f"Endpoint/{endpoint_id}"}]
    if started:
        res["started"] = started
    # CY7-03 (Chain-7): reasonCode from encounter chief complaint (text-only
    # CodeableConcept per no-fabrication policy — the actual ICD/SNOMED
    # code lives on the Condition; ImagingStudy references it via encounter).
    if enc_reason_by_id:
        _rc = enc_reason_by_id.get(_o(study, "encounter_id", ""))
        if _rc:
            res["reasonCode"] = _rc
    # CY7-04 (Chain-7): procedureCode — resolve LOINC from body_sites.yaml
    # procedure_codes for the (modality, body_site, contrast) triplet. Uses
    # the same resolver as the SR / radiology-DR emit paths so the codes
    # match across resources.
    body_site_snomed = _o(study, "body_site_snomed", "")
    from clinosim.modules.imaging.engine import (
        load_body_sites,
        resolve_imaging_procedure_code_key,
    )

    body_sites = load_body_sites()
    _bs_key = None
    for bsk, bsv in body_sites.items():
        if bsv["snomed"] == body_site_snomed:
            _bs_key = bsk
            break
    if _bs_key is not None:
        try:
            _contrast = bool(_o(study, "contrast", False))
            _ck = resolve_imaging_procedure_code_key(
                modality_code, _bs_key, list(_o(study, "views", []) or []), _contrast
            )
            _proc = (body_sites[_bs_key].get("procedure_codes") or {}).get(_ck, {})
            _proc_loinc = _proc.get("loinc", "")
            # META #1805 Phase B.2 Part 2: display resolves via the LOINC
            # authority (clinosim/codes/data/loinc.yaml), not the body_sites
            # procedure_codes[*].display_en/display_ja fields (retired).
            # LOINC canonical EN (Long Common Name) + clinosim-curated JA
            # were registered in Phase B.2 Part 1 (#1835) for every
            # procedure_code loinc used here.
            _proc_display = code_lookup("loinc", _proc_loinc, lang) if _proc_loinc else ""
            if not _proc_display or _proc_display == _proc_loinc:
                _proc_display = ""
            # Issue #779: ImagingStudy.description = clinical procedure name.
            # Pre-fix behaviour: 0/90 studies (JP p=500) had a populated
            # description; consumer viewers could only fall back to DICOM
            # modality codes to label the study. `_proc_display` here is the
            # authored language-scoped procedure name from body_sites.yaml
            # (`display_ja` / `display_en`) — the same string that
            # DiagnosticReport.code.text carries — so populating it makes the
            # two resources internally consistent.
            if _proc_display:
                res["description"] = _proc_display
            if _proc_loinc:
                # #319 JP output は procedureCode 要素を完全省略。
                # JP_ImagingStudy_Radiology profile は procedureCode binding
                # strength "required" + valueSet =
                # http://playbook.radlex.org/playbook/SearchRadlexAction
                # (RadLexPlaybook)。#315 で text-only emit を
                # 試みたが v6.1 で regression(571→589)、"コードが提供
                # されていません" error 発火。
                #
                # 【新規教訓】FHIR R4 required binding は text-only
                # 回避不可 — text は補助表示のためのフィールドで、required
                # binding の充足条件に含まれない。VS が空でよい唯一の方法は
                # 要素自体を省略すること。
                #
                # 検査内容は関連 resource で追跡可能:
                # - series[].description(view label)
                # - DiagnosticReport.code(18748-4、#302 済)
                # - ServiceRequest.code(SR builder の LOINC 検査コード)
                #
                # US path は LOINC coding + text 両方 emit(US profile は
                # 該当 binding なし、情報保持)。
                if not country_profile(country).uses("jp_core"):
                    res["procedureCode"] = [
                        {
                            "coding": [
                                {
                                    "system": get_system_uri("loinc"),
                                    "code": _proc_loinc,
                                    "display": _proc_display,
                                }
                            ],
                            "text": _proc_display,
                        }
                    ]
        except ValueError:
            pass  # unknown combination, procedureCode omitted (forward-compat)

    # Issue #822 (N-9) fallback: stub-only studies (metadata inference
    # failed → no body_sites lookup possible) still need an informative
    # description so consumer UIs don't default it to the generic
    # "画像検査" placeholder that reads as duplication. The enricher
    # populates `study.description` from `order.display_name` in the
    # stub-only branch specifically for this purpose. Only applies when
    # the primary body_sites lookup did not already set description.
    if "description" not in res:
        _stub_desc = _o(study, "description", "") or ""
        if _stub_desc:
            # Issue #862 / #2268: the CIF stub description is an exam slug
            # (`FAST_Ultrasound`, `ECG_12lead`, ...) from disease-YAML
            # `- {test: "..."}` items; show its display name from the one
            # imaging-exam table in the output language (no raw slug).
            _stub_desc = imaging_exam_display(_stub_desc, lang)
            res["description"] = _stub_desc
    return res


def _build_series(series: Any, lang: str) -> dict[str, Any]:
    """Build one FHIR R4 ImagingStudy.series element from an ImagingSeries."""
    snomed_system = get_system_uri("snomed-ct")
    body_site_snomed = _o(series, "body_site_snomed", "")
    # Resolve body site display via code registry (AD-30 — CIF stores the code
    # only; import-time validation guarantees every body_sites.yaml SNOMED
    # code resolves).
    # Issue #3026: series.bodySite / modality are Coding-typed (no text
    # slot), so they carry the English canonical display on every output.
    body_site_display = code_lookup("snomed-ct", body_site_snomed, "en")
    modalities = load_modalities()
    modality_code = _o(series, "modality_code", "")
    mod_def = modalities.get(modality_code, {})  # noqa: F841 — kept for parity with series validator contract
    # META #1805 Phase C: DICOM modality display via dicom-modality authority.
    modality_display = code_lookup("dicom-modality", modality_code, "en") if modality_code else modality_code
    return {
        "uid": _o(series, "series_uid", ""),
        "number": _o(series, "series_number", 1),
        "modality": {
            "system": get_system_uri("dicom-modality"),
            "code": modality_code,
            **display_entry(modality_display),
        },
        "numberOfInstances": _o(series, "instance_count", 0),
        # Issue #3030: the view in the output language ("PA view" -> 正面像 (PA)).
        "description": series_view_display(str(_o(series, "description", "") or ""), lang),
        "bodySite": {
            "system": snomed_system,
            "code": body_site_snomed,
            **display_entry(body_site_display),
        },
    }
