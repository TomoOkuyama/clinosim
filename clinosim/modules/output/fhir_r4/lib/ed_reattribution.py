"""N-3 fix: attribute ED-period child resources to the synthesized ``-ED``
bridge Encounter instead of the IMP encounter.

Background (CY7-05, 2026-07-11): when a CIF inpatient encounter has
``admit_source=EMD`` (admitted via emergency department), the FHIR adapter
synthesizes a minimal companion Encounter with id ``{IMP_id}-ED`` so the
``partOf`` reference on the IMP resolves. That bridge Encounter had zero
child resources — every ED-time document (救急科記録 / triage note) and
every ED-time observation was silently attached to the IMP Encounter,
losing the semantic distinction between "what happened in ED" and "what
happened during the inpatient stay".

Resources that semantically belong to the ED stay reference
``Encounter/{IMP_id}-ED`` instead of ``Encounter/{IMP_id}``.

**Document trigger: doc_type.** Composition / DocumentReference whose
LOINC type code is 34878-9 (ED note, 救急科記録) or 54094-8 (ED triage note,
トリアージ記録) is attributed to the ED bridge; the document builders ask
:func:`attributed_encounter_id` for it (Issue #4193; the document engine
already files both notes on the bridge in the CIF).

**Vital-sign trigger: provenance** (Issue #3243). The ED arrival vital-sign
set the triage enricher records for a via-ED admission carries
``data_source == ED_TRIAGE_DATA_SOURCE``; its Observations (and the NEWS2 /
GCS scored from it) are emitted on the ED bridge through
:func:`vital_sign_encounter_id`, which the builders call when they emit.

**Time trigger for orders, results, doses and procedures** (Issue #3672).
A resource earlier than an Encounter's start is not part of that Encounter.
Observation, ServiceRequest, DiagnosticReport, MedicationRequest,
MedicationAdministration, Procedure and ImagingStudy whose own clinical time
falls in the ED window ``ed_phase_window(admission)``, ``[start, end)``, of a
via-ED admission reference the bridge (no CIF flag, no RNG). The clinical time
is the resource's own time (a lab drawn in the ED and resulted after admission
goes to the ED), not its issue / result time: the effective / collection time
of a result, the ``authoredOn`` of an order, the administration time of a dose,
the start of a procedure and the ``started`` of an ImagingStudy. The
imaging-report Composition (LOINC 18748-4) follows the start of the
ImagingStudy it describes (its own ``date`` is the report time, after the
study). A MedicationAdministration carries its Encounter in ``context``
(Issue #3866).

**Why other documents stay type-routed:** an earlier draft routed documents by
timestamp too. Testing against the 200-patient baseline showed CIF timestamps
are unreliable proxies for the locus of a *document* — nursing intake notes
are stamped at 08:00 (which happens to land in the ED window preceding an
08:37 admission) but are clinically ward activity, not ED activity. So
Composition / DocumentReference keep their doc-type routing only (imaging
reports excepted, above).

**Attribution index** (Issue #4192). The IMP id of a via-ED admission, its
bridge id, the ED window and the stay's ED physician are computed once per
record into an :class:`EncounterAttribution`, stored on
``BundleContext.encounter_attribution``; its ``encounter_for`` gives the
encounter id of a resource the builders would attach to the IMP encounter.

**Builders set the encounter** (Issues #4193, #4234). Every builder of a
routed resource calls :func:`attributed_encounter_id` with the clinical time
(or document type) it emits; the order builders (MedicationRequest,
ServiceRequest) call :func:`attributed_order`, which also names the stay's ED
physician as the requester of an order of the ED phase (Issue #3888). The
builders write both before ``_finalize_resource``, so the requester carries
the Practitioner ``display`` like every other Practitioner reference. The
post-build walkers that rewrote the encounter of a built resource (by document
type and by time) are gone; ``tests/unit/output/test_builder_encounter_attribution_4193.py``
keeps the rule as an invariant over forced via-ED stays.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules._shared import ED_TRIAGE_DATA_SOURCE, get_attr_or_key, is_admitted_via_ed
from clinosim.modules.document.narrative.registry import document_loinc
from clinosim.modules.triage.engine import ed_bridge_encounter_id, ed_phase_window
from clinosim.timeutil import parse_iso_datetime

# LOINC codes that semantically belong to the ED stay (the document types
# ``EncounterAttribution.encounter_for`` routes to the bridge).
ED_DOC_TYPE_LOINC: frozenset[str] = frozenset(
    {
        document_loinc("ed_note"),  # ED note (救急科記録)
        document_loinc("ed_triage_note"),  # ED triage note (トリアージ記録)
    }
)


def vital_sign_encounter_id(vs: Any, ctx: Any) -> str:
    """CIF encounter id a vital-sign set's Observations reference: the ED
    bridge ``{IMP}-ED`` for the ED arrival set of a via-ED admission
    (``data_source == ED_TRIAGE_DATA_SOURCE``, Issue #3243); else, when the
    set was taken outside the primary encounter's period, the record's other
    outpatient encounter (the companion vaccination visit) whose period
    holds its timestamp (Issue #3656); else the record's primary encounter
    (``ctx.primary_enc_id``)."""
    if get_attr_or_key(vs, "data_source", "") == ED_TRIAGE_DATA_SOURCE:
        imp_id = encounter_attribution(ctx).imp_id
        if imp_id is not None:
            return ed_bridge_encounter_id(imp_id)
    primary = str(getattr(ctx, "primary_enc_id", "") or "")
    at = _naive_datetime(get_attr_or_key(vs, "recorded_datetime", None))
    record = getattr(ctx, "record", None)
    encounters = record.get("encounters", []) if isinstance(record, dict) else []
    if at is None or not encounters:
        return primary
    held: list[str] = []
    for enc in encounters:
        eid = str(get_attr_or_key(enc, "encounter_id", "") or "")
        start = _naive_datetime(get_attr_or_key(enc, "admission_datetime", None))
        end = _naive_datetime(get_attr_or_key(enc, "discharge_datetime", None))
        if not eid or start is None or end is None or not start <= at <= end:
            continue
        if eid == primary:
            return primary
        etype = str(get_attr_or_key(enc, "encounter_type", "") or "").lower()
        if etype in ("outpatient", "amb", "ambulatory"):
            held.append(eid)
    return held[0] if held else primary


def vital_sign_encounter_end(vs: Any, ctx: Any) -> datetime | None:
    """End of the Encounter a vital-sign set's Observations reference
    (Issue #3959): the end of the ED window for the ED bridge, else the
    discharge time of the CIF encounter :func:`vital_sign_encounter_id` names;
    ``None`` when that encounter has no end (the offsets are left alone)."""
    eid = vital_sign_encounter_id(vs, ctx)
    att = encounter_attribution(ctx)
    imp_id = att.imp_id
    if imp_id is not None and eid == ed_bridge_encounter_id(imp_id):
        window = att.ed_window
        return window[1] if window is not None else None
    record = getattr(ctx, "record", None)
    for enc in record.get("encounters", []) if isinstance(record, dict) else []:
        if str(get_attr_or_key(enc, "encounter_id", "") or "") == eid:
            return _naive_datetime(get_attr_or_key(enc, "discharge_datetime", None))
    return None


def _naive_datetime(value: Any) -> datetime | None:
    """``value`` (a datetime or an ISO string) as a naive datetime, tz dropped."""
    parsed = parse_iso_datetime(value)
    return None if parsed is None else parsed.replace(tzinfo=None)


def _ed_imp_id_of_record(record: Any) -> str | None:
    """The IMP encounter id when the record's primary encounter was admitted
    via the ED (``admit_source == emd``); otherwise ``None``."""
    encounters = record.get("encounters", []) if isinstance(record, dict) else []
    if encounters:
        imp = encounters[0]
        if is_admitted_via_ed(imp):
            raw = get_attr_or_key(imp, "encounter_id") or ""
            if raw:
                return str(raw)
    return None


# Resource types whose own clinical time places them in the ED window.
_TIME_ROUTED_TYPES: frozenset[str] = frozenset(
    {
        "Observation",
        "ServiceRequest",
        "DiagnosticReport",
        "MedicationRequest",
        "MedicationAdministration",
        "Procedure",
        "ImagingStudy",
    }
)
# The imaging report Composition (LOINC 18748-4) is routed by the start of the
# ImagingStudy it describes, not by its own (report-issue) date.
_IMAGING_REPORT_LOINC = "18748-4"
_TZ_TAIL_RE = re.compile(r"(Z|[+-]\d{2}:?\d{2})$")


def _naive_local(value: Any) -> datetime | None:
    """Parse an ISO datetime string to a naive local datetime (the zone
    suffix is dropped: the CIF times are local and so is the window)."""
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        return datetime.fromisoformat(_TZ_TAIL_RE.sub("", value))
    except ValueError:
        return None


def _ed_window_of_record(record: Any, imp_id: str | None) -> tuple[datetime, datetime] | None:
    """``ed_phase_window(admission)`` as ``[start, end)`` of a via-ED admission
    (the bridge Encounter's period); None when not via ED."""
    if imp_id is None:
        return None
    adm = _naive_local(str(get_attr_or_key(record["encounters"][0], "admission_datetime", "") or ""))
    return ed_phase_window(adm) if adm is not None else None


def ed_window_of_record(record: Any) -> tuple[datetime, datetime] | None:
    """The ED window of a record's via-ED admission (None when not via ED), for
    callers that hold the record and not the bundle context (Issue #3958)."""
    return _ed_window_of_record(record, _ed_imp_id_of_record(record))


def is_time_in_ed_window(window: tuple[datetime, datetime] | None, value: Any) -> bool:
    """Whether ``value`` (a datetime or an ISO string) lies in the ED window
    ``[start, end)``; the one predicate that routes a resource to the bridge."""
    at = _naive_datetime(value)
    return window is not None and at is not None and window[0] <= at < window[1]


_DOC_ROUTED_TYPES: frozenset[str] = frozenset({"Composition", "DocumentReference"})


@dataclass(frozen=True)
class EncounterAttribution:
    """The encounter facts of one record the ED routing decides with (Issue #4192).

    ``primary_id`` is the record's primary encounter (``encounters[0]``);
    ``imp_id`` is the same id when that encounter was admitted via the ED,
    else ``None``; ``bridge_id`` is its synthesized ED encounter
    (``ed_bridge_encounter_id``) or ``None``; ``ed_window`` is the ED window
    ``[start, end)`` or ``None``; ``ed_physician_id`` is the ED physician of
    that encounter (``ed_physician_id``, Issue #3874), ``""`` when none is
    recorded or the stay was not admitted via the ED. Built once per record by
    :meth:`of_record`.
    """

    primary_id: str
    imp_id: str | None
    bridge_id: str | None
    ed_window: tuple[datetime, datetime] | None
    ed_physician_id: str = ""

    @classmethod
    def of_record(cls, record: Any) -> EncounterAttribution:
        """Work out, for one patient record, which encounter id an emergency-department (ED) visit is attributed to: the
        primary encounter, the ED impression id, the bridge encounter, the ED time window and the ED physician."""
        encounters = record.get("encounters", []) if isinstance(record, dict) else []
        primary = str(get_attr_or_key(encounters[0], "encounter_id", "") or "") if encounters else ""
        imp_id = _ed_imp_id_of_record(record)
        return cls(
            primary_id=primary,
            imp_id=imp_id,
            bridge_id=ed_bridge_encounter_id(imp_id) if imp_id is not None else None,
            ed_window=_ed_window_of_record(record, imp_id),
            ed_physician_id=(
                str(get_attr_or_key(encounters[0], "ed_physician_id", "") or "") if imp_id is not None else ""
            ),
        )

    def encounter_for(self, resource_type: str, clinical_time: datetime | None, doc_type: str | None) -> str:
        """The CIF encounter id a resource of ``resource_type`` the builders
        attach to the primary encounter ends on after the ED routing: the
        bridge for an ED note or ED triage note (``doc_type`` in
        ``ED_DOC_TYPE_LOINC``) and for a time-routed resource (an imaging
        report, ``doc_type`` 18748-4, by its study's start) whose
        ``clinical_time`` lies in the ED window; else the primary encounter."""
        if self.imp_id is None or self.bridge_id is None:
            return self.primary_id
        if resource_type in _DOC_ROUTED_TYPES and doc_type in ED_DOC_TYPE_LOINC:
            return self.bridge_id
        time_routed = resource_type in _TIME_ROUTED_TYPES or (
            resource_type == "Composition" and doc_type == _IMAGING_REPORT_LOINC
        )
        if time_routed and is_time_in_ed_window(self.ed_window, clinical_time):
            return self.bridge_id
        return self.imp_id


def encounter_attribution(ctx: Any) -> EncounterAttribution:
    """The attribution of ``ctx``'s record: ``ctx.encounter_attribution`` when
    the bundle builder filled it; else built from ``ctx.record`` (and stored
    on a ``BundleContext``, whose declared field it is)."""
    att = getattr(ctx, "encounter_attribution", None)
    if isinstance(att, EncounterAttribution):
        return att
    att = EncounterAttribution.of_record(getattr(ctx, "record", None))
    if hasattr(ctx, "encounter_attribution"):
        ctx.encounter_attribution = att
    return att


def attributed_encounter_id(
    attribution: EncounterAttribution | None,
    encounter_id: str,
    resource_type: str,
    clinical_time: Any,
    doc_type: str | None = None,
) -> str:
    """The CIF encounter id a builder references for a resource it attaches to
    ``encounter_id`` (Issue #4193): ``encounter_id`` itself, unless it is the
    inpatient encounter of a via-ED admission, then
    ``attribution.encounter_for(resource_type, clinical_time, doc_type)``.

    ``clinical_time`` is the resource's own clinical time as the builder emits
    it (an ISO dateTime string, of which a date without a time is no clinical
    time, as for the walker; or a datetime). ``attribution`` None
    (a caller without a bundle context) leaves ``encounter_id`` unchanged.
    Counts ``fhir.ed_attribution.by_builder`` when the answer is the bridge."""
    if attribution is None or attribution.imp_id is None or encounter_id != attribution.imp_id:
        return encounter_id
    at = _naive_local(clinical_time) if isinstance(clinical_time, str) else _naive_datetime(clinical_time)
    routed = attribution.encounter_for(resource_type, at, doc_type)
    count("fhir.ed_attribution.by_builder", when=routed != encounter_id)
    return routed


def attributed_order(
    attribution: EncounterAttribution | None,
    encounter_id: str,
    resource_type: str,
    clinical_time: Any,
    requester_id: str,
) -> tuple[str, str]:
    """``(encounter id, requester Practitioner id)`` of an order (MedicationRequest,
    ServiceRequest) a builder attaches to ``encounter_id`` and that names
    ``requester_id`` as its requester (Issue #4234).

    The encounter is :func:`attributed_encounter_id`'s. An order it puts on the
    ED bridge is requested by the stay's ED physician (the bridge Encounter's
    attender, Issue #3888), not by the inpatient attending the order carries,
    when the stay records an ED physician and the order names a requester;
    otherwise ``requester_id`` is kept. The builder writes the returned id in
    every element that repeats the requester (``MedicationRequest.recorder``,
    the ``ServiceRequest.performer`` fallback)."""
    routed = attributed_encounter_id(attribution, encounter_id, resource_type, clinical_time)
    if attribution is not None and routed != encounter_id and requester_id and attribution.ed_physician_id:
        return routed, attribution.ed_physician_id
    return routed, requester_id


def imaging_study_start(study: Any) -> datetime | None:
    """The start of a CIF imaging study (``started_datetime``, naive), the clinical
    time of the study's imaging-report Composition (Issue #3866)."""
    return _naive_datetime(get_attr_or_key(study, "started_datetime", None))
