"""The FHIR adapter of the record invariants (Issue #4043): FHIR resources in the record shape.

The invariants of this package read one record in the shape of a structural CIF
record (``cif.RecordView``). This module builds that shape from the exported
FHIR R4 NDJSON (``fhir_r4/<ResourceType>.ndjson``), one record per Patient, so
every rule is written once and runs on both layers. The record holds what FHIR
states, never what the CIF says:

* ``encounters`` - every Encounter with its own ``period``. The ED bridge
  Encounter of a stay admitted through the ED and the inpatient Encounter are
  two windows (the CIF window of such a stay covers both); no ``admit_source``
  is set, so no ED phase is added. An Encounter without ``period.end`` was open
  at the snapshot (or ended with the death), as in the CIF.
* ``orders`` - a ServiceRequest (``authoredOn``; type ``lab`` / ``imaging`` from
  its category, else ``service``; ``revoked`` = cancelled; the analyte is every
  code of its result Observation, else of the request; a lab request's ``result`` is its earliest-issued laboratory
  Observation outside a culture report; its panel is the code of a report whose
  results carry two or more codes) and a MedicationRequest
  (``authoredOn``; drug = ``medicationCodeableConcept.text``; status = its
  ``status``, on JP output the status its note states, the eCS profile fixing
  ``status`` to ``completed``; end = the stated
  ``boundsPeriod.end``, else ``dispenseRequest.validityPeriod.end``; a
  ``boundsPeriod.start`` later than ``authoredOn`` is ``administration_start``; a
  ``-STOP-`` key is a stop marker; ``timing.repeat.count == 1`` is a one-time
  dose; ``priorPrescription`` is the order it replaces).
* ``medication_administrations`` - the time is ``effectiveDateTime`` or the start
  of ``effectivePeriod``; the Encounter is the dose's own ``context``.
* ``vital_signs`` (Observations of category ``vital-signs``) and
  ``observations`` (every other Observation that names an Encounter), each with
  its own Encounter; ``documents`` (DocumentReference, Composition,
  ClinicalImpression; the Composition of an imaging report is of task type
  ``imaging_report``); ``procedures``; ``microbiology`` (a DiagnosticReport of
  category ``MB``: collected = its Specimen, reported = ``issued``); imaging
  (an ImagingStudy, its request and the ``issued`` time and Encounter of the
  report that names it; the time is ``report.issued_datetime``, where CIF
  stores it).
* ``reports`` - every DiagnosticReport: its Encounter, ``effectiveDateTime``,
  ``issued``, the requests of ``basedOn`` and the Observations of ``result``
  with their Encounter, times and specimen collection times.

Ids are the structural keys FHIR carries (the ``urn:clinosim:identifier:*-key``
identifier, else the resource id), so a FHIR violation names the same order,
dose or encounter as its CIF counterpart. Times keep their local clock (the
zone suffix is dropped, as ``cif.parse_time`` does).
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from clinosim.locale.loader import load_narrative_labels
from clinosim.modules._shared import MED_STOP_ORDER_ID_MARKER
from clinosim.modules.output.fhir_r4.post_process.populate import _effective_status_note
from tests.invariants.cif import NEWBORN_SCREEN_KIND, STOP_MARKER_PREFIX, parse_time

FHIR_SUBDIR = "fhir_r4"
KEY_SYSTEM_PREFIX = "urn:clinosim:identifier:"
"""Identifier systems that carry the structural (CIF) key of a resource."""
NEWBORN_SCREEN_REQUEST_KEY_SYSTEM = f"{KEY_SYSTEM_PREFIX}newborn-metabolic-screen-sr-key"
"""The key system of the newborn metabolic screen request (``newborn/fhir_emit.py``)."""

ENCOUNTER_TYPES = {
    "IMP": "inpatient",
    "ACUTE": "inpatient",
    "NONAC": "inpatient",
    "EMER": "emergency",
    "AMB": "outpatient",
}
"""``Encounter.class.code`` (v3 ActCode) -> the CIF encounter type."""

LAB_CATEGORIES = frozenset({"LAB", "108252007"})
IMAGING_CATEGORIES = frozenset({"RAD", "394914008", "363679005"})
MICROBIOLOGY_CATEGORIES = frozenset({"MB", "LP7819-8"})
CANCELLED_STATUSES = frozenset({"revoked", "cancelled", "entered-in-error"})
IMAGING_REPORT_COMPOSITION_TYPE = "18748-4"
"""LOINC ``Composition.type`` of the imaging report document (``fhir_r4/documents/imaging_report.py``): the
document form of an imaging study's report, dated at the report time, of task type ``imaging_report``."""

