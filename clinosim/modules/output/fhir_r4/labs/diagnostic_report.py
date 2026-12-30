"""Groups the lab Observations into FHIR DiagnosticReport resources by panel, and builds the radiology
DiagnosticReports of imaging studies that have a report.

The grouping happens when the bundle is written and changes no Observation. A radiology report is coded with SNOMED
CT and the HL7 v2-0074 `RAD` category, its findings and impression are the narrative text, and the impression is the
conclusion.

Post-hoc grouping of lab Observations into DiagnosticReport resources at
emit time. Pure function over the CIF orders list: no RNG, no CIF schema
read, no Observation-resource mutation. The bundle builder appends new
``dr-{panel}-{enc}-{seq}`` DRs after the existing microbiology ``dr-mb-*``
DRs.

Also emits radiology DiagnosticReports for ImagingStudy
records that carry a RadiologyReport. Radiology DRs use SNOMED 394914008
+ HL7 v2-0074 RAD dual coding (AD-46). text.div narrative carries
findings_text + impression_text (FHIR Radiology IG standard). conclusion
= impression_text. conclusionCode emitted only when findings_codes non-empty
(forward-compat slot for NLP/IE enrichment, PR1 default empty → gate skipped).

Spec: docs/history/specs-archive/2026-06-22-diagnostic-report-panels-design.md

Panel YAML + canonical loader live in ``clinosim.modules.order.panel_grouping``
(single source of truth per user directive: "データ参照やデータ生成のロジックは統一").
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any, NamedTuple

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri, tho
from clinosim.codes import lookup as _codes_lookup
from clinosim.codes.snomed_concepts import FINDING_ABNORMAL, FINDING_NORMAL
from clinosim.codes.ucum import ucum_prose
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.i18n import t
from clinosim.locale.loader import lab_display, lab_result_display
from clinosim.locale.localized import language_slot, localized_field
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.imaging.engine import (
    RADIOLOGY_REPORT_ID_PREFIX,
    imaging_impression_keywords,
    load_body_sites,
    resolve_imaging_procedure_code_key,
)
from clinosim.modules.order.panel_grouping import load_panel_definitions
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.labs.imaging_study import imaging_study_id_for_cif_study_id
from clinosim.modules.output.fhir_r4.labs.service_request import (
    LAB_CATEGORY_V2_0074,
    V2_0074_SYSTEM,
    _build_sr_code_field,
    _evaluation_category,
    _order_to_sr_structural_key,
    _resolve_service_request_id,
    _to_naive_iso,
    build_panel_counter,
    order_to_sr_id,
    standalone_lab_order_code,
)
from clinosim.modules.output.fhir_r4.lib.common import (
    PROCEDURE_RESULT_ANALYTES,
    _escape_html,
    build_presented_form,
    display_entry,
    dual_slot_concept,
    is_instrument_result,
    is_procedure_result,
    system_coding,
)
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    EncounterAttribution,
    attributed_encounter_id,
    ed_window_of_record,
    encounter_attribution,
    is_time_in_ed_window,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.localization import localize_fixed_label
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.types.encounter import OrderType

# === Radiology DR constants ===
# RADIOLOGY_REPORT_ID_PREFIX is canonical in imaging/engine.py; this alias
# provides a stable import path for consumers of _fhir_diagnostic_report.
# The CIF-side `report.report_id` retains the pre-#854 shape
# `imgrpt-{encounter_id}-{idx}` (parsed by `documents/imaging_report.py`
# to extract the composition seq); the FHIR-side DR.id is opaque per
# Issue #854 (see resolvers below).
RADIOLOGY_DR_ID_PREFIX = RADIOLOGY_REPORT_ID_PREFIX


# === Issue #854 Bucket B (PR-diagnostic-report): opaque DR.id ===
# Same pattern as PR #357 / #863 / #867 / #868 / #869 / #878 / #879 /
# #880 / #881 / #882 / #883. Three distinct DR emit paths — each
# preserves its historical prefix so consumers filtering by
# `.startswith("dr-mb-")` / `.startswith("imgrpt-")` / etc. keep
# working:
#
#   lab-panel DR:    dr-<12hex>       (15 chars, fixed)
#   microbiology DR: dr-mb-<12hex>    (18 chars, fixed)
#   radiology DR:    imgrpt-<12hex>   (19 chars, fixed)
#
# Structural keys (pre-#854 id body without prefix):
#   lab-panel:    ``{panel_name_lower}-{encounter_id}-{seq}``
#   microbiology: ``{enc or patient_id}-{i}`` (i = culture index)
#   radiology:    ``{encounter_id}-{idx}`` (extracted from the CIF-side
#                 ``report.report_id`` = ``imgrpt-{encounter_id}-{idx}``
#                 — the CIF prefix is stripped so downstream consumers
#                 recover a compact structural key from
#                 ``identifier[]`` under the resolver's key system).
#
# PUBLIC constants so downstream readers (identifier[] lookup, future
# audit tooling) can import them.
LAB_PANEL_DR_ID_PREFIX = "dr-"
MB_DR_ID_PREFIX_FHIR = "dr-mb-"  # aliased on labs/microbiology.py::MB_DR_ID_PREFIX
LAB_PANEL_DR_KEY_SYSTEM = structural_key_system("lab-panel-diagnostic-report-key")
MB_DR_KEY_SYSTEM = structural_key_system("mb-diagnostic-report-key")
RADIOLOGY_DR_KEY_SYSTEM = structural_key_system("radiology-diagnostic-report-key")
# Issue #2586: a report for one order that no panel report covers; the key is
# the order's ServiceRequest structural key.
LAB_ORDER_DR_KEY_SYSTEM = structural_key_system("lab-order-diagnostic-report-key")


def _resolve_lab_panel_dr_id(structural_key: str) -> str:
    """Return the FHIR DR.id for a lab-panel DiagnosticReport."""
    return derive_opaque_id(LAB_PANEL_DR_ID_PREFIX, structural_key)


def _resolve_mb_dr_id(structural_key: str) -> str:
    """Return the FHIR DR.id for a microbiology DiagnosticReport."""
    return derive_opaque_id(MB_DR_ID_PREFIX_FHIR, structural_key)


def _radiology_dr_structural_key(report_id: str) -> str:
    """The radiology DR structural key: the CIF report id without ``imgrpt-``."""
    return (
        report_id.removeprefix(RADIOLOGY_REPORT_ID_PREFIX)
        if report_id.startswith(RADIOLOGY_REPORT_ID_PREFIX)
        else report_id
    )


def radiology_report_id(report_id: str) -> str:
    """The FHIR DiagnosticReport.id of CIF radiology report ``report_id``
    (Issue #2656: shared with the imaging report Composition)."""
    return _resolve_radiology_dr_id(_radiology_dr_structural_key(report_id))


def _resolve_radiology_dr_id(structural_key: str) -> str:
    """Return the FHIR DR.id for a radiology DiagnosticReport."""
    return derive_opaque_id(RADIOLOGY_DR_ID_PREFIX, structural_key)


# SNOMED CT 394914008 "Radiology" — owner: this file (builder that emits radiology DRs).
RADIOLOGY_CATEGORY_SNOMED = "394914008"
# HL7 v2-0074 "Radiology" — owner: this file.
RADIOLOGY_CATEGORY_V2_0074 = "RAD"

# === #218:JP Core DiagnosticReport_Radiology profile constants ===
# spec: jp_core/package/StructureDefinition-jp-diagnosticreport-radiology.json
# 従来 JP output は `_Common` profile を使用していたが radiology は専用 profile
# (`_Radiology`)が存在(chain #2 導入時に見落とし)。以下の slice
# 制約に対応:
#   category:first  = LOINC LP29684-5(放射線)
#   category:second = DICOM modality(CT/CR/MR ...)
#   code.coding:radiologyReportCode = JP_DocumentCodes_CS 18748-4(画像検査報告書)
# The profile URL is ``variants: DiagnosticReport/Radiology`` in
# ``codes/data/fhir-profiles-jp-core.yaml`` (Issue #3201).
_JP_DR_RADIOLOGY_CATEGORY_LOINC_CODE = "LP29684-5"
_JP_DR_DICOM_MODALITY_SYSTEM = get_system_uri("dicom-modality")
_JP_DOCUMENT_CODES_CS = get_system_uri("jp-document-codes")
_JP_DR_RADIOLOGY_REPORT_CODE = "18748-4"
# JP_DR_RADIOLOGY_CATEGORY/REPORT displays live in
# `narrative_phrases.yaml` under
# `diagnostic_report_fhir.jp_radiology_{category,report}_display`.

# JP Core DiagnosticReport_LabResult profile (`jp-diagnosticreport-labresult`)
# requires `category:first.coding.code` fixedCode = `LP29693-6` on LOINC
# (see fhir-jp-validator/jp_core/package/
# StructureDefinition-jp-diagnosticreport-labresult.json). Emitted alongside
# the v2-0074 LAB category element for JP-locale lab DRs so the slice
# discriminator (`value $this` on CodeableConcept) can identify a category
# element that matches the fixed LOINC binding.
JP_LAB_DR_CATEGORY_LOINC = "LP29693-6"


def _o(obj: Any, name: str, default: Any = None) -> Any:
    """Dual-access helper: dataclass attribute OR dict key (production path)."""
    return get_attr_or_key(obj, name, default)


class _GroupedPanel(NamedTuple):
    panel_name: str
    bucket: str  # "YYYY-MM-DD" (day-resolution; see group_lab_orders)
    # Issue #854 Bucket A row 4 (PR-obs-lab): carry the 0-based order-list
    # indices of the contributing lab Observations rather than pre-computed
    # id strings. The opaque Observation.id is derived at emit time via
    # ``lab_observation_id(order, enc_id, idx)`` — this keeps the internal group
    # representation independent of the id-emit format, so a future
    # format change ripples through a single call site (PR-90 silent-no-op
    # defense; supersedes the prior lab_obs_id / parse_lab_obs_id pair).
    obs_idxs: list[int]  # Order-list indices in YAML-component order
    # Issue #821 (N-7): representative full datetime for DR.effectiveDateTime.
    # Uses the max (latest) result_datetime among the component observations
    # in this bucket — i.e., the report is "effective as of" when the last
    # analyte was resulted. Fallback: bucket + T00:00 (date-only precision).
    effective_datetime: str = ""


def group_lab_orders(
    orders: list[Any],
    encounter_id: str,
    ed_window: tuple[datetime, datetime] | None = None,
) -> list[_GroupedPanel]:
    """Group lab orders into panel DiagnosticReport candidates.

    For each lab order with a result, derive (analyte_name, bucket, obs_id).
    Then per day-bucket, iterate panels in priority order; for each
    panel collect any matching analyte that has not already been consumed
    by a higher-priority panel at the same bucket. If at least
    ``min_components`` are matched (and, when ``skip_if_no_components_present``
    is set, at least one component was present), emit a ``_GroupedPanel``.

    Day-resolution bucket (YYYY-MM-DD) is the right granularity here: the
    clinosim lab generator randomizes per-component ``result_datetime`` even
    inside one panel order (ABG components from a single order may span
    multiple hours), so a minute- or hour-bucket would group almost nothing.
    Repeat draws on the same day (e.g. q4-6h BMP in DKA) collapse into one
    DR per panel per day — the FHIR DR result[] just grows accordingly. The
    DR's effectiveDateTime is reported as a date-only value (FHIR R4 allows
    partial-precision dateTime).

    Accepts both Order dataclass instances and JSON-deserialized dicts
    (production CIF path). Uses _o() for dual dict/dataclass field access.

    ``ed_window`` is the ED window of a via-ED admission (``ed_window_of_record``):
    the bucket is then the day and the FHIR Encounter the order belongs to (ED
    bridge or inpatient stay, decided by the one ED-window predicate that routes
    the resources), so a report never holds the results of both Encounters
    (Issue #3958). Without a window the grouping is by day alone.

    Returns groups sorted by (bucket ascending, ED phase before the stay,
    panel-priority order).
    """
    panels = load_panel_definitions()

    # The panel each order was placed as part of ("" for a stand-alone order).
    panel_of_idx: dict[int, str] = {}
    # Build: bucket -> lab_name -> [order-list idx]. Same analyte drawn
    # multiple times in a day (e.g. serial Cr) accumulates multiple idxs; the
    # first unconsumed idx per panel-component is used (see consume loop
    # below). Issue #854 Bucket A row 4: switched from pre-computed obs_id
    # strings to raw indices so the id-emit format lives at one point.
    by_bucket: dict[tuple[str, int], dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    # Issue #2634: each order's effective time, so a report is effective at
    # its own components' draw, not at another order placed later that day.
    effective_by_idx: dict[int, str] = {}
    # Issue #821 (N-7): track the max (latest) full timestamp per bucket
    # so DR.effectiveDateTime can carry time precision (was date-only bucket).
    #
    # F11: prefer the parent Order.ordered_datetime (a close
    # proxy for sample-collection time) over result_datetime. `effective`
    # on a DiagnosticReport is the clinically-relevant time (collection
    # window end), not the result-availability time — the latter belongs
    # on `issued`, which the DR builder sets separately from
    # `latest_issued`. Late-ED lab results were producing DRs dated after
    # the parent encounter's period.end because result_datetime > enc end.
    bucket_max_dt: dict[tuple[str, int], str] = {}
    for idx, order in enumerate(orders):
        ot = _o(order, "order_type")
        if ot not in (OrderType.LAB, "lab"):
            continue
        result = _o(order, "result")
        if not result:
            continue
        # Effective proxy: prefer ordered_datetime, fall back to result_datetime.
        # result_datetime may be a datetime object (dataclass) or ISO string (dict).
        ordered_raw = _o(order, "ordered_datetime")
        result_raw = _o(result, "result_datetime")
        effective_raw = ordered_raw or result_raw
        dt_full = str(effective_raw) if effective_raw else ""
        # Day-resolution bucket keys still come from result_datetime so
        # existing group_lab_orders behaviour (day-level DR grouping) is
        # unchanged — only `effective_datetime` on the emitted DR shifts.
        when = str(result_raw)[:10] if result_raw else dt_full[:10]
        if len(when) < 10:
            continue
        lab_name = _o(result, "lab_name") or _o(order, "display_name") or ""
        if not lab_name:
            continue
        # Issue #3958: the Encounter of the order, by its effective time (ED = 0).
        key = (when, 0 if is_time_in_ed_window(ed_window, effective_raw) else 1)
        by_bucket[key][lab_name].append(idx)
        panel_of_idx[idx] = str(_o(order, "panel_key", "") or "")
        effective_by_idx[idx] = dt_full
        # Track max full datetime per bucket. String compare is safe here since
        # `dt_full` is a normalized ISO-8601 form (both dataclass str() and
        # JSON-dict str values sort chronologically as strings).
        prev = bucket_max_dt.get(key, "")
        if dt_full > prev:
            bucket_max_dt[key] = dt_full

    groups: list[_GroupedPanel] = []
    for bucket_key in sorted(by_bucket.keys()):
        bucket = bucket_key[0]
        consumed: set[int] = set()
        for panel_name, panel in panels.items():
            components: list[str] = panel["components"]
            min_required: int = panel["min_components"]
            skip_if_empty: bool = bool(panel.get("skip_if_no_components_present"))

            present_count = 0
            obs_idxs: list[int] = []
            for comp in components:
                idxs = by_bucket[bucket_key].get(comp, [])
                # The panel's own order first, a stand-alone order next, another
                # panel's order last: an analyte two panels share (bicarbonate:
                # blood gas and metabolic panel) is not crossed between their
                # reports, and an earlier single test of the day does not take the
                # place of a result of the panel order, which would leave that
                # order's request in two reports (Issue #4764).
                for _idx in sorted(idxs, key=lambda i: (panel_of_idx[i] != panel_name, panel_of_idx[i] in panels)):
                    if _idx in consumed:
                        continue
                    obs_idxs.append(_idx)
                    consumed.add(_idx)
                    present_count += 1
                    break
            if skip_if_empty and present_count == 0:
                continue
            if present_count < min_required:
                # Release partially-consumed idxs so a later panel can grab them.
                for _idx in obs_idxs:
                    consumed.discard(_idx)
                continue
            groups.append(
                _GroupedPanel(
                    panel_name=panel_name,
                    bucket=bucket,
                    obs_idxs=obs_idxs,
                    effective_datetime=max((effective_by_idx[i] for i in obs_idxs), default="")
                    or bucket_max_dt.get(bucket_key, ""),
                )
            )
    return groups


# ----------------------------------------------------------------------------
# FHIR resource construction
# ----------------------------------------------------------------------------

# === Issue #854 Bucket A row 4 (PR-obs-lab): opaque lab Observation.id ===
# Same pattern as PR #357 (antibiotic MR) → #863 (all MR + MA) → #867
# (Device + DUS) → #868 (Procedure) → #869 (ServiceRequest).
#
# Structural key = the lab order's own ``order_id`` (Issue #4301), as a
# MedicationRequest id is derived from its ``order_id`` (Issue #853): one lab
# order carries one result, so the order id identifies the Observation, and an
# unrelated change to the record (a stop marker, a hold, an extra dose) renames
# no Observation. Before #4301 the key was ``{encounter_id}-{idx:04d}`` with
# ``idx`` the position in the record's whole order list.
#
# PUBLIC constants so downstream readers (Observation.identifier[]
# round-trip, DR.result[] cross-ref emit, future audit tooling) can import
# them for identifier-based lookup without string-parsing the (now opaque)
# ``.id``.
LAB_OBSERVATION_ID_PREFIX = "lab-"
LAB_OBSERVATION_KEY_SYSTEM = structural_key_system("lab-observation-key")


def _lab_observation_structural_key(order: Any, encounter_id: str, idx: int) -> str:
    """Compose the structural key that resolves a lab Observation.

    The order's ``order_id``. Every order a simulation writes has one (unique
    in the record); only a synthetic order without it (a unit-test fixture, the
    release catalog's minimal order) falls back to the positional
    ``{encounter_id}-{idx:04d}``, the pre-#4301 key.
    """
    order_id = (_o(order, "order_id", "") or "") if order is not None else ""
    return str(order_id) or f"{encounter_id}-{idx:04d}"


def _resolve_lab_observation_id(structural_key: str) -> str:
    """Return the FHIR Observation.id for a lab result (Issue #854 Bucket A row 4).

    Shape: ``lab-{sha256(structural_key)[:12]}`` = 16 chars, fixed. The
    ``lab-`` prefix retains the human-recognisable identity (URLs like
    ``/Observation/lab-<hex>`` read as a lab Observation at a glance) —
    consistent with the sibling resolvers introduced in PR #863 / #867 /
    #868 / #869.

    The structural key is preserved on ``Observation.identifier[]`` via
    ``wrap_as_identifier`` under :data:`LAB_OBSERVATION_KEY_SYSTEM` for
    round-trip. Every cross-reference site (``DiagnosticReport.result[]``,
    ``ClinicalImpression.finding[]``) funnels through the sibling
    :func:`lab_observation_id` (which uses this resolver) so ``.id``
    derivations stay byte-consistent across every resource that references
    the same lab observation.
    """
    return derive_opaque_id(LAB_OBSERVATION_ID_PREFIX, structural_key)


def lab_observation_id(order: Any, encounter_id: str, idx: int) -> str:
    """Convenience wrapper: opaque lab Observation.id of the lab ``order``.

    ``idx`` is the order's position in the record's order list and matters only
    to an order without an ``order_id`` (:func:`_lab_observation_structural_key`).

    Called by both the writer (``observations._build_lab_observation``)
    AND every reader that needs to construct a reference to a given lab
    observation. Never inline — a future format change ripples
    through this one call site (PR-90 silent-no-op defense).
    """
    return _resolve_lab_observation_id(_lab_observation_structural_key(order, encounter_id, idx))


def lab_observation_ref(orders: list[Any] | None, encounter_id: str, idx: int) -> str:
    """``Observation/<id>`` of the lab order at position ``idx`` of ``orders``."""
    order = orders[idx] if orders is not None and idx < len(orders) else None
    return f"Observation/{lab_observation_id(order, encounter_id, idx)}"


# HL7 v3 ObservationInterpretation abnormal group (per issue #846). Values
# collected from ``OrderResult.flag`` that mark a value as out of reference
# range — any one of these on a panel component makes the whole panel DR
# Abnormal for ``conclusionCode`` purposes.
_ABNORMAL_LAB_FLAGS: frozenset[str] = frozenset({"H", "L", "HH", "LL", "A", "AA", "HU", "LU"})


# Radiology impression phrases that explicitly commit the report to Normal
# regardless of the abnormal-keyword vocabulary that may follow. Read
# BEFORE the abnormal-keyword search so a negation ("認めず" — "not
# found") is never overridden by the negated abnormality it excludes.
# Issue #846 fu: 2,857 imaging DR carried an Abnormal verdict on an
# impression such as "急性期異常所見を認めず" because the prior
# substring search matched "異常" and "認め" without noticing the
# negation. Case-insensitive on the ASCII patterns.
def _imaging_normal_impression_patterns() -> tuple[str, ...]:
    return imaging_impression_keywords()["normal"]


# Radiology impression phrases that flag the report as Abnormal. Consulted
# only after the negation gate above has been checked, so a "no acute
# consolidation" impression is not mis-classified because of the
# "consolidation" substring.
#
# Issue #1324: extended with CXR / chest-imaging descriptor keywords that
# describe specific abnormal findings without carrying the generic
# "異常" / "abnormal" marker — e.g. COPD emphysema ("肺過膨張、
# 横隔膜平坦化、胸骨後腔拡大" / "Hyperinflation with flattened
# diaphragms and increased retrosternal airspace") was previously
# misclassified as Normal because none of the listed substrings matched.
# The extended list captures the descriptor-only impressions that
# radiologists use for chronic parenchymal disease.
def _imaging_abnormal_impression_patterns() -> tuple[str, ...]:
    return imaging_impression_keywords()["abnormal"]


def _derive_imaging_conclusion_code(impression_text: str, lang: str) -> dict:
    """Return the ``conclusionCode`` coding entry for a radiology DR.

    Empty / whitespace-only impression → Normal (nothing said, nothing
    to flag). Negation phrase present → Normal (radiologist committed to
    the negative reading). Abnormal-keyword present → Abnormal.
    Otherwise → Normal (default). Consult negation FIRST so
    "no acute consolidation" is not mis-classified because of the
    ``consolidation`` substring.
    """
    text = (impression_text or "").strip()
    if not text:
        code = FINDING_NORMAL
    else:
        low = text.lower()
        if any(p in text if not p.isascii() else p in low for p in _imaging_normal_impression_patterns()):
            code = FINDING_NORMAL
        elif any(p in text if not p.isascii() else p in low for p in _imaging_abnormal_impression_patterns()):
            code = FINDING_ABNORMAL
        else:
            code = FINDING_NORMAL
    return dual_slot_concept("snomed-ct", code, lang)


def _imaging_conclusion_code(modality: str, body_site_snomed: str, impression_text: str, lang: str) -> dict:
    """The ``conclusionCode`` of a radiology DR (Issue #3676): the read the
    imaging engine drew, recovered from the impression text through the
    disease templates (a normal template's impression is a normal read, any
    other templated impression an abnormal one), so the code and the text
    cannot disagree. A text no template wrote (generic and cardiac reports)
    falls back to the keyword classifier."""
    from clinosim.modules.imaging.engine import imaging_template_read_is_abnormal

    abnormal = imaging_template_read_is_abnormal(modality, body_site_snomed, (impression_text,))
    if abnormal is None:
        return _derive_imaging_conclusion_code(impression_text, lang)
    return dual_slot_concept("snomed-ct", FINDING_ABNORMAL if abnormal else FINDING_NORMAL, lang)


def _build_lab_panel_conclusion(
    group: _GroupedPanel,
    orders: list[Any],
    encounter_id: str,
    lang: str,
) -> tuple[str, bool]:
    """Compose a fact-only ``DiagnosticReport.conclusion`` for a lab panel.

    P1-10 (META #774 follow-up): PR #791 removed the static
    template sentence ("XX パネル(N項目):個別検査値および解釈は関連
    Observation を参照。") because it added zero clinical information and
    read as an assertion the report never made. The follow-up requirement
    is a *fact-only* aggregation of the contributing Observations' values
    + flags — no interpretation, no clinical judgement, no counsel. That
    keeps the field useful for list-view consumers (who cannot cheaply
    walk ``.result[]``) without introducing unattributed clinical claims
    (audit paper §4.4 A9).

    Format: ``"{lab_name} {value} {unit} [{flag}]"`` per Observation,
    joined by ``、`` (JA) / ``, `` (EN). When any Observation carries a
    flag, a trailing ``"参照範囲外: {names}"`` / ``"Out of reference
    range: {names}"`` sentence lists the flagged analyte names. Returns
    ``""`` when no contributing Observation carries a usable
    (name + value) pair, so the caller can skip emit rather than write
    an empty string.

    Returns ``(text, has_abnormal)``. ``has_abnormal`` is True iff any
    contributing Observation's ``result.flag`` names an abnormal
    interpretation (``_ABNORMAL_LAB_FLAGS``). Issue #846: the caller
    uses this same signal to set ``DiagnosticReport.conclusionCode``,
    keeping the code and the text derived from a single walk — they
    can never disagree within a single resource.
    """
    parts: list[str] = []
    flagged: list[str] = []
    has_abnormal = False
    for idx in group.obs_idxs:
        if idx >= len(orders):
            continue
        order = orders[idx]
        result = _o(order, "result")
        if result is None:
            continue
        lab_name = _o(result, "lab_name") or _o(order, "display_name") or ""
        value = _o(result, "value")
        if not lab_name or value is None:
            continue
        # The same prose name and unit the narrative uses (Issue #2267): no
        # CIF slug ("T_Bil") or raw UCUM ("{INR}", "mm[Hg]") in the text.
        lab_name = lab_display(lab_name, lang)
        unit = ucum_prose(_o(result, "unit"))
        if unit.lower() == lab_name.lower():  # "pH 7.31", not "pH 7.31 pH"
            unit = ""
        flag = _o(result, "flag") or ""
        # Format the value: drop a trailing ".0" for integer-valued floats
        # (matches the human convention used elsewhere in the emitter and
        # keeps "4mg" over "4.0mg").
        if isinstance(value, float) and value.is_integer():
            value_str = str(int(value))
        else:
            # Issue #3031: a qualitative result in the output language.
            value_str = str(lab_result_display(value, lang))
        bits = [lab_name, value_str]
        if unit:
            bits.append(unit)
        segment = " ".join(bits)
        if flag:
            # Issue #3031: H / L stay as written; "critical" is named.
            flag_text = t("diagnostic_report_fhir.flag_critical", lang) if flag.lower() == "critical" else flag
            segment = f"{segment} [{flag_text}]"
            flagged.append(lab_name)
            if flag.upper() in _ABNORMAL_LAB_FLAGS:
                has_abnormal = True
        parts.append(segment)
    if not parts:
        return ("", False)
    joiner = t("list_sep.serial", lang)
    body = joiner.join(parts)
    if flagged:
        body = t(
            "diagnostic_report_fhir.out_of_reference_range",
            lang,
            body=body,
            names=joiner.join(flagged),
        )
    return (body, has_abnormal)


def build_dr_resource(
    group: _GroupedPanel,
    patient_id: str,
    encounter_id: str,
    country: str,
    performer_ref: str | None,
    issued: str | None,
    seq: int,
    orders: list[Any] | None = None,
    attribution: EncounterAttribution | None = None,
) -> dict:
    """Build a single FHIR DiagnosticReport resource for a grouped panel.

    Args:
      group: a _GroupedPanel from group_lab_orders().
      patient_id: CIF patient id (becomes Patient/{patient_id} subject).
      encounter_id: CIF encounter id (becomes Encounter/{encounter_id}).
      country: "US" or "JP" — selects English vs Japanese LOINC display.
      performer_ref: optional FHIR-shaped reference (e.g. "Practitioner/TECH-LAB-001").
      issued: optional ISO timestamp of report issuance; if None, omitted.
      seq: encounter-scoped sequence number for id uniqueness when the
        same panel emits at multiple draw-times.

    Returns: a raw FHIR resource dict (no Bundle envelope).
    """
    panels = load_panel_definitions()
    panel = panels[group.panel_name]
    lang = lang_for(country)
    display = registry_display("loinc", panel["loinc"], lang) or language_slot(panel["display"], "en")
    # Issue #783: `code.text` = JA primary label on JP output (panel `display_ja`
    # in `lab_panels.yaml`), English `display` on US. Prior emit left
    # `code.text` unset entirely — consumers saw only the LOINC code string
    # and could not distinguish CBC vs Coag vs LFT DRs at a glance
    # (95.8% of JP DR had null `.text` in baseline).
    text_display = localized_field(panel, "display", lang_for(country))

    _summary = _lab_panel_presented_text(panel, display, group, lang)
    return _lab_report_resource(
        structural_key=f"{group.panel_name.lower()}-{encounter_id}-{seq}",
        key_system=LAB_PANEL_DR_KEY_SYSTEM,
        code={
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": panel["loinc"],
                    # Issue #3026: English LOINC display; the label is text.
                    "display": registry_display("loinc", panel["loinc"], "en") or language_slot(panel["display"], "en"),
                }
            ],
            "text": text_display,
        },
        group=group,
        patient_id=patient_id,
        encounter_id=encounter_id,
        country=country,
        performer_ref=performer_ref,
        issued=issued,
        orders=orders,
        presented_text=_summary,
        presented_title=display,
        attribution=attribution,
    )


