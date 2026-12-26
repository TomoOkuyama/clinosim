"""Builds the FHIR DocumentReference resources of free-text documents (notes, letters) from the record's structural
documents, with the text taken from the merged narrative.

A document whose narrative has not been generated yet is skipped with a warning instead of emitting an empty
DocumentReference.

Extracted verbatim from ``fhir_r4_adapter``. Self-contained: imports only
leaf data, shared helpers, and stdlib/first-party deps — never the adapter.

Stage 1: _bb_document_references reads record.documents
(populated by document_enricher POST_ENCOUNTER) where
format_type='free_text'. This is the sole DocumentReference emit path; the
legacy narrate-walk path was removed (narrate subcommand
deprecated, document_generator.py deleted).

the flat ClinicalDocument.text field was removed;
content now lives at doc["narrative"]["text"], merged in by CIFReader
 before builders run. A stub whose narrative is still None (Stage 2
narrative pass hasn't run for this doc yet) is skipped with a warning
rather than emitting an empty-attachment DocumentReference.

FREE_TEXT doc types:
  PROGRESS_NOTE (LOINC 11506-3)

FREE_TEXT doc types (automatically dispatched via
format_type string match; no engine code changes required):
  NURSING_SHIFT_NOTE (LOINC 34746-8)
  ED_TRIAGE_NOTE     (LOINC 54094-8)

COMPOSITION format docs (ADMISSION_HP, DISCHARGE_SUMMARY, ADMISSION_NURSING_
ASSESSMENT, NURSING_DISCHARGE_SUMMARY, OUTPATIENT_SOAP, ED_NOTE) are handled
by fhir_r4/documents/composition.py; this builder skips them. QUESTIONNAIRE_RESPONSE is
infrastructure-stub and not yet emitted.
"""

from __future__ import annotations

import base64
import logging
from typing import Any

from clinosim.codes import display as registry_display
from clinosim.codes import (
    get_system_uri,
    tho,
)
from clinosim.countries import lang_for
from clinosim.country_profile import country_profile
from clinosim.modules._shared import get_attr_or_key as _o
from clinosim.modules.document import DOC_REFERENCE_ID_PREFIX
from clinosim.modules.output.fhir_r4.demographics.patient import patient_ref
from clinosim.modules.output.fhir_r4.encounters.encounter import encounter_ref
from clinosim.modules.output.fhir_r4.lib.common import _sha1_b64, display_entry, system_coding
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import (
    EncounterAttribution,
    attributed_encounter_id,
    encounter_attribution,
)
from clinosim.modules.output.fhir_r4.lib.fhir_time import to_fhir_instant
from clinosim.modules.output.fhir_r4.lib.ids import (
    derive_opaque_id,
    structural_key_system,
    wrap_as_identifier,
)

# === Issue #854 Bucket B (PR-document-reference): opaque DocumentReference.id ===
# Same pattern as PR #357 / #863 / #867 / #868 / #869 / #878 / #879 /
# #880 / #881 / #882 / #883 / #884 / #885. The CIF-side
# `doc.document_id` retains the pre-#854 shape
# `doc-{encounter_id}-{task_type}[-{seq}]` (used elsewhere as the
# structural bridge to Composition.id and various reference sites);
# the FHIR-side DocumentReference.id becomes opaque per Issue #854.
#
# Structural key = pre-#854 id body without the `doc-` prefix,
# preserved on `identifier[]` under
# `DOCUMENT_REFERENCE_KEY_SYSTEM`.
DOCUMENT_REFERENCE_KEY_SYSTEM = structural_key_system("document-reference-key")
NARRATIVE_GENERATOR_TAG_SYSTEM = "urn:clinosim:narrative-generator"


def narrative_generator_meta(narrative: Any) -> dict[str, Any] | None:
    """``meta`` for a resource whose text a language model wrote (Issue #4807), else None.

    ``meta.tag`` is the R4 element for process information about a resource and takes codes the
    implementation defines; the code is the narrative pass's generator name (``llm-<provider>``).
    Template text, an LLM run's fallback included, carries no tag.
    """
    if _o(_o(narrative, "generator_metadata", None) or {}, "generator", "") != "llm":
        return None
    code = str(_o(narrative, "generator", "") or "llm")
    return {"tag": [{"system": NARRATIVE_GENERATOR_TAG_SYSTEM, "code": code}]}


def _resolve_document_reference_id(structural_key: str) -> str:
    """Return the opaque FHIR DocumentReference.id from a structural key.

    Shape: ``doc-{sha256(structural_key)[:12]}`` = 16 chars, fixed.
    """
    return derive_opaque_id(DOC_REFERENCE_ID_PREFIX, structural_key)


