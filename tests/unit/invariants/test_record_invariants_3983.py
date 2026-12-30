"""The record invariants of ``tests/invariants/`` on hand-built CIF records (Issue #3983).

Each invariant passes on a clean record and fails, naming the item and its
window, on a record that breaks it. The cohort run of the same functions is
``tests/invariants/test_cohort_invariants.py`` (nightly).
"""

from __future__ import annotations

import copy
from datetime import date
from typing import Any

import pytest

from tests.invariants import registry
from tests.invariants.cif import (
    ENC,
    RecordView,
    sample_administration,
    sample_medication_order,
    sample_order,
    sample_record,
)

SNAPSHOT = date(2026, 6, 30)


def _violations(record: dict[str, Any], allowances: dict[str, float] | None = None) -> list[registry.Violation]:
    return registry.check_record(RecordView.of(record, SNAPSHOT, allowances or {}))


def _rules(record: dict[str, Any], allowances: dict[str, float] | None = None) -> list[str]:
    return sorted(v.rule for v in _violations(record, allowances))


def test_a_clean_record_has_no_violation() -> None:
    assert _violations(sample_record()) == []


# --- (1) every timed item lies inside its encounter window ---------------------


def test_an_order_five_minutes_before_the_start_is_outside_the_window() -> None:
    rec = sample_record()
    rec["orders"].append(sample_order("L2", "2025-08-01T09:55:00"))
    (v,) = _violations(rec)
    assert v.rule == "window.before_start"
    assert (v.encounter_id, v.item, v.time) == (ENC, "order.lab L2", "2025-08-01T09:55:00")
    assert v.bound == "[2025-08-01T10:00:00, 2025-08-05T11:00:00]"


def test_the_ed_phase_of_a_stay_admitted_through_the_ed_is_inside_its_window() -> None:
    rec = sample_record()
    rec["encounters"][0]["admit_source"] = "emd"
    rec["orders"].append(sample_order("L2", "2025-08-01T07:00:00"))  # 3 h before admission, in the 210-min ED phase
    assert _violations(rec) == []
    rec["orders"].append(sample_order("L3", "2025-08-01T06:00:00"))  # 4 h before admission
    (v,) = _violations(rec)
    assert (v.rule, v.item) == ("window.before_start", "order.lab L3")
    assert v.bound == "[2025-08-01T06:30:00, 2025-08-05T11:00:00]"


def test_an_administration_after_discharge_is_outside_the_window() -> None:
    rec = sample_record()
    rec["medication_administrations"].append(sample_administration("M1", "2025-08-05T12:00:00"))
    assert _rules(rec) == ["window.after_end"]


def test_an_item_without_an_encounter_id_may_lie_in_another_encounter_of_the_record() -> None:
    rec = sample_record()
    rec["encounters"].append(
        {
            "encounter_id": "ENC-2",
            "encounter_type": "outpatient",
            "admit_source": "outp",
            "admission_datetime": "2025-08-10T09:00:00",
            "discharge_datetime": "2025-08-10T09:30:00",
        }
    )
    rec["vital_signs"].append({"recorded_datetime": "2025-08-10T09:10:00"})
    assert _violations(rec) == []
    rec["vital_signs"].append({"recorded_datetime": "2025-08-11T09:10:00"})
    assert _rules(rec) == ["window.after_end"]


def test_an_allowance_admits_its_class_after_the_end_up_to_its_bound() -> None:
    rec = sample_record(
        microbiology=[
            {
                "encounter_id": ENC,
                "test_loinc": "600-7",
                "collected_datetime": "2025-08-04T09:00:00",
                "reported_datetime": "2025-08-07T09:00:00",
            }
        ]
    )
    assert _rules(rec) == ["window.after_end"]
    assert _violations(rec, {"microbiology_report": 72.0}) == []
    assert _rules(rec, {"microbiology_report": 24.0}) == ["window.after_end"]
    assert _rules(rec, {"document": 72.0}) == ["window.after_end"]  # another class is not admitted