Resources = Mapping[str, Iterable[dict[str, Any]]]


def key_of(resource: Mapping[str, Any]) -> str:
    """The structural key of ``resource`` (its ``urn:clinosim:identifier:*`` value), else its id."""
    identifiers = resource.get("identifier") or []
    if isinstance(identifiers, dict):
        identifiers = [identifiers]
    for ident in identifiers:
        if str(ident.get("system") or "").startswith(KEY_SYSTEM_PREFIX) and ident.get("value"):
            return str(ident["value"])
    return str(resource.get("id") or "")


def ref_id(ref: Any) -> str:
    """``{"reference": "Type/id"}`` -> ``id``."""
    text = str((ref or {}).get("reference") or "") if isinstance(ref, dict) else ""
    return text.rsplit("/", 1)[-1]


def category_codes(resource: Mapping[str, Any]) -> set[str]:
    cats = resource.get("category") or []
    if isinstance(cats, dict):
        cats = [cats]
    return {str(c.get("code") or "") for cat in cats for c in cat.get("coding") or []}


def _code(concept: Mapping[str, Any] | None) -> str:
    codings = (concept or {}).get("coding") or []
    return str(codings[0].get("code") or "") if codings else str((concept or {}).get("text") or "")


def _analyte(concept: Mapping[str, Any] | None) -> str:
    """The analyte a concept names: every code of its codings, else its text. A JP request
    names a JLAC10 analyte code that results the CIF tells apart share (PT and PT-INR are
    both 2B030); the codings of the result Observation (JLAC10 and LOINC) tell them apart."""
    codes = sorted({str(c.get("code") or "") for c in (concept or {}).get("coding") or []} - {""})
    return "+".join(codes) or str((concept or {}).get("text") or "")


_ADI_PROFILE = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-adi-documentreference"


def _is_adi(resource: Mapping[str, Any]) -> bool:
    return _ADI_PROFILE in ((resource.get("meta") or {}).get("profile") or [])


def _patient_of(resource: Mapping[str, Any]) -> str:
    if resource.get("resourceType") == "Patient":
        return str(resource.get("id") or "")
    return ref_id(resource.get("subject") or resource.get("patient"))


def _encounter_ref(resource: Mapping[str, Any]) -> str:
    if resource.get("resourceType") == "MedicationAdministration":
        return ref_id(resource.get("context"))
    if resource.get("resourceType") == "DocumentReference":
        encs = (resource.get("context") or {}).get("encounter") or []
        return ref_id(encs[0]) if encs else ""
    return ref_id(resource.get("encounter"))


class _Index:
    """Every resource by type and id, and the structural key of every Encounter."""

    def __init__(self, resources: Resources) -> None:
        self.by_type: dict[str, list[dict[str, Any]]] = {t: list(rs) for t, rs in resources.items()}
        self.by_id: dict[tuple[str, str], dict[str, Any]] = {
            (t, str(r.get("id") or "")): r for t, rs in self.by_type.items() for r in rs
        }
        self.encounter_key = {str(e.get("id") or ""): key_of(e) for e in self.by_type.get("Encounter", [])}

    def get(self, resource_type: str, ref: Any) -> dict[str, Any] | None:
        return self.by_id.get((resource_type, ref_id(ref)))

    def encounter(self, resource: Mapping[str, Any]) -> str:
        """The structural key of the Encounter ``resource`` references ("" when none)."""
        rid = _encounter_ref(resource)
        return self.encounter_key.get(rid, rid)

    def key(self, resource_type: str, ref: Any) -> str:
        target = self.get(resource_type, ref)
        return key_of(target) if target is not None else ref_id(ref)


