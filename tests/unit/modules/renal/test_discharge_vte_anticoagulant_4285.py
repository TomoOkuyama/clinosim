"""Oral anticoagulant renal limits of the venous thromboembolism indication (Issue #4285).

The labels set a stricter clearance limit when the drug treats venous
thromboembolism (deep vein thrombosis or pulmonary embolism) or prevents its
recurrence:

- JP apixaban (エリキュース錠 2.5 / 9.2.3): "重度の腎障害（CLcr30mL/min未満）"
  for the VTE indication; below 15 mL/min (2.4 / 9.2.1) otherwise.
- JP rivaroxaban (イグザレルト錠 2.13 / 9.2.2): "重度の腎障害（成人ではクレアチニン
  クリアランス30mL/min未満…）" for the VTE indication; 2.12 / 9.2.1 "腎不全
  （クレアチニンクリアランス15mL/min未満）" otherwise.
- US rivaroxaban (XARELTO 2.1, 8.6): treatment of DVT and/or PE "CrCl <15
  mL/min Avoid Use"; no limit for non-valvular atrial fibrillation.

A drug treats venous thromboembolism when the stay is a venous
thromboembolism stay or the patient carries a VTE condition.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from clinosim.modules.renal.renal_antibiotic_dose import (
    RenalAntibioticDosing,
    _rules,
    discharge_renal_dose,
    has_discharge_band,
    treats_venous_thromboembolism,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("drug", "dose", "per_day"),
    [("apixaban", "5mg PO BID", 2), ("rivaroxaban", "15mg PO daily", 1)],
)
@pytest.mark.parametrize(
    ("crcl", "withhold"),
    [(60.0, False), (30.0, False), (29.6, False), (29.4, True), (20.0, True), (14.0, True)],
)
def test_jp_vte_withheld_below_30(drug: str, dose: str, per_day: int, crcl: float, withhold: bool) -> None:
    decision = discharge_renal_dose(drug, "JP", dose, per_day, crcl, vte=True)
    assert decision is not None
    assert decision.withhold is withhold
    if not withhold:
        assert (decision.dose, decision.adjusted) == (dose, False)


@pytest.mark.parametrize(
    ("drug", "dose", "per_day"),
    [("apixaban", "5mg PO BID", 2), ("rivaroxaban", "15mg PO daily", 1)],
)
@pytest.mark.parametrize(("crcl", "withhold"), [(29.0, False), (20.0, False), (15.0, False), (14.4, True)])
def test_jp_other_indication_withheld_below_15(drug: str, dose: str, per_day: int, crcl: float, withhold: bool) -> None:
    decision = discharge_renal_dose(drug, "JP", dose, per_day, crcl)
    assert decision is not None
    assert decision.withhold is withhold


@pytest.mark.parametrize(("crcl", "withhold"), [(30.0, False), (15.0, False), (14.6, False), (14.4, True)])
def test_us_rivaroxaban_vte_withheld_below_15(crcl: float, withhold: bool) -> None:
    decision = discharge_renal_dose("rivaroxaban", "US", "20mg PO daily", 1, crcl, vte=True)
    assert decision is not None
    assert decision.withhold is withhold


def test_us_rivaroxaban_other_indication_has_no_limit() -> None:
    assert has_discharge_band("rivaroxaban", "US")
    decision = discharge_renal_dose("rivaroxaban", "US", "20mg PO daily", 1, 5.0)
    assert decision is not None and not decision.withhold
    assert decision.dose == "20mg PO daily"


@pytest.mark.parametrize("drug", ["warfarin", "edoxaban"])
def test_jp_vte_indication_does_not_change_other_drugs(drug: str) -> None:
    """The edoxaban (2.4) and warfarin (2.3) inserts state one limit for every indication."""
    for crcl, withhold in ((20.0, False), (14.0, True)):
        decision = discharge_renal_dose(drug, "JP", "30mg PO daily", 1, crcl, vte=True)
        assert decision is not None and decision.withhold is withhold


def test_us_apixaban_still_has_no_rule() -> None:
    assert discharge_renal_dose("apixaban", "US", "5mg PO BID", 2, 5.0, vte=True) is None


@pytest.mark.parametrize(
    ("chronic", "disease_id", "expected"),
    [
        (["I82.41"], "", True),
        (["I26.9"], "", True),
        (["I80.20"], "", True),
        ([], "pulmonary_embolism", True),
        ([], "deep_vein_thrombosis", True),
        (["I48.91", "N18"], "cerebral_infarction", False),
        ([], "", False),
    ],
)
def test_treats_venous_thromboembolism(patient_factory, chronic, disease_id, expected) -> None:
    patient = patient_factory(chronic_icds=chronic)
    assert treats_venous_thromboembolism(patient, disease_id) is expected


def test_a_vte_limit_is_a_discharge_rule_only() -> None:
    data = _rules().model_dump()
    data["drugs"]["meropenem"]["US"]["vte_withhold_max_crcl"] = 29
    with pytest.raises(ValidationError, match="discharge_oral rule only"):
        RenalAntibioticDosing.model_validate(data)


def test_a_vte_limit_is_not_below_the_general_one() -> None:
    data = _rules().model_dump()
    data["discharge_oral"]["apixaban"]["JP"]["vte_withhold_max_crcl"] = 10
    with pytest.raises(ValidationError, match="vte_withhold_max_crcl"):
        RenalAntibioticDosing.model_validate(data)