def test_an_encounter_in_progress_at_the_snapshot_ends_with_the_snapshot_day() -> None:
    rec = sample_record()
    rec["encounters"][0]["discharge_datetime"] = None
    rec["vital_signs"].append({"recorded_datetime": "2026-06-30T23:00:00"})
    assert _violations(rec) == []
    rec["vital_signs"].append({"recorded_datetime": "2026-07-01T01:00:00"})
    assert _rules(rec) == ["window.after_snapshot"]
    assert _rules(rec, {"vital_sign": 48.0}) == ["window.after_snapshot"]  # no allowance past the snapshot


# --- (2) order <= specimen <= result <= report; administration >= order ---------


def test_a_result_before_its_order_is_a_violation() -> None:
    rec = sample_record()
    rec["orders"][0]["result"]["result_datetime"] = "2025-08-01T10:59:00"
    assert _rules(rec) == ["sequence.result_before_order"]


def test_a_culture_reported_before_it_was_collected_is_a_violation() -> None:
    rec = sample_record(
        microbiology=[
            {
                "encounter_id": ENC,
                "test_loinc": "600-7",
                "collected_datetime": "2025-08-03T09:00:00",
                "reported_datetime": "2025-08-03T08:00:00",
            }
        ]
    )
    assert _rules(rec) == ["sequence.report_before_specimen"]


def test_an_imaging_study_before_its_order_or_read_before_it_started_is_a_violation() -> None:
    rec = sample_record()
    rec["orders"].append(sample_order("I1", "2025-08-02T10:00:00", order_type="imaging", display_name="CXR"))
    study = {
        "study_id": "S1",
        "encounter_id": ENC,
        "order_id": "I1",
        "started_datetime": "2025-08-02T10:30:00",
        "report": {"issued_datetime": "2025-08-02T11:30:00"},
    }
    rec["extensions"] = {"imaging": [study]}
    assert _violations(rec) == []
    study["started_datetime"] = "2025-08-02T09:30:00"
    assert _rules(rec) == ["sequence.study_before_order"]
    study["started_datetime"] = "2025-08-02T12:00:00"
    assert _rules(rec) == ["sequence.report_before_study"]


def test_an_administration_before_its_order_is_a_violation() -> None:
    rec = sample_record()
    rec["medication_administrations"].append(sample_administration("M1", "2025-08-01T11:00:00"))
    (v,) = _violations(rec)
    assert (v.rule, v.time) == ("medication.administration_before_order", "2025-08-01T11:00:00")


# --- no administration after its order's stop ---------------------------------


def test_an_administration_after_its_order_ended_is_a_violation() -> None:
    rec = sample_record()
    rec["orders"][1].update(status="stopped", end_datetime="2025-08-02T12:00:00")
    rec["medication_administrations"].append(sample_administration("M1", "2025-08-02T12:00:00"))
    assert _violations(rec) == []
    rec["medication_administrations"].append(sample_administration("M1", "2025-08-03T12:00:00"))
    assert _rules(rec) == ["medication.administration_after_order_end"]


def test_an_administration_after_a_discontinue_order_of_the_drug_is_a_violation() -> None:
    rec = sample_record()
    rec["orders"].append(
        sample_medication_order("M1-STOP-D2-0-Ceftriax", "2025-08-02T13:00:00", display_name="DISCONTINUE: Ceftriaxone")
    )
    rec["medication_administrations"].append(sample_administration("M1", "2025-08-02T12:00:00"))
    assert _violations(rec) == []
    rec["medication_administrations"].append(sample_administration("M1", "2025-08-03T12:00:00"))
    (v,) = _violations(rec)
    assert (v.rule, v.item) == ("medication.administration_after_discontinue", "administration M1@2025-08-03T12:00:00")
    # A new order of the drug written after the stop may be given.
    rec["medication_administrations"].pop()
    rec["orders"].append(sample_medication_order("M2", "2025-08-03T09:00:00"))
    rec["medication_administrations"].append(sample_administration("M2", "2025-08-03T12:00:00"))
    assert _violations(rec) == []