def _lab_report_resource(
    *,
    structural_key: str,
    key_system: str,
    code: dict,
    group: _GroupedPanel,
    patient_id: str,
    encounter_id: str,
    country: str,
    performer_ref: str | None,
    issued: str | None,
    orders: list[Any] | None,
    presented_text: str,
    presented_title: str,
    questionnaire: bool = False,
    attribution: EncounterAttribution | None = None,
) -> dict:
    """The lab DiagnosticReport shared by panel and single-test reports.

    ``group.obs_idxs`` are the reported Observations; ``issued`` falls back
    to ``group.bucket`` when the caller has no report time. The encounter is
    the one ``attribution`` gives for the report's ``effectiveDateTime``
    (Issue #4193).
    """
    lang = lang_for(country)
    jp_core = country_profile(country).uses("jp_core")
    # Issue #854 Bucket B (PR-diagnostic-report): opaque lab-panel DR.id.
    _lab_dr_structural_key = structural_key
    res: dict[str, object] = {
        "resourceType": "DiagnosticReport",
        "id": _resolve_lab_panel_dr_id(_lab_dr_structural_key),
        "identifier": [wrap_as_identifier(_lab_dr_structural_key, key_system)],
        # chain #2: JP Core DiagnosticReport_LabResult profile. A questionnaire
        # score is no laboratory report (Issue #3802): no lab profile, and the
        # category is the order's own evaluation procedure.
        **({} if questionnaire else profile_meta("DiagnosticReport/LabResult", country)),
        "status": "final",
        "category": (
            [{"coding": _evaluation_category(None, lang)[0], "text": _evaluation_category(None, lang)[1]}]
            if questionnaire
            else (
                # Issue #3026: English LOINC display, the label in text.
                [dual_slot_concept("loinc", JP_LAB_DR_CATEGORY_LOINC, lang_for(country))] if jp_core else []
            )
            + [
                {
                    "coding": [
                        {
                            "system": V2_0074_SYSTEM,
                            "code": LAB_CATEGORY_V2_0074,
                            "display": tho.display("v2-0074", LAB_CATEGORY_V2_0074),
                        }
                    ],
                }
            ]
        ),
        "code": code,
        "subject": patient_ref(patient_id),
        "encounter": encounter_ref(
            attributed_encounter_id(
                attribution, encounter_id, "DiagnosticReport", group.effective_datetime or group.bucket
            )
        ),
        # Issue #821 (N-7): DR.effectiveDateTime carries the latest component
        # result_datetime (full precision) so consumer time-series UIs sort
        # correctly. Falls back to date-only bucket when no full datetime is
        # available (defensive; group_lab_orders always populates it).
        "effectiveDateTime": group.effective_datetime or group.bucket,
        # Issue #854 Bucket A row 4: DR.result[] references funnel through
        # ``lab_observation_id`` — the same resolver the writer
        # (``observations._build_lab_observation``) calls at Observation.id
        # emit time. Never inline the id format string here.
        "result": [{"reference": lab_observation_ref(orders, encounter_id, idx)} for idx in group.obs_idxs],
    }
    # CY8-16 fix: lab DR.issued default = effectiveDateTime。
    # 従来 imaging DR のみ issued が入り lab DR は 0% だった (6.9% overall)。
    # 実運用では検査値確定+ラボ承認時刻が入るが、CIF 相当時刻無いため
    # effectiveDateTime を近似として emit(100% coverage 実現)。
    # feedback FB-F1: instant 型は 秒精度 + TZ 必須
    from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_instant

    if issued:
        res["issued"] = to_fhir_instant(issued)
    else:
        res["issued"] = to_fhir_instant(group.bucket)
    if performer_ref:
        res["performer"] = [{"reference": performer_ref}]
        # CY8-13 fix: DR.resultsInterpreter — lab DR は
        # 検査技師(performer)が解釈も担う運用が多い。imaging は放射線科医が
        # 別途担うが CIF 相当 field 無いため performer を fallback として emit。
        res["resultsInterpreter"] = [{"reference": performer_ref}]
    else:
        # cycle 8 cross-seed verify fix (C6-DR-perf regression): 健診 panel
        # 等 performer 未指定 DR にも performer + resultsInterpreter を
        # hospital-main で fallback emit(CY6-03 の 100% 発火を維持)。
        res["performer"] = [{"reference": "Organization/hospital-main"}]
        res["resultsInterpreter"] = [{"reference": "Organization/hospital-main"}]
    # Issue #784 (part of #774): the pre-fix path emitted a static template
    # sentence ("XX パネル(N項目):個別検査値および解釈は関連 Observation を
    # 参照。") on every lab DR — no clinical value, silently asserting a
    # summary the report never made.
    # P1-10 (META #774 follow-up): compose ``conclusion`` from
    # the contributing Observations' values + flags. Fact-only aggregation
    # (no interpretation, no counsel — audit paper §4.4 A9) so list-view
    # consumers can identify + triage the report without walking
    # ``.result[]`` themselves. When ``orders`` is not provided (callers
    # that pre-date the P1-10 signature bump), we still fall through to
    # the "no conclusion" behaviour PR #791 established — safer than
    # crashing an emit path.
    #
    # Issue #846: DR.conclusionCode (SNOMED 17621005 Normal / 263654008
    # Abnormal) is derived from the SAME single walk that composes
    # ``.conclusion`` — ``_build_lab_panel_conclusion`` returns
    # ``(text, has_abnormal)`` where ``has_abnormal`` is True iff any
    # contributing Observation carries an abnormal HL7 v3 flag
    # (``_ABNORMAL_LAB_FLAGS``). Reusing one walk guarantees the code
    # and the text of a single resource cannot disagree. When ``orders``
    # is not available (legacy callers), we omit ``conclusionCode``
    # rather than emit a value we cannot back with the resource's own
    # data (cardinality is 0..*).
    if orders is not None:
        _conclusion, _abnormal = _build_lab_panel_conclusion(group, orders, encounter_id, lang)
        if _conclusion:
            res["conclusion"] = _conclusion
        res["conclusionCode"] = [
            dual_slot_concept("snomed-ct", FINDING_ABNORMAL if _abnormal else FINDING_NORMAL, lang)
        ]
    # C5-20 (Chain 3): presentedForm — text-plain rendered summary of the
    # panel report (patient-facing form). Header + observation count is
    # sufficient without inflating the attachment with per-analyte lines;
    # downstream systems render the full lab result grid from Observation
    # refs. Titled after the panel.
    _pf = build_presented_form(presented_text, presented_title, lang)
    if _pf:
        res["presentedForm"] = _pf
    return res