def _service_order_type(sr: Mapping[str, Any]) -> str:
    cats = category_codes(sr)
    if cats & LAB_CATEGORIES:
        return "lab"
    if cats & IMAGING_CATEGORIES:
        return "imaging"
    return "service"


def _lab_panels(idx: _Index) -> dict[str, str]:
    """ServiceRequest id -> the code of the panel report holding its result: a
    DiagnosticReport whose results have two or more codes is a panel; a request
    whose report has one code is stand-alone (absent here)."""
    panels: dict[str, str] = {}
    for dr in idx.by_type.get("DiagnosticReport", []):
        observations = [o for o in (idx.get("Observation", r) for r in dr.get("result") or []) if o is not None]
        if len({_analyte(o.get("code")) for o in observations}) < 2:
            continue
        for obs in observations:
            for based_on in obs.get("basedOn") or []:
                # A Japanese laboratory report carries one code whatever its panel (JP_DocumentCodes_CS 11502-2), and
                # one report can hold the results of two panel orders; the panel is told by the order's own text
                # (Issue #4981).
                order = idx.get("ServiceRequest", based_on) or {}
                panels.setdefault(
                    ref_id(based_on), f"{_code(dr.get('code'))}|{(order.get('code') or {}).get('text') or ''}"
                )
    return panels


def _culture_observations(idx: _Index) -> set[str]:
    """Ids of the Observations a microbiology report holds (a culture is not a lab result)."""
    return {
        ref_id(ref)
        for dr in idx.by_type.get("DiagnosticReport", [])
        if _report_kind(dr) == "microbiology"
        for ref in dr.get("result") or []
    }


def _lab_results(idx: _Index) -> dict[str, dict[str, Any]]:
    """ServiceRequest id -> the CIF-shaped result of its earliest-issued laboratory Observation
    (the Observations of a culture report excepted: they are the culture's ``microbiology`` entry)."""
    cultures = _culture_observations(idx)
    earliest: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for obs in idx.by_type.get("Observation", []):
        issued = parse_time(obs.get("issued"))
        if "laboratory" not in category_codes(obs) or issued is None or obs.get("id") in cultures:
            continue
        for based_on in obs.get("basedOn") or []:
            sid = ref_id(based_on)
            if sid not in earliest or issued < earliest[sid][0]:
                earliest[sid] = (issued, obs)
    return {
        sid: {
            "result_datetime": obs["issued"],
            "lab_name": _analyte(obs.get("code")),
            "encounter_id": idx.encounter(obs),
        }
        for sid, (_, obs) in earliest.items()
    }


def _is_newborn_screen_request(sr: Mapping[str, Any]) -> bool:
    """The ServiceRequest of the newborn metabolic screen (its own structural key system)."""
    return any(
        ident.get("system") == NEWBORN_SCREEN_REQUEST_KEY_SYSTEM
        for ident in ([sr["identifier"]] if isinstance(sr.get("identifier"), dict) else sr.get("identifier") or [])
    )


def _service_orders(idx: _Index) -> dict[str, dict[str, Any]]:
    """ServiceRequest id -> its CIF-shaped order."""
    panels, results = _lab_panels(idx), _lab_results(idx)
    orders: dict[str, dict[str, Any]] = {}
    for sr in idx.by_type.get("ServiceRequest", []):
        sid = str(sr.get("id") or "")
        order_type = _service_order_type(sr)
        result = results.get(sid) if order_type == "lab" else None
        orders[sid] = {
            "order_id": key_of(sr),
            "encounter_id": idx.encounter(sr),
            "order_type": order_type,
            "display_name": result["lab_name"] if result else _analyte(sr.get("code")),
            "ordered_datetime": sr.get("authoredOn"),
            "status": "cancelled" if sr.get("status") in CANCELLED_STATUSES else str(sr.get("status") or ""),
            "result": result,
            "panel_key": panels.get(sid, ""),
            "result_kind": NEWBORN_SCREEN_KIND if _is_newborn_screen_request(sr) else "",
        }
    return orders


