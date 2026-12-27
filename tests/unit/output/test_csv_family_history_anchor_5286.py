"""The family history of a patient is written at their earliest record, wherever the export starts (Issue #5286)."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from pathlib import Path

from clinosim.modules.output.csv_adapter import convert_cif_to_csv

FAMILY = [{"relationship": "MTH", "sex": "female", "deceased": False, "condition_codes": ["I10"]}]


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


def _export(cif: str, out: Path) -> list[dict[str, str]]:
    convert_cif_to_csv(cif, str(out), country="US")
    return _rows(out)


def test_the_rows_are_written_at_the_earliest_record_not_the_first_file(
    tmp_path: Path, cif_record_dict_factory: Callable[..., dict]
):
    cif = _cif(
        tmp_path / "cif",
        {
            "ENC-A": cif_record_dict_factory(encounter_id="ENC-A", start="2025-07-02T09:00:00", family_history=FAMILY),
            "ENC-B": cif_record_dict_factory(encounter_id="ENC-B", start="2025-01-20T09:00:00", family_history=FAMILY),
        },
    )
    rows = _export(cif, tmp_path / "out")
    assert [row["record_id"] for row in rows] == ["ENC-B"]
    assert rows[0]["condition_code"] == "I10"


def test_a_later_record_does_not_move_the_rows(tmp_path: Path, cif_record_dict_factory: Callable[..., dict]):
    early = {"ENC-B": cif_record_dict_factory(encounter_id="ENC-B", start="2025-01-20T09:00:00", family_history=FAMILY)}
    later = dict(
        early,
        **{"ENC-C": cif_record_dict_factory(encounter_id="ENC-C", start="2025-09-09T09:00:00", family_history=FAMILY)},
    )
    first = _export(_cif(tmp_path / "cif-one", early), tmp_path / "one")
    second = _export(_cif(tmp_path / "cif-two", later), tmp_path / "two")
    assert first == second


def test_each_patient_keeps_their_own_rows(tmp_path: Path, cif_record_dict_factory: Callable[..., dict]):
    cif = _cif(
        tmp_path / "cif",
        {
            "ENC-A": cif_record_dict_factory(encounter_id="ENC-A", start="2025-03-01T09:00:00", family_history=FAMILY),
            "ENC-B": cif_record_dict_factory(
                patient_id="P2", encounter_id="ENC-B", start="2025-02-01T09:00:00", family_history=FAMILY
            ),
            "ENC-C": cif_record_dict_factory(
                patient_id="P2", encounter_id="ENC-C", start="2025-04-01T09:00:00", family_history=FAMILY
            ),
        },
    )
    rows = _export(cif, tmp_path / "out")
    assert sorted((row["patient_id"], row["record_id"]) for row in rows) == [("P1", "ENC-A"), ("P2", "ENC-B")]


def test_a_record_without_a_family_history_does_not_hold_the_rows(
    tmp_path: Path, cif_record_dict_factory: Callable[..., dict]
):
    cif = _cif(
        tmp_path / "cif",
        {
            "ENC-A": cif_record_dict_factory(encounter_id="ENC-A", start="2025-01-05T09:00:00"),
            "ENC-B": cif_record_dict_factory(encounter_id="ENC-B", start="2025-06-05T09:00:00", family_history=FAMILY),
        },
    )
    assert [row["record_id"] for row in _export(cif, tmp_path / "out")] == ["ENC-B"]
