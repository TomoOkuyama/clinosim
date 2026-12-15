"""Builds a sectioned FHIR Composition for each radiology report, so consumers get the findings and impression as a
structured document and not only the one-line DiagnosticReport conclusion.

The Composition is typed with the LOINC diagnostic imaging report code and has two sections (Findings, Impression)
in the country's language; sections the CIF does not hold are not invented.

Emits a formal `Composition` resource per `RadiologyReport` (one per
`ImagingStudyRecord.report`) so consumers get a section-structured
radiology narrative document, not just the 1-line ``DR.conclusion`` and
free-text ``text.div``.

Composition shape (mirrors JP-CLINS eDS / eReferral layout):
- ``type``: LOINC ``18748-4`` "画像検査報告書" / "Diagnostic imaging study"
- ``category``: LOINC LP29684-5 (Radiology; JP-CLINS convention) +
  v2-0074 RAD (FHIR-standard consumer-query tag for
  ``Composition?category=RAD``)
- ``section``: 2 required sections rebuilt from the RadiologyReport
  template — "Findings" + "Impression" (localized per country). More
  sections (imaging technique, differential, follow-up recommendations)
  are deliberately not fabricated — the CIF does not carry those data.
- ``author``: RadiologyReport doesn't currently carry a reading-
  radiologist id, so the encounter attending physician is the fallback
  (see roster) — same fallback rule as the sibling radiology DR
  ``_build_radiology_dr``.

The Composition id follows the pattern
``comp-{encounter_id}-imgrpt-{n}`` — parallels the imaging DR's
``imgrpt-{encounter_id}-{n}`` prefix for easy cross-reference.

Background: see Issue #818 for the discussion behind this module.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import get_system_uri, tho
from clinosim.countries import lang_for
from clinosim.locale.i18n import t
from clinosim.locale.localized import localized_field
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import (  # type: ignore[attr-defined]
    RADIOLOGY_CATEGORY_V2_0074,
    RADIOLOGY_REPORT_ID_PREFIX,
    V2_0074_SYSTEM,
    radiology_report_issued,
)
from clinosim.modules.output.fhir_r4.lib.common import _escape_html, display_entry, dual_slot_concept
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    attributed_encounter_id,
    encounter_attribution,
    imaging_study_start,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_datetime

# LOINC "画像検査報告書" — the canonical Composition.type for radiology
# reports, verified via JP-CLINS eImaging / JP Core radiology profile.
# Composition.title + .type.display live in `narrative_phrases.yaml`
# under `imaging_report_fhir.title` — resolved via `t()` at emit.
_IMAGING_REPORT_LOINC = "18748-4"

# LOINC LP29684-5 "放射線" for category:first slice (JP-CLINS
# JP_DiagnosticReport_Radiology profile). Display lives in
# `narrative_phrases.yaml` under
# `imaging_report_fhir.radiology_category_display`.
_LP29684_5_LOINC = "LP29684-5"

# Section titles + LOINC codes. Only Findings + Impression are
# populated from the CIF; other sections (technique, differential,
# recommendations) are documented deferrals — the CIF does not carry
# them, and fabricating them violates the no-fabrication policy.
_SECTION_FINDINGS_LOINC = "18782-3"  # LOINC "Study observation"
_SECTION_IMPRESSION_LOINC = "19005-8"  # LOINC "Radiology imaging study impression"

# Issue #818 follow-up: id-shape must interleave with the other
# Composition ids (`comp-<encounter>-<seq>`) so that any consumer
# alphabetic-sort default-paginated query (`_count=500` etc.) returns a
# representative mix rather than 0 imgrpt records because
# `comp-imgrpt-…` sorts after every `comp-ENC-…`. Encounter goes first
# so all Compositions for one encounter cluster together in the sort;
# the trailing `imgrpt-<seq>` differentiates from the encounter's other
# document Compositions.
_COMPOSITION_ID_PATTERN = "comp-{encounter_id}-imgrpt-{seq}"

# JP-CLINS Composition profile — reuse the eDischargeSummary shape for
# `meta.profile` optional interop; not strictly required by JP-CLINS
# eImaging spec (which currently references only DR / ImagingStudy),
# so we leave it off by default and let downstream validators pin as
# needed.


def _build_imaging_report_composition(
    study: Any,
    report: Any,
    ctx: BundleContext,
    seq: str,
) -> dict[str, Any]:
    """Build one Composition resource for a single ImagingStudy + RadiologyReport.

    ``seq`` is passed as a string to match the ``imgrpt-<enc>-<n>`` DR id
    suffix — this keeps DR ↔ Composition id parity even when the sequence
    would produce a non-integer suffix (e.g. legacy `imgrpt-<enc>-a`).
    """
    country = ctx.country

    encounter_id = _o(study, "encounter_id", "") or ""
    patient_id = _o(study, "patient_id", "") or ctx.patient_id
    # Issue #2999: the report document is dated when the read is signed.
    issued_dt = radiology_report_issued(study)
    date_iso = to_fhir_datetime(issued_dt) if issued_dt else ""

    # Author: reader-radiologist not on report; fall back to the encounter's
    # attending physician via roster_map (mirrors radiology DR fallback).
    attending_id: str = ""
    for enc in ctx.record.get("encounters", []) or []:
        eid = _o(enc, "encounter_id", "")
        if eid == encounter_id:
            attending_id = _o(enc, "attending_physician_id", "") or ""
            break
    if not attending_id and ctx.roster_map:
        attending_id = next(
            (s.get("staff_id", "") for s in ctx.roster_map.values() if s.get("role") == "physician"),
            "",
        )

    lang = lang_for(country)
    findings = localized_field(report, "findings_text", lang)
    impression = localized_field(report, "impression_text", lang)

    sections: list[dict[str, Any]] = []
    # p=500 review finding: LOINC is on the English-only-CS
    # list, so `_strip_japanese_display_on_english_only_systems` strips
    # `coding.display` when JP. Populate `.text` on the CodeableConcept
    # so the dual-slot pattern (coding.display=EN-canonical-or-stripped
    # + text=locale) holds on the radiology imaging-report Composition
    # section codes too. See feedback_dual_slot_english_only_cs.
    if findings:
        _findings_disp = t("imaging_report_fhir.findings_section_code_display", lang)
        sections.append(
            {
                "title": t("imaging_report_fhir.findings_section_title", lang),
                "code": dual_slot_concept(
                    "loinc", _SECTION_FINDINGS_LOINC, lang, text=_findings_disp, fallback_display=_findings_disp
                ),
                "text": {
                    "status": "generated",
                    "div": f"<div xmlns='http://www.w3.org/1999/xhtml'>{_escape_html(findings)}</div>",
                },
            }
        )
    if impression:
        _impression_disp = t("imaging_report_fhir.impression_section_code_display", lang)
        sections.append(
            {
                "title": t("imaging_report_fhir.impression_section_title", lang),
                "code": dual_slot_concept(
                    "loinc", _SECTION_IMPRESSION_LOINC, lang, text=_impression_disp, fallback_display=_impression_disp
                ),
                "text": {
                    "status": "generated",
                    "div": f"<div xmlns='http://www.w3.org/1999/xhtml'>{_escape_html(impression)}</div>",
                },
            }
        )

    _title = t("imaging_report_fhir.title", lang)
    _lp_display = t("imaging_report_fhir.radiology_category_display", lang)

    # Issue #854 Bucket B (PR-composition): opaque Composition.id.
    # Structural key = pre-#854 id body (without `comp-` prefix) =
    # `{encounter_id}-imgrpt-{seq}`. The routed derivation ensures the
    # id stays byte-consistent with the shared resolver.
    from clinosim.modules.output.fhir_r4.documents.composition import _resolve_composition_id

    _comp_structural_key = f"{encounter_id}-imgrpt-{seq}"
    resource: dict[str, Any] = {
        "resourceType": "Composition",
        "id": _resolve_composition_id(_comp_structural_key),
        "status": "final",
        "type": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": _IMAGING_REPORT_LOINC,
                    # Issue #3026: English LOINC display; the title is text.
                    # Issue #3127: the LOINC display, also for an English title.
                    **display_entry(registry_display("loinc", _IMAGING_REPORT_LOINC, "en") or ""),
                }
            ],
            "text": _title,
        },
        # Issue #815 / #818 pattern: dual category (LOINC LP29684-5 for
        # JP-CLINS profile compliance; v2-0074 RAD for FHIR-standard
        # ?category=RAD query).
        "category": [
            # English LOINC display in the coding, localized label in text
            # (dual slot, Issue #2375).
            dual_slot_concept("loinc", _LP29684_5_LOINC, lang, text=_lp_display),
            {
                "coding": [
                    {
                        "system": V2_0074_SYSTEM,
                        "code": RADIOLOGY_CATEGORY_V2_0074,
                        "display": tho.display("v2-0074", RADIOLOGY_CATEGORY_V2_0074),
                    }
                ]
            },
        ],
        "subject": patient_ref(patient_id),
        "title": _title,
    }
    if encounter_id:
        # Issue #4193: a report with sections describes its study, and is filed
        # with the encounter of the study's start (its own date is the read).
        _study_at = imaging_study_start(study) if sections and _o(study, "study_id", "") else None
        resource["encounter"] = encounter_ref(
            attributed_encounter_id(
                encounter_attribution(ctx), encounter_id, "Composition", _study_at, _IMAGING_REPORT_LOINC
            )
        )
    if date_iso:
        resource["date"] = date_iso
    if attending_id:
        resource["author"] = [{"reference": f"Practitioner/{attending_id}"}]
    if sections:
        # Issue #2656: the document and the DiagnosticReport are one report;
        # each section points at the report and the study it describes.
        from clinosim.modules.output.fhir_r4.labs.diagnostic_report import radiology_report_id
        from clinosim.modules.output.fhir_r4.labs.imaging_study import imaging_study_id_for_cif_study_id

        entry = [{"reference": f"DiagnosticReport/{radiology_report_id(_o(report, 'report_id', '') or '')}"}]
        study_id = _o(study, "study_id", "") or ""
        if study_id:
            entry.append({"reference": f"ImagingStudy/{imaging_study_id_for_cif_study_id(study_id)}"})
        for section in sections:
            section["entry"] = list(entry)
        resource["section"] = sections
    return resource


def _bb_imaging_report_compositions(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder (AD-56): one Composition per RadiologyReport.

    Coexists with `_build_radiology_dr` (which emits the parallel
    `imgrpt-*` DiagnosticReport). Together they give consumers both a
    machine-friendly DR resource AND a section-structured Composition
    for narrative rendering.
    """
    out: list[dict[str, Any]] = []
    studies = (_o(ctx.record, "extensions", {}) or {}).get("imaging") or []
    for study in studies:
        report = _o(study, "report")
        if not report:
            continue
        # Reuse the imgrpt id suffix so DR & Composition ids line up.
        rep_id = _o(report, "report_id", "") or ""
        seq = "1"
        if rep_id.startswith(RADIOLOGY_REPORT_ID_PREFIX):
            trailing = rep_id[len(RADIOLOGY_REPORT_ID_PREFIX) :]
            parts = trailing.rsplit("-", 1)
            if len(parts) == 2:
                seq = parts[1]
        out.append(_build_imaging_report_composition(study, report, ctx, seq))
    return out
