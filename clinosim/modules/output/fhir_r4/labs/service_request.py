"""Builds the FHIR ServiceRequest resources of lab and imaging orders.

A lab panel (for example a blood count) becomes one ServiceRequest with the panel's LOINC code and a stand-alone lab
order gets its own; an imaging order becomes one ServiceRequest with the body site. The profiles followed are US
Core and JP Core.

Reads CIF Orders (with ``order_type=OrderType.LAB`` and Order.panel_key
populated by the order engine), emits one ServiceRequest per panel
instance (4 CBC tests → 1 SR) and one per stand-alone Order. Panel SR
uses the LOINC panel code (58410-2 for CBC etc.) sourced from
``lab_panels.yaml``; stand-alone uses Order.order_code (individual
LOINC for the analyte).

For IMAGING orders, emits one ServiceRequest per Order (1 Order = 1 SR;
multi-series is handled on the ImagingStudy side). Category uses SNOMED
363679005 + HL7 v2-0074 RAD dual coding (AD-46). bodySite is populated
from Order.imaging_body_site_code (SNOMED).

Compliance:
- US Core ServiceRequest profile (LAB category via SNOMED 108252007;
  Imaging category via SNOMED 363679005).
- JP Core ServiceRequest profile (placerOrderNumber via v2-0203 PLAC
  identifier.type.coding).
- Status aggregation rule (panel SR): any non-terminal member → active;
  all CANCELLED/STOPPED → revoked; otherwise (all terminal, at least one
  RESULTED/REVIEWED) → completed.
- Imaging SR status: 1:1 mapping (PLACED/ACCEPTED/IN_PROGRESS → active;
  CANCELLED/STOPPED → revoked; otherwise → completed).
"""

from __future__ import annotations

import dataclasses
import hashlib
from collections import defaultdict
from functools import lru_cache
from typing import Any, NamedTuple

from clinosim.codes import code_exists, get_system_uri, system_key_for, tho
from clinosim.codes import display as registry_display
from clinosim.codes import lookup as code_lookup
from clinosim.codes.snomed import snomed_for
from clinosim.countries import country_code as _country_code
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.locale.loader import lab_display, load_code_mapping
from clinosim.locale.localized import localized_field
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.imaging.display import imaging_exam_display
from clinosim.modules.observation.engine import canonical_lab_name
from clinosim.modules.order.panel_grouping import load_panel_definitions
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import (
    display_entry,
    is_instrument_result,
    is_procedure_result,
    is_questionnaire_score,
    system_coding,
    text_if_localized,
)
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    EncounterAttribution,
    attributed_order,
    encounter_attribution,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)
from clinosim.modules.output.fhir_r4.lib.localization import display_slugs_in_text, localize_fixed_label


# C1-16: FHIR R4 ServiceRequest.intent values are
# proposal / plan / directive / order / original-order / reflex-order /
# filler-order / instance-order / option. clinosim's Order.clinical_intent
# carries provenance hints (populated by simulator/*.py). Map only the
# unambiguous cases; default to "order" so the semantic doesn't drift on
# unclassified orders.
def _sr_intent_from_clinical_intent(clinical_intent: str) -> str:
    if not clinical_intent:
        return "order"
    ci = clinical_intent.lower()
    # Outpatient follow-up prescription/labs re-issued from a chronic plan.
    if ci.startswith("outpatient follow-up") or "follow-up" in ci:
        return "instance-order"
    # Fresh ED workup/imaging orders authored by the initial clinician.
    if ci.startswith("ed workup") or ci.startswith("ed imaging"):
        return "original-order"
    return "order"


def _select_reason_text(source: Any, lang: str) -> str:
    """Return the ``reasonCode.text`` payload preferring the locale-specific
    ``clinical_intent_ja`` when JP output + populated, else the EN
    ``clinical_intent`` (Issue #871).

    Rationale:
    - CIF canonical field ``clinical_intent`` (EN) is behavior-load-bearing:
      ``_sr_intent_from_clinical_intent`` above, ``order.route.
      determine_route``, ``validator.consistency`` and ``medications.py``
      substring-match against it. We MUST NOT localize the CIF field.
    - JP consumers want a Japanese ``reasonCode.text``. The parallel
      ``clinical_intent_ja`` slot on ``Order`` (see ``types/encounter.py``)
      carries the display-only JA translation, populated by writers that
      author the intent template in both languages (e.g.
      ``monitoring/enricher.py``).
    - Empty ``clinical_intent_ja`` means "no JA authored" (default for
      writers that have not migrated yet) → fall back to EN so the JP
      output still shows something rather than an empty ``reasonCode``.
      This preserves pre-#871 behavior on any writer path that has not
      yet been updated.

    Same writer/reader locale-split pattern as
    ``Encounter.chief_complaint`` / ``chief_complaint_ja`` (Issue #360 G1).
    """
    # Issue #3025: the intent names its test / clinical course by an internal
    # key ("Day 3 monitoring: PT_INR"); the reason text shows its display.
    return display_slugs_in_text(localized_field(source, "clinical_intent", lang), lang)


from clinosim.locale.snomed_policy import snomed_text
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.types.encounter import OrderStatus, OrderType

# === Canonical constants (silent-no-op defense, PR-90 lesson) ===
SR_ID_PREFIX = "sr-"
# Issue #854 Bucket A: opaque id + identifier[] round-trip for ServiceRequest.
# Same pattern as PR #357 (antibiotic MR) → #863 (all MR + MA) → #867
# (Device + DUS) → #868 (Procedure). PUBLIC constant so downstream readers
# (audit, cross-referencing DR/Observation/ImagingStudy emit paths) can
# import it for identifier[]-based lookup without string-parsing the
# (now opaque) id.
SERVICE_REQUEST_KEY_SYSTEM = structural_key_system("service-request-key")


def _resolve_service_request_id(structural_key: str) -> str:
    """Return the FHIR ServiceRequest.id for a CIF Order (Issue #854 Bucket A).

    Shape: ``sr-{sha256(structural_key)[:12]}`` = 15 chars, fixed. The 3-char
    ``sr-`` prefix retains the human-recognisable identity (URLs like
    ``/ServiceRequest/sr-<hex>`` read as a ServiceRequest at a glance) and
    the ``modules/order/audit.py:155`` ``.startswith(SR_ID_PREFIX)`` gate
    keeps firing correctly.

    Structural key = pre-#854 SR id body (without ``sr-`` prefix):
    - stand-alone: ``order_id``
    - panel: ``{encounter_id}-{panel_key}-{index}``

    The compound structural key is preserved on
    ``ServiceRequest.identifier[]`` via :func:`wrap_as_identifier` under
    :data:`SERVICE_REQUEST_KEY_SYSTEM` for round-trip. Cross-reference
    sites (``DiagnosticReport.basedOn[]``, ``Observation.basedOn[]``,
    ``ImagingStudy.basedOn[]``) all funnel through :func:`order_to_sr_id`
    (which uses this resolver) so ``.id`` derivations stay byte-consistent
    across every resource that references the same order.
    """
    return derive_opaque_id(SR_ID_PREFIX, structural_key)


PLACER_ORDER_NUMBER_SYSTEM = "urn:clinosim:placer-order-number"
LAB_CATEGORY_SNOMED: str = snomed_for("order_category", "laboratory") or ""
LAB_CATEGORY_V2_0074 = "LAB"


