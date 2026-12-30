"""Issue #4783: a potassium drawn late in a hospital day is resulted with the
next day's results, after that day's doses were charted; a potassium chloride
dose scheduled after a result at or above the hold level is held once the
result is known, and a dose before it stays given."""

from datetime import datetime

from clinosim.modules.drug_safety.hyperkalemia import PotassiumHold, hold_supplement_doses_after_late_results
from clinosim.types.encounter import MedicationAdministration


def _dose(at: datetime, drug: str = "Potassium Chloride") -> MedicationAdministration:
    return MedicationAdministration(
        order_id="O1",
        drug_id="potassium_chloride",
        drug_name=drug,
        scheduled_datetime=at,
        actual_datetime=at,
        status="given",
    )


def test_dose_after_late_high_result_is_held() -> None:
    hold = PotassiumHold(
        hold_start=None, value=5.2, history=((datetime(2024, 6, 16, 7, 36), 3.7), (datetime(2024, 6, 16, 11, 0), 5.2))
    )
    before, after = _dose(datetime(2024, 6, 16, 8, 0)), _dose(datetime(2024, 6, 16, 12, 0))
    assert hold_supplement_doses_after_late_results([before, after], hold) == 1
    assert before.status == "given"
    assert after.status == "held" and after.hold_reason == "K 5.2 mmol/L" and after.actual_datetime is None


def test_other_drugs_and_low_results_untouched() -> None:
    hold = PotassiumHold(hold_start=None, value=4.1, history=((datetime(2024, 6, 16, 7, 36), 4.1),))
    dose = _dose(datetime(2024, 6, 16, 12, 0))
    other = _dose(datetime(2024, 6, 16, 12, 0), drug="Normal Saline")
    assert hold_supplement_doses_after_late_results([dose, other], hold) == 0
    assert dose.status == other.status == "given"
    assert hold_supplement_doses_after_late_results([dose], None) == 0
