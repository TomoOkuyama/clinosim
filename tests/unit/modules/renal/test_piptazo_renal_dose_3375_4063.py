"""Issue #4063: a US piperacillin / tazobactam order of 3.375 g every 6 hours is
dosed by the creatinine clearance from the "All Indications (except nosocomial
pneumonia)" column of the label's Table 1 (section 2.3), beside the 4.5 g order
that follows the nosocomial pneumonia column."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from clinosim.modules.order.engine import protocol_medication_orders
from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalAntibioticDosing,
    RenalDoseContext,
    _load_rules,
    apply_renal_dose,
)
from clinosim.types.encounter import Order, OrderResult

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 3, 28, 15, 0)
_AGE, _WEIGHT = 70, 70.0


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """The weight charted on the encounter is the test patient's weight."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: _WEIGHT,
    )


def _order(dose: str) -> Order:
    (order,) = protocol_medication_orders(
        {"drug_id": "piperacillin_tazobactam", "dose": dose},
        order_id="ORD-E1-ADM-M01",
        encounter_id="E1",
        patient_id="P1",
        country="US",
        ordered_datetime=_ADM + timedelta(hours=1),
        ordered_by="DR",
    )
    return order


@pytest.fixture
def _dosed(patient_factory):
    patient = patient_factory(patient_id="P1", age=_AGE, sex="M", date_of_birth=date(2026 - _AGE, 3, 28))

    def dosed(dose: str, crcl: float, country: str = "US") -> Order:
        return _decided(patient, dose, crcl, country)

    return dosed


def _decided(patient, dose: str, crcl: float, country: str) -> Order:
    """``dose`` of piperacillin / tazobactam decided for a man whose
    Cockcroft-Gault clearance is ``crcl`` mL/min."""
    creatinine = (140 - _AGE) * _WEIGHT / (72 * crcl)
    result = OrderResult(
        result_datetime=_ADM + timedelta(minutes=30),
        performed_by="T",
        lab_name="Creatinine",
        value=creatinine,
        unit="mg/dL",
        flag="",
    )
    order = _order(dose)
    apply_renal_dose(order, patient, _ADM, _ADM + timedelta(hours=1), RenalDoseContext([result], country))
    return order


def _regimen(order: Order) -> tuple:
    return (order.dose_quantity, order.dose_unit, order.frequency, order.frequency_per_day, order.renal_dose_adjusted)


@pytest.mark.parametrize(
    ("crcl", "regimen"),
    [
        # Table 1, All Indications (except nosocomial pneumonia): greater than 40
        # mL/min 3.375 every 6 hours (unchanged); 20 to 40 2.25 every 6 hours;
        # less than 20 2.25 every 8 hours.
        (60, (3.375, "g", "Q6H", 4, False)),
        (41, (3.375, "g", "Q6H", 4, False)),
        (40, (2.25, "g", "Q6H", 4, True)),
        (30, (2.25, "g", "Q6H", 4, True)),
        (20, (2.25, "g", "Q6H", 4, True)),
        (19, (2.25, "g", "Q8H", 3, True)),
        (10, (2.25, "g", "Q8H", 3, True)),
    ],
)
def test_us_3375_order_follows_the_all_indications_column(_dosed, crcl: float, regimen: tuple) -> None:
    order = _dosed("3.375g IV q6h", crcl)
    assert order.renal_crcl_ml_per_minute == pytest.approx(crcl, abs=0.1)
    assert _regimen(order) == regimen
    if order.renal_dose_adjusted:
        assert order.display_name.endswith("2.25g IV " + order.frequency.lower())


@pytest.mark.parametrize(
    ("crcl", "regimen"),
    [
        # The 4.5 g order keeps the nosocomial pneumonia column.
        (41, (4.5, "g", "Q6H", 4, False)),
        (30, (3.375, "g", "Q6H", 4, True)),
        (15, (2.25, "g", "Q6H", 4, True)),
    ],
)
def test_us_4500_order_keeps_the_nosocomial_pneumonia_column(_dosed, crcl: float, regimen: tuple) -> None:
    assert _regimen(_dosed("4.5g IV q6h", crcl)) == regimen


def test_a_dose_of_no_column_and_jp_are_not_adjusted(_dosed) -> None:
    assert _regimen(_dosed("2.25g IV q6h", 15)) == (2.25, "g", "Q6H", 4, False)
    jp = _dosed("3.375g IV q6h", 15, "JP")
    assert not jp.renal_dose_adjusted and jp.renal_crcl_ml_per_minute is None


def test_the_3375_column_is_loaded_as_the_label_states() -> None:
    rule = _load_rules().drugs["piperacillin_tazobactam"]["US"]
    assert rule.reference_dose_mg == 4500
    assert [(b.max_crcl, b.dose_factor, b.interval_hours) for b in rule.bands] == [(19, 0.5, 6), (40, 0.75, 6)]
    (column,) = rule.columns
    assert column.reference_dose_mg == 3375
    assert [(b.max_crcl, b.dose_mg, b.interval_hours) for b in column.bands] == [(19, 2250, 8), (40, 2250, 6)]
    assert "JP" not in _load_rules().drugs["piperacillin_tazobactam"]


def test_a_column_needs_its_own_distinct_reference_dose() -> None:
    base = {
        "cockcroft_gault": _load_rules().cockcroft_gault.model_dump(),
        "review_stability": _load_rules().review_stability.model_dump(),
        "oral_withhold_reason": _load_rules().oral_withhold_reason,
        "venous_thromboembolism": _load_rules().venous_thromboembolism.model_dump(),
    }
    band = {"max_crcl": 40, "dose_mg": 2250, "interval_hours": 6}

    def rule(**kwargs) -> dict:
        return {**base, "drugs": {"x": {"US": {"bands": [band], **kwargs}}}}

    ok = RenalAntibioticDosing.model_validate(
        rule(reference_dose_mg=4500, columns=[{"reference_dose_mg": 3375, "bands": [band]}])
    )
    assert ok.drugs["x"]["US"].columns[0].reference_dose_mg == 3375
    for bad in (
        rule(columns=[{"reference_dose_mg": 3375, "bands": [band]}]),  # the rule's own column has no dose
        rule(reference_dose_mg=3375, columns=[{"reference_dose_mg": 3375, "bands": [band]}]),  # the same dose twice
        rule(reference_dose_mg=4500, columns=[{"bands": [band]}]),  # a column without a dose
        rule(
            reference_dose_mg=4500, columns=[{"reference_dose_mg": 3375, "bands": [band], "first_dose_unchanged": True}]
        ),
    ):
        with pytest.raises(ValidationError):
            RenalAntibioticDosing.model_validate(bad)
