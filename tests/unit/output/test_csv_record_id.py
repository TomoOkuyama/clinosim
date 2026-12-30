"""Every CSV row carries the key of the CIF record it was produced from (the structural file stem)."""

import csv
import glob
import os

import pytest

from clinosim.modules.output.cif_reader import CIFReader
from clinosim.modules.output.csv_adapter import convert_cif_to_csv

pytestmark = pytest.mark.unit


def _cif_file(enc_id: str, with_family: bool = False) -> dict:
    rec: dict = {
        "patient": {"patient_id": "P1", "name": {"family_name": "A"}},
        "encounters": [{"encounter_id": enc_id, "encounter_type": "outpatient", "admission_datetime": "2026-01-01"}],
        "clinical_diagnosis": {},
        "lab_results": [{"lab_name": "CRP", "value": 1.0, "unit": "mg/dL"}],
        "vital_signs": [{"recorded_datetime": "2026-01-01T00:00", "heart_rate": 70}],
        "orders": [{"order_id": "O-" + enc_id, "order_type": "other", "encounter_id": enc_id}],
        "immunizations": [{"vaccine_cvx": "140", "occurrence_date": "2026-01-01"}],
        "code_status": "304251008",
    }
    if with_family:
        rec["family_history"] = [
            {"relationship": "MTH", "sex": "female", "deceased": False, "condition_codes": ["E11"]},
        ]
    return rec


def _make_cif(tmp_path) -> tuple[str, str]:
    import json

    cif = str(tmp_path / "cif")
    pdir = os.path.join(cif, "structural", "patients")
    os.makedirs(pdir)
    for key in ("ENC-A", "ENC-B"):
        with open(os.path.join(pdir, key + ".json"), "w") as f:
            json.dump(_cif_file(key, with_family=True), f)
    return cif, str(tmp_path / "out")


def _rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_iter_records_yields_file_stem(tmp_path):
    cif, _ = _make_cif(tmp_path)
    keys = [k for k, _r in CIFReader(cif).iter_records()]
    assert keys == ["ENC-A", "ENC-B"]
    assert len(list(CIFReader(cif).iter_patients())) == 2


def test_every_csv_row_has_record_id(tmp_path):
    cif, out = _make_cif(tmp_path)
    convert_cif_to_csv(cif, out, country="US")
    stems = {os.path.basename(p)[:-5] for p in glob.glob(os.path.join(cif, "structural", "patients", "*.json"))}
    files = glob.glob(os.path.join(out, "*.csv"))
    assert len(files) >= 8
    for path in files:
        rows = _rows(path)
        assert rows, path
        header = list(rows[0].keys())
        assert "record_id" in header, path
        if "patient_id" in header:
            assert header.index("record_id") == header.index("patient_id") + 1, path
        for r in rows:
            assert r["record_id"] in stems, path
    # rows of each record carry that record's key
    for r in _rows(os.path.join(out, "encounters.csv")):
        assert r["record_id"] == r["encounter_id"]
    assert {r["record_id"] for r in _rows(os.path.join(out, "patients.csv"))} == stems


def test_family_history_row_carries_its_record(tmp_path):
    cif, out = _make_cif(tmp_path)
    convert_cif_to_csv(cif, out, country="US")
    rows = _rows(os.path.join(out, "family_history.csv"))
    assert [r["record_id"] for r in rows] == ["ENC-A"]
