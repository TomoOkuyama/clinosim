"""Issue #5274: the cohort summary is kept per record, so a resume can regenerate one record of a patient."""

from __future__ import annotations

from typing import Any

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.modules.output.cohort_summary import merge_record_summaries, patient_summaries, record_summary
from clinosim.types.output import Encounter
from tests.factories import build_record


def _written_dict(patient_id: str, start: str, *, code: str = "E11.9") -> dict[str, Any]:
    """The CIF dict of a record holding one inpatient stay of three days, as the writer writes it."""
    day = int(start[-2:])
    record = build_record(
        patient_id,
        encounters=[
            Encounter(
                encounter_id=f"{patient_id}-{start}",
                encounter_type="inpatient",
                admission_datetime=f"{start}T08:00:00",
                discharge_datetime=f"{start[:-2]}{day + 3:02d}T10:00:00",
            )
        ],
        clinical_diagnosis={"discharge_diagnosis_code": code},
    )
    return cif_record_dict(record)


def _pid(record: dict[str, Any]) -> str:
    """The patient id of a CIF record dict."""
    return str((record.get("patient") or {}).get("patient_id") or "")


def test_a_patient_is_the_merge_of_their_records() -> None:
    records = [
        _written_dict("P1", "2025-01-05"),
        _written_dict("P1", "2025-06-10", code="I50.9"),
        _written_dict("P2", "2025-03-02"),
    ]

    whole = patient_summaries(records, country="US")
    merged = {
        pid: merge_record_summaries([record_summary(r, country="US")[1] for r in records if _pid(r) == pid])
        for pid in ("P1", "P2")
    }

    assert merged == whole
    assert whole["P1"]["stays"] == 2
    assert len(whole["P1"]["principal"]) == 2


def test_merging_in_record_order_takes_the_patient_from_the_last_start() -> None:
    early, late = _written_dict("P1", "2025-01-05"), _written_dict("P1", "2025-06-10")
    late["patient"]["age"] = 66

    merged = merge_record_summaries([record_summary(r, country="US")[1] for r in (early, late)])

    assert merged["patient"]["age"] == 66
    assert merged["latest_start"] == "2025-06-10T08:00:00"


def test_a_record_without_a_patient_id_contributes_nothing() -> None:
    pid, item = record_summary({"encounters": [{"encounter_type": "inpatient"}]}, country="US")

    assert pid == ""
    assert item["patient"] is None
    assert merge_record_summaries([item])["patient"] is None
