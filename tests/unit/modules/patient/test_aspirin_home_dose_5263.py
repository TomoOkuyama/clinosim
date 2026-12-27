"""Issue #5263: chronic aspirin is the country's low-dose tablet."""

import pytest

from clinosim.modules.patient.activator import derive_home_medications
from clinosim.types.patient import ChronicCondition


@pytest.mark.parametrize(("country", "dose"), [("US", "81mg"), ("JP", "100mg")])
@pytest.mark.parametrize("code", ["I25", "I63"])
def test_chronic_aspirin_dose_by_country(country: str, dose: str, code: str) -> None:
    doses: set[str] = set()
    for i in range(30):
        meds = derive_home_medications(
            [ChronicCondition(code=code, system="icd-10-cm")], country=country, patient_id=f"P{i}", patient_age=70
        )
        picked = [m.dose for m in meds if m.drug_id == "aspirin"]
        assert len(picked) <= 1
        doses.update(picked)
    assert doses == {dose}