# --- (3) nothing after death ----------------------------------------------------


def test_an_item_after_the_death_is_a_violation() -> None:
    rec = sample_record()
    rec["patient"]["death_datetime"] = "2025-08-04T08:00:00"
    rec["encounters"][0]["discharge_datetime"] = "2025-08-04T08:00:00"
    assert _violations(rec) == []
    rec["orders"].append(
        sample_order("L2", "2025-08-04T07:00:00", result={"result_datetime": "2025-08-04T09:00:00", "lab_name": "CRP"})
    )
    assert _rules(rec) == ["after_death", "window.after_end"]
    assert _rules(rec, {"lab_result": 2.0}) == ["after_death"]  # an allowance does not reach past a death


# --- (4) one analyte per draw ---------------------------------------------------


def test_an_analyte_ordered_alone_and_in_a_panel_of_the_same_draw_is_a_violation() -> None:
    rec = sample_record()
    at = "2025-08-02T06:00:00"
    rec["orders"] += [
        sample_order("B1", at, display_name="K", panel_key="BMP"),
        sample_order("B2", at, display_name="Na", panel_key="BMP"),
        sample_order("K1", at, display_name="K"),
    ]
    (v,) = _violations(rec)
    assert (v.rule, v.item) == ("labs.analyte_twice_in_draw", "K@2025-08-02T06:00:00")


def test_two_panels_that_share_an_analyte_are_two_specimens() -> None:
    rec = sample_record()
    at = "2025-08-02T06:00:00"
    rec["orders"] += [
        sample_order("B1", at, display_name="HCO3", panel_key="BMP"),
        sample_order("A1", at, display_name="HCO3", panel_key="ABG"),
        sample_order("K1", "2025-08-02T18:00:00", display_name="HCO3"),  # another draw
    ]
    assert _violations(rec) == []


# --- (5) one ingredient running at a time ---------------------------------------


def test_two_running_orders_of_one_drug_are_a_violation_unless_the_later_replaces_the_earlier() -> None:
    rec = sample_record()
    rec["orders"].append(sample_medication_order("M2", "2025-08-02T09:00:00"))
    (v,) = _violations(rec)
    assert (v.rule, v.item) == ("medication.ingredient_running_twice", "ceftriaxone M1+M2")
    rec["orders"][-1]["prior_order_id"] = "M1"
    assert _violations(rec) == []


def test_orders_of_one_drug_that_do_not_overlap_or_are_one_time_doses_are_not_running_twice() -> None:
    rec = sample_record()
    rec["orders"][1]["end_datetime"] = "2025-08-02T08:00:00"
    rec["orders"] += [
        sample_medication_order("M2", "2025-08-02T09:00:00"),
        sample_medication_order("M3", "2025-08-02T10:00:00", single_dose=True),
    ]
    assert _violations(rec) == []


# --- registry -------------------------------------------------------------------


def test_a_domain_registers_its_own_invariant() -> None:
    saved = copy.copy(registry.INVARIANTS)
    try:

        def no_vitals(view: RecordView):
            for vs in view.record.get("vital_signs", []):
                yield registry.Violation(
                    "demo.no_vitals", view.primary_id, f"vital_sign {vs['recorded_datetime']}", "", ""
                )

        registry.register_invariant(registry.Invariant("demo.no_vitals", "no vital signs", no_vitals))
        assert "demo.no_vitals" in registry.rule_ids()
        assert _rules(sample_record()) == ["demo.no_vitals"]
        with pytest.raises(ValueError, match="already registered"):
            registry.register_invariant(registry.Invariant("demo.no_vitals", "again", no_vitals))
    finally:
        registry.INVARIANTS.clear()
        registry.INVARIANTS.update(saved)