def _lab_panel_presented_text(panel: dict, display: str, group: _GroupedPanel, lang: str) -> str:
    """Compose a short text/plain summary for lab panel presentedForm.

    Deterministic (no timestamps beyond the effectiveDateTime already on the
    resource) so regeneration is byte-identical (AD-16).
    """
    header = t("diagnostic_report_fhir.lab_panel_title", lang, display=display)
    body = t(
        "diagnostic_report_fhir.lab_panel_body",
        lang,
        bucket=group.bucket,
        n_obs=len(group.obs_idxs),
    )
    return f"{header}\n\n{body}\n"


class _OrderReport(NamedTuple):
    """Resulted orders of one ServiceRequest that no panel report covers."""

    sr_structural_key: str
    group: _GroupedPanel  # panel_name "" — obs_idxs are the order's results
    issued: str  # latest result time of the order's results


def single_test_report_groups(
    orders: list[Any],
    panel_groups: list[_GroupedPanel],
    panel_counter: dict,
) -> list[_OrderReport]:
    """Group the resulted lab orders no panel report covers, per ServiceRequest.

    Issue #2586: a real LIS returns one report per order, so a stand-alone
    test (troponin, lactate, a lone creatinine) and a panel order whose
    results did not make up its panel report each get a report of their own.
    Only results with a value count — those are the ones that become an
    Observation (``_build_lab_observation`` skips a ``None`` value).
    """
    covered = {idx for g in panel_groups for idx in g.obs_idxs}
    by_sr: dict[str, list[int]] = defaultdict(list)
    for idx, order in enumerate(orders):
        if idx in covered or _o(order, "order_type") not in (OrderType.LAB, "lab"):
            continue
        if _o(order, "display_name", "") == "Type_and_screen":
            continue  # Issue #2587: reported by blood_type.py
        result = _o(order, "result")
        if not result or _o(result, "value") is None:
            continue
        by_sr[_order_to_sr_structural_key(order, panel_counter)].append(idx)
    out: list[_OrderReport] = []
    for key in sorted(by_sr):
        idxs = by_sr[key]
        anchor = orders[idxs[0]]
        issued = max(_to_naive_iso(_o(_o(orders[i], "result"), "result_datetime")) for i in idxs)
        effective = _to_naive_iso(_o(anchor, "ordered_datetime")) or issued
        group = _GroupedPanel(panel_name="", bucket=issued[:10], obs_idxs=idxs, effective_datetime=effective)
        out.append(_OrderReport(sr_structural_key=key, group=group, issued=issued))
    return out