def medication_request_status(mr: Mapping[str, Any]) -> str:
    """The status a MedicationRequest states: its ``status``, or, on JP output,
    where the JP-CLINS eCS profile fixes it to ``completed``, the status its note
    states (``_effective_status_note``, Issues #778 / #3130 / #4083)."""
    notes = {str(n.get("text") or "") for n in mr.get("note") or [] if isinstance(n, Mapping)}
    stated = next(
        (s for s in load_narrative_labels()["medication_request_status"] if _effective_status_note(s) in notes),
        str(mr.get("status") or ""),
    )
    return "cancelled" if stated in CANCELLED_STATUSES else stated


_DISCHARGE_CATEGORY_CODES = frozenset({"discharge", "DCG"})


def _repeat(mr: Mapping[str, Any]) -> dict[str, Any]:
    dosages = mr.get("dosageInstruction") or [{}]
    return dict(((dosages[0] or {}).get("timing") or {}).get("repeat") or {})


def _regimen(mr: Mapping[str, Any]) -> list[Any] | None:
    """The regimen the first dosage states (dose or rate, route, timing), compared
    between requests of one export only (Issue #4339); None without a stated dose
    and for a discharge prescription (the CIF keeps it apart from the stay's orders): category
    ``discharge`` in the US export, ``DCG`` (退院処方) of the JP medication category code system
    in the Japanese one (Issue #5065: a home medication never given ends at the discharge, where
    the discharge prescription that continues it starts)."""
    if _DISCHARGE_CATEGORY_CODES & {_code(c) for c in mr.get("category") or [] if isinstance(c, Mapping)}:
        return None
    dosage = (mr.get("dosageInstruction") or [{}])[0] or {}
    rate = (dosage.get("doseAndRate") or [{}])[0] or {}
    dose = rate.get("doseQuantity") or rate.get("rateQuantity")
    if not isinstance(dose, Mapping) or dose.get("value") is None:
        return None
    timing = dosage.get("timing") or {}
    repeat = timing.get("repeat") or {}
    return [
        dose.get("value"),
        str(dose.get("unit") or dose.get("code") or "").lower(),
        _code(dosage.get("route")),
        _code(timing.get("code")),
        [repeat.get(k) for k in ("frequency", "period", "periodUnit")],
    ]


def _medication_order(idx: _Index, mr: Mapping[str, Any]) -> dict[str, Any]:
    key = key_of(mr)
    drug = str((mr.get("medicationCodeableConcept") or {}).get("text") or _code(mr.get("medicationCodeableConcept")))
    repeat = _repeat(mr)
    bounds = repeat.get("boundsPeriod") or {}
    validity = (mr.get("dispenseRequest") or {}).get("validityPeriod") or {}
    authored = parse_time(mr.get("authoredOn"))
    start = parse_time(bounds.get("start"))
    prior = mr.get("priorPrescription")
    return {
        "order_id": key,
        "encounter_id": idx.encounter(mr),
        "order_type": "medication",
        "display_name": f"{STOP_MARKER_PREFIX} {drug}" if MED_STOP_ORDER_ID_MARKER in key else drug,
        "drug_id": drug.lower(),
        "ordered_datetime": mr.get("authoredOn"),
        "administration_start": bounds.get("start") if start and authored and start > authored else None,
        "end_datetime": bounds.get("end") or validity.get("end"),
        "status": medication_request_status(mr),
        "single_dose": repeat.get("count") == 1,
        "regimen": _regimen(mr),
        "prior_order_id": idx.key("MedicationRequest", prior) if prior else "",
        "result": None,
        "panel_key": "",
    }


def _administration(idx: _Index, ma: Mapping[str, Any]) -> dict[str, Any]:
    at = ma.get("effectiveDateTime") or (ma.get("effectivePeriod") or {}).get("start")
    return {
        "order_id": idx.key("MedicationRequest", ma.get("request")),
        "actual_datetime": at,
        "scheduled_datetime": at,
        "status": str(ma.get("status") or ""),
        "encounter_id": idx.encounter(ma),
    }


def _specimen_times(idx: _Index, refs: Any) -> list[str]:
    if isinstance(refs, dict):
        refs = [refs]
    times = []
    for ref in refs or []:
        spec = idx.get("Specimen", ref)
        collected = ((spec or {}).get("collection") or {}).get("collectedDateTime")
        if collected:
            times.append(str(collected))
    return times


