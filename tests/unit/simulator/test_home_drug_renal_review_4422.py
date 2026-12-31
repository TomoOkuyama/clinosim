"""Issue #4422: the oral renal band of a continued home drug is reviewed in the
stay by the daily renal review of Issue #4316.

The admission order of a home drug with an oral band (``oral_bands`` of
``renal_antibiotic_dosing.yaml``) is decided when it is placed, from the
patient's usual creatinine (Issue #4319). A creatinine of the stay that puts
the clearance where the label rules the drug out now stops the running order
from the result (a stop marker with the reason ``renal_withhold``), and a
result that moves the patient into another band replaces the order with the
band's dose (reason ``renal_dose_change``), as the review does for an
antibiotic. The stay's results are all read: the placement read none.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.fired_counters import snapshot as count_snapshot
from clinosim.modules.order import stop_marker as sm
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.medication_course import medication_courses_in_time_order
from clinosim.modules.order.renal_placement import renal_dose_changes
from clinosim.modules.order.supersede import drop_doses_after_stop, supersede_orders
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders
from clinosim.types.encounter import MedicationAdministration, Order, OrderResult, OrderType
from clinosim.types.patient import HomeMedication
from clinosim.types.staff import StaffRoster

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 18, 9, 0)
_PNEUMONIA = "bacterial_pneumonia"
# A man aged 60 (60.5 at admission) charted at 70 kg: Cockcroft-Gault clearance 77.3 / creatinine.
_AGE, _KG = 60, 70.0


@pytest.fixture
def home_cr(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """The charted weight (fixed) and the usual creatinine the order reads."""
    values = {"cr": 1.0}
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg", lambda *args, **kwargs: _KG
    )
    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda patient: values["cr"])
    return values


def _admitted_on(patient_factory, drug: str, dose: str, frequency: str):
    p = patient_factory(age=_AGE, sex="M", date_of_birth=date(ADMIT.year - _AGE, 1, 1), chronic_icds=["N18.4"])
    p.current_medications = [HomeMedication(drug_name=drug, dose=dose, route="PO", frequency=frequency)]
    return p


def _home_order(patient, country_key: str, disease_id: str = _PNEUMONIA) -> Order:
    orders, _ = _generate_home_medication_orders(
        patient, "ENC-1", ADMIT, "PR-1", np.random.default_rng(0), disease_id=disease_id, country_key=country_key
    )
    (order,) = [o for o in orders if o.order_type == OrderType.MEDICATION and not sm.is_stop_marker(o)]
    return order


def _creatinine(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")


def _day_start(day: int) -> datetime:
    return datetime.combine(ADMIT.date() + timedelta(days=day), datetime.min.time())


def _review(patient, orders, results, country: str, day: int, disease_id: str = _PNEUMONIA) -> list[Order]:
    return renal_dose_changes(
        orders,
        patient,
        ADMIT,
        RenalDoseContext(list(results), country, None),
        day=day,
        not_before=_day_start(day),
        encounter_id="ENC-1",
        patient_id=patient.patient_id,
        ordered_by="DR",
        disease_id=disease_id,
    )


@pytest.mark.parametrize(("drug", "dose", "frequency"), [("Apixaban", "5mg", "bid"), ("Warfarin", "3mg", "daily")])
def test_a_clearance_the_japanese_label_rules_out_stops_the_home_drug(
    patient_factory, home_cr, drug, dose, frequency
) -> None:
    """Ordered at a clearance of 38.9 mL/min (usual creatinine 2.0); a
    creatinine of 6.0 on day 1 gives 12.9 mL/min, at or below the JP limit of
    14: the running order is stopped from the result, with the renal reason,
    and nothing replaces it."""
    home_cr["cr"] = 2.0
    patient = _admitted_on(patient_factory, drug, dose, frequency)
    order = _home_order(patient, "jp")
    assert order.renal_crcl_ml_per_minute == pytest.approx(38.9, abs=0.1)
    result = _creatinine(6.0, _day_start(1) + timedelta(hours=7))
    before = count_snapshot()
    (marker,) = _review(patient, [order], [result], "JP", 1)
    assert sm.is_stop_marker(marker) and sm.is_stop_order_id(marker)
    assert (marker.stops_order_id, marker.stop_reason) == (order.order_id, "renal_withhold")
    assert marker.ordered_datetime == result.result_datetime
    assert "13 mL/min" in marker.clinical_intent and "13 mL/分" in marker.clinical_intent_ja
    assert count_snapshot().get("renal.home_medication_dose.review.withheld", 0) == (
        before.get("renal.home_medication_dose.review.withheld", 0) + 1
    )
    # Once stopped, the drug is not reviewed again.
    later = _creatinine(6.5, _day_start(2) + timedelta(hours=7))
    assert _review(patient, [order, marker], [result, later], "JP", 2) == []


def test_no_dose_of_the_stopped_home_drug_is_given_after_the_result(patient_factory, home_cr) -> None:
    home_cr["cr"] = 2.0
    patient = _admitted_on(patient_factory, "Apixaban", "5mg", "bid")
    order = _home_order(patient, "jp")
    result = _creatinine(6.0, _day_start(1) + timedelta(hours=12))
    orders = [order, *_review(patient, [order], [result], "JP", 1)]
    mars: list[MedicationAdministration] = []
    for day in range(4):
        mars += generate_mar(patient, orders, day, ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))
    kept = [m for m in supersede_orders(orders, drop_doses_after_stop(orders, mars)) if m.order_id == order.order_id]
    assert kept, "the doses before the result stand"
    assert all((m.actual_datetime or m.scheduled_datetime) < result.result_datetime for m in kept)


def test_a_result_in_the_same_band_keeps_the_home_drug(patient_factory, home_cr) -> None:
    home_cr["cr"] = 2.0
    patient = _admitted_on(patient_factory, "Apixaban", "5mg", "bid")
    order = _home_order(patient, "jp")
    assert _review(patient, [order], [_creatinine(2.6, _day_start(1) + timedelta(hours=7))], "JP", 1) == []


def test_a_result_before_the_order_is_read(patient_factory, home_cr) -> None:
    """The admission order is decided from the usual creatinine, not from a
    result: a creatinine resulted before it (an emergency work-up) is
    reviewed, and the stop is written from the order on."""
    home_cr["cr"] = 2.0
    patient = _admitted_on(patient_factory, "Warfarin", "3mg", "daily")
    order = _home_order(patient, "jp")
    early = _creatinine(6.0, ADMIT - timedelta(minutes=30))
    orders = [order, *_review(patient, [order], [early], "JP", 0)]
    marker = orders[1]
    assert marker.stop_reason == "renal_withhold" and marker.ordered_datetime > order.ordered_datetime
    # The marker ends the order's course (a marker at the order's own time would not).
    assert [c.stop_datetime for c in medication_courses_in_time_order(orders)] == [marker.ordered_datetime]
    mars: list[MedicationAdministration] = []
    for day in range(3):
        mars += generate_mar(patient, orders, day, ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))
    assert [m for m in drop_doses_after_stop(orders, mars) if m.status == "given"] == []


def test_the_venous_thromboembolism_limit_applies_in_a_vte_stay(patient_factory, home_cr) -> None:
    """A clearance of 25.8 mL/min (creatinine 3.0) is within the atrial
    fibrillation use of the JP apixaban insert but below its venous
    thromboembolism limit (29)."""
    home_cr["cr"] = 1.0
    patient = _admitted_on(patient_factory, "Apixaban", "5mg", "bid")
    result = _creatinine(3.0, _day_start(1) + timedelta(hours=7))
    order = _home_order(patient, "jp")
    assert _review(patient, [order], [result], "JP", 1) == []
    order = _home_order(patient, "jp", "pulmonary_embolism")
    (marker,) = _review(patient, [order], [result], "JP", 1, "pulmonary_embolism")
    assert marker.stop_reason == "renal_withhold"


def test_a_band_change_replaces_the_home_drug_and_a_recovery_restores_it(patient_factory, home_cr) -> None:
    """US edoxaban 60 mg daily ordered at 77.3 mL/min; a creatinine of 2.0
    (38.9 mL/min) gives the 15-50 band's 30 mg from the next dose, and a
    recovered creatinine of 1.0 the written 60 mg again."""
    home_cr["cr"] = 1.0
    patient = _admitted_on(patient_factory, "Edoxaban", "60mg", "daily")
    order = _home_order(patient, "us")
    assert (order.dose_quantity, order.renal_dose_adjusted) == (60.0, False)
    worse = _creatinine(2.0, _day_start(1) + timedelta(hours=7))
    marker, lower = _review(patient, [order], [worse], "US", 1)
    assert (marker.stops_order_id, marker.stop_reason) == (order.order_id, "renal_dose_change")
    assert (lower.prior_order_id, lower.dose_quantity, lower.dose_unit, lower.frequency) == (
        order.order_id,
        30.0,
        "mg",
        order.frequency,
    )
    assert lower.renal_dose_adjusted and lower.renal_crcl_ml_per_minute == pytest.approx(38.9, abs=0.1)
    assert lower.clinical_intent.startswith("Home medication (continue): Edoxaban 30mg")
    assert "39 mL/min" in lower.clinical_intent and "60mg" in lower.clinical_intent
    assert "30mg" in lower.clinical_intent_ja and "39 mL/分" in lower.clinical_intent_ja
    better = _creatinine(1.0, _day_start(3) + timedelta(hours=7))
    marker2, restored = _review(patient, [order, marker, lower], [worse, better], "US", 3)
    assert marker2.stops_order_id == lower.order_id
    assert (restored.dose_quantity, restored.renal_dose_adjusted) == (60.0, False)
    assert restored.clinical_intent.startswith("Home medication (continue): Edoxaban 60mg")


def test_a_home_drug_lowered_at_admission_is_restored_from_its_home_dose(patient_factory, home_cr) -> None:
    """Placed at the band's 30 mg (usual creatinine 2.0); the stay's
    creatinine of 1.0 gives the home 60 mg again."""
    home_cr["cr"] = 2.0
    patient = _admitted_on(patient_factory, "Edoxaban", "60mg", "daily")
    order = _home_order(patient, "us")
    assert (order.dose_quantity, order.renal_dose_adjusted) == (30.0, True)
    assert order.renal_written_regimen["dose_quantity"] == 60.0
    _marker, restored = _review(patient, [order], [_creatinine(1.0, _day_start(1) + timedelta(hours=7))], "US", 1)
    assert (restored.dose_quantity, restored.dose_unit, restored.renal_dose_adjusted) == (60.0, "mg", False)
    assert restored.clinical_intent.startswith("Home medication (continue): Edoxaban 60mg")


def test_a_home_drug_without_a_band_in_the_country_is_not_reviewed(patient_factory, home_cr) -> None:
    home_cr["cr"] = 1.0
    patient = _admitted_on(patient_factory, "Warfarin", "3mg", "daily")
    order = _home_order(patient, "us")
    assert _review(patient, [order], [_creatinine(6.0, _day_start(1) + timedelta(hours=7))], "US", 1) == []


def test_renal_withhold_is_a_stop_reason() -> None:
    assert sm.STOP_REASON_RENAL_WITHHOLD == "renal_withhold" and "renal_withhold" in sm.STOP_REASONS
    assert drug_key("Apixaban") == "apixaban"
