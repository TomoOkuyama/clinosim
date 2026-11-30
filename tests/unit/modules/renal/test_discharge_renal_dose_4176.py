"""Oral discharge renal dose bands (Issue #4176).

The bands of ``renal_antibiotic_dosing.yaml`` ``discharge_oral`` (the schema of
the antibiotic bands, plus ``withhold_max_crcl`` for a clearance at which the
label contraindicates or does not recommend the drug) decide the dose of a
discharge prescription item for the creatinine clearance at discharge. Each
band edge is tested just above and below.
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


def _decide(drug: str, country: str, dose: str, per_day: int | None, crcl: float):
    return discharge_renal_dose(drug, country, dose, per_day, crcl)


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize(
    ("crcl", "dose", "withhold"),
    [
        (95.0, "60mg PO daily", False),
        (50.4, "30mg PO daily", False),  # rounds to 50: in the 15-50 band
        (50.6, "60mg PO daily", False),  # rounds to 51: above it
        (30.0, "30mg PO daily", False),
        (15.0, "30mg PO daily", False),  # JP 15 <= CLcr < 30: 30 mg if given
        (14.6, "30mg PO daily", False),  # rounds to 15
        (14.4, "", True),  # rounds to 14: below 15, withheld
        (12.0, "", True),
    ],
)
def test_edoxaban_bands(country: str, crcl: float, dose: str, withhold: bool) -> None:
    decision = _decide("edoxaban", country, "60mg PO daily", 1, crcl)
    assert decision is not None
    assert decision.withhold is withhold
    if not withhold:
        assert decision.dose == dose
        assert decision.adjusted is (dose != "60mg PO daily")


def test_edoxaban_written_lower_dose_is_kept() -> None:
    # The lowest applicable dose wins: an item already at 30 mg (body weight
    # 60 kg or less) is not raised and states one dose.
    decision = _decide("edoxaban", "JP", "30mg PO daily", 1, 40.0)
    assert decision is not None and not decision.withhold
    assert decision.dose == "30mg PO daily" and decision.adjusted is False


def test_band_with_another_interval_leaves_the_item() -> None:
    # The 30 mg band is once daily; an item written with another cadence (or
    # none) is not rewritten: the band states a dose for that interval only.
    for per_day in (2, None):
        decision = _decide("edoxaban", "JP", "60mg PO bid", per_day, 40.0)
        assert decision is not None and decision.dose == "60mg PO bid" and not decision.adjusted


@pytest.mark.parametrize(
    ("crcl", "dose", "withhold"),
    [
        (51.0, "666mg", False),
        (50.0, "333mg", False),
        (31.0, "333mg", False),
        (30.4, "", True),  # rounds to 30: "creatinine clearance of <= 30 mL/min" contraindicated
        (10.0, "", True),
    ],
)
def test_acamprosate_us_bands(crcl: float, dose: str, withhold: bool) -> None:
    decision = _decide("acamprosate", "US", "666mg", 3, crcl)
    assert decision is not None
    assert decision.withhold is withhold
    if not withhold:
        assert decision.dose == dose


def test_acamprosate_band_with_another_interval_leaves_the_item() -> None:
    # The 333 mg band is three times daily; an item written twice daily is not
    # rewritten (the band states a dose for that interval only).
    decision = _decide("acamprosate", "US", "666mg", 2, 40.0)
    assert decision is not None and decision.dose == "666mg" and not decision.adjusted


def test_unlisted_drug_or_country() -> None:
    # JP acamprosate: the PMDA insert names no clearance (9.2.2 "減量を考慮");
    # the antibiotics' injection bands are not discharge bands.
    assert not has_discharge_band("acamprosate", "JP")
    assert discharge_renal_dose("acamprosate", "JP", "666mg", 3, 20.0) is None
    assert not has_discharge_band("levofloxacin", "JP")
    assert has_discharge_band("edoxaban", "JP") and has_discharge_band("edoxaban", "US")
    assert has_discharge_band("acamprosate", "US")


def test_withhold_only_in_discharge_bands() -> None:
    data = _rules().model_dump()
    data["drugs"]["meropenem"]["US"]["withhold_max_crcl"] = 5
    with pytest.raises(ValidationError, match="withhold_max_crcl"):
        RenalAntibioticDosing.model_validate(data)


def test_discharge_bands_state_dose_mg() -> None:
    data = _rules().model_dump()
    data["discharge_oral"]["edoxaban"]["JP"]["bands"][0] = {
        "max_crcl": 50,
        "dose_factor": 0.5,
        "interval_hours": 24,
    }
    with pytest.raises(ValidationError, match="dose_mg"):
        RenalAntibioticDosing.model_validate(data)


def test_withhold_below_the_bands() -> None:
    data = _rules().model_dump()
    data["discharge_oral"]["edoxaban"]["JP"]["withhold_max_crcl"] = 60
    with pytest.raises(ValidationError, match="withhold_max_crcl"):
        RenalAntibioticDosing.model_validate(data)
