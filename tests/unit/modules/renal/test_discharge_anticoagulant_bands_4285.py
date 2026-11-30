"""Oral anticoagulant discharge rules of each country (Issue #4285).

The Japanese package inserts contraindicate apixaban below a creatinine
clearance of 15 mL/min (エリキュース錠 2.4 / 9.2.1, non-valvular atrial
fibrillation) and warfarin in severe renal impairment (ワーファリン錠 2.3 /
9.2.1, "重篤な腎障害"; the insert names no clearance, read as below 15 mL/min,
the 腎不全 of the DOAC inserts). Neither insert states a clearance dose band.
The US labels need no renal rule: ELIQUIS 8.6 doses by age, weight and serum
creatinine (Issue #4251) and recommends no adjustment for dialysis; warfarin
8.6 says "No dosage adjustment is necessary for patients with renal
impairment". A discharge rule may therefore be a withhold without a band.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalAntibioticDosing,
    _rules,
    discharge_renal_dose,
    has_discharge_band,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("drug", "dose", "per_day"),
    [("apixaban", "5mg PO BID", 2), ("apixaban", "2.5mg PO BID", 2), ("warfarin", "1-5mg PO daily", 1)],
)
@pytest.mark.parametrize(
    ("crcl", "withhold"),
    [(60.0, False), (30.0, False), (15.0, False), (14.6, False), (14.4, True), (5.0, True)],
)
def test_jp_withheld_below_15(drug: str, dose: str, per_day: int, crcl: float, withhold: bool) -> None:
    decision = discharge_renal_dose(drug, "JP", dose, per_day, crcl)
    assert decision is not None
    assert decision.withhold is withhold
    if not withhold:
        # No clearance band: the written dose stays (the apixaban 2.5 mg of
        # the counted criteria, Issue #4251, is decided before).
        assert (decision.dose, decision.adjusted) == (dose, False)


@pytest.mark.parametrize("drug", ["apixaban", "warfarin"])
def test_us_has_no_renal_rule(drug: str) -> None:
    assert not has_discharge_band(drug, "US")
    assert discharge_renal_dose(drug, "US", "5mg PO BID", 2, 5.0) is None


def test_a_discharge_rule_without_bands_needs_a_withhold() -> None:
    data = _rules().model_dump()
    data["discharge_oral"]["warfarin"]["JP"]["withhold_max_crcl"] = None
    with pytest.raises(ValidationError, match="withhold_max_crcl"):
        RenalAntibioticDosing.model_validate(data)


def test_an_antibiotic_rule_still_needs_a_band() -> None:
    data = _rules().model_dump()
    data["drugs"]["meropenem"]["US"]["bands"] = []
    with pytest.raises(ValidationError, match="band"):
        RenalAntibioticDosing.model_validate(data)
