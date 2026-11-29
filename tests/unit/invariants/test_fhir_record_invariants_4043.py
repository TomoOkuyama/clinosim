"""The record invariants over FHIR resources, on hand-built resources (Issue #4043).

``tests/invariants/fhir.py`` turns the FHIR resources of one patient into the
record shape the invariants read, so each rule of ``tests/invariants/`` runs
unchanged on the exported FHIR. Each test starts from a clean via-ED stay
(``sample_resources``: the ED bridge Encounter and the inpatient Encounter as
two periods, a lab draw with its specimen, observation and report, a
medication order with a dose, a vital sign, a document, an imaging study with
its report and a culture) and breaks one rule.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.invariants import registry, run
from tests.invariants.cif import ENC, RecordView, sample_record
from tests.invariants.fhir import (
    ED_ENC,
    FHIR_SUBDIR,
    IMP_ENC,
    find,
    records_from_resources,
    sample_resources,
)

SNAPSHOT = date(2026, 6, 30)
_ALLOWANCES = {"microbiology_report": 72.0}


def _violations(resources: dict[str, list[dict[str, Any]]]) -> list[registry.Violation]:
    return [
        v
        for record in records_from_resources(resources)
        for v in registry.check_record(RecordView.of(record, SNAPSHOT, _ALLOWANCES))
    ]


def _rules(resources: dict[str, list[dict[str, Any]]]) -> list[str]:
    return sorted(v.rule for v in _violations(resources))


@pytest.fixture
def res() -> dict[str, list[dict[str, Any]]]:
    return sample_resources()


def test_a_clean_stay_has_no_violation(res) -> None:
    assert _violations(res) == []


def test_the_record_has_both_encounters_and_every_kind_of_item(res) -> None:
    (record,) = records_from_resources(res)
    view = RecordView.of(record, SNAPSHOT, {})
    assert set(view.windows) == {ED_ENC, IMP_ENC}
    assert str(view.windows[ED_ENC]) == "[2025-08-01T06:30:00, 2025-08-01T10:00:00]"
    assert {i.item_class for i in view.items} == {
        "order.lab",
        "order.imaging",
        "order.medication",
        "lab_result",
        "administration",
        "vital_sign",
        "document.11506-3",
        "procedure",
        "specimen",
        "microbiology_report",
        "imaging_study",
        "imaging_report",
        "observation.laboratory",
        "report.lab",
        "report.imaging",
        "report.microbiology",
    }


# --- resource time inside its Encounter period (the ED bridge is its own period) -----


def test_a_resource_of_the_inpatient_encounter_timed_in_the_ed_phase_is_before_its_start(res) -> None:
    # CIF counts the ED phase in the stay's window; FHIR states two periods.
    find(res, "Observation", "vs-1")["effectiveDateTime"] = "2025-08-01T08:00:00Z"
    (v,) = _violations(res)
    assert (v.rule, v.encounter_id) == ("window.before_start", IMP_ENC)
    assert v.bound == "[2025-08-01T10:00:00, 2025-08-05T11:00:00]"


def test_a_resource_of_the_ed_bridge_after_the_ed_period_is_after_its_end(res) -> None:
    vs = find(res, "Observation", "vs-1")
    vs["encounter"] = {"reference": "Encounter/enc-ed"}
    assert _rules(res) == ["window.after_end"]
    vs["effectiveDateTime"] = "2025-08-01T09:00:00Z"
    assert _violations(res) == []


def test_a_dose_counts_in_the_encounter_of_its_own_context(res) -> None:
    # The MedicationAdministration names its Encounter in ``context``, not through its order.
    find(res, "MedicationAdministration", "ma-1")["context"] = {"reference": "Encounter/enc-ed"}
    (v,) = _violations(res)
    assert (v.rule, v.encounter_id, v.item) == ("window.after_end", ED_ENC, "administration M1@2025-08-01T12:00:00")


def test_a_microbiology_report_keeps_its_allowance_after_the_end(res) -> None:
    find(res, "DiagnosticReport", "dr-mb")["issued"] = "2025-08-07T09:00:00Z"
    assert _violations(res) == []
    find(res, "DiagnosticReport", "dr-mb")["issued"] = "2025-08-09T09:00:00Z"
    assert _rules(res) == ["window.after_end"]


def test_an_encounter_in_progress_ends_with_the_snapshot_day(res) -> None:
    imp = find(res, "Encounter", "enc-imp")
    imp["status"] = "in-progress"
    del imp["period"]["end"]
    find(res, "Observation", "vs-1")["effectiveDateTime"] = "2026-07-01T01:00:00Z"
    assert _rules(res) == ["window.after_snapshot"]


def test_a_jp_time_is_read_as_the_local_time(res) -> None:
    find(res, "Observation", "vs-1")["effectiveDateTime"] = "2025-08-01T10:30:00+09:00"
    assert _violations(res) == []


# --- ServiceRequest before DiagnosticReport; specimen, observation, report ordering ------


def test_a_report_collected_before_its_service_request_is_a_violation(res) -> None:
    find(res, "DiagnosticReport", "dr-lab")["effectiveDateTime"] = "2025-08-01T10:50:00Z"
    find(res, "Observation", "lab-1")["effectiveDateTime"] = "2025-08-01T10:50:00Z"
    find(res, "Specimen", "spec-1")["collection"]["collectedDateTime"] = "2025-08-01T10:50:00Z"
    (v,) = _violations(res)
    assert (v.rule, v.item) == ("report.before_order", "report.lab L1 order L1")
    assert v.bound == ">= 2025-08-01T11:00:00"


def test_an_observation_issued_before_its_service_request_is_a_violation(res) -> None:
    find(res, "Observation", "lab-1")["issued"] = "2025-08-01T10:59:00Z"
    assert "sequence.result_before_order" in _rules(res)


def test_a_report_issued_before_one_of_its_results_is_a_violation(res) -> None:
    find(res, "DiagnosticReport", "dr-lab")["issued"] = "2025-08-01T11:30:00Z"
    (v,) = _violations(res)
    assert (v.rule, v.item) == ("report.before_result", "report.lab L1 result ENC-1-0001")


def test_an_observation_before_its_specimen_was_collected_is_a_violation(res) -> None:
    find(res, "Specimen", "spec-1")["collection"]["collectedDateTime"] = "2025-08-01T11:10:00Z"
    (v,) = _violations(res)
    assert (v.rule, v.item) == ("report.result_before_specimen", "report.lab L1 result ENC-1-0001")


def test_a_culture_reported_before_its_specimen_is_a_violation(res) -> None:
    find(res, "DiagnosticReport", "dr-mb")["issued"] = "2025-08-02T08:00:00Z"
    assert "sequence.report_before_specimen" in _rules(res)


def test_an_imaging_study_before_its_order_or_read_before_it_started_is_a_violation(res) -> None:
    find(res, "ImagingStudy", "img-1")["started"] = "2025-08-02T09:30:00Z"
    assert _rules(res) == ["sequence.study_before_order"]
    find(res, "ImagingStudy", "img-1")["started"] = "2025-08-02T12:00:00Z"
    assert _rules(res) == ["sequence.report_before_study"]


# --- every result / basedOn reference of a DiagnosticReport within one Encounter ---------


def test_a_report_whose_result_lies_in_another_encounter_is_a_violation(res) -> None:
    find(res, "Observation", "lab-1")["encounter"] = {"reference": "Encounter/enc-ed"}
    rules = _rules(res)
    assert "report.encounters_mixed" in rules
    (v,) = [v for v in _violations(res) if v.rule == "report.encounters_mixed"]
    assert (v.item, v.bound) == ("report.lab L1 result ENC-1-0001", f"encounter {IMP_ENC}")


def test_a_report_based_on_an_order_of_another_encounter_is_a_violation(res) -> None:
    find(res, "ServiceRequest", "sr-1")["encounter"] = {"reference": "Encounter/enc-ed"}
    mixed = [v for v in _violations(res) if v.rule == "report.encounters_mixed"]
    assert [v.item for v in mixed] == ["report.lab L1 order L1"]


# --- nothing after the death -------------------------------------------------------------


def test_a_resource_after_the_death_is_a_violation(res) -> None:
    find(res, "Patient", "pt-1")["deceasedDateTime"] = "2025-08-04T08:00:00Z"
    find(res, "Encounter", "enc-imp")["period"]["end"] = "2025-08-04T08:00:00Z"
    assert _violations(res) == []
    find(res, "Observation", "vs-1")["effectiveDateTime"] = "2025-08-04T09:00:00Z"
    assert _rules(res) == ["after_death", "window.after_end"]


# --- MedicationAdministration inside its MedicationRequest period -------------------------


def test_a_dose_before_its_medication_request_is_a_violation(res) -> None:
    find(res, "MedicationAdministration", "ma-1")["effectiveDateTime"] = "2025-08-01T11:00:00Z"
    assert _rules(res) == ["medication.administration_before_order"]


def test_a_dose_after_the_stated_period_end_is_a_violation(res) -> None:
    find(res, "MedicationAdministration", "ma-1")["effectiveDateTime"] = "2025-08-04T12:00:00Z"
    assert _rules(res) == ["medication.administration_after_order_end"]


def test_a_dose_before_the_stated_period_start_is_a_violation(res) -> None:
    bounds = find(res, "MedicationRequest", "mr-1")["dosageInstruction"][0]["timing"]["repeat"]["boundsPeriod"]
    bounds["start"] = "2025-08-02T00:00:00Z"
    (v,) = _violations(res)
    assert (v.rule, v.bound) == ("medication.administration_before_period_start", ">= 2025-08-02T00:00:00")


def test_a_request_without_a_stated_end_bounds_nothing(res) -> None:
    mr = find(res, "MedicationRequest", "mr-1")
    del mr["dosageInstruction"][0]["timing"]["repeat"]["boundsPeriod"]["end"]
    del mr["dispenseRequest"]["validityPeriod"]["end"]
    find(res, "MedicationAdministration", "ma-1")["effectiveDateTime"] = "2025-08-04T12:00:00Z"
    assert _violations(res) == []


def test_a_dose_after_a_stop_order_of_its_drug_is_a_violation(res) -> None:
    res["MedicationRequest"].append(
        {
            **find(res, "MedicationRequest", "mr-1"),
            "id": "mr-stop",
            "identifier": [{"system": "urn:clinosim:identifier:medication-request-key", "value": "M1-STOP-D2"}],
            "status": "stopped",
            "authoredOn": "2025-08-02T13:00:00Z",
        }
    )
    assert _violations(res) == []
    res["MedicationAdministration"].append(
        {**find(res, "MedicationAdministration", "ma-1"), "id": "ma-2", "effectiveDateTime": "2025-08-03T12:00:00Z"}
    )
    assert _rules(res) == ["medication.administration_after_discontinue"]


# --- duplicate orders, where FHIR states them ------------------------------------------


def test_two_running_requests_of_one_drug_are_a_violation_unless_the_later_replaces_the_earlier(res) -> None:
    later = {
        **find(res, "MedicationRequest", "mr-1"),
        "id": "mr-2",
        "identifier": [{"system": "urn:clinosim:identifier:medication-request-key", "value": "M2"}],
        "authoredOn": "2025-08-02T09:00:00Z",
    }
    res["MedicationRequest"].append(later)
    (v,) = _violations(res)
    assert (v.rule, v.item) == ("medication.ingredient_running_twice", "ceftriaxone M1+M2")
    later["priorPrescription"] = {"reference": "MedicationRequest/mr-1"}
    assert _violations(res) == []


def test_a_one_time_request_is_not_a_running_order(res) -> None:
    once = {
        **find(res, "MedicationRequest", "mr-1"),
        "id": "mr-2",
        "identifier": [{"system": "urn:clinosim:identifier:medication-request-key", "value": "M2"}],
        "authoredOn": "2025-08-02T09:00:00Z",
        "dosageInstruction": [{"timing": {"repeat": {"count": 1}}}],
    }
    res["MedicationRequest"].append(once)
    assert _violations(res) == []


def test_an_analyte_requested_twice_in_one_draw_is_a_violation(res) -> None:
    twin = {
        **find(res, "ServiceRequest", "sr-1"),
        "id": "sr-2",
        "identifier": [{"system": "urn:clinosim:identifier:service-request-key", "value": "L2"}],
    }
    res["ServiceRequest"].append(twin)
    (v,) = _violations(res)
    assert (v.rule, v.item) == ("labs.analyte_twice_in_draw", "1988-5@2025-08-01T11:00:00")


def test_two_requests_of_one_jp_analyte_code_whose_results_differ_are_two_analytes(res) -> None:
    # JP: PT and PT-INR are both requested as JLAC10 2B030; their results carry different LOINC codes.
    pt = find(res, "ServiceRequest", "sr-1")
    pt["code"] = {"coding": [{"code": "2B030"}], "text": "PT"}
    res["ServiceRequest"].append({**pt, "id": "sr-2", "identifier": _sr_key("L2")})
    lab1 = find(res, "Observation", "lab-1")
    lab1["code"] = {"coding": [{"code": "2B030"}, {"code": "5902-2"}]}
    inr = {**lab1, "id": "lab-2", "identifier": _obs_key("2"), "basedOn": [{"reference": "ServiceRequest/sr-2"}]}
    inr["code"] = {"coding": [{"code": "2B030"}, {"code": "6301-6"}]}
    res["Observation"].append(inr)
    assert _violations(res) == []
    inr["code"] = lab1["code"]
    (v,) = _violations(res)
    assert (v.rule, v.item) == ("labs.analyte_twice_in_draw", "2B030+5902-2@2025-08-01T11:00:00")


def test_two_panel_reports_that_share_an_analyte_are_two_specimens(res) -> None:
    # A report with results of two or more codes is a panel; CRP in two panels of one draw is kept.
    res["ServiceRequest"].append({**find(res, "ServiceRequest", "sr-1"), "id": "sr-2", "identifier": _sr_key("L2")})
    lab1 = find(res, "Observation", "lab-1")
    res["Observation"] += [
        {**lab1, "id": "lab-2", "identifier": _obs_key("2"), "basedOn": [{"reference": "ServiceRequest/sr-2"}]},
        {**lab1, "id": "lab-k", "identifier": _obs_key("3"), "code": _code("2823-3"), "basedOn": []},
        {**lab1, "id": "lab-na", "identifier": _obs_key("4"), "code": _code("2951-2"), "basedOn": []},
    ]
    panel_a = find(res, "DiagnosticReport", "dr-lab")
    panel_a.update(code=_code("24323-8"), result=[_obs("lab-1"), _obs("lab-k")])
    res["DiagnosticReport"].append(
        {
            **panel_a,
            "id": "dr-lab-2",
            "identifier": [{"system": "urn:clinosim:identifier:lab-order-diagnostic-report-key", "value": "L2"}],
            "code": _code("24362-6"),
            "result": [_obs("lab-2"), _obs("lab-na")],
            "basedOn": [{"reference": "ServiceRequest/sr-2"}],
        }
    )
    assert _violations(res) == []
    # A stand-alone CRP beside the CRP of a panel in the same draw is ordered twice.
    panel_a["result"] = [_obs("lab-1")]
    assert _rules(res) == ["labs.analyte_twice_in_draw"]


def _sr_key(value: str) -> list[dict[str, str]]:
    return [{"system": "urn:clinosim:identifier:service-request-key", "value": value}]


def _obs_key(n: str) -> list[dict[str, str]]:
    return [{"system": "urn:clinosim:identifier:lab-observation-key", "value": f"ENC-1-000{n}"}]


def _code(code: str) -> dict[str, Any]:
    return {"coding": [{"system": "http://loinc.org", "code": code}]}


def _obs(rid: str) -> dict[str, str]:
    return {"reference": f"Observation/{rid}"}


# --- the same rules on CIF -------------------------------------------------------------


def test_a_cif_dose_before_the_stated_start_of_its_order_is_a_violation() -> None:
    rec = sample_record()
    rec["orders"][1]["administer_from"] = "2025-08-02T11:30:00"
    (v,) = registry.check_record(RecordView.of(rec, SNAPSHOT, {}))
    assert (v.rule, v.item) == (
        "medication.administration_before_period_start",
        "administration M1@2025-08-01T12:00:00",
    )


def test_a_cif_record_implies_its_reports() -> None:
    rec = sample_record()
    rec["microbiology"] = [
        {
            "encounter_id": ENC,
            "test_loinc": "600-7",
            "collected_datetime": "2025-08-02T09:00:00",
            "reported_datetime": "2025-08-03T09:00:00",
        }
    ]
    reports = RecordView.of(rec, SNAPSHOT, {}).reports
    assert [(r.kind, r.report_id, r.order_ids) for r in reports] == [
        ("lab", "L1", ("L1",)),
        ("microbiology", "600-7#0", ()),
    ]
    assert reports[0].results[0].issued == datetime(2025, 8, 1, 12, 0)
    assert registry.check_record(RecordView.of(rec, SNAPSHOT, _ALLOWANCES)) == []


# --- the FHIR layer in the shrink-only baseline -----------------------------------------


def test_the_fhir_export_beside_a_cif_tree_is_its_own_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "BASELINE", tmp_path / "baseline.json")
    for source in run.SOURCES:
        cif = tmp_path / "out" / source / ("scenario" if source.startswith("corpus_") else "") / "cif"
        (cif / "structural" / "patients").mkdir(parents=True)
        (cif / "metadata.json").write_text(json.dumps({"snapshot_date": "2026-06-30"}), encoding="utf-8")
    fhir_dir = tmp_path / "out" / "cohort_US" / FHIR_SUBDIR
    fhir_dir.mkdir()
    res = sample_resources()
    find(res, "Observation", "vs-1")["effectiveDateTime"] = "2025-08-01T08:00:00Z"
    for resource_type, resources in res.items():
        lines = "".join(json.dumps(r) + "\n" for r in resources)
        (fhir_dir / f"{resource_type}.ndjson").write_text(lines, encoding="utf-8")
    assert run.main(["--from", str(tmp_path / "out"), "--write"]) == 0
    totals = json.loads((tmp_path / "baseline.json").read_text(encoding="utf-8"))["totals"]
    assert {k: v for k, v in totals.items() if v} == {"fhir_cohort_US/window.before_start": 1}
    assert set(totals) == set(run.kinds())