def _single_test_report_code(anchor: Any, country: str) -> tuple[dict, str]:
    """The report's ``code`` and its title: the order's own code.

    A panel order is coded by its panel; a stand-alone test by the same
    resolution its ServiceRequest uses.
    """
    lang = lang_for(country)
    panel_key = _o(anchor, "panel_key", "")
    panels = load_panel_definitions()
    if panel_key in panels:
        panel = panels[panel_key]
        display = registry_display("loinc", panel["loinc"], lang) or language_slot(panel["display"], "en")
        code = {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": panel["loinc"],
                    "display": registry_display("loinc", panel["loinc"], "en") or language_slot(panel["display"], "en"),
                }
            ],
            "text": localized_field(panel, "display", lang),
        }
        return (code, display)
    # The order's coding and title, as on its ServiceRequest (whose title is
    # the Observation's, Issue #2636).
    resolved = standalone_lab_order_code(anchor, lang, country.lower())
    code = _build_sr_code_field(
        system=get_system_uri(resolved.system_key),
        code=resolved.code,
        display=resolved.display,
        text=resolved.text,
        codings=resolved.codings,
    )
    return (code, resolved.text)


def build_single_test_report(
    report: _OrderReport,
    orders: list[Any],
    patient_id: str,
    encounter_id: str,
    country: str,
    performer_ref: str | None,
    attribution: EncounterAttribution | None = None,
) -> dict:
    """Build the DiagnosticReport for one order that no panel report covers."""
    anchor = orders[report.group.obs_idxs[0]]
    code, title = _single_test_report_code(anchor, country)
    lang = lang_for(country)
    analyte = _o(_o(anchor, "result"), "lab_name", "") or _o(anchor, "display_name", "")
    if is_procedure_result(analyte):
        # Issue #3837: the report of a procedure result is the procedure's report
        # (the polysomnography study), the result being its Observation.
        report_loinc = PROCEDURE_RESULT_ANALYTES[analyte]
        title = registry_display("loinc", report_loinc, lang) or ""
        code = {"coding": [system_coding("loinc", report_loinc, "en")], "text": title}
    return _lab_report_resource(
        structural_key=report.sr_structural_key,
        key_system=LAB_ORDER_DR_KEY_SYSTEM,
        code=code,
        group=report.group,
        patient_id=patient_id,
        encounter_id=encounter_id,
        country=country,
        performer_ref=performer_ref,
        issued=report.issued,
        orders=orders,
        presented_text=_lab_panel_presented_text({}, title, report.group, lang),
        presented_title=title,
        questionnaire=is_instrument_result(analyte),
        attribution=attribution,
    )