def _report_kind(dr: Mapping[str, Any]) -> str:
    cats = category_codes(dr)
    if cats & MICROBIOLOGY_CATEGORIES:
        return "microbiology"
    if dr.get("imagingStudy") or cats & IMAGING_CATEGORIES:
        return "imaging"
    return "lab"


def _report(idx: _Index, dr: Mapping[str, Any]) -> dict[str, Any]:
    results = []
    for ref in dr.get("result") or []:
        obs = idx.get("Observation", ref)
        if obs is None:
            continue
        results.append(
            {
                "result_id": key_of(obs),
                "encounter_id": idx.encounter(obs),
                "effective_datetime": obs.get("effectiveDateTime"),
                "issued_datetime": obs.get("issued"),
                "specimen_collected": _specimen_times(idx, obs.get("specimen")),
            }
        )
    return {
        "report_id": key_of(dr),
        "kind": _report_kind(dr),
        "encounter_id": idx.encounter(dr),
        "effective_datetime": dr.get("effectiveDateTime"),
        "issued_datetime": dr.get("issued"),
        "order_ids": [idx.key("ServiceRequest", b) for b in dr.get("basedOn") or []],
        "results": results,
    }


def _document(idx: _Index, resource: Mapping[str, Any]) -> dict[str, Any]:
    rtype = resource.get("resourceType")
    if rtype == "ClinicalImpression":
        task_type, at = "clinical_impression", resource.get("effectiveDateTime")
    elif rtype == "Composition" and _code(resource.get("type")) == IMAGING_REPORT_COMPOSITION_TYPE:
        task_type, at = "imaging_report", resource.get("date")
    elif rtype == "Composition":
        task_type, at = f"composition.{_code(resource.get('type'))}", resource.get("date")
    else:
        task_type, at = _code(resource.get("type")), resource.get("date")
    return {
        "document_id": key_of(resource),
        "task_type": task_type,
        "encounter_id": idx.encounter(resource),
        "authored_datetime": at,
    }


def _procedure(idx: _Index, proc: Mapping[str, Any]) -> dict[str, Any]:
    period = proc.get("performedPeriod") or {}
    return {
        "procedure_id": key_of(proc),
        "encounter_id": idx.encounter(proc),
        "start_datetime": period.get("start") or proc.get("performedDateTime"),
        "end_datetime": period.get("end"),
    }


def _encounter(enc: Mapping[str, Any]) -> dict[str, Any]:
    period = enc.get("period") or {}
    cls = str((enc.get("class") or {}).get("code") or "")
    return {
        "encounter_id": key_of(enc),
        "encounter_type": ENCOUNTER_TYPES.get(cls, cls.lower()),
        "admission_datetime": period.get("start"),
        "discharge_datetime": period.get("end"),
        # Issue #4343: the ward / ICU periods of a stay (cif._icu_items).
        "class_history": [
            {"class": str((h.get("class") or {}).get("code") or ""), "start": (h.get("period") or {}).get("start")}
            for h in enc.get("classHistory") or []
        ],
    }


def _empty_record(patient: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "patient": {"patient_id": key_of(patient), "death_datetime": patient.get("deceasedDateTime")},
        "encounters": [],
        "orders": [],
        "medication_administrations": [],
        "vital_signs": [],
        "observations": [],
        "documents": [],
        "procedures": [],
        "microbiology": [],
        "rehab_sessions": [],
        "reports": [],
        "extensions": {"imaging": []},
    }


