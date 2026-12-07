"""Issue #4646: a patient on maintenance dialysis takes the label's hemodialysis row of a renally
dosed antibiotic (dose, interval and the supplemental dose after each session where the label
states one) instead of the clearance band, at placement, at the daily review and for the antibiotics
of a stay's infections. A drug whose label states no hemodialysis row keeps its lowest band. An oral
band drug is decided at the lowest band (no oral label read states a hemodialysis dose)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.order.renal_placement import decide_renal_dose_at_placement, renal_dose_changes
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalDoseContext,
    oral_band_decision,
    oral_renal_dose_at_placement,
)
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import (  # noqa: F401
    _ADM,
    _charted_weight,
    _creatinine,
    _order,
    _patient,
)

pytestmark = pytest.mark.unit

_NORMAL = 1.0  # mg/dL: a clearance of about 65 mL/min, above every band of the drugs below


def _dialysed() -> SimpleNamespace:
    patient = _patient()
    patient.maintenance_dialysis = True
    return patient


def _placed(drug: str, dose: str, country: str, patient: SimpleNamespace, creatinine: float = _NORMAL):
    order = _order(drug, dose, country)
    results = [_creatinine(creatinine, _ADM)]
    decide_renal_dose_at_placement(order, patient, _ADM, RenalDoseContext(results, country, creatinine))
    return order


@pytest.mark.parametrize(
    ("drug", "dose", "country", "regimen", "supplement"),
    [
        # "Hemodialysis 2.25 every 12 hours" (3.375 g column), "0.75 g ... following each hemodialysis session"
        ("piperacillin_tazobactam", "3.375g IV q6h", "US", (2.25, "g", "Q12H"), "750 mg"),
        ("piperacillin_tazobactam", "4.5g IV q6h", "US", (2.25, "g", "Q8H"), "750 mg"),
        ("levofloxacin", "750mg IV daily", "US", (500.0, "mg", "Q48H"), None),
        ("aztreonam", "2g IV q8h", "US", (500.0, "mg", "Q8H"), "250 mg"),
        ("imipenem_cilastatin", "500mg IV q6h", "US", (200.0, "mg", "Q6H"), None),
        ("cefepime", "1g IV q8h", "US", (500.0, "mg", "DAILY"), None),
        ("cefepime", "1g IV q12h", "JP", (500.0, "mg", "DAILY"), None),
        ("ciprofloxacin", "400mg IV q12h", "JP", (200.0, "mg", "DAILY"), None),
        ("famotidine", "20mg IV q12h", "JP", (5.0, "mg", "DAILY"), None),
    ],
)
def test_a_dialysis_patient_takes_the_label_hemodialysis_row(drug, dose, country, regimen, supplement) -> None:
    order = _placed(drug, dose, country, _dialysed())  # a normal creatinine: the clearance band is no band
    assert (order.dose_quantity, order.dose_unit, order.frequency) == regimen
    assert order.renal_dose_adjusted
    assert "maintenance hemodialysis" in order.clinical_intent and "維持透析" in order.clinical_intent_ja
    assert ("supplemental dose of " + str(supplement) in order.clinical_intent) == (supplement is not None)
    assert ("追加投与" in order.clinical_intent_ja) == (supplement is not None)
    # The same order of a patient who is not on dialysis is dosed by the clearance, not for hemodialysis.
    other = _placed(drug, dose, country, _patient())
    assert "hemodialysis" not in other.clinical_intent and "透析" not in other.clinical_intent_ja


@pytest.mark.parametrize(
    ("drug", "dose", "country", "regimen"),
    [
        ("meropenem", "1g IV q8h", "US", (500.0, "mg", "DAILY")),  # US label: inadequate information on hemodialysis
        ("meropenem", "1g IV q8h", "JP", (500.0, "mg", "DAILY")),  # JP insert: timing only
        ("cefazolin", "2g IV q8h", "US", (1.0, "g", "DAILY")),
        ("ampicillin_sulbactam", "3g IV q6h", "US", (3.0, "g", "DAILY")),
        ("ciprofloxacin", "400mg IV q12h", "US", (400.0, "mg", "DAILY")),
        ("famotidine", "20mg IV q12h", "US", (10.0, "mg", "Q12H")),
    ],
)
def test_a_drug_without_a_hemodialysis_row_keeps_its_lowest_band(drug, dose, country, regimen) -> None:
    order = _placed(drug, dose, country, _dialysed())
    assert (order.dose_quantity, order.dose_unit, order.frequency) == regimen
    assert "lowest renal function band" in order.clinical_intent and "最も低い腎機能区分" in order.clinical_intent_ja


def test_the_label_fixed_first_dose_is_kept_for_a_dialysis_patient() -> None:
    order = _placed("levofloxacin", "750mg IV daily", "US", _dialysed())
    assert order.renal_first_dose and order.renal_first_dose_name


def test_the_daily_review_keeps_the_dialysis_regimen() -> None:
    patient = _dialysed()
    order = _placed("piperacillin_tazobactam", "3.375g IV q6h", "US", patient)
    later = _creatinine(6.0, _ADM + timedelta(days=1, hours=2))  # a result after the first dose
    changes = renal_dose_changes(
        [order],
        patient,
        _ADM,
        RenalDoseContext([_creatinine(_NORMAL, _ADM), later], "US", _NORMAL),
        day=1,
        not_before=datetime.combine(_ADM.date() + timedelta(days=1), datetime.min.time()),
        encounter_id="E1",
        patient_id="P1",
        ordered_by="DR",
    )
    assert changes == []


def test_an_oral_band_drug_of_a_dialysis_patient_is_decided_at_the_lowest_band() -> None:
    # Edoxaban US: withheld below 15 mL/min; at a clearance of 90 the dialysed patient is still withheld.
    plain = oral_band_decision("edoxaban", "US", "60mg", 1, 90.0)
    dialysed = oral_band_decision("edoxaban", "US", "60mg", 1, 90.0, dialysis=True)
    assert plain is not None and not plain.withhold
    assert dialysed is not None and dialysed.withhold
    # Enoxaparin US has no withhold limit: its lowest band dose (30 mg once daily).
    enoxaparin = oral_band_decision("enoxaparin", "US", "40mg", 1, 90.0, dialysis=True)
    assert enoxaparin is not None and not enoxaparin.withhold and enoxaparin.dose.startswith("30")


def test_the_admission_order_of_a_home_oral_drug_reads_the_marker() -> None:
    context = RenalDoseContext([], "US", _NORMAL)
    args = ("edoxaban", "60mg", 1, None, "E1", _ADM, _ADM, context)
    plain = oral_renal_dose_at_placement(args[0], args[1], args[2], _patient(), *args[4:])
    dialysed = oral_renal_dose_at_placement(args[0], args[1], args[2], _dialysed(), *args[4:])
    assert plain is not None and not plain.decision.withhold
    assert dialysed is not None and dialysed.decision.withhold