def panel_report_issued(group: _GroupedPanel, orders: list[Any]) -> str:
    """When a panel report is released: its latest component result (Issue #2634).

    Naive ISO string; the day bucket at midnight only when no component
    carries a result time.
    """
    times = [
        _to_naive_iso(_o(_o(orders[idx], "result"), "result_datetime"))
        for idx in group.obs_idxs
        if idx < len(orders) and _o(orders[idx], "result")
    ]
    times = [t for t in times if t]
    return max(times) if times else f"{group.bucket[:10]}T00:00:00"


def _sr_ids_for_group(
    group: _GroupedPanel,
    orders: list[Any],
    panel_counter: dict,
    enc_id: str,
) -> list[str]:
    """Derive ServiceRequest ids for the contributing Orders of a panel group.

    Issue #854 Bucket A row 4: iterates ``group.obs_idxs`` directly (0-based
    positions in the ``orders`` list passed to ``group_lab_orders``) and
    looks up the exact Order objects to derive their SR ids deterministically.
    Handles both panel orders (panel_key set → SR id = ``sr-<12hex>`` derived
    from ``{enc}-{panel}-N``) and stand-alone orders (panel_key="" → SR id =
    ``sr-<12hex>`` derived from ``order_id``) without any panel_key filter
    that would silently miss stand-alone tests grouped into a panel DR.
    """
    contributing: list[Any] = []
    for idx in group.obs_idxs:
        if idx >= len(orders):
            continue  # defensive: out-of-range idx from a stale group
        contributing.append(orders[idx])
    assert contributing, (
        f"_sr_ids_for_group: no contributing orders for panel {group.panel_name!r} "
        f"in encounter {enc_id!r} — group.obs_idxs={group.obs_idxs!r} vs "
        f"len(orders)={len(orders)}"
    )
    return sorted({order_to_sr_id(o, panel_counter) for o in contributing})


