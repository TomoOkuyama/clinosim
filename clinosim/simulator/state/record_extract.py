"""The extract of a CIF record: the few values of it that the output of the patient's other records reads.

A finished visit does not change when a run goes on, so a resume does not build its record again (Issue #5273). What it
still needs of that record is what the others take from it: the conditions and prescriptions behind the export facts
(``ExportFacts``), and the earlier results, procedures and visits a note mentions (``cited_part``). The extract holds
those values, and the ledger keeps it with the record's row.

An extract has the shape of a record with most of it left out, so every function that reads a patient's records reads
their extracts as well, with the same result. A new cross-record reader must find its fields here:
``test_record_extract_5273.py`` compares both on a cohort.
"""

from __future__ import annotations

from typing import Any

from clinosim.modules.document.narrative.earlier_records import cited_part, stated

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
_ITEM_VALUES = ("drug_name", "course", "duration_days")


def record_extract(record: dict[str, Any]) -> dict[str, Any]:
    """The extract of ``record``, a CIF record as its file holds it (see the module docstring)."""
    patient = record.get("patient") or {}
    out: dict[str, Any] = {
        **stated(record, _RECORD_VALUES),
        "patient": {
            **stated(patient, _PATIENT_VALUES),
            "name": stated(patient.get("name"), ("display_name",)),
            "contact": stated(patient.get("contact"), ("emergency_contact_name",)),
            "chronic_conditions": [
                c if isinstance(c, str) else stated(c, ("code",)) for c in patient.get("chronic_conditions") or []
            ],
            "state_periods": [
                stated(p, _PERIOD_VALUES)
                for p in patient.get("state_periods") or []
                if p.get("state_type") == "pregnancy" and p.get("outcome") == "delivered"
            ],
        },
        "encounters": [stated(e, _ENCOUNTER_VALUES) for e in record.get("encounters") or []],
        **cited_part(record),
    }
    authored = max((str(d.get("authored_datetime") or "") for d in record.get("documents") or []), default="")
    if authored:
        out["documents"] = [{"authored_datetime": authored}]
    if record.get("family_history"):
        out["family_history"] = True
    prescription = record.get("discharge_prescription")
    if prescription is not None:
        items = [stated(i, _ITEM_VALUES) for i in prescription.get("items") or [] if isinstance(i, dict)]
        out["discharge_prescription"] = {**stated(prescription, ("issue_datetime",)), "items": items}
    return out
