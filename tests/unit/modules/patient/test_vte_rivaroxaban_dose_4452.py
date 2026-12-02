"""Chronic rivaroxaban for VTE (I26 / I82) is the dose of each country's label (Issue #4452).

PMDA Xarelto tablets 10 mg / 15 mg (revised 2026-10, 11th edition), 6. Dosage and
administration, venous thromboembolism: 15 mg twice daily for the first 3 weeks, then
15 mg once daily. US label: 15 mg twice daily for 21 days, then 20 mg once daily.
"""

from __future__ import annotations

import pytest

from clinosim.modules.patient.activator import derive_home_medications
from clinosim.types.patient import ChronicCondition

pytestmark = pytest.mark.unit

_PATIENTS = 120


def _riva(country: str, icd: str) -> dict[str, str]:
    """patient id -> dose of the chronic rivaroxaban the patient is given."""
    out: dict[str, str] = {}
    for i in range(_PATIENTS):
        pid = f"pt-vte-{i}"
        meds = derive_home_medications(
            [ChronicCondition(code=icd, system="icd-10-cm")], country=country, patient_id=pid
        )
        for m in meds:
            if (m.drug_name or "").lower() == "rivaroxaban":
                out[pid] = m.dose
    return out


@pytest.mark.parametrize("icd", ["I26", "I82"])
@pytest.mark.parametrize(("country", "dose"), [("US", "20mg"), ("JP", "15mg")])
def test_vte_chronic_rivaroxaban_dose_per_country(icd: str, country: str, dose: str) -> None:
    given = _riva(country, icd)
    assert given, "the seeded patients include rivaroxaban users"
    assert set(given.values()) == {dose}


@pytest.mark.parametrize("icd", ["I26", "I82"])
def test_the_same_patients_take_rivaroxaban_in_both_countries(icd: str) -> None:
    """One entry per country: the categorical draw over the anticoagulants is unchanged."""
    assert set(_riva("US", icd)) == set(_riva("JP", icd))
