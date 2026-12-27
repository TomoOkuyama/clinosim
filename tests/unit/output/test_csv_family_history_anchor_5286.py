"""The family history of a patient is written at their earliest record, wherever the export starts (Issue #5286)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from clinosim.modules.output.csv_adapter import convert_cif_to_csv


def _record(patient: str, key: str, start: str, family: bool) -> dict:
    record: dict = {
        "patient": {"patient_id": patient, "date_of_birth": "1960-01-01", "sex": "female"},
        "encounters": [{"encounter_id": key, "encounter_type": "outpatient", "admission_datetime": start}],
    }
    if family:
        record["family_history"] = [
            {"relationship": "MTH", "sex": "female", "deceased": False, "condition_codes": ["I10"]}
        ]
    return record


def _cif(directory: Path, records: dict[str, dict]) -> str:
    patients = directory / "structural" / "patients"
    patients.mkdir(parents=True, exist_ok=True)
    (directory / "metadata.json").write_text(json.dumps({"country": "US"}), encoding="utf-8")
    for key, record in records.items():
        (patients / f"{key}.json").write_text(json.dumps(record), encoding="utf-8")
    return str(directory)


def _rows(out: Path) -> list[dict[str, str]]:
    with open(out / "family_history.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_the_rows_are_written_at_the_earliest_record_not_the_first_file(tmp_path: Path):
    cif = _cif(
        tmp_path / "cif",
        {
            "ENC-A": _record("P1", "ENC-A", "2025-07-02T09:00:00", True),
            "ENC-B": _record("P1", "ENC-B", "2025-01-20T09:00:00", True),
        },
    )
    out = tmp_path / "out"
    convert_cif_to_csv(cif, str(out), country="US")
    rows = _rows(out)
    assert [row["record_id"] for row in rows] == ["ENC-B"]
    assert rows[0]["condition_code"] == "I10"


def test_a_later_record_does_not_move_the_rows(tmp_path: Path):
    early = {"ENC-B": _record("P1", "ENC-B", "2025-01-20T09:00:00", True)}
    later = dict(early, **{"ENC-C": _record("P1", "ENC-C", "2025-09-09T09:00:00", True)})
    first, second = tmp_path / "one", tmp_path / "two"
    convert_cif_to_csv(_cif(tmp_path / "cif-one", early), str(first), country="US")
    convert_cif_to_csv(_cif(tmp_path / "cif-two", later), str(second), country="US")
    assert _rows(first) == _rows(second)


def test_each_patient_keeps_their_own_rows(tmp_path: Path):
    cif = _cif(
        tmp_path / "cif",
        {
            "ENC-A": _record("P1", "ENC-A", "2025-03-01T09:00:00", True),
            "ENC-B": _record("P2", "ENC-B", "2025-02-01T09:00:00", True),
            "ENC-C": _record("P2", "ENC-C", "2025-04-01T09:00:00", True),
        },
    )
    out = tmp_path / "out"
    convert_cif_to_csv(cif, str(out), country="US")
    assert sorted((row["patient_id"], row["record_id"]) for row in _rows(out)) == [("P1", "ENC-A"), ("P2", "ENC-B")]


def test_a_record_without_a_family_history_does_not_hold_the_rows(tmp_path: Path):
    cif = _cif(
        tmp_path / "cif",
        {
            "ENC-A": _record("P1", "ENC-A", "2025-01-05T09:00:00", False),
            "ENC-B": _record("P1", "ENC-B", "2025-06-05T09:00:00", True),
        },
    )
    out = tmp_path / "out"
    convert_cif_to_csv(cif, str(out), country="US")
    assert [row["record_id"] for row in _rows(out)] == ["ENC-B"]