# ===========================================================================
# Non-order-driven LAB Observation ID prefix registry.
#
# Some ``category=laboratory`` Observations are legitimately NOT backed by
# a ServiceRequest and therefore have no ``basedOn`` reference. The
# clinical-integrity audit (``audit/axes/clinical.py::_check_lab_basedon``)
# imports this tuple to skip them when computing basedOn coverage — the
# ``lab_obs.basedOn → ServiceRequest`` invariant only applies to
# order-driven lab observations.
#
# Adding a new demographic / non-order-driven lab Observation family: add
# its ID prefix here with a one-line justification. Structural changes
# (e.g. an emitter that now creates ServiceRequests) should remove entries.
#
# by-design registry: `[[project_by_design_registry]]` — this is the
# canonical source-of-truth for "lab Observations legitimately without
# basedOn"; per that pattern the audit reads the registry rather than
# hardcoding its own exclusion list (which would silently rot as new
# families are added).
# ===========================================================================
NON_ORDER_DRIVEN_LAB_OBS_ID_PREFIXES: tuple[str, ...] = (
    # Microbiology: culture + susceptibility observations are emitted from
    # ``modules/output/fhir_r4/labs/microbiology.py`` without a paired
    # ServiceRequest — microbiology SR support is backlog.
    "mb-org-",
    "mb-sus-",
    # Blood-type (ABO / RhD): patient-lifetime demographic facts emitted
    # by ``modules/output/fhir_r4/labs/blood_type.py`` at patient-enrichment
    # time. Not per-encounter order-driven — Type & Screen re-verification
    # at each admission is not modelled in clinosim (see
    # ``blood_type.py`` module docstring).
    "blood-abo-",
    "blood-rh-",
)
# === Imaging category constants ===
# SNOMED CT 363679005 "Imaging" — owner: this file (builder that emits imaging SRs).
IMAGING_CATEGORY_SNOMED: str = snomed_for("order_category", "imaging") or ""
# HL7 v2-0074 "Radiology" — owner: this file.
IMAGING_CATEGORY_V2_0074 = "RAD"
# Issue #2621: ECG orders (SNOMED "Evaluation procedure", v2-0074 "Electrocardiac").
EVALUATION_CATEGORY_SNOMED: str = snomed_for("order_category", "evaluation") or ""
ELECTROCARDIAC_V2_0074 = "EC"
ELECTROCARDIAC_V2_0074_DISPLAY = tho.display("v2-0074", ELECTROCARDIAC_V2_0074)  # HL7's own text
# Issue #2789: v2-0074 sections an evaluation order may carry (the displays are HL7's own, read from its file).
_V2_0074_DISPLAYS = {"PF": tho.display("v2-0074", "PF")}


@lru_cache(maxsize=1)
def _load_evaluation_orders() -> dict[str, dict[str, Any]]:
    """Issue #2789: lab-path orders that are evaluation procedures
    (``reference_data/evaluation_orders.yaml``). Imaging-path bedside
    examinations are the imaging module's ``load_bedside_examination_names()``."""
    from pathlib import Path

    from clinosim.datafiles import load_data_yaml

    data = load_data_yaml(Path(__file__).resolve().parents[1] / "reference_data" / "evaluation_orders.yaml")
    out = {"lab_orders": dict(data.get("lab_orders") or {})}
    for table in out.values():
        for key, entry in table.items():
            section = (entry or {}).get("v2_0074")
            if section and section not in _V2_0074_DISPLAYS:
                raise ValueError(f"evaluation_orders.yaml: {key!r} has unknown v2-0074 section {section!r}")
    return out


def _evaluation_category(entry: dict[str, Any] | None, lang: str) -> tuple[list[dict[str, Any]], str]:
    """``(category coding, text)`` of an evaluation-procedure order (Issue #2789)."""
    text = snomed_text(EVALUATION_CATEGORY_SNOMED, lang) or "Evaluation procedure"
    coding: list[dict[str, Any]] = [system_coding("snomed-ct", EVALUATION_CATEGORY_SNOMED, "en")]  # Issue #3026
    section = (entry or {}).get("v2_0074")
    if section:
        coding.append({"system": V2_0074_SYSTEM, "code": section, "display": _V2_0074_DISPLAYS[section]})
    return coding, text


# System URIs derived from the canonical registry (never hardcode per CLAUDE.md).
V2_0203_SYSTEM = get_system_uri("hl7-v2-0203")
V2_0074_SYSTEM = get_system_uri("hl7-diagnostic-service-section")
SNOMED_CT_SYSTEM = get_system_uri("snomed-ct")

# The English displays of the HL7 v2 codes ("Placer Identifier", "Laboratory", "Radiology") are HL7's own, read from
# its CodeSystem files (clinosim.codes.tho); clinosim writes none of them.

# Stand-alone Order priority → SR.priority pass-through.
_PRIORITY_MAP = {
    "routine": "routine",
    "urgent": "urgent",
    "stat": "stat",
    "asap": "asap",
}

# Non-terminal OrderStatus values — stored as string .value to support both
# enum instances (dataclass path) and plain strings (JSON-deserialized dict path).
_NON_TERMINAL_STATUSES = frozenset({"placed", "accepted", "in_progress"})
_CANCELLED_STATUSES = frozenset({"cancelled", "stopped"})


def _o(order: Any, name: str, default: Any = None) -> Any:
    """Dual-access helper: dataclass attribute OR dict key (production path)."""
    return get_attr_or_key(order, name, default)


def _to_naive_iso(dt: Any) -> str:
    """Return a naive ISO-8601 string (no TZ) from a datetime obj or string.

    Issue #971 helper. Mirrors the pre-TZ-suffix form used by the PR #970
    MA/MR clamp so `_clamp_authored_to_earliest_report` can compare naive
    values lexically (chronological ordering == lexical ordering for
    same-shape ``YYYY-MM-DDTHH:MM:SS[.ffffff]`` strings).
    """
    if dt is None or dt == "":
        return ""
    if hasattr(dt, "isoformat"):
        # datetime / date object — .isoformat() is naive when tzinfo is None
        # (production CIF stores naive datetimes; TZ is appended at emit
        # time by `to_fhir_datetime` / `to_fhir_instant`).
        return dt.isoformat()
    s = str(dt)
    if len(s) >= 11 and s[10] == " ":
        s = s[:10] + "T" + s[11:]
    # Strip any TZ suffix (defensive — CIF-side ordered_datetime values are
    # naive today, but future serialization changes should not silently break
    # the naive-form assumption of the lexical compare below).
    if s.endswith("Z"):
        return s[:-1]
    if len(s) >= 20:
        for _sep in ("+", "-"):
            _at = s.find(_sep, 19)
            if _at >= 0:
                return s[:_at]
    return s


