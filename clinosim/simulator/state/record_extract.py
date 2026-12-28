"""The extract of a CIF record: the few values of it that the output of the patient's other records reads.

A finished visit does not change when a run goes on, so a resume does not build its record again (Issue #5273). What it
still needs of that record is what the others take from it: the conditions and prescriptions behind the export facts
(``ExportFacts``), and the earlier results, procedures and visits a note mentions. The extract holds those values, and
the ledger keeps it with the record's row.

An extract has the shape of a record with most of it left out, so every function that reads a patient's records reads
their extracts as well, with the same result. A new cross-record reader must find its fields here:
``test_record_extract_5273.py`` compares both on a cohort.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from clinosim.modules.document.narrative._interval_events import PROCEDURE_KEYS
from clinosim.modules.document.narrative._narrative_interpretation_thresholds import notable_lab_rules
from clinosim.modules.document.narrative._outpatient_results import outpatient_results
from clinosim.modules.observation.engine import canonical_lab_name

_RECORD_VALUES = ("code_status", "airway_declined", "deceased")
_PATIENT_VALUES = ("patient_id", "date_of_birth", "age", "date_of_death")
_ENCOUNTER_VALUES = (
    "encounter_id",
    "encounter_type",
    "admission_datetime",
    "discharge_datetime",
    "admit_source",
    "admit_source_encounter_id",
    "attending_physician_id",
)
_PERIOD_VALUES = ("state_type", "outcome", "end_date")
_EVENT_VALUES = ("visit_type", "visit_condition_id")
_DIAGNOSIS_VALUES = ("discharge_diagnosis_code", "admission_diagnosis_code")
# Besides the keys of an interval event, what the operative note names an earlier operation by.
_PROCEDURE_VALUES = (*PROCEDURE_KEYS, "procedure_id", "implants_used")
_LAB_VALUES = ("lab_name", "value", "unit", "result_datetime")
_ITEM_VALUES = ("drug_name", "course", "duration_days")


@lru_cache(maxsize=1)
def _cited_labs() -> frozenset[str]:
    """The canonical names, in lower case, of the results a later note may cite."""
    return frozenset(
        {a.lower() for a in outpatient_results().prior_lab_analytes} | {notable_lab_rules().aki.analyte.lower()}
    )


def _pick(source: dict[str, Any] | None, names: tuple[str, ...]) -> dict[str, Any]:
    """The ``names`` of ``source`` that say something; a number 0 does."""
    found = {n: (source or {}).get(n) for n in names}
    return {n: v for n, v in found.items() if v is not None and v is not False and v != "" and v != []}


def record_extract(record: dict[str, Any]) -> dict[str, Any]:
    """The extract of ``record``, a CIF record as its file holds it (see the module docstring)."""
    patient = record.get("patient") or {}
    out: dict[str, Any] = {
        **_pick(record, _RECORD_VALUES),
        "patient": {
            **_pick(patient, _PATIENT_VALUES),
            "name": _pick(patient.get("name"), ("display_name",)),
            "contact": _pick(patient.get("contact"), ("emergency_contact_name",)),
            "chronic_conditions": [
                c if isinstance(c, str) else _pick(c, ("code",)) for c in patient.get("chronic_conditions") or []
            ],
            "state_periods": [
                _pick(p, _PERIOD_VALUES)
                for p in patient.get("state_periods") or []
                if p.get("state_type") == "pregnancy" and p.get("outcome") == "delivered"
            ],
        },
        "encounters": [_pick(e, _ENCOUNTER_VALUES) for e in record.get("encounters") or []],
        "condition_event": _pick(record.get("condition_event"), _EVENT_VALUES),
        "clinical_diagnosis": _pick(record.get("clinical_diagnosis"), _DIAGNOSIS_VALUES),
        "procedures": [_pick(p, _PROCEDURE_VALUES) for p in record.get("procedures") or []],
        "lab_results": [
            _pick(lab, _LAB_VALUES)
            for lab in record.get("lab_results") or []
            if canonical_lab_name(str(lab.get("lab_name") or "")).lower() in _cited_labs()
        ],
    }
    own = {str(e.get("encounter_id") or "") for e in record.get("encounters") or []}
    given_at = {str(i.get("encounter_id") or "") for i in record.get("immunizations") or []}
    out["immunizations"] = [{"encounter_id": e} for e in sorted(own & given_at) if e]
    authored = max((str(d.get("authored_datetime") or "") for d in record.get("documents") or []), default="")
    if authored:
        out["documents"] = [{"authored_datetime": authored}]
    if record.get("family_history"):
        out["family_history"] = True
    prescription = record.get("discharge_prescription")
    if prescription is not None:
        items = [_pick(i, _ITEM_VALUES) for i in prescription.get("items") or [] if isinstance(i, dict)]
        out["discharge_prescription"] = {**_pick(prescription, ("issue_date",)), "items": items}
    return out