def records_from_resources(resources: Resources) -> list[dict[str, Any]]:
    """One record per Patient of ``resources`` (resource type -> resources), sorted by patient key."""
    idx = _Index(resources)
    records: dict[str, dict[str, Any]] = {
        str(p.get("id") or ""): _empty_record(p) for p in idx.by_type.get("Patient", [])
    }

    def record_of(resource: Mapping[str, Any]) -> dict[str, Any] | None:
        return records.get(_patient_of(resource))

    def add(section: str, resource: Mapping[str, Any], item: dict[str, Any]) -> None:
        if (rec := record_of(resource)) is not None:
            rec[section].append(item)

    for enc in idx.by_type.get("Encounter", []):
        add("encounters", enc, _encounter(enc))
    service_orders = _service_orders(idx)
    for sr in idx.by_type.get("ServiceRequest", []):
        add("orders", sr, service_orders[str(sr.get("id") or "")])
    for mr in idx.by_type.get("MedicationRequest", []):
        add("orders", mr, _medication_order(idx, mr))
    for ma in idx.by_type.get("MedicationAdministration", []):
        add("medication_administrations", ma, _administration(idx, ma))
    for obs in idx.by_type.get("Observation", []):
        eid = idx.encounter(obs)
        if "vital-signs" in category_codes(obs):
            add("vital_signs", obs, {"recorded_datetime": obs.get("effectiveDateTime"), "encounter_id": eid})
        elif eid:
            category = sorted(category_codes(obs) or {"unknown"})[0]
            item = {"observation_id": key_of(obs), "category": category, "encounter_id": eid}
            add("observations", obs, {**item, "effective_datetime": obs.get("effectiveDateTime")})
    for rtype in ("DocumentReference", "Composition", "ClinicalImpression"):
        for doc in idx.by_type.get(rtype, []):
            # An advance directive is a document the patient brought from before the first contact, so it is
            # not a timed item of a stay. Only ADI DocumentReferences without an Encounter are skipped; every
            # other DocumentReference stays checked.
            if rtype == "DocumentReference" and not _encounter_ref(doc) and _is_adi(doc):
                continue
            add("documents", doc, _document(idx, doc))
    for proc in idx.by_type.get("Procedure", []):
        add("procedures", proc, _procedure(idx, proc))
    study_reports: dict[str, dict[str, Any]] = {}
    for dr in idx.by_type.get("DiagnosticReport", []):
        add("reports", dr, _report(idx, dr))
        for ref in dr.get("imagingStudy") or []:
            study_reports.setdefault(ref_id(ref), dr)
        if _report_kind(dr) == "microbiology":
            collected = _specimen_times(idx, dr.get("specimen"))
            item = {"test_loinc": _code(dr.get("code")), "encounter_id": idx.encounter(dr)}
            item["collected_datetime"] = collected[0] if collected else dr.get("effectiveDateTime")
            add("microbiology", dr, {**item, "reported_datetime": dr.get("issued")})
    for study in idx.by_type.get("ImagingStudy", []):
        report = study_reports.get(str(study.get("id") or "")) or {}
        based_on = study.get("basedOn") or []
        if (rec := record_of(study)) is not None:
            rec["extensions"]["imaging"].append(
                {
                    "study_id": key_of(study),
                    "encounter_id": idx.encounter(study),
                    "order_id": idx.key("ServiceRequest", based_on[0]) if based_on else "",
                    "started_datetime": study.get("started"),
                    "report": {"issued_datetime": report.get("issued")} if report else None,
                    "report_encounter_id": idx.encounter(report) if report else "",
                }
            )
    return [records[k] for k in sorted(records, key=lambda pid: records[pid]["patient"]["patient_id"])]