def document_reference_id_for_cif_doc_id(cif_doc_id: str) -> str:
    """Convenience wrapper: opaque DocumentReference.id from CIF-side ``document_id``.

    Every consumer that has a CIF ``document_id`` (which carries the
    ``doc-`` prefix) can call this to obtain the FHIR
    DocumentReference.id — the CIF prefix is stripped, then the body
    is hashed under the same ``doc-`` prefix.
    """
    key = (
        cif_doc_id.removeprefix(DOC_REFERENCE_ID_PREFIX)
        if cif_doc_id.startswith(DOC_REFERENCE_ID_PREFIX)
        else cif_doc_id
    )
    return _resolve_document_reference_id(key)


def _fhir_instant_or_empty(s: str) -> str:
    """feedback FB-F1 helper: 空文字は "" 保持、それ以外は to_fhir_instant()。"""
    return to_fhir_instant(s) if s else ""


logger = logging.getLogger(__name__)

__all__ = [
    "_bb_document_references",
]


# === Stage 1 default: record.documents path ===


def _bb_document_references(ctx: BundleContext) -> list[dict[str, Any]]:
    """Bundle builder: emit DocumentReference for record.documents where format_type='free_text'.

    COMPOSITION format docs are handled by fhir_r4/documents/composition.py; this builder
    skips them. QUESTIONNAIRE_RESPONSE is infrastructure-stub and
    not yet emitted.

    Called by _BUNDLE_BUILDERS registry (fhir_r4_adapter.py) after ImagingStudy
    and before Composition, per spec §2.2 ordering.

    Skips (with a warning) any stub whose narrative subtree is still None —
    i.e. the Stage 2 narrative pass has not (yet) generated content for this
    document_id. This is expected for documents produced between `generate`
    and `narrate` runs, not a data-quality defect.
    """
    raw_docs = _o(ctx.record, "documents", []) or []
    patient_id = _o(_o(ctx.record, "patient", {}), "patient_id", "")
    country = ctx.country or "us"

    # C5-30 (Chain 1 close-out): pre-compute relatesTo chains. Group free-text
    # docs by (encounter_id, loinc_code) and sort by authored_datetime; each
    # DR after the first in its group `appends` the immediately-prior DR
    # (progress note day N appends day N-1; nursing record N appends N-1).
    # Requires the whole doc set up-front so it must run before per-doc emit.
    doc_id_to_prior: dict[str, str] = _build_prior_doc_chain(raw_docs)

    out: list[dict[str, Any]] = []
    for doc in raw_docs:
        if _o(doc, "format_type", "") != "free_text":
            continue
        narrative = _o(doc, "narrative", None)
        if not narrative:
            logger.warning(
                "document reference stub %s has no narrative (Stage 2 pass not run for this document) — skipping",
                _o(doc, "document_id", ""),
            )
            continue
        resource = _build_dref_from_clinical_doc(doc, narrative, patient_id, country, encounter_attribution(ctx))
        if resource:
            # Issue #854 Bucket B (PR-document-reference): both the
            # lookup key AND the prior value are CIF-doc-id (pre-#854
            # compound). Route both through the shared resolver so the
            # relatesTo reference lands on the opaque emit output.
            _cif_doc_id = _o(doc, "document_id", "") or ""
            prior_cif = doc_id_to_prior.get(_cif_doc_id, "")
            if prior_cif:
                resource["relatesTo"] = [
                    {
                        "code": "appends",
                        "target": {"reference": f"DocumentReference/{document_reference_id_for_cif_doc_id(prior_cif)}"},
                    }
                ]
            out.append(resource)
    return out


def _build_prior_doc_chain(raw_docs: list[Any]) -> dict[str, str]:
    """Return {doc_id -> immediately-prior doc_id in same (encounter, loinc) group}.

    Only free-text docs with populated narrative participate. Groups sort by
    authored_datetime ascending so a later entry `appends` an earlier one.
    """
    groups: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for doc in raw_docs:
        if _o(doc, "format_type", "") != "free_text":
            continue
        if not _o(doc, "narrative", None):
            continue
        enc_id = _o(doc, "encounter_id", "") or ""
        loinc = _o(doc, "loinc_code", "") or ""
        doc_id = _o(doc, "document_id", "") or (
            f"{DOC_REFERENCE_ID_PREFIX}{enc_id or 'unknown'}-{_o(doc, 'task_type', 'note') or 'note'}"
        )
        authored = _o(doc, "authored_datetime", "") or ""
        groups.setdefault((enc_id, loinc), []).append((authored, doc_id))

    prior: dict[str, str] = {}
    for _key, entries in groups.items():
        # Sort by authored_datetime then doc_id for deterministic tie-break.
        entries.sort(key=lambda t: (t[0] or "", t[1] or ""))
        for i in range(1, len(entries)):
            prior[entries[i][1]] = entries[i - 1][1]
    return prior