def build_lab_panel_reports(ctx) -> list[dict]:
    """Bundle builder (AD-56): group ctx.record["orders"] into DR resources.

    Returns DRs in (bucket, panel-priority) order so the NDJSON output is
    stable across runs. Each DR carries ``basedOn`` referencing the
    ServiceRequest(s) for the contributing Orders (PR1: consistent
    writer↔reader derivation via build_panel_counter + order_to_sr_id).

    Accepts both Order dataclass instances and JSON-deserialized dicts
    (production CIF path). Uses _o() for dual dict/dataclass field access.
    """
    orders = ctx.record.get("orders", []) or []
    enc_id = ctx.primary_enc_id or ""
    if not enc_id:
        return []

    # Collect lab orders with dual-access type check (dict + dataclass).
    lab_orders = [o for o in orders if _o(o, "order_type") in (OrderType.LAB, "lab")]

    # Pre-compute panel counter once — same derivation as _bb_service_requests
    # so the SR ids produced here match those emitted in ServiceRequest.ndjson.
    panel_counter = build_panel_counter(lab_orders)

    # CY6-03 (Chain-6): DR.performer fallback to encounter attending physician.
    # FHIR R4 DiagnosticReport.performer is 0..* — but a real lab report is
    # always attributable to the ordering/reporting physician (or the lab
    # itself). Radiology DR builder path already carries a performer via the
    # radiology report; lab panel DR was 0% populated. Attending fallback
    # mirrors the C4-17 / C4-22 / C4-23 pattern used by other builders.
    _attending_by_enc: dict[str, str] = {}
    for _enc in ctx.record.get("encounters", []) or []:
        _eid = _o(_enc, "encounter_id", "") or ""
        _att = _o(_enc, "attending_physician_id", "") or ""
        if _eid and _att:
            _attending_by_enc[_eid] = _att
    _lab_performer_ref = ""
    _att_for_enc = _attending_by_enc.get(enc_id, "")
    if _att_for_enc:
        _lab_performer_ref = f"Practitioner/{_att_for_enc}"

    groups = group_lab_orders(orders, enc_id, ed_window_of_record(ctx.record))
    seq_by_panel: dict[str, int] = defaultdict(int)
    out: list[dict] = []
    for g in groups:
        seq = seq_by_panel[g.panel_name]
        seq_by_panel[g.panel_name] = seq + 1
        report = build_dr_resource(
            g,
            ctx.patient_id,
            enc_id,
            ctx.country,
            performer_ref=_lab_performer_ref or None,
            issued=panel_report_issued(g, orders),
            seq=seq,
            orders=orders,
            attribution=encounter_attribution(ctx),
        )
        # basedOn: look up contributing orders via the (now opaque-emitted)
        # order-list indices carried on ``group.obs_idxs`` (post-#854 Bucket A
        # row 4). Handles both panel orders (panel_key set) and stand-alone
        # orders (panel_key="") — either way the SR id is derived via
        # order_to_sr_id + panel_counter.
        sr_ids = _sr_ids_for_group(g, orders, panel_counter, enc_id)
        report["basedOn"] = [{"reference": f"ServiceRequest/{sid}"} for sid in sr_ids]
        out.append(report)
    # Issue #2586: every other resulted order is reported on its own.
    for single in single_test_report_groups(orders, groups, panel_counter):
        report = build_single_test_report(
            single,
            orders,
            ctx.patient_id,
            enc_id,
            ctx.country,
            performer_ref=_lab_performer_ref or None,
            attribution=encounter_attribution(ctx),
        )
        report["basedOn"] = [{"reference": f"ServiceRequest/{_resolve_service_request_id(single.sr_structural_key)}"}]
        out.append(report)
    return out


# ---------------------------------------------------------------------------
# Polymorphic bundle builder entry point
# ---------------------------------------------------------------------------


def _bb_diagnostic_reports(ctx: Any) -> list[dict]:
    """Bundle builder (AD-56): emit LAB panel DRs + radiology DRs.

    Dispatches to:
    1. ``build_lab_panel_reports(ctx)`` — existing panel DR path (unchanged).
    2. Radiology DR for each ImagingStudy with a non-None ``report`` field.

    Returns resources in LAB-then-radiology order for stable NDJSON output.

    Accepts both Order dataclass instances and JSON-deserialized dicts
    (production CIF path). Uses _o() for dual dict/dataclass field access.
    """
    resources: list[dict] = []
    # Existing LAB panel DR path (unchanged logic, delegated to existing function).
    resources.extend(build_lab_panel_reports(ctx))
    # Radiology DR for each ImagingStudy with a report.
    studies = (_o(ctx.record, "extensions", {}) or {}).get("imaging") or []
    for study in studies:
        report = _o(study, "report")
        if report:
            resources.append(_build_radiology_dr(study, report, ctx))
    return resources


# Issue #3020: studies interpreted by cardiology, not radiology.
_CARDIOLOGY_READ_MODALITIES = frozenset({"ECG", "XA"})


