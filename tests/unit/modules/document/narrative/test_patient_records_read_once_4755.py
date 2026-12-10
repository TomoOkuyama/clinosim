"""Issue #4755: the template narrative pass parses each structural record once.

A patient with N record files used to trigger N * (N - 1) ``json.load`` calls
(every document's context re-read every other record of the patient).
"""

import json

from clinosim.modules.document.narrative import passes
from clinosim.modules.document.narrative.passes import TemplateNarrativePass

N_RECORDS = 12


def _write_patient(tmp_path, pid, count):
    for i in range(count):
        rec = {
            "patient": {"patient_id": pid},
            "encounters": [
                {
                    "encounter_id": f"E-{pid}-{i:03d}",
                    "encounter_type": "outpatient",
                    "admission_datetime": f"2025-03-{i + 1:02d}T09:00:00",
                    "discharge_datetime": f"2025-03-{i + 1:02d}T10:00:00",
                }
            ],
            "lab_results": [{"lab_name": "Hb", "value": 10.0 + i, "unit": "g/dL"}],
        }
        (tmp_path / f"ENC-{pid}-{i:03d}.json").write_text(json.dumps(rec))


def _count_loads(monkeypatch):
    calls = {"n": 0}
    real = passes.json.load

    def counting(fh, *a, **kw):
        calls["n"] += 1
        return real(fh, *a, **kw)

    monkeypatch.setattr(passes.json, "load", counting)
    return calls


def test_each_record_of_a_patient_is_parsed_once_per_pass(tmp_path, monkeypatch):
    _write_patient(tmp_path, "POP-000001", N_RECORDS)
    p = TemplateNarrativePass(cif_dir=str(tmp_path), country="US")
    calls = _count_loads(monkeypatch)
    cache = passes._PatientRecordCache()
    names = sorted(f.name for f in tmp_path.iterdir())
    for name in names:
        labs = p._patient_prior_labs(str(tmp_path), name, cache)
        assert len(labs) == N_RECORDS - 1
        others = p._patient_other_encounters(str(tmp_path), name, None, cache)
        assert len(others) == N_RECORDS - 1
    assert calls["n"] == N_RECORDS


def test_without_a_cache_the_contract_is_unchanged(tmp_path):
    _write_patient(tmp_path, "POP-000002", 3)
    got = TemplateNarrativePass._patient_record_files(str(tmp_path), "ENC-POP-000002-001.json")
    assert [r["encounters"][0]["encounter_id"] for r in got] == ["E-POP-000002-000", "E-POP-000002-002"]


def test_a_template_run_parses_each_record_once(tmp_path, monkeypatch):
    structural = tmp_path / "structural" / "patients"
    structural.mkdir(parents=True)
    for i in range(N_RECORDS):
        eid = f"ENC-POP-000009-{i:03d}"
        rec = {
            "patient": {"patient_id": "POP-000009", "age": 60, "sex": "M", "chronic_conditions": []},
            "encounters": [
                {
                    "encounter_id": eid,
                    "encounter_type": "outpatient",
                    "admission_datetime": f"2025-03-{i + 1:02d}T09:00:00",
                    "discharge_datetime": f"2025-03-{i + 1:02d}T10:00:00",
                }
            ],
            "documents": [
                {
                    "document_id": f"doc-{i}",
                    "task_type": "outpatient_soap",
                    "encounter_id": eid,
                    "loinc_code": "11506-3",
                    "narrative": None,
                    "format_type": "composition",
                    "authored_datetime": f"2025-03-{i + 1:02d}T09:30:00",
                }
            ],
            "vitals": [],
            "lab_results": [{"lab_name": "Hb", "value": 10.0 + i, "unit": "g/dL"}],
            "medications": [],
            "diagnoses": [],
            "procedures": [],
            "allergies": [],
        }
        (structural / f"{eid}.json").write_text(json.dumps(rec))
    calls = _count_loads(monkeypatch)
    manifest = TemplateNarrativePass(cif_dir=str(tmp_path), country="US", tasks=["outpatient_soap"]).run()
    assert manifest.document_count == N_RECORDS
    # one parse per record for the pass itself, one per record for the patient's other-record reads
    assert calls["n"] <= 2 * N_RECORDS