def _build_dref_from_clinical_doc(
    doc: Any, narrative: Any, patient_id: str, country: str, attribution: EncounterAttribution | None = None
) -> dict[str, Any] | None:
    """Build DocumentReference from a ClinicalDocument stub + its narrative.

    Its ``context.encounter`` is the one ``attribution`` gives for the document
    type (Issue #4193).

    ``narrative`` is the already-resolved ``doc["narrative"]`` subtree
    (extracted by ``_bb_document_references`` so this function stays
    narrative-presence agnostic and testable in isolation).

    Returns None if text is empty (FHIR R4 requires attachment content) or if
    loinc_code is missing (no meaningful type coding possible).
    """
    text = _o(narrative, "text", "") or ""
    if not text:
        return None

    loinc_code = _o(doc, "loinc_code", "")
    if not loinc_code:
        return None

    lang = _o(doc, "language", "") or lang_for(country)
    # Issue #360 G5 (iris4h-ai 2026-07-22 feedback): DocumentReference.type
    # needs a display consumers can render. LOINC is treated as an
    # English-only CodeSystem by ``_strip_japanese_display_on_english_only_
    # systems`` (walker in fhir_r4_adapter.py) — a Japanese display on
    # ``coding[].display`` would be stripped on JP output, leaving the
    # coding without any display. Emit English canonical on
    # ``coding[].display`` (survives walker) and Japanese on ``text``
    # (walker does not touch text) so the JP UI has a Japanese label AND
    # the LOINC coding stays FHIR-canonical for interop consumers.
    en_display = registry_display("loinc", loinc_code, "en") or ""
    # Unregistered code: the document type name, never the code (Issue #2416).
    text_display = (
        registry_display("loinc", loinc_code, lang)
        or en_display
        or str(_o(doc, "task_type", "") or "document").replace("_", " ")
    )

    # Issue #854 Bucket B (PR-document-reference): opaque DocumentReference.id.
    # Structural key = pre-#854 CIF-doc-id body (with `doc-` prefix stripped)
    # OR the fallback `{enc}-{task}` shape when CIF doc_id is empty. The
    # opaque id is derived through the shared resolver; the structural key
    # is preserved on `identifier[]` under `DOCUMENT_REFERENCE_KEY_SYSTEM`.
    _cif_doc_id = _o(doc, "document_id", "") or ""
    _fallback_key = f"{_o(doc, 'encounter_id', 'unknown')}-{_o(doc, 'task_type', 'note')}"
    _dref_structural_key = (
        _cif_doc_id.removeprefix(DOC_REFERENCE_ID_PREFIX)
        if _cif_doc_id.startswith(DOC_REFERENCE_ID_PREFIX)
        else (_cif_doc_id or _fallback_key)
    )
    resource_id = _resolve_document_reference_id(_dref_structural_key)

    # base64-encode the content
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")

    resource: dict[str, Any] = {
        "resourceType": "DocumentReference",
        "id": resource_id,
        # CY7-09 (Chain-7): DocumentReference.masterIdentifier — the
        # authoritative unique document instance identifier (FHIR R4 spec
        # recommends OID or UUID). Deterministic OID under clinosim namespace
        # so re-generation is stable (AD-16 byte-determinism).
        "masterIdentifier": {
            "system": "urn:clinosim:documentreference-master",
            "value": resource_id,
        },
        # C4-05: DocumentReference.identifier 0..* for
        # cross-system document tracking (JP Core recommends). Uses the same
        # id under a clinosim namespace URI — deterministic + unique across
        # the export, mirrors Composition.identifier (C2-34).
        "identifier": [
            {
                "system": "urn:clinosim:documentreference-id",
                "value": resource_id,
            },
            # Issue #854 Bucket B (PR-document-reference): structural-key
            # round-trip identifier so consumers can recover the pre-#854
            # doc-id body verbatim from the opaque `.id`.
            wrap_as_identifier(_dref_structural_key, DOCUMENT_REFERENCE_KEY_SYSTEM),
        ],
        "status": "current",
        # Stage 1 (template) output IS production; "preliminary" would imply draft.
        # Stage 2 (LLM-augmented) will re-evaluate this when llm_service is wired.
        "docStatus": "final",
        "type": {
            "coding": [
                {
                    "system": get_system_uri("loinc"),
                    "code": loinc_code,
                    **display_entry(en_display),
                }
            ],
            "text": text_display,
        },
        # Issue #4979: the clinical-note category is a US Core code. The JP Core
        # JP_DocumentReference profile does not constrain
        # DocumentReference.category (its differential only touches
        # meta.lastUpdated), so JP output omits the element.
        **(
            {
                "category": [
                    {
                        "coding": [
                            {
                                "system": get_system_uri("us-core-documentreference-category"),
                                "code": "clinical-note",
                                **display_entry(
                                    registry_display("us-core-documentreference-category", "clinical-note") or ""
                                ),
                            }
                        ]
                    }
                ]
            }
            if country_profile(country).uses("us_core")
            else {}
        ),
        # C5-28: DocumentReference.securityLabel
        # (0..* CodeableConcept). Mirrors Composition.confidentiality "N".
        # Uses HL7 v3-Confidentiality valueset (system + code).
        "securityLabel": [
            {
                "coding": [
                    {
                        "system": get_system_uri("hl7-v3-confidentiality"),
                        "code": "N",
                        "display": tho.display("v3-Confidentiality", "N"),
                    }
                ],
            }
        ],
        "subject": patient_ref(patient_id),
        # feedback FB-F1: DocumentReference.date は instant 型 (秒精度+TZ 必須)
        "date": _fhir_instant_or_empty(_o(doc, "authored_datetime", "") or _o(narrative, "generated_at", "")),
        "content": [
            {
                "attachment": {
                    # Issue #343: fallback は bare "text/plain"
                    # (charset parameter は IANA Media Types VS 外)。
                    "contentType": _o(doc, "content_type", "text/plain"),
                    "language": lang,
                    "data": encoded,
                    "title": text_display,
                    "size": len(text.encode("utf-8")),
                    "hash": _sha1_b64(text),
                },
                # C4-06: DocumentReference.content.format
                # 0..1 IHE XDS format code. Non-standardized here — plain-text
                # narrative in UTF-8 corresponds to IHE PCC "medical summary" =
                # "urn:ihe:iti:xds:2017:mimeTypeSufficient" (uses contentType).
                # Source: profiles.ihe.net/ITI/TF/Volume3/ch-4.2 XDS metadata
                # attribute formatCode.
                "format": system_coding("ihe-formatcode", "urn:ihe:iti:xds:2017:mimeTypeSufficient", lang),
            }
        ],
    }

    # Issue #4807: a document whose text a language model wrote says so, with the provider.
    # ``meta.tag`` is the R4 element for process information about a resource and takes codes the
    # implementation defines. A template document (also an LLM run's fallback) carries no tag.
    if llm_meta := narrative_generator_meta(narrative):
        resource["meta"] = llm_meta

    # P2-4: DocumentReference.description — first non-empty
    # line of the narrative body (≤100 chars). Consumers list documents
    # by (type + date + description); with description=null they see only
    # type+date and cannot distinguish sibling documents of the same
    # type (e.g. three progress notes on the same admission day). The
    # attachment.data (base64) still carries the full body verbatim;
    # description is purely a list-view identification aid, so a
    # deterministic first-line snippet is sufficient — no interpretation.
    _first_line = next((_ln.strip() for _ln in text.splitlines() if _ln.strip()), "")
    if _first_line:
        resource["description"] = _first_line[:100]

    # Author (Practitioner reference)
    author_id = _o(doc, "author_practitioner_id", "")
    if author_id:
        resource["author"] = [{"reference": f"Practitioner/{author_id}"}]

    # CY7-10 (Chain-7): DocumentReference.custodian — the managing hospital.
    # 100% of clinosim documents are custodied by hospital-main Organization.
    resource["custodian"] = {"reference": "Organization/hospital-main"}

    # Encounter context
    enc_id = _o(doc, "encounter_id", "")
    if enc_id:
        context: dict[str, Any] = {
            "encounter": [
                encounter_ref(attributed_encounter_id(attribution, enc_id, "DocumentReference", None, loinc_code))
            ]
        }
        period_start = _o(doc, "period_start", "")
        period_end = _o(doc, "period_end", "")
        if period_start and period_end:
            context["period"] = {"start": period_start, "end": period_end}
        elif period_start:
            context["period"] = {"start": period_start}
        resource["context"] = context

    return resource