def read_resources(fhir_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Every resource of the NDJSON files of ``fhir_dir``, by resource type."""
    resources: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for path in sorted(fhir_dir.glob("*.ndjson")):
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    resource = json.loads(line)
                    resources[str(resource.get("resourceType") or path.stem)].append(resource)
    return dict(resources)


def read_fhir(fhir_dir: Path) -> list[dict[str, Any]]:
    """One record per Patient of the FHIR NDJSON export ``fhir_dir``."""
    return records_from_resources(read_resources(fhir_dir))


# --- sample resources for the unit tests of the invariants ------------------------

ED_ENC = "ENC-1-ED"
IMP_ENC = "ENC-1"


def find(resources: Mapping[str, list[dict[str, Any]]], resource_type: str, rid: str) -> dict[str, Any]:
    """The resource ``rid`` of ``resource_type`` in ``resources`` (to edit in a test)."""
    return next(r for r in resources[resource_type] if r.get("id") == rid)


def _key(kind: str, value: str) -> list[dict[str, str]]:
    return [{"system": f"{KEY_SYSTEM_PREFIX}{kind}-key", "value": value}]


def _ref(resource_type: str, rid: str) -> dict[str, str]:
    return {"reference": f"{resource_type}/{rid}"}


def _cat(code: str) -> list[dict[str, Any]]:
    return [{"coding": [{"code": code}]}]


def _loinc(code: str) -> dict[str, Any]:
    return {"coding": [{"system": "http://loinc.org", "code": code}]}


def sample_resources() -> dict[str, list[dict[str, Any]]]:
    """A clean four-day stay admitted through the ED, as exported FHIR resources (no invariant fires).

    ED bridge ``enc-ed`` 06:30-10:00 on 1 August 2025, inpatient ``enc-imp`` 10:00
    to 5 August 11:00; a CRP draw at 11:00 (request ``L1``, specimen,
    observation issued 12:00, report), ceftriaxone ordered 11:30 (``M1``, stated
    period to 4 August 11:30) and given at 12:00, a vital sign at 10:30, a note
    at 10:00, a procedure, a chest X-ray on 2 August (request 10:00, study 10:30,
    report 11:30) and a blood culture collected 2 August 09:00, reported 3 August.
    """
    pt, imp = _ref("Patient", "pt-1"), _ref("Encounter", "enc-imp")
    day1, day2 = "2025-08-01T", "2025-08-02T"
    return {
        "Patient": [{"resourceType": "Patient", "id": "pt-1", "identifier": [{"value": "P-1"}]}],
        "Encounter": [
            {
                "resourceType": "Encounter",
                "id": "enc-ed",
                "identifier": _key("encounter", ED_ENC),
                "status": "finished",
                "class": {"code": "EMER"},
                "subject": pt,
                "period": {"start": f"{day1}06:30:00Z", "end": f"{day1}10:00:00Z"},
            },
            {
                "resourceType": "Encounter",
                "id": "enc-imp",
                "identifier": _key("encounter", IMP_ENC),
                "status": "finished",
                "class": {"code": "IMP"},
                "subject": pt,
                "period": {"start": f"{day1}10:00:00Z", "end": "2025-08-05T11:00:00Z"},
                "partOf": _ref("Encounter", "enc-ed"),
            },
        ],
        "ServiceRequest": [
            {
                "resourceType": "ServiceRequest",
                "id": "sr-1",
                "identifier": _key("service-request", "L1"),
                "status": "completed",
                "category": _cat("LAB"),
                "code": _loinc("1988-5"),
                "subject": pt,
                "encounter": imp,
                "authoredOn": f"{day1}11:00:00Z",
            },
            {
                "resourceType": "ServiceRequest",
                "id": "sr-img",
                "identifier": _key("service-request", "I1"),
                "status": "completed",
                "category": _cat("394914008"),
                "code": _loinc("36643-5"),
                "subject": pt,
                "encounter": imp,
                "authoredOn": f"{day2}10:00:00Z",
            },
        ],
        "Specimen": [
            {"resourceType": "Specimen", "id": "spec-1", "collection": {"collectedDateTime": f"{day1}11:00:00Z"}},
            {"resourceType": "Specimen", "id": "spec-mb", "collection": {"collectedDateTime": f"{day2}09:00:00Z"}},
        ],
        "Observation": [
            {
                "resourceType": "Observation",
                "id": "lab-1",
                "identifier": _key("lab-observation", "ENC-1-0001"),
                "category": _cat("laboratory"),
                "code": _loinc("1988-5"),
                "subject": pt,
                "encounter": imp,
                "effectiveDateTime": f"{day1}11:00:00Z",
                "issued": f"{day1}12:00:00Z",
                "basedOn": [_ref("ServiceRequest", "sr-1")],
                "specimen": _ref("Specimen", "spec-1"),
            },
            {
                "resourceType": "Observation",
                "id": "vs-1",
                "identifier": _key("vital-sign-observation", "ENC-1-VS-0001"),
                "category": _cat("vital-signs"),
                "code": _loinc("8867-4"),
                "subject": pt,
                "encounter": imp,
                "effectiveDateTime": f"{day1}10:30:00Z",
            },
            {
                "resourceType": "Observation",
                "id": "mb-1",
                "identifier": _key("mb-organism-observation", "ENC-1-MB-0"),
                "category": _cat("laboratory"),
                "code": _loinc("600-7"),
                "subject": pt,
                "encounter": imp,
                "effectiveDateTime": f"{day2}09:00:00Z",
                "issued": "2025-08-03T09:00:00Z",
                "specimen": _ref("Specimen", "spec-mb"),
            },
        ],
        "DiagnosticReport": [
            {
                "resourceType": "DiagnosticReport",
                "id": "dr-lab",
                "identifier": _key("lab-order-diagnostic-report", "L1"),
                "category": _cat("LAB"),
                "code": _loinc("1988-5"),
                "subject": pt,
                "encounter": imp,
                "effectiveDateTime": f"{day1}11:00:00Z",
                "issued": f"{day1}12:00:00Z",
                "result": [_ref("Observation", "lab-1")],
                "basedOn": [_ref("ServiceRequest", "sr-1")],
            },
            {
                "resourceType": "DiagnosticReport",
                "id": "dr-img",
                "identifier": _key("radiology-diagnostic-report", "S1"),
                "category": _cat("RAD"),
                "code": _loinc("36643-5"),
                "subject": pt,
                "encounter": imp,
                "effectiveDateTime": f"{day2}10:30:00Z",
                "issued": f"{day2}11:30:00Z",
                "basedOn": [_ref("ServiceRequest", "sr-img")],
                "imagingStudy": [_ref("ImagingStudy", "img-1")],
            },
            {
                "resourceType": "DiagnosticReport",
                "id": "dr-mb",
                "identifier": _key("microbiology-diagnostic-report", "MB-1"),
                "category": _cat("MB"),
                "code": _loinc("600-7"),
                "subject": pt,
                "encounter": imp,
                "effectiveDateTime": f"{day2}09:00:00Z",
                "issued": "2025-08-03T09:00:00Z",
                "result": [_ref("Observation", "mb-1")],
                "specimen": [_ref("Specimen", "spec-mb")],
            },
        ],
        "ImagingStudy": [
            {
                "resourceType": "ImagingStudy",
                "id": "img-1",
                "identifier": _key("imaging-study", "S1"),
                "subject": pt,
                "encounter": imp,
                "basedOn": [_ref("ServiceRequest", "sr-img")],
                "started": f"{day2}10:30:00Z",
            }
        ],
        "MedicationRequest": [
            {
                "resourceType": "MedicationRequest",
                "id": "mr-1",
                "identifier": _key("medication-request", "M1"),
                "status": "completed",
                "medicationCodeableConcept": {"text": "Ceftriaxone"},
                "subject": pt,
                "encounter": imp,
                "authoredOn": f"{day1}11:30:00Z",
                "dosageInstruction": [
                    {
                        "timing": {
                            "repeat": {
                                "frequency": 1,
                                "period": 24,
                                "periodUnit": "h",
                                "boundsPeriod": {"start": f"{day1}11:30:00Z", "end": "2025-08-04T11:30:00Z"},
                            }
                        }
                    }
                ],
                "dispenseRequest": {"validityPeriod": {"start": f"{day1}11:30:00Z", "end": "2025-08-04T11:30:00Z"}},
            }
        ],
        "MedicationAdministration": [
            {
                "resourceType": "MedicationAdministration",
                "id": "ma-1",
                "identifier": _key("medication-administration", "ENC-1-00001"),
                "status": "completed",
                "subject": pt,
                "context": imp,
                "request": _ref("MedicationRequest", "mr-1"),
                "effectiveDateTime": f"{day1}12:00:00Z",
            }
        ],
        "DocumentReference": [
            {
                "resourceType": "DocumentReference",
                "id": "doc-1",
                "identifier": _key("document-reference", "ENC-1-01"),
                "type": _loinc("11506-3"),
                "subject": pt,
                "date": f"{day1}10:00:00Z",
                "context": {"encounter": [imp]},
            }
        ],
        "Procedure": [
            {
                "resourceType": "Procedure",
                "id": "proc-1",
                "identifier": _key("procedure", "ENC-1-PROC-1"),
                "subject": pt,
                "encounter": imp,
                "performedPeriod": {"start": f"{day2}09:00:00Z", "end": f"{day2}09:30:00Z"},
            }
        ],
    }