def _clamp_authored_to_earliest_report(authored_naive: str, earliest_dr_issued: str) -> str:
    """Return an ``authoredOn`` value guaranteed to be ≤ the earliest linked DR.

    Issue #971 (sibling of #967). Mirror of ``_clamp_authored_to_earliest_admin``
    in ``clinosim/modules/output/fhir_r4/medications/medications.py``: when any
    linked ``DiagnosticReport`` carries an ``issued`` timestamp earlier than
    the naive ``ordered_datetime``, pull ``ServiceRequest.authoredOn`` back to
    ``(min DR.issued − 1 minute)`` so the temporal invariant
    ``SR.authoredOn ≤ min(DR.issued)`` holds.

    Since Issue #2634 a lab panel DR is issued at its latest component result,
    so the clamp only fires when a result precedes its order. Original root
    cause (parallel to #967 for MR ↔ MA):

    - Lab-panel DRs defaulted ``DR.issued`` to ``group.bucket + T00:00:00``
      (date-only, derived from ``result_datetime[:10]``) because ``clinosim``
      has no separate report-signing timestamp for lab panels — see
      ``build_dr_resource(..., issued=None, ...)`` in ``diagnostic_report.py``.
    - ``SR.authoredOn`` comes from the real ``Order.ordered_datetime`` (mid-day
      timestamp for most acute orders), so for any lab SR whose order was
      placed after 00:00 on the result day, ``authoredOn > DR.issued`` —
      2,592 records in a JP sample of 1,000 patients.

    Fixing at the DR-issued source (assigning a real report-signing time)
    would drift the CIF and cascade the RNG (MINOR-bump per
    ``feedback_versioning_policy_cif_narrative_consistency``). The invariant
    belongs at the emit layer per
    ``feedback_fhir_emit_bug_no_direct_patch`` — this clamp keeps CIF
    ``ordered_datetime`` unchanged, only the emitted ``authoredOn`` moves.

    Lexical compare is safe here: both values are naive ISO-8601 strings
    (``YYYY-MM-DDTHH:MM:SS[.ffffff]``) — TZ suffix is appended downstream by
    ``to_fhir_datetime`` / ``to_fhir_instant``, not by the builders. Same
    TZ-less shape → the string ordering matches the chronological ordering.
    """
    if not authored_naive:
        return earliest_dr_issued or ""
    if not earliest_dr_issued:
        return authored_naive
    if earliest_dr_issued >= authored_naive:
        return authored_naive
    from datetime import datetime as _dt
    from datetime import timedelta as _td

    for _fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
        try:
            _parsed = _dt.strptime(earliest_dr_issued, _fmt)
        except ValueError:
            continue
        return (_parsed - _td(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S")
    # Unparseable value — better to emit the raw earliest_dr_issued than to
    # keep the known-wrong authored_naive, so the invariant still holds.
    return earliest_dr_issued


def _build_earliest_issued_by_sr(record: dict, primary_enc_id: str) -> dict[str, str]:
    """Return ``{sr_id: earliest linked DR.issued}`` as naive ISO strings.

    Issue #971 helper. Mirrors the DR emit paths in ``diagnostic_report.py``
    so the clamp compares like-for-like with what will actually be emitted:

    - Lab panel DRs (``build_dr_resource``): ``issued`` =
      ``panel_report_issued(group, orders)``, the latest component result
      time (Issue #2634). SR ids per group via ``_sr_ids_for_group`` (same helper the DR writer
      uses, so the map keys match by construction).
    - Radiology DRs (``_build_radiology_dr``): ``issued =
      radiology_report_issued(study)`` (Issue #2999: the signed read). SR id via ``_resolve_service_request_id
      (order_id)`` (imaging = 1 Order = 1 SR).

    Lazy import of ``diagnostic_report`` internals avoids the circular
    back-edge (``diagnostic_report`` already imports ``build_panel_counter`` /
    ``order_to_sr_id`` from this module).

    ``primary_enc_id`` gates the lab side because ``build_lab_panel_reports``
    itself only walks ``ctx.primary_enc_id`` — mirroring that scope keeps the
    map from clamping SRs whose orders never actually reach a DR.
    """
    from clinosim.modules.output.fhir_r4.labs.diagnostic_report import (
        _sr_ids_for_group,
        group_lab_orders,
        panel_report_issued,
        radiology_report_issued,
        single_test_report_groups,
    )
    from clinosim.modules.output.fhir_r4.lib.ed_reattribution import ed_window_of_record

    out: dict[str, str] = {}
    orders = record.get("orders", []) or []

    # Lab side — panel-group DRs (issued fallback = bucket midnight).
    if primary_enc_id:
        lab_orders = [o for o in orders if _o(o, "order_type") in (OrderType.LAB, "lab")]
        if lab_orders:
            panel_counter = build_panel_counter(lab_orders)
            groups = group_lab_orders(orders, primary_enc_id, ed_window_of_record(record))
            for g in groups:
                if not g.bucket or len(g.bucket) < 10:
                    continue
                # Issue #2634: the same release time the panel report carries.
                issued_naive = panel_report_issued(g, orders)
                for sid in _sr_ids_for_group(g, orders, panel_counter, primary_enc_id):
                    prev = out.get(sid)
                    if prev is None or issued_naive < prev:
                        out[sid] = issued_naive
            # Issue #2586: single-test reports are issued at the result time.
            for single in single_test_report_groups(orders, groups, panel_counter):
                issued_naive = _to_naive_iso(single.issued)
                if not issued_naive:
                    continue
                sid = _resolve_service_request_id(single.sr_structural_key)
                prev = out.get(sid)
                if prev is None or issued_naive < prev:
                    out[sid] = issued_naive

    # Imaging side — radiology DRs (issued = the signed read, Issue #2999).
    studies = (get_attr_or_key(record, "extensions", {}) or {}).get("imaging") or []
    for study in studies:
        rep = _o(study, "report")
        if not rep:
            continue
        issued_naive = _to_naive_iso(radiology_report_issued(study))
        if not issued_naive:
            continue
        order_id = _o(study, "order_id", "") or ""
        if not order_id:
            continue
        sid = _resolve_service_request_id(order_id)
        prev = out.get(sid)
        if prev is None or issued_naive < prev:
            out[sid] = issued_naive
    return out


def _build_sr_code_field(
    *,
    system: str,
    code: str,
    display: str,
    text: str,
    codings: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    """Build `ServiceRequest.code` while skipping the coding[] entry on empty code.

    FHIR R4 `ele-1` (`All FHIR elements must have a @value or children`) rejects
    an empty-string element value. Imaging orders in particular lack a LOINC
    procedure code (clinosim identifies imaging via DICOM modality + SNOMED body
    site instead), and a subset of lab orders arrive with an empty resolved code
    (panel-level orders where the panel LOINC could not be resolved). In both
    cases the human-readable name is preserved in ``text`` — a `code` field with
    only ``text`` is FHIR-valid and covers the "coding-less" recommendation from
    the 2026-07-16 fhir-jp-validator feedback.
    """
    code_field: dict[str, Any] = {}
    if codings:
        # Issue #4981: the laboratory Observation's own codings (JLAC10 and the JP-CLINS slices).
        code_field["coding"] = [dict(c) for c in codings]
        if text:
            code_field["text"] = text
        return code_field
    if code and system == get_system_uri("loinc"):
        # Issue #3026: LOINC is English-only; the coding keeps the English
        # display and the localized name stays in ``text``.
        display = registry_display("loinc", code, "en") or (display if display.isascii() else "")
    if code:
        entry: dict[str, Any] = {"system": system, "code": code}
        if display:
            entry["display"] = display
        code_field["coding"] = [entry]
    if text:
        code_field["text"] = text
    return code_field


def _status_value(s: Any) -> str:
    """Normalize OrderStatus enum OR plain string to a comparable string value."""
    if isinstance(s, OrderStatus):
        return s.value
    if isinstance(s, str):
        return s
    return ""


def aggregate_panel_status(member_orders: list[Any]) -> str:
    """Aggregate panel member OrderStatus into a single FHIR ServiceRequest.status.

    Rule:
    - If ANY member is in {PLACED, ACCEPTED, IN_PROGRESS} → "active".
    - Else if ALL members are in {CANCELLED, STOPPED} → "revoked".
    - Else → "completed" (all terminal, at least one RESULTED/REVIEWED).

    Accepts both Order dataclass instances (test/direct-object path) and
    JSON-deserialized dicts (production CIF path).
    """
    assert member_orders, (
        "aggregate_panel_status: member_orders must be non-empty. "
        "Stand-alone callers pass [o] (single-element list); panel callers always "
        "have ≥1 member — empty list is a caller bug."
    )
    statuses = {_status_value(_o(o, "status")) for o in member_orders}
    # Treat None/unknown status (normalised to "") as non-terminal — conservative:
    # an unresolvable status should not be classified as terminal.
    if "" in statuses or statuses & _NON_TERMINAL_STATUSES:
        return "active"
    if statuses <= _CANCELLED_STATUSES:
        return "revoked"
    return "completed"


PanelMembers = dict[tuple[str, str, Any], tuple[str, ...]]
"""Panel instance ``(encounter_id, panel_key, ordered_datetime)`` -> its sorted member order ids."""


def build_panel_counter(
    orders: list[Any],
) -> PanelMembers:
    """Group panel Orders into panel instances and list each one's member order ids.

    For panel Orders (non-empty panel_key), one entry per distinct
    (encounter_id, panel_key, ordered_datetime) tuple; the value is the sorted
    tuple of the member ``order_id`` (Issue #4392: the panel's identity is its
    members, not the order in which the builder meets the panels). Stand-alone
    Orders are not listed (their SR id uses order_id directly).

    Accepts both Order dataclass instances and JSON-deserialized dicts
    (production CIF path). ``ordered_datetime`` may be a ``datetime`` object
    or an ISO-string; both are hashable and consistent within a single run.
    """
    members: dict[tuple[str, str, Any], set[str]] = defaultdict(set)
    for o in orders:
        panel_key = _o(o, "panel_key", "")
        if panel_key:
            key = (_o(o, "encounter_id", ""), panel_key, _o(o, "ordered_datetime"))
            members[key].add(str(_o(o, "order_id", "") or ""))
    return {key: tuple(sorted(ids)) for key, ids in members.items()}


def _order_to_sr_structural_key(
    order: Any,
    panel_counter: PanelMembers,
) -> str:
    """Compute the SR structural key (id body without the ``sr-`` prefix).

    Stand-alone → ``order_id``; panel →
    ``{encounter_id}-{panel_key}-{first 12 hex of sha256 of the sorted member
    order ids joined by "|"}`` (Issue #4392). Split out so :func:`order_to_sr_id`
    (opaque id) and callers that need the compound (identifier[] wrap-site) both
    consult a single source of truth. Accepts both Order dataclass instances and
    JSON-deserialized dicts.
    """
    panel_key = _o(order, "panel_key", "")
    if panel_key:
        enc_id = _o(order, "encounter_id", "")
        dt = _o(order, "ordered_datetime")
        member_ids = panel_counter[(enc_id, panel_key, dt)]
        # Only synthetic orders carry no id: the panel time then tells the panels apart.
        basis = "|".join(member_ids) if any(member_ids) else str(dt)
        return f"{enc_id}-{panel_key}-{hashlib.sha256(basis.encode('utf-8')).hexdigest()[:12]}"
    return _o(order, "order_id", "") or ""


def order_to_sr_id(
    order: Any,
    panel_counter: PanelMembers,
) -> str:
    """Compute the FHIR ServiceRequest.id for an Order (deterministic, stateless).

    Post-Issue-#854: returns ``sr-<12hex>`` (opaque). The pre-#854 compound
    (``sr-{order_id}`` or ``sr-{encounter_id}-{panel_key}-{member hash}``) is
    preserved on the emitted ServiceRequest's ``identifier[]`` under
    :data:`SERVICE_REQUEST_KEY_SYSTEM` (see :func:`_bb_service_requests`
    for the wrap-site). Every cross-referencing reader
    (``DiagnosticReport.basedOn[]``, ``Observation.basedOn[]``,
    ``ImagingStudy.basedOn[]``) funnels through here so the reference
    matches the emitted ``.id`` by construction.

    Accepts both Order dataclass instances and JSON-deserialized dicts.
    """
    return _resolve_service_request_id(_order_to_sr_structural_key(order, panel_counter))


def _bb_service_requests(ctx: BundleContext) -> list[dict[str, Any]]:
    """Builder entry point — emit ServiceRequest resources for LAB + IMAGING orders.

    Polymorphic dispatch:
    - LAB orders  → panel-aware grouping (existing PR1 path, unchanged).
    - IMAGING orders → 1 Order = 1 SR (multi-series handled by ImagingStudy).

    Returns a list of raw FHIR ServiceRequest resources to be appended to
    the per-resource NDJSON files by ``_build_bundle``.

    Accepts both Order dataclass instances (test/direct-object path) and
    JSON-deserialized dicts (production CIF path via json.load).
    """
    orders: list[Any] = ctx.record.get("orders", []) or []
    # Issue #971: per-SR earliest linked DiagnosticReport.issued lookup. Used
    # by `_build_sr_skeleton` / `_build_imaging_sr` to clamp `authoredOn` back
    # to `min(DR.issued) − 1 min` when the naive `ordered_datetime` would
    # otherwise post-date the report (see `_clamp_authored_to_earliest_report`
    # and the PR #970 sibling for MR ↔ MA authored timing).
    _earliest_dr_issued_by_sr = _build_earliest_issued_by_sr(ctx.record, ctx.primary_enc_id or "")
    # C4-23: SR.requester fallback to encounter attending
    # (was 2% missing requester). Same pattern as C4-17 / C4-22. Applied to
    # dict-shaped orders only (test-path dataclasses already carry ordered_by).
    _attending_by_enc: dict[str, str] = {}
    for _enc in ctx.record.get("encounters", []) or []:
        _eid = _o(_enc, "encounter_id", "") or ""
        _att = _o(_enc, "attending_physician_id", "") or ""
        if _eid and _att:
            _attending_by_enc[_eid] = _att
    if _attending_by_enc:
        enriched: list[Any] = []
        for o in orders:
            if isinstance(o, dict) and not o.get("ordered_by"):
                _eid = o.get("encounter_id", "") or ""
                _att = _attending_by_enc.get(_eid, "")
                if _att:
                    o = dict(o)
                    o["ordered_by"] = _att
            enriched.append(o)
        orders = enriched
    resources: list[dict[str, Any]] = []

    lab_orders = [o for o in orders if _o(o, "order_type") in (OrderType.LAB, "lab")]
    if lab_orders:
        resources.extend(_build_lab_service_requests(lab_orders, ctx, _earliest_dr_issued_by_sr))

    imaging_orders = [o for o in orders if _o(o, "order_type") in (OrderType.IMAGING, "imaging")]
    if imaging_orders:
        resources.extend(_build_imaging_service_requests(imaging_orders, ctx, _earliest_dr_issued_by_sr))

    return resources


def _build_lab_service_requests(
    lab_orders: list[Any],
    ctx: BundleContext,
    earliest_dr_issued_by_sr: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Emit ServiceRequest resources for LAB orders (PR1 panel-aware path).

    Extracted from the original ``_bb_service_requests`` body — logic unchanged.
    Accepts both Order dataclass instances and JSON-deserialized dicts.
    """
    counter = build_panel_counter(lab_orders)
    panels = load_panel_definitions()
    country = ctx.country.lower()
    lang = lang_for(country)

    # Group panel orders by SR id; stand-alone Orders emit 1 SR each.
    panel_buckets: dict[str, list[Any]] = defaultdict(list)
    standalone_orders: list[Any] = []
    for o in lab_orders:
        if _o(o, "panel_key", ""):
            panel_buckets[order_to_sr_id(o, counter)].append(o)
        else:
            standalone_orders.append(o)

    _issued_map = earliest_dr_issued_by_sr or {}
    resources: list[dict[str, Any]] = []
    # Issue #2661: a lab order still unresulted when its stay was discharged
    # was not done; it is revoked rather than left active.
    discharged = {
        _o(e, "encounter_id", "") for e in ctx.record.get("encounters", []) or [] if _o(e, "discharge_datetime")
    }
    for sr_id, members in sorted(panel_buckets.items()):
        anchor = members[0]
        panel_def = panels[_o(anchor, "panel_key", "")]
        sr = _build_panel_sr(
            sr_id,
            anchor,
            members,
            panel_def,
            lang,
            country,
            counter,
            earliest_dr_issued=_issued_map.get(sr_id, ""),
            attribution=encounter_attribution(ctx),
        )
        if sr["status"] == "active" and _o(anchor, "encounter_id", "") in discharged:
            sr["status"] = "revoked"
        resources.append(sr)
    # Issue #2585: a culture order is reported by its microbiology result,
    # not by a lab value, so it is completed when a culture reports it.
    from clinosim.modules.output.fhir_r4.labs.microbiology import culture_reported_order_ids

    culture_reported = culture_reported_order_ids(ctx.record)
    for o in sorted(standalone_orders, key=lambda x: _o(x, "order_id", "")):
        _sr_id = order_to_sr_id(o, counter)
        sr = _build_standalone_sr(
            o, lang, country, earliest_dr_issued=_issued_map.get(_sr_id, ""), attribution=encounter_attribution(ctx)
        )
        if _o(o, "order_id", "") in culture_reported and sr["status"] == "active":
            sr["status"] = "completed"
        elif sr["status"] == "active" and _o(o, "encounter_id", "") in discharged:
            sr["status"] = "revoked"
        resources.append(sr)
    return resources


def _map_order_status_to_sr_status(status: Any) -> str:
    """Map OrderStatus → SR.status for imaging (1:1 Order:SR, no aggregation).

    Imaging SRs use simple 1:1 status mapping (unlike LAB panel SRs which
    aggregate member statuses). Rule mirrors aggregate_panel_status but
    operates on a single Order status value.

    Accepts both OrderStatus enum instances (dataclass path) and plain
    strings (JSON-deserialized dict path).
    """
    s = _status_value(status)
    if s in _NON_TERMINAL_STATUSES or s == "":
        return "active"
    if s in _CANCELLED_STATUSES:
        return "revoked"
    return "completed"


def _build_imaging_service_requests(
    orders: list[Any],
    ctx: BundleContext,
    earliest_dr_issued_by_sr: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Emit one ServiceRequest per IMAGING Order.

    1 Order = 1 SR. Multi-series imaging (e.g. PA + Lateral CXR) is
    modelled as multiple ImagingSeries under one ImagingStudy — the SR
    references the study as a whole, not individual series.

    Accepts both Order dataclass instances and JSON-deserialized dicts.
    """
    lang = lang_for(ctx.country)
    country = ctx.country.lower()
    _issued_map = earliest_dr_issued_by_sr or {}
    from clinosim.modules.imaging.engine import load_bedside_examination_names

    # Issue #2653: the order's status follows its study. CIF imaging orders
    # stay "placed"; a performed study completes the order, and an order of a
    # discharged stay that was never performed is revoked.
    performed = {
        _o(s, "order_id", "")
        for s in (_o(ctx.record, "extensions", {}) or {}).get("imaging") or []
        if _o(s, "status", "available") not in ("registered", "cancelled", "entered-in-error")
    }
    discharged = {
        _o(e, "encounter_id", "") for e in ctx.record.get("encounters", []) or [] if _o(e, "discharge_datetime")
    }
    out: list[dict[str, Any]] = []
    for o in sorted(orders, key=lambda x: _o(x, "order_id", "")):
        # imaging SR id = _resolve_service_request_id(order_id) (1 Order = 1 SR).
        _sr_id = _resolve_service_request_id(_o(o, "order_id", ""))
        sr = _build_imaging_sr(
            o, lang, country, earliest_dr_issued=_issued_map.get(_sr_id, ""), attribution=encounter_attribution(ctx)
        )
        if sr["status"] == "active":
            # Issue #2796: a bedside examination has no study; it is done at the bedside.
            if (
                _o(o, "order_id", "") in performed
                or (_o(o, "display_name", "") or "") in load_bedside_examination_names()
            ):
                sr["status"] = "completed"
            elif _o(o, "encounter_id", "") in discharged:
                sr["status"] = "revoked"
        out.append(sr)
    return out


def _imaging_side(encounter_id: str, body_site_snomed: str) -> str:
    """The side the order's study images (Issue #2657), or ""."""
    from clinosim.modules.imaging.engine import imaging_laterality, load_body_sites

    key = next((k for k, v in load_body_sites().items() if v.get("snomed") == body_site_snomed), "")
    return imaging_laterality(str(encounter_id or ""), key) if key else ""


def _infer_imaging_procedure(display_name: str) -> tuple[str, str, str]:
    """``(modality, body-site SNOMED, procedure LOINC)`` for an imaging order
    name, as the ImagingStudy and radiology report resolve it (Issue #2621);
    empty strings when the name or the combination is not resolved."""
    from clinosim.modules.imaging.engine import imaging_procedure_loinc
    from clinosim.modules.imaging.inference import infer_imaging_metadata

    meta = infer_imaging_metadata(display_name or "")
    if not meta:
        return "", "", ""
    modality, site_key = str(meta.get("modality", "")), str(meta.get("body_site_key", ""))
    # Issue #2699: the same views-aware resolution as the study and report.
    code = imaging_procedure_loinc(modality, site_key, list(meta.get("views") or []), bool(meta.get("contrast")))
    return modality, str(meta.get("body_site_snomed", "")), code


def _build_imaging_sr(
    order: Any,
    lang: str,
    country: str,
    earliest_dr_issued: str = "",
    attribution: EncounterAttribution | None = None,
) -> dict[str, Any]:
    """Build one ServiceRequest resource for an IMAGING Order.

    Accepts both Order dataclass instances and JSON-deserialized dicts
    (production CIF path). Uses ``_o()`` for dual field access.

    The encounter and the requester (with the performer fallback that repeats
    it) are the ones ``attribution`` gives for ``authoredOn``
    (``attributed_order``, Issue #4234).

    category: SNOMED 363679005 + HL7 v2-0074 RAD (AD-46 dual coding).
    bodySite: SNOMED from imaging_body_site_code.
    code: LOINC from order_code with display from body_sites.yaml when
      the code is not in clinosim/codes/data/loinc.yaml (imaging LOINC
      codes have limited ja entries; body_sites.yaml carries authoritative
      display_ja / display_en for the supported procedure+modality combos).
    """
    # Lazy import avoids circular dependency at module level.
    from clinosim.modules.imaging.engine import load_body_sites

    # Issue #854 Bucket A: opaque SR.id via the shared resolver. Structural
    # key = pre-#854 id body (``order_id`` for imaging orders — 1 Order = 1 SR).
    _sr_structural_key = _o(order, "order_id", "")
    sr_id = _resolve_service_request_id(_sr_structural_key)
    body_sites = load_body_sites()
    body_site_snomed = _o(order, "imaging_body_site_code", "")
    loinc_code = _o(order, "order_code", "")
    # Issue #2621: an order placed by name only (ED work-up, archetype and
    # daily imaging) takes its modality, body site and procedure code from
    # the same inference the ImagingStudy / report use.
    modality, inferred_site, inferred_code = _infer_imaging_procedure(_o(order, "display_name", ""))
    body_site_snomed = body_site_snomed or inferred_site
    loinc_code = loinc_code or inferred_code

    body_site_display = ""
    for bs_def in body_sites.values():
        if bs_def["snomed"] == body_site_snomed:
            # META #1805 Phase B: top-level body_site display_en/ja retired;
            # resolve via snomed-ct.yaml authority instead.
            body_site_display = snomed_text(body_site_snomed, lang)
            # META #1805 Phase B.2 Part 2: procedure_codes[*].display_en/
            # display_ja retired. The LOINC authority
            # (clinosim/codes/data/loinc.yaml) carries the canonical EN
            # (Long Common Name) + clinosim-curated JA for every
            # procedure_code loinc used here; resolve via code_lookup
            # directly in the main display cascade below instead of
            # from the body_sites inline fields.
            break

    # Display resolution: LOINC authority (loinc.yaml) → Order.display_name.
    # META #1805 Phase B.2 Part 2: body_sites procedure_codes[*].display_en/
    # display_ja fields retired — the LOINC authority holds the canonical
    # EN + clinosim-curated JA for every used procedure LOINC. For imaging
    # LOINC codes not in clinosim/codes/data/loinc.yaml, code_lookup
    # returns the code itself (not a meaningful display); fall back to
    # the order's own display_name in that case.
    raw_loinc_display = code_lookup("loinc", loinc_code, lang)
    loinc_display = (
        raw_loinc_display if (raw_loinc_display and raw_loinc_display != loinc_code) else _o(order, "display_name", "")
    )

    snomed_imaging_display = snomed_text(IMAGING_CATEGORY_SNOMED, lang) or (localize_fixed_label("Imaging", country))
    category_coding = [
        system_coding("snomed-ct", IMAGING_CATEGORY_SNOMED, "en"),  # Issue #3026: English display
        {
            "system": V2_0074_SYSTEM,
            "code": IMAGING_CATEGORY_V2_0074,
            "display": tho.display("v2-0074", IMAGING_CATEGORY_V2_0074),
        },
    ]
    category_text = snomed_imaging_display
    from clinosim.modules.imaging.engine import load_bedside_examination_names

    if modality == "ECG":
        # Issue #2621: an electrocardiogram is not an imaging study.
        category_text = snomed_text(EVALUATION_CATEGORY_SNOMED, lang) or "Evaluation procedure"
        category_coding = [
            system_coding("snomed-ct", EVALUATION_CATEGORY_SNOMED, "en"),
            {
                "system": V2_0074_SYSTEM,
                "code": ELECTROCARDIAC_V2_0074,
                "display": ELECTROCARDIAC_V2_0074_DISPLAY,
            },
        ]
    elif (_o(order, "display_name", "") or "") in load_bedside_examination_names():
        # Issue #2789: a bedside eye examination is not an imaging study
        # (the list is the imaging module's, Issue #2796).
        category_coding, category_text = _evaluation_category(None, lang)

    # Fail-loud on empty subject/encounter (PR-90 lesson: "Patient/" is FHIR-invalid).
    patient_id = _o(order, "patient_id", "")
    encounter_id_val = _o(order, "encounter_id", "")
    assert patient_id, f"_build_imaging_sr: patient_id must be non-empty (sr_id={sr_id!r})"
    assert encounter_id_val, f"_build_imaging_sr: encounter_id must be non-empty (sr_id={sr_id!r})"
    dt = _o(order, "ordered_datetime")
    authored_on = occurrence_on = ""
    if dt is not None:
        # Issue #971: clamp authoredOn back to (min linked DR.issued − 1 min)
        # when the raw ordered_datetime would post-date the report; keep
        # occurrenceDateTime at the original ordered_datetime because
        # occurrence-after-authored is the natural relationship (planned
        # fulfillment follows the order stamp).
        authored_on = to_fhir_datetime(_clamp_authored_to_earliest_report(_to_naive_iso(dt), earliest_dr_issued))
        # CY7-02 (Chain-7): occurrenceDateTime = expected fulfillment time
        # (same as authoredOn — see _build_sr_skeleton for rationale).
        occurrence_on = to_fhir_datetime(dt)
    routed_encounter_id, ordered_by = attributed_order(
        attribution,
        encounter_id_val,
        "ServiceRequest",
        authored_on or occurrence_on,
        str(_o(order, "ordered_by", "") or ""),
    )

    sr: dict[str, Any] = {
        "resourceType": "ServiceRequest",
        "id": sr_id,
        "identifier": [
            {
                "type": {
                    "coding": [
                        {
                            "system": V2_0203_SYSTEM,
                            "code": "PLAC",
                            "display": tho.display("v2-0203", "PLAC"),
                        }
                    ],
                },
                "system": PLACER_ORDER_NUMBER_SYSTEM,
                "value": _o(order, "order_id", ""),
            },
            # Issue #854 Bucket A: structural-key round-trip alongside PLAC.
            wrap_as_identifier(_sr_structural_key, SERVICE_REQUEST_KEY_SYSTEM),
        ],
        "status": _map_order_status_to_sr_status(_o(order, "status")),
        "intent": _sr_intent_from_clinical_intent(_o(order, "clinical_intent", "") or ""),
        "category": [
            {
                "coding": category_coding,
                # Preserve the human-readable localized label in `text` even
                # after the P2 A post-emit walker strips the Japanese `display`
                # from the SNOMED coding on JP output (JP display + SNOMED URI
                # combination is rejected by HAPI Validator as "Wrong Display
                # Name" — feedback Option 1 keeps the label in `text`).
                "text": category_text,
            }
        ],
        "priority": _PRIORITY_MAP.get(_o(order, "urgency", "routine"), "routine"),
        # Imaging orders often lack a LOINC procedure code (clinosim identifies
        # imaging via DICOM modality + SNOMED body site). FHIR R4 `ele-1` forbids
        # empty-string element values, so skip the coding[] entry when the LOINC
        # code is unavailable; the human-readable name is preserved in `text`.
        # feedback fix (2026-07-16, PR-H): "code": ""ele-1 violation on 5,274
        # imaging + 19,090 lab ServiceRequest resources.
        "code": _build_sr_code_field(
            system=get_system_uri("loinc"),
            code=loinc_code,
            display=loinc_display,
            # Issue #2621: the readable study name when the code resolves.
            # Issue #3025: else the exam's display name, not the order key.
            text=loinc_display if loinc_code else imaging_exam_display(_o(order, "display_name", ""), lang),
        ),
        "subject": patient_ref(patient_id),
        "encounter": encounter_ref(routed_encounter_id),
    }

    # bodySite: emit when imaging_body_site_code is populated.
    if body_site_snomed:
        sr["bodySite"] = [
            {
                "coding": [
                    {
                        "system": SNOMED_CT_SYSTEM,
                        "code": body_site_snomed,
                        # Issue #3026: English display, the label in text.
                        **display_entry(registry_display("snomed-ct", body_site_snomed, "en") or ""),
                    }
                ],
                **text_if_localized(registry_display("snomed-ct", body_site_snomed, "en") or "", body_site_display),
            }
        ]
        # Issue #2657: the side of a paired structure, as on the study.
        side = _imaging_side(_o(order, "encounter_id", ""), body_site_snomed)
        if side and body_site_display:
            from clinosim.locale.i18n import t as _t

            _lower = body_site_display[:1].lower() + body_site_display[1:]
            sr["bodySite"][0]["text"] = _t(f"imaging_side.{side}", lang, site=body_site_display, site_lower=_lower)

    # Optional fields
    if dt is not None:
        sr["authoredOn"] = authored_on
        sr["occurrenceDateTime"] = occurrence_on
    if ordered_by:
        sr["requester"] = {"reference": f"Practitioner/{ordered_by}"}
        # CY7-01 (Chain-7): imaging SR.performer — requester fallback (no
        # distinct radiology-tech assignment in the roster model).
        sr["performer"] = [{"reference": f"Practitioner/{ordered_by}"}]
    else:
        # cycle 8 cross-seed verify fix (CY7-01 regression): ordered_by 未設定
        # SR にも hospital-main を performer fallback として emit。
        sr["performer"] = [{"reference": "Organization/hospital-main"}]
    reason_text = _select_reason_text(order, lang)
    if reason_text:
        sr["reasonCode"] = [{"text": reason_text}]
    return sr


def _build_panel_sr(
    sr_id: str,
    anchor: Any,
    members: list[Any],
    panel_def: dict[str, Any],
    lang: str,
    country: str,
    panel_counter: PanelMembers,
    earliest_dr_issued: str = "",
    attribution: EncounterAttribution | None = None,
) -> dict[str, Any]:
    """Build one ServiceRequest resource for a panel (all members share the SR).

    Accepts both Order dataclass instances and JSON-deserialized dicts.
    """
    panel_loinc = panel_def["loinc"]
    panel_display = registry_display("loinc", panel_loinc, lang) or panel_def.get("display", "")
    # Issue #854 Bucket A: sr_id is now opaque (`sr-<12hex>`), so we can't
    # recover the compound structural key by stripping the prefix. Rebuild
    # it from the anchor Order (same helper the SR-id derivation uses) so
    # placer_value stays the human-readable panel key
    # (``{enc_id}-{panel_key}-{N}``) that hospital ordering systems expect.
    placer_value = _order_to_sr_structural_key(anchor, panel_counter)
    status = aggregate_panel_status(members)
    return _build_sr_skeleton(
        sr_id=sr_id,
        placer_value=placer_value,
        status=status,
        priority=_PRIORITY_MAP.get(_o(anchor, "urgency", "routine"), "routine"),
        loinc_code=panel_loinc,
        loinc_display=panel_display,
        # Issue #2632: the panel's name (as on its DiagnosticReport), not its key.
        loinc_text=localized_field(panel_def, "display", lang),
        anchor=anchor,
        lang=lang,
        country=country,
        # JLAC10 codes analytes only: a panel is coded in LOINC on every locale.
        code_system_override_key="loinc",
        earliest_dr_issued=earliest_dr_issued,
        attribution=attribution,
    )


class LabOrderCode(NamedTuple):
    """How a stand-alone lab order is coded (ServiceRequest and its report)."""

    code: str  # "" when the order resolves to no standard code
    display: str
    text: str
    system_key: str  # code-system key the coding is emitted under
    loinc_fallback: bool  # True when a JP order fell back to LOINC
    # The laboratory Observation's own codings (JLAC10 and the JP-CLINS slices) of a stand-alone test in a country
    # whose lab code system is not LOINC; empty for a panel and for a LOINC country (Issue #4981).
    codings: tuple[dict[str, Any], ...] = ()


def standalone_lab_order_code(o: Any, lang: str, country: str) -> LabOrderCode:
    """Resolve a stand-alone lab order's code, display and text.

    Applies the same internal-name → standard-code resolution as
    ``_build_lab_observation``: looks up ``display_name`` in the locale
    code mapping (code_mapping_lab.yaml) so that an order whose
    ``order_code`` is an internal test name (e.g. ``"WBC"``) resolves to
    the real LOINC / JLAC10 code (e.g. ``"6690-2"``). Shared by the
    ServiceRequest and the single-test DiagnosticReport (Issue #2586) so
    an order and its report never disagree on the code.

    Accepts both Order dataclass instances and JSON-deserialized dicts.
    """
    raw_code = _o(o, "order_code", "")
    display_name = _o(o, "display_name", "")

    # Resolve internal test name → real standard code via locale mapping.
    # Mirrors _build_lab_observation (code_map.get(lab_name, order_code)).
    # country arrives lowercase ("us"/"jp"); load_code_mapping expects uppercase.
    country_code = _country_code(country)
    code_map = load_code_mapping("lab", country_code)
    # Issue #2299: the code mappings are keyed by canonical lab name.
    lab_key = canonical_lab_name(display_name)
    resolved_code = code_map.get(lab_key) or code_map.get(display_name)
    # Two-tier fallback: when the map of a country whose lab code system is
    # not LOINC lacks the entry, try the LOINC map (Issue #3201: the country
    # profile's lab code system decides; Issue #3216: the LOINC map is the one
    # of the country that codes labs in LOINC).
    used_loinc_fallback = False
    if not resolved_code and country_profile(country_code).code_system("lab") != "loinc":
        from clinosim.modules.output.fhir_r4.labs.coding_strategy import loinc_lab_code_mapping

        us_map = loinc_lab_code_mapping()
        us_resolved = us_map.get(lab_key) or us_map.get(display_name)
        if us_resolved:
            resolved_code = us_resolved
            used_loinc_fallback = True

    panel_def: dict[str, Any] | None = None
    # C5-01: also treat display_name as a panel key.
    # Orders emitted at panel granularity (order.display_name == "CBC" /
    # "ABG" / "BMP") have no JLAC10 code — JLAC10 vocabulary is analyte-
    # only. Fall back to the panel's LOINC. Fixes 12,604 SRs emitting
    # `{system:"jlac10",code:"CBC",display:"CBC"}` = spec-invalid JLAC10.
    if not resolved_code:
        panels = load_panel_definitions()
        # Issue #2583: an alias of a panel (``Basic_metabolic_panel`` → BMP) too.
        panel_key = display_name if display_name in panels else lab_key
        if panel_key in panels:
            panel_def = panels[panel_key]
            resolved_code = panel_def.get("loinc", "")
            used_loinc_fallback = True

    # Issue #2584: an order code is used only when it is a registered LOINC
    # code; an internal name never goes under the LOINC system (the SR then
    # carries ``code.text`` only).
    if not resolved_code and raw_code and code_exists("loinc", raw_code, exact=True):
        resolved_code = raw_code
        used_loinc_fallback = True
    resolved_code = resolved_code or ""

    # Display text comes from the code system (LOINC for US, JLAC10 for JP).
    # When we fall back to LOINC (used_loinc_fallback=True), also override
    # the SR.code.coding.system to loinc.org so system + code stay consistent.
    if used_loinc_fallback:
        code_system_key = "loinc"
    else:
        code_system_key = system_key_for("lab", country_code)
    loinc_display = registry_display(code_system_key, resolved_code, lang) or lab_display(
        display_name, lang, style="formal"
    )
    if loinc_display == resolved_code:  # no translation found
        loinc_display = lab_display(display_name, lang, style="formal")
    # Issue #2636: titled like the Observation the order produces (coded
    # display, or the analyte's name when uncoded), never the prose short form.
    from clinosim.modules.output.fhir_r4.labs.observations import lab_observation_coding

    order = o if isinstance(o, dict) else dataclasses.asdict(o)
    result = order.get("result") or {}
    own_codings: tuple[dict[str, Any], ...] = ()
    if panel_def is not None:
        # A panel ordered by an alias is titled like the panel (Issue #2632).
        text = localized_field(panel_def, "display", lang)
    else:
        _codings, text = lab_observation_coding(
            result.get("lab_name") or canonical_lab_name(display_name), order, result, country_code
        )
        # Issue #4981: a test is ordered by the code its result carries (the 17-digit JLAC10 code of JP-CLINS), not by
        # the 5-digit analyte part.
        # A procedure or an instrument result (a spirometry, a questionnaire score) is no laboratory analyte.
        _analyte = result.get("lab_name") or canonical_lab_name(display_name)
        if (
            resolved_code
            and country_profile(country_code).code_system("lab") != "loinc"
            and not is_procedure_result(_analyte)
            and not is_instrument_result(_analyte)
        ):
            own_codings = tuple(_codings)
    return LabOrderCode(
        code=resolved_code,
        display=loinc_display,
        text=text,
        system_key=code_system_key,
        loinc_fallback=used_loinc_fallback,
        codings=own_codings,
    )


def _build_standalone_sr(
    o: Any, lang: str, country: str, earliest_dr_issued: str = "", attribution: EncounterAttribution | None = None
) -> dict[str, Any]:
    """Build one ServiceRequest resource for a stand-alone test.

    The code comes from :func:`standalone_lab_order_code`.

    Accepts both Order dataclass instances and JSON-deserialized dicts.
    """
    order_id = _o(o, "order_id", "")
    # Issue #854 Bucket A: opaque SR.id via the shared resolver. Structural
    # key = pre-#854 id body (``order_id`` for stand-alone lab orders).
    sr_id = _resolve_service_request_id(order_id)
    placer_value = order_id
    status = aggregate_panel_status([o])
    code = standalone_lab_order_code(o, lang, country)
    return _build_sr_skeleton(
        sr_id=sr_id,
        placer_value=placer_value,
        status=status,
        priority=_PRIORITY_MAP.get(_o(o, "urgency", "routine"), "routine"),
        loinc_code=code.code,
        loinc_display=code.display,
        loinc_text=code.text,
        anchor=o,
        lang=lang,
        country=country,
        code_system_override_key=code.system_key if code.loinc_fallback else None,
        codings=code.codings,
        earliest_dr_issued=earliest_dr_issued,
        attribution=attribution,
    )


def _build_sr_skeleton(
    *,
    sr_id: str,
    placer_value: str,
    status: str,
    priority: str,
    loinc_code: str,
    loinc_display: str,
    loinc_text: str,
    anchor: Any,
    lang: str,
    country: str,
    code_system_override_key: str | None = None,
    codings: tuple[dict[str, Any], ...] = (),
    earliest_dr_issued: str = "",
    attribution: EncounterAttribution | None = None,
) -> dict[str, Any]:
    """Shared SR resource skeleton for panel + stand-alone.

    Accepts both Order dataclass instances and JSON-deserialized dicts.
    ``anchor.ordered_datetime`` may be a ``datetime`` object or an ISO string.
    The encounter and the requester (with the performer fallback that repeats
    it) are the ones ``attribution`` gives for ``authoredOn``
    (``attributed_order``, Issue #4234).
    """
    # Fail-loud on empty subject/encounter — "Patient/" is FHIR-invalid (PR-90 lesson).
    patient_id = _o(anchor, "patient_id", "")
    encounter_id_val = _o(anchor, "encounter_id", "")
    assert patient_id, f"_build_sr_skeleton: patient_id must be non-empty (sr_id={sr_id!r})"
    assert encounter_id_val, f"_build_sr_skeleton: encounter_id must be non-empty (sr_id={sr_id!r})"

    snomed_display = snomed_text(LAB_CATEGORY_SNOMED, lang) or (localize_fixed_label("Laboratory procedure", country))
    lab_category_coding: list[dict[str, Any]] = [
        system_coding("snomed-ct", LAB_CATEGORY_SNOMED, "en"),  # Issue #3026: English display
        {
            "system": V2_0074_SYSTEM,
            "code": LAB_CATEGORY_V2_0074,
            "display": tho.display("v2-0074", LAB_CATEGORY_V2_0074),
        },
    ]
    lab_category_text = snomed_display
    _eval_lab = _load_evaluation_orders()["lab_orders"]
    _eval_key = next(
        (c for c in (_o(anchor, "order_code", "") or "", _o(anchor, "display_name", "") or "") if c in _eval_lab),
        None,
    )
    if _eval_key:
        # Issue #2789: a bedside respiratory function test is not a specimen test.
        lab_category_coding, lab_category_text = _evaluation_category(_eval_lab[_eval_key], lang)
    elif any(
        is_questionnaire_score(c) for c in (_o(anchor, "order_code", "") or "", _o(anchor, "display_name", "") or "")
    ):
        # Issue #3802: a questionnaire score is administered, no specimen is taken.
        lab_category_coding, lab_category_text = _evaluation_category(None, lang)
    # ordered_datetime may arrive as a datetime object (dataclass path) or an
    # ISO string (JSON-deserialized dict path). If None, authoredOn is omitted.
    # Issue #971: clamp authoredOn back to (min linked DR.issued − 1 min) so
    # the invariant ``SR.authoredOn ≤ min(DR.issued)`` holds — most lab DRs
    # default ``issued`` to ``bucket + T00:00:00`` (date-only from
    # result_datetime[:10]), so mid-day ordered_datetimes routinely trip this
    # clamp (see `_clamp_authored_to_earliest_report` for the emit-layer
    # rationale, mirror of PR #970 for MR ↔ MA).
    _raw_ordered = _o(anchor, "ordered_datetime")
    authored_on_naive = _clamp_authored_to_earliest_report(_to_naive_iso(_raw_ordered), earliest_dr_issued)
    authored_on = to_fhir_datetime(authored_on_naive)
    # occurrenceDateTime keeps the un-clamped ordered_datetime — occurrence-
    # after-authored is the natural relationship (planned fulfillment follows
    # the order stamp), and clamping both would silently drift the fulfillment
    # window backward.
    occurrence_on = to_fhir_datetime(_raw_ordered)
    routed_encounter_id, ordered_by = attributed_order(
        attribution,
        encounter_id_val,
        "ServiceRequest",
        authored_on or occurrence_on,
        str(_o(anchor, "ordered_by", "") or ""),
    )

    sr: dict[str, Any] = {
        "resourceType": "ServiceRequest",
        "id": sr_id,
        "identifier": [
            {
                "type": {
                    "coding": [
                        {
                            "system": V2_0203_SYSTEM,
                            "code": "PLAC",
                            "display": tho.display("v2-0203", "PLAC"),
                        }
                    ]
                },
                "system": PLACER_ORDER_NUMBER_SYSTEM,
                "value": placer_value,
            },
            # Issue #854 Bucket A: structural-key round-trip. placer_value
            # is the pre-#854 SR id body (order_id or {enc}-{panel}-{N}),
            # so it doubles as the structural key input to
            # _resolve_service_request_id. Consumers recover the compound
            # verbatim from this identifier without string-parsing the
            # (now opaque) .id.
            wrap_as_identifier(placer_value, SERVICE_REQUEST_KEY_SYSTEM),
        ],
        "status": status,
        "intent": _sr_intent_from_clinical_intent(_o(anchor, "clinical_intent", "") or ""),
        "category": [
            {
                "coding": lab_category_coding,
                # Preserve the localized label in `text` (see the imaging SR
                # `text` sibling above for the P2 A rationale).
                "text": lab_category_text,
            }
        ],
        "priority": priority,
        # CO-4: route SR.code.system through
        # system_key_for("lab", country) so JP emits JLAC10 URI, not the
        # hardcoded loinc.org. This was cycle-2's C2-04 root cause — JLAC10
        # codes were labeled with LOINC system URI (spec violation).
        # C5-01: the caller may override the code system
        # when a JLAC10 fallback to LOINC is needed (panel-level orders, or
        # analytes missing from the JLAC10 mapping).
        # feedback fix (2026-07-16, PR-H): skip coding[] when loinc_code is
        # empty (FHIR R4 `ele-1` violation on ~19k lab SRs); preserve text.
        "code": _build_sr_code_field(
            system=get_system_uri(code_system_override_key or system_key_for("lab", _country_code(country))),
            code=loinc_code,
            display=loinc_display,
            text=loinc_text,
            codings=codings,
        ),
        "subject": patient_ref(patient_id),
        "encounter": encounter_ref(routed_encounter_id),
    }
    if authored_on:
        sr["authoredOn"] = authored_on
    if ordered_by:
        sr["requester"] = {"reference": f"Practitioner/{ordered_by}"}
        # CY7-01 (Chain-7): SR.performer — clinosim's simulator does not
        # have a distinct lab/imaging technician assignment step, so we use
        # the requester as performer fallback. Real EHR systems record the
        # ordering physician here when the fulfilling department has not yet
        # assigned an executor. Mirrors the C4-17 attending-fallback pattern.
        sr["performer"] = [{"reference": f"Practitioner/{ordered_by}"}]
    else:
        # cycle 8 cross-seed verify fix (CY7-01 regression): 健診 panel SR 等
        # ordered_by 未指定 SR にも performer を hospital-main で fallback。
        sr["performer"] = [{"reference": "Organization/hospital-main"}]
    reason_text = _select_reason_text(anchor, lang)
    if reason_text:
        sr["reasonCode"] = [{"text": reason_text}]
    # CY7-02 (Chain-7): SR.occurrenceDateTime — when the order should be
    # fulfilled. For labs/imaging the practical answer is "as soon as
    # possible after ordered_datetime" so we set it to authoredOn as a
    # deterministic realistic estimate. Real EHR practice is to set this
    # when the fulfillment slot is scheduled; clinosim's model has no
    # separate scheduling module, so authored = expected occurrence is
    # a defensible approximation.
    if occurrence_on:
        sr["occurrenceDateTime"] = occurrence_on
    return sr