def radiology_report_issued(study: Any) -> Any:
    """When an imaging study's report is signed (Issue #2999).

    ``report.issued_datetime`` (the study start plus the modality's read
    time, set by the imaging enricher); the study start for CIF written
    before the read time existed. The radiology DiagnosticReport, its
    Composition and the ServiceRequest clamp all read this one value.
    """
    return _o(_o(study, "report"), "issued_datetime") or _o(study, "started_datetime")


def _build_radiology_dr(study: Any, report: Any, ctx: Any) -> dict:
    """Build one radiology DiagnosticReport resource for an ImagingStudy.

    Canonical constant ownership (silent-no-op defense Layer 2):
    - RADIOLOGY_DR_ID_PREFIX: this module (alias of RADIOLOGY_REPORT_ID_PREFIX
      from imaging/engine.py — engine is the canonical owner).
    - RADIOLOGY_CATEGORY_SNOMED / RADIOLOGY_CATEGORY_V2_0074: this module.
    - SR_ID_PREFIX / IMAGING_STUDY_ID_PREFIX: imported from canonical owners.

    No-drop invariant (CIF → FHIR):
    - findings_text  → text.div (FHIR Radiology IG narrative requirement).
    - impression_text → conclusion.
    - findings_codes → conclusionCode when non-empty (PR1 default empty → gate skipped).
    - started_datetime → effectiveDateTime.
    - report.issued_datetime → issued (Issue #2999; the study start for CIF
      written before the read time existed).
    - order_id → basedOn[ServiceRequest].
    - study_id → imagingStudy[ImagingStudy].

    Accepts both ImagingStudyRecord dataclass instances and JSON-deserialized
    dicts (production CIF path). Uses _o() for dual field access.
    """
    lang = lang_for(ctx.country)

    rep_id = _o(report, "report_id", "")
    study_id = _o(study, "study_id", "")
    order_id = _o(study, "order_id", "")
    body_site_snomed = _o(study, "body_site_snomed", "")
    modality_code = _o(study, "modality_code", "")
    started = _o(study, "started_datetime")
    started_iso = to_fhir_datetime(started)

    # Procedure code resolution: contrast-aware via resolve_imaging_procedure_code_key
    # (canonical owner: imaging/engine.py). Replaces startswith() fallback that
    # silently picks the wrong variant when CT_with_contrast is added (I-2 fix, 2026-06-30).
    body_sites = load_body_sites()
    proc_code = ""
    proc_display = ""
    _body_site_key: str | None = None
    for _bsk, _bsv in body_sites.items():
        if _bsv["snomed"] == body_site_snomed:
            _body_site_key = _bsk
            break
    if _body_site_key is not None:
        try:
            contrast: bool = bool(get_attr_or_key(study, "contrast", False))
            code_key = resolve_imaging_procedure_code_key(
                modality_code, _body_site_key, list(get_attr_or_key(study, "views", []) or []), contrast
            )
            _proc = (body_sites[_body_site_key].get("procedure_codes") or {}).get(code_key, {})
            proc_code = _proc.get("loinc", "")
            # META #1805 Phase B.2 Part 2: display resolves via the LOINC
            # authority (clinosim/codes/data/loinc.yaml), not the body_sites
            # procedure_codes[*].display_en/display_ja fields (retired).
            proc_display = _codes_lookup("loinc", proc_code, lang) if proc_code else ""
            if proc_display == proc_code:
                proc_display = ""
        except ValueError:
            pass  # Unknown combination — proc_code stays ""; forward-compat for new modalities

    # Locale-bound findings + impression text (JP cohort → ja slot with
    # bare-slot fallback for test stubs). Uses the shared
    # `localized_field` helper so adding a new locale (fr/zh/…)
    # requires only new CIF `findings_text_<lang>` / `impression_text_<lang>`
    # fields, no code change.
    findings_text = localized_field(report, "findings_text", lang)
    impression_text = localized_field(report, "impression_text", lang)

    # Build text.div (FHIR Narrative, Radiology IG requirement); headings in
    # the output language (Issue #3030).
    div = (
        '<div xmlns="http://www.w3.org/1999/xhtml">'
        f"<h5>{_escape_html(t('diagnostic_report_fhir.radiology_findings_heading', lang))}</h5>"
        f"<p>{_escape_html(findings_text)}</p>"
        f"<h5>{_escape_html(t('diagnostic_report_fhir.radiology_impression_heading', lang))}</h5>"
        f"<p>{_escape_html(impression_text)}</p>"
        "</div>"
    )

    # Issue #4954: coding.display is the preferred term as published, never clinosim's own wording.
    snomed_radiology_display = registry_display("snomed-ct", RADIOLOGY_CATEGORY_SNOMED, "en") or (
        localize_fixed_label("Radiology", ctx.country)
    )

    # #218:JP output は `_Radiology` profile 準拠へ切替(従来 Common)。
    # 制約:
    #   category:first  = LOINC LP29684-5 "放射線"
    #   category:second = DICOM modality(CT/CR/MR etc.)
    #   code.coding:radiologyReportCode = JP_DocumentCodes_CS 18748-4 "画像検査報告書"
    _jp_core = country_profile(ctx.country).uses("jp_core")
    _jp_dr_category: list[dict] = []
    _jp_code_coding: list[dict] = []
    if _jp_core:
        _lp_display = t("diagnostic_report_fhir.jp_radiology_category_display", lang)
        _jp_dr_category.append(
            {
                "coding": [
                    # Issue #3026: English LOINC display; the label is text.
                    system_coding("loinc", _JP_DR_RADIOLOGY_CATEGORY_LOINC_CODE, "en")
                ],
                "text": _lp_display,
            }
        )
        if modality_code:
            _modality_label = registry_display("dicom-modality", modality_code, lang) or ""
            _jp_dr_category.append(
                {
                    "coding": [
                        {
                            "system": _JP_DR_DICOM_MODALITY_SYSTEM,
                            "code": modality_code,
                            **display_entry(registry_display("dicom-modality", modality_code, "en") or ""),
                        }
                    ],
                    **({"text": _modality_label} if _modality_label else {}),
                }
            )
        # Issue #815 (P1-11): also add the FHIR-standard v2-0074 "RAD"
        # category tag so `GET /DiagnosticReport?category=RAD` returns
        # radiology reports on JP output. LP29684-5 (LOINC "放射線") and
        # DICOM modality remain (JP-CLINS #218 profile requirement); RAD
        # is added as a third coding for cross-system consumer queries.
        _jp_dr_category.append(
            {
                "coding": [
                    {
                        "system": V2_0074_SYSTEM,
                        "code": RADIOLOGY_CATEGORY_V2_0074,
                        "display": tho.display("v2-0074", RADIOLOGY_CATEGORY_V2_0074),
                    }
                ]
            }
        )
        _report_disp = t("diagnostic_report_fhir.jp_radiology_report_display", lang)
        _jp_code_coding.append(
            {
                "system": _JP_DOCUMENT_CODES_CS,
                "code": _JP_DR_RADIOLOGY_REPORT_CODE,
                "display": _report_disp,
            }
        )

    # US path / default: 従来 SNOMED + v2-0074 category, LOINC procedure code.
    _default_category = [
        {
            "coding": [
                {
                    "system": get_system_uri("snomed-ct"),
                    "code": RADIOLOGY_CATEGORY_SNOMED,
                    "display": snomed_radiology_display,
                },
                {
                    "system": V2_0074_SYSTEM,
                    "code": RADIOLOGY_CATEGORY_V2_0074,
                    "display": tho.display("v2-0074", RADIOLOGY_CATEGORY_V2_0074),
                },
            ],
        }
    ]
    # Issue #3028: a study with no LOINC procedure code (no modality / body
    # site) gets no coding, never ``{"code": ""}``; the code keeps its text.
    # Issue #3026: English LOINC display; the localized name is text.
    _default_code_coding = (
        [
            {
                "system": get_system_uri("loinc"),
                "code": proc_code,
                **display_entry(_codes_lookup("loinc", proc_code, "en")),
            }
        ]
        if proc_code
        else []
    )
    _code_coding = (_jp_code_coding + _default_code_coding) if _jp_core else _default_code_coding

    # Issue #854 Bucket B (PR-diagnostic-report): opaque radiology DR.id.
    # `rep_id` (CIF) retains the pre-#854 shape `imgrpt-{enc_id}-{idx}`
    # for `documents/imaging_report.py::seq` parsing; the FHIR DR.id
    # here is derived by stripping the CIF `imgrpt-` prefix, hashing the
    # remaining body under the same `imgrpt-` prefix. The `.identifier[]`
    # entry carries the stripped structural key so consumers can recover
    # the CIF report_id verbatim from the opaque DR.id.
    _rad_dr_structural_key = _radiology_dr_structural_key(rep_id)
    dr: dict = {
        "resourceType": "DiagnosticReport",
        "id": _resolve_radiology_dr_id(_rad_dr_structural_key),
        "identifier": [wrap_as_identifier(_rad_dr_structural_key, RADIOLOGY_DR_KEY_SYSTEM)],
        # #218:JP Core DiagnosticReport_Radiology profile
        # (was _Common — chain #2 で見落とし、v5 で 499 errors)。
        **profile_meta("DiagnosticReport/Radiology", ctx.country),
        "status": _o(report, "status", "final"),
        "text": {"status": "generated", "div": div},
        "category": _jp_dr_category if _jp_core else _default_category,
        "code": {
            **({"coding": _code_coding} if _code_coding else {}),
            "text": proc_display or t("diagnostic_report_fhir.radiology_title_bare", lang),
        },
        "subject": patient_ref(_o(study, "patient_id", "")),
        # Issue #4193: the encounter of the study's start (``effectiveDateTime``).
        "encounter": encounter_ref(
            attributed_encounter_id(
                encounter_attribution(ctx), _o(study, "encounter_id", ""), "DiagnosticReport", started_iso or None
            )
        ),
        # Issue #854 Bucket A: SR.id is opaque; radiology DR basedOn goes
        # through the same resolver the imaging SR builder uses (structural
        # key = order_id for imaging 1 Order = 1 SR).
        "basedOn": [{"reference": f"ServiceRequest/{_resolve_service_request_id(order_id)}"}],
        # Issue #854 Bucket B (PR-imaging-study): ImagingStudy.id is opaque;
        # route through the shared resolver so this reference stays
        # byte-consistent with the ImagingStudy writer.
        "imagingStudy": [{"reference": f"ImagingStudy/{imaging_study_id_for_cif_study_id(study_id)}"}],
        "conclusion": impression_text,
    }
    # Issue #915: radiology DR performer + resultsInterpreter should point
    # to a radiologist (DR-RAD-*), not the ordering / attending physician.
    # Pre-fix, imaging DiagnosticReports fell back to
    # ``encounter.attending_physician_id`` (an internist or ED physician
    # in the vast majority of cases), leaving the whole DR-RAD pool
    # generated in the roster but never referenced by any FHIR resource
    # — a real image report is signed by the radiologist who read the
    # study, not the requesting clinician.
    #
    # Selection: deterministic per-study using
    # ``sha-lite(role-name-salt + study_id / order_id)`` % len(radiologists)
    # so re-generation is byte-identical (a pure function of the ids, no
    # random stream is drawn). Salt with ``radiologist:`` so
    # the picked index is not identical to any other allied-role picker
    # keyed off the same encounter/order id (e.g. pharmacist / PT / OT
    # blocks in care_team.py).
    #
    # Fallback: when the roster carries no radiologist (small hospital
    # config, test fixture without radiology service line), continue to
    # attribute the read to the encounter attending — preserves the pre-
    # fix contract for reference integrity.
    _enc_id = _o(study, "encounter_id", "") or ""
    _att = ""
    for _enc in ctx.record.get("encounters", []) or []:
        if _o(_enc, "encounter_id", "") == _enc_id:
            _att = _o(_enc, "attending_physician_id", "") or ""
            break
    _radiologists = sorted(
        sid
        for sid, staff in (getattr(ctx, "roster_map", None) or {}).items()
        if (staff.get("role", "") or "") == "radiologist"
    )
    _reader = ""
    # Issue #3020: an ECG or a coronary angiogram is read by a cardiologist
    # (else the attending), not a radiologist.
    _cardiologists = sorted(
        sid
        for sid, staff in (getattr(ctx, "roster_map", None) or {}).items()
        if (staff.get("role", "") or "") == "physician" and (staff.get("department", "") or "") == "cardiology"
    )
    if modality_code in _CARDIOLOGY_READ_MODALITIES:
        if _cardiologists:
            _hash_key = f"cardiologist:{study_id}:{order_id}"
            _reader = _cardiologists[sum(ord(c) for c in _hash_key) % len(_cardiologists)]
        elif _att:
            _reader = _att
    elif _radiologists:
        # Key on study_id + order_id so two DRs for the same encounter but
        # different studies can plausibly be read by different radiologists
        # (a 24/7 radiology group rotates).
        _hash_key = f"radiologist:{study_id}:{order_id}"
        _reader = _radiologists[sum(ord(c) for c in _hash_key) % len(_radiologists)]
    elif _att:
        _reader = _att
    if _reader:
        dr["performer"] = [{"reference": f"Practitioner/{_reader}"}]
        # CY8-13 fix: radiology DR resultsInterpreter =
        # 放射線科医(clinosim roster では attending fallback、performer と同一)。
        dr["resultsInterpreter"] = [{"reference": f"Practitioner/{_reader}"}]

    if started_iso:
        dr["effectiveDateTime"] = started_iso
        # Issue #2999: issued when the read is signed, after the study.
        dr["issued"] = to_fhir_datetime(radiology_report_issued(study))

    # Issue #2234: the study is referenced only through ``imagingStudy``.
    # ``DiagnosticReport.media.link`` is Reference(Media) in FHIR R4; the
    # former media entry pointing at the ImagingStudy was rejected by
    # servers that validate reference target types.

    # conclusionCode: emit only when findings_codes is populated (PR1 default: empty → skipped).
    # CY8-14 fix: findings_codes 空でも normal/abnormal SNOMED を
    # default emit。従来 0/imaging DR。radiology impression の存否で分岐。
    #
    # Issue #846 fu: the empty-findings_codes fallback previously flipped
    # ``impression_text`` to Abnormal via a naive substring search that
    # ignored negation — "急性期異常所見を認めず" ("no acute abnormal
    # findings") matched both "異常" and "認め" and read as Abnormal
    # even though the impression explicitly excludes abnormality.
    # Result: 2,857 imaging DR in the JP sample of 10,000 patients carried a
    # 263654008 verdict while impression text stated the opposite.
    # Fix: check normal-phrasing patterns FIRST — any radiologist
    # negation phrase (認めず / 認めない / no acute / negative /
    # unremarkable / 正常) commits the report to Normal regardless of
    # the abnormal-keyword vocabulary that follows.
    findings_codes = _o(report, "findings_codes", []) or []
    if findings_codes:
        dr["conclusionCode"] = [
            {"coding": [{"system": get_system_uri("snomed-ct"), "code": code}]} for code in findings_codes
        ]
    else:
        dr["conclusionCode"] = [_imaging_conclusion_code(modality_code, body_site_snomed, impression_text, lang)]
    # C5-20 (Chain 3): presentedForm — findings + impression as text/plain
    # (mirrors text.div content, formatted for direct patient reading).
    if proc_display:
        _title = t("diagnostic_report_fhir.radiology_title_with_display", lang, display=proc_display)
    else:
        _title = t("diagnostic_report_fhir.radiology_title_bare", lang)
    _summary = _radiology_presented_text(findings_text, impression_text, lang)
    _pf = build_presented_form(_summary, _title, lang)
    if _pf:
        dr["presentedForm"] = _pf
    return dr


def _radiology_presented_text(findings: str, impression: str, lang: str) -> str:
    """Compose text/plain radiology summary for presentedForm."""
    return t(
        "diagnostic_report_fhir.radiology_presented_form",
        lang,
        findings=findings,
        impression=impression,
    )
