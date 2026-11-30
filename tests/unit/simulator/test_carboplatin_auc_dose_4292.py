"""Issue #4292: the carboplatin of a CarboPem cycle is given in mg — the
Calvert dose for the Cockcroft-Gault clearance from the visit's pre-treatment
creatinine — and the order, the administration and their FHIR resources state
the same amount."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.modules.order.absolute_dose import calvert_dose
from clinosim.modules.output.fhir_r4.lib.dosage import build_dosage_instruction
from clinosim.modules.output.fhir_r4.medications.medications import _build_medication_admin
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, creatinine_clearance
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 2, 10, 10, 0)


def _carbopem_visit(country: str, sex: str = "M", weight_kg: float = 70.0):
    patient = PatientProfile(patient_id="POP-000001", sex=sex, age=68, height_cm=170.0, weight_kg=weight_kg)
    rec = _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=_VISIT,
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code="C34",
        followup_spec=chemo_visit_spec("chemo_regimens:CarboPem", 1),
        country=country,
    )
    return patient, rec


def _carboplatin(rec):
    [order] = [o for o in rec.orders if o.display_name == "Carboplatin"]
    [mar] = [m for m in rec.medication_administrations if m.order_id == order.order_id]
    return order, mar


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("sex", ["M", "F"])
def test_carboplatin_is_given_as_the_calvert_dose_of_the_visit_clearance(country: str, sex: str) -> None:
    patient, rec = _carbopem_visit(country, sex)
    order, mar = _carboplatin(rec)
    # The cycle draws a creatinine before dosing; it is resulted before the drug.
    [creatinine] = [r for r in rec.lab_results if r.lab_name == "Creatinine"]
    assert creatinine.result_datetime <= mar.actual_datetime
    crcl = creatinine_clearance(
        patient,
        rec.encounters[0].encounter_id,
        _VISIT,
        mar.actual_datetime,
        RenalDoseContext(rec.lab_results, country),
    )
    assert crcl is not None
    mg = calvert_dose(5.0, crcl)
    assert mar.dose == f"{mg:g}mg"
    assert (order.dose_quantity, order.dose_unit) == (mg, "mg")
    # The order keeps the prescribed target as its text.
    assert order.dose_text_en == "AUC5"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_fhir_request_and_administration_state_the_same_mg(country: str) -> None:
    patient, rec = _carbopem_visit(country)
    order, mar = _carboplatin(rec)
    order_dict = asdict(order)
    dosage = build_dosage_instruction(order_dict, country, (patient.height_cm, patient.weight_kg))
    assert dosage is not None
    mr_dose = dosage["doseAndRate"][0]["doseQuantity"]
    ma = _build_medication_admin(
        asdict(mar),
        patient.patient_id,
        0,
        country,
        encounter_id=order.encounter_id,
        parent_order=order_dict,
        encounter_type="outpatient",
    )
    ma_dose = ma["dosage"]["dose"]
    assert (mr_dose["value"], mr_dose["code"]) == (order.dose_quantity, "mg")
    assert (ma_dose["value"], ma_dose["code"]) == (order.dose_quantity, "mg")


def test_a_high_clearance_is_capped_at_the_maximum_dose() -> None:
    # A heavy patient's clearance is above 125 mL/min: the dose is 5 x 150 mg.
    _, rec = _carbopem_visit("US", weight_kg=160.0)
    order, mar = _carboplatin(rec)
    assert mar.dose == "750mg"
    assert order.dose_quantity == 750.0


def test_per_m2_agents_of_the_cycle_are_unchanged() -> None:
    _, rec = _carbopem_visit("US")
    [pem] = [o for o in rec.orders if o.display_name == "Pemetrexed"]
    [mar] = [m for m in rec.medication_administrations if m.order_id == pem.order_id]
    assert (pem.dose_quantity, pem.dose_unit) == (500.0, "mg/m2")
    assert mar.dose == "909mg"
