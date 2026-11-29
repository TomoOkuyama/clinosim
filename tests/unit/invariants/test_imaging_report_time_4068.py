"""The imaging report time of the CIF is the one the FHIR export states, and the invariants see it (Issue #4068).

The imaging enricher stores the read time on the report of each study
(``extensions.imaging[].report.issued_datetime``, Issue #2999); the radiology
DiagnosticReport ``issued`` and the imaging-report Composition ``date`` read
that value. The record invariants read the same field on the CIF layer, and an
imaging report of an ambulatory visit may follow the end of the visit by at most
the longest read time of the reading-delay model (``modalities.yaml``).
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from clinosim.modules.encounter import load_temporal_allowances
from clinosim.modules.imaging.engine import imaging_enricher, load_modalities, stub_report_read_minutes
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import radiology_report_issued
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.invariants import registry
from tests.invariants.cif import ENC, RecordView, imaging_report_time, parse_time, sample_order, sample_record
from tests.invariants.fhir import records_from_resources, sample_resources

pytestmark = pytest.mark.unit

SNAPSHOT = date(2026, 6, 30)


def _outpatient_record(study: dict[str, Any]) -> dict[str, Any]:
    rec = sample_record(orders=[], medication_administrations=[], vital_signs=[], documents=[])
    rec["encounters"][0].update(
        encounter_type="outpatient",
        admission_datetime="2025-08-01T10:00:00",
        discharge_datetime="2025-08-01T10:40:00",
    )
    rec["orders"].append(sample_order("I1", "2025-08-01T10:05:00", order_type="imaging", display_name="Mammogram"))
    rec["extensions"] = {"imaging": [study]}
    return rec


def _cif_study(issued: str | None, started: str = "2025-08-01T10:20:00") -> dict[str, Any]:
    """A study as the CIF writes it: the read time is on its report."""
    return {
        "study_id": "S1",
        "encounter_id": ENC,
        "order_id": "I1",
        "modality_code": "MG",
        "started_datetime": started,
        "report": {"report_id": "R1", "issued_datetime": issued},
    }


def _violations(rec: dict[str, Any], allowances: Any = None) -> list[registry.Violation]:
    return registry.check_record(RecordView.of(rec, SNAPSHOT, {} if allowances is None else allowances))


def test_the_cif_layer_sees_the_report_time_stored_on_the_report() -> None:
    rec = _outpatient_record(_cif_study("2025-08-02T09:00:00"))
    (v,) = _violations(rec)
    assert (v.rule, v.item, v.time) == ("window.after_end", "imaging_report S1", "2025-08-02T09:00:00")


def test_a_cif_report_read_before_its_study_started_is_a_violation() -> None:
    rec = _outpatient_record(_cif_study("2025-08-01T10:10:00"))
    assert [v.rule for v in _violations(rec)] == ["sequence.report_before_study"]


def test_a_study_without_a_report_has_no_report_time() -> None:
    study = _cif_study(None)
    study["report"] = None
    assert imaging_report_time(study) is None
    assert _violations(_outpatient_record(study)) == []


def _longest_read_hours() -> float:
    longest = max(max(m["report_read_minutes"]) for m in load_modalities().values())
    return max(longest, max(stub_report_read_minutes())) / 60


@pytest.mark.parametrize("item_class", ["imaging_report", "document.imaging_report"])
def test_the_allowance_bound_is_the_longest_read_time_of_the_model(item_class: str) -> None:
    """The report and its Composition may follow an ambulatory visit by the longest read time; a stay may not."""
    (allowance,) = load_temporal_allowances()[item_class].entries
    assert allowance.basis == "modelling"
    assert allowance.after_end_hours == _longest_read_hours()
    assert allowance.hours_for("outpatient") == allowance.hours_for("emergency") == _longest_read_hours()
    assert allowance.hours_for("inpatient") == 0.0


def test_an_outpatient_report_inside_the_allowance_passes_and_one_beyond_fails() -> None:
    allowances = load_temporal_allowances()
    inside = _outpatient_record(_cif_study("2025-08-03T10:20:00"))  # 48 h after the study start
    assert _violations(inside, allowances) == []
    beyond = _outpatient_record(_cif_study("2025-08-03T11:00:00"))  # 48 h 20 min after the visit ended
    (v,) = _violations(beyond, allowances)
    assert (v.rule, v.item) == ("window.after_end", "imaging_report S1")


def _mammogram_order() -> Order:
    return Order(
        order_id="ORD-pt1-enc1-I01",
        encounter_id="enc1",
        patient_id="pt1",
        order_type=OrderType.IMAGING,
        display_name="Screening mammogram",
        urgency="routine",
        ordered_datetime=datetime(2025, 8, 1, 10, 5),
        status=OrderStatus.PLACED,
        imaging_modality="MG",
        imaging_body_site_code="76752008",
        imaging_views=["CC", "MLO"],
    )


def test_the_enriched_cif_study_and_the_export_carry_one_report_time() -> None:
    record = SimpleNamespace(
        patient_id="pt1", orders=[_mammogram_order()], extensions={}, disease_id="", severity="moderate"
    )
    imaging_enricher(SimpleNamespace(master_seed=42, records=[record], config=SimpleNamespace()))
    [study] = record.extensions["imaging"]
    cif = asdict(study)
    cif["started_datetime"] = study.started_datetime.isoformat()
    cif["report"]["issued_datetime"] = study.report.issued_datetime.isoformat()
    assert imaging_report_time(cif) == study.report.issued_datetime
    assert radiology_report_issued(study) == study.report.issued_datetime


def test_the_fhir_adapter_writes_the_report_time_where_the_cif_has_it() -> None:
    resources = sample_resources()
    [rec] = records_from_resources(resources)
    [study] = rec["extensions"]["imaging"]
    [dr] = [r for r in resources["DiagnosticReport"] if r["id"] == "dr-img"]
    assert imaging_report_time(study) == parse_time(dr["issued"])
