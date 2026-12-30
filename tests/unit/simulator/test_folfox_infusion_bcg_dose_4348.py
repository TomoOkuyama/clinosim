"""Issue #4348: a FOLFOX cycle charts the fluorouracil bolus and the 22-hour
infusion as two orders and two administrations, the infusion with its start and
end; a BCG instillation is one vial of the product coded in the country (TICE
BCG in the US, Immunobladder 80 mg in Japan), not the first number of a list of
alternatives."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timedelta

import pytest

from clinosim import determinism
from clinosim.modules.order.absolute_dose import absolute_dose
from clinosim.modules.output.fhir_r4.lib.dosage import build_dosage_instruction
from clinosim.modules.output.fhir_r4.medications.medications import _build_medication_admin
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile
from tests.invariants.cif import RecordView
from tests.invariants.medication import administration_violations, running_twice_violations

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 2, 10, 10, 0)


def _visit(regimen: str, chronic_code: str, country: str):
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    rec = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=_VISIT,
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code=chronic_code,
        followup_spec=chemo_visit_spec(f"chemo_regimens:{regimen}", 1),
        country=country,
    )
    return patient, rec


def _jsonable(value: object) -> object:
    iso = getattr(value, "isoformat", None)
    return iso() if iso else getattr(value, "value", str(value))


def _fluorouracil(rec):
    orders = [o for o in rec.orders if o.display_name == "Fluorouracil"]
    mars = {m.order_id: m for m in rec.medication_administrations}
    return [(o, mars[o.order_id]) for o in orders]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_folfox_charts_the_bolus_and_the_22_hour_infusion(country: str) -> None:
    patient, rec = _visit("FOLFOX", "C18", country)
    [(bolus, bolus_mar), (infusion, infusion_mar)] = _fluorouracil(rec)
    # The bolus: 400 mg/m2, the amount given from the body surface area.
    assert (bolus.dose_quantity, bolus.dose_unit) == (400.0, "mg/m2")
    mg = absolute_dose(400.0, "mg/m2", patient.height_cm, patient.weight_kg)
    assert mg is not None and bolus_mar.dose == f"{mg[0]:g}mg"
    # The infusion: 600 mg/m2 over 22 hours (oxaliplatin label 2.1) from the pump connection.
    assert (infusion.dose_quantity, infusion.dose_unit) == (600.0, "mg/m2")
    total = absolute_dose(600.0, "mg/m2", patient.height_cm, patient.weight_kg)
    assert total is not None and infusion_mar.dose == f"{total[0]:g}mg"
    start = infusion_mar.actual_datetime
    assert start is not None and start >= bolus_mar.actual_datetime
    assert infusion.single_dose
    assert infusion.administration_start == start
    assert infusion.administration_end == start + timedelta(hours=22)
    assert infusion.end_datetime == start + timedelta(hours=22)
    # The pump is connected during the visit.
    [enc] = rec.encounters
    assert enc.admission_datetime <= start <= enc.discharge_datetime


@pytest.mark.parametrize("country", ["US", "JP"])
def test_fhir_states_the_infusion_period(country: str) -> None:
    patient, rec = _visit("FOLFOX", "C18", country)
    [_, (infusion, infusion_mar)] = _fluorouracil(rec)
    order = asdict(infusion)
    dosage = build_dosage_instruction(order, country, (patient.height_cm, patient.weight_kg))
    assert dosage is not None
    repeat = dosage["timing"]["repeat"]
    assert (repeat["duration"], repeat["durationUnit"]) == (22, "h")
    ma = _build_medication_admin(
        asdict(infusion_mar),
        patient.patient_id,
        0,
        country,
        encounter_id=infusion.encounter_id,
        parent_order=order,
        encounter_type="outpatient",
    )
    period = ma["effectivePeriod"]
    start = datetime.fromisoformat(str(period["start"]))
    end = datetime.fromisoformat(str(period["end"]))
    assert end - start == timedelta(hours=22)
    assert ma["dosage"]["dose"]["code"] == "mg"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_two_fluorouracil_orders_keep_the_medication_invariants(country: str) -> None:
    patient, rec = _visit("FOLFOX", "C18", country)
    patient.visit_ledger.chemo_marrow_scores.clear()  # tuple-keyed ledger notes are not JSON (Issue #4712)
    record = json.loads(json.dumps(asdict(rec), default=_jsonable))
    view = RecordView(record=record, snapshot=None)
    assert list(administration_violations(view)) == []
    assert list(running_twice_violations(view)) == []


def _bcg(rec):
    [order] = [o for o in rec.orders if o.display_name == "BCG"]
    [mar] = [m for m in rec.medication_administrations if m.order_id == order.order_id]
    return order, mar


def test_us_bcg_is_one_vial_of_tice_bcg() -> None:
    patient, rec = _visit("BCG_intravesical", "C67", "US")
    order, mar = _bcg(rec)
    assert (order.dose_quantity, order.dose_unit) == (1.0, "vial")
    assert order.dose_text_en == "1 vial"
    dosage = build_dosage_instruction(asdict(order), "US", (patient.height_cm, patient.weight_kg))
    assert dosage is not None
    assert dosage["doseAndRate"][0]["doseQuantity"]["code"] == "{vial}"
    ma = _build_medication_admin(
        asdict(mar), patient.patient_id, 0, "US", encounter_id=order.encounter_id, parent_order=asdict(order)
    )
    assert (ma["dosage"]["dose"]["value"], ma["dosage"]["dose"]["code"]) == (1.0, "{vial}")


def test_jp_bcg_is_one_80_mg_vial_of_immunobladder() -> None:
    _, rec = _visit("BCG_intravesical", "C67", "JP")
    order, mar = _bcg(rec)
    assert (order.dose_quantity, order.dose_unit) == (80.0, "mg")
    assert mar.dose == "80mg"
