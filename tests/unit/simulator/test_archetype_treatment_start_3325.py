"""Issue #3325: archetype treatment starts listed under ``all`` (every country)
are applied, and a start block keyed by anything other than a country slot or
``all`` fails disease-protocol validation instead of silently starting
nothing."""

from __future__ import annotations

import copy
from datetime import timedelta

import pytest

from clinosim.codes.drugs import drug_classes
from clinosim.modules.disease.localization import archetype_start_entries
from clinosim.modules.disease.protocol import DiseaseProtocol, load_disease_protocol

pytestmark = pytest.mark.unit

_NE = {"drug_id": "norepinephrine", "dose": "0.1 ug/kg/min IV drip"}
_MICA = {"drug_id": "micafungin", "dose": "100mg IV daily"}


def test_all_key_applies_to_every_country() -> None:
    for country in ("US", "JP"):
        assert archetype_start_entries({"start": {"all": [_NE]}}, country) == [_NE]


def test_country_entries_are_added_to_all() -> None:
    mod = {"start": {"all": [_NE], "japan": [_MICA]}}
    assert archetype_start_entries(mod, "JP") == [_NE, _MICA]
    assert archetype_start_entries(mod, "US") == [_NE]


def test_no_start_block_starts_nothing() -> None:
    assert archetype_start_entries({"action": "icu_transfer"}, "US") == []


def test_unknown_start_key_fails_validation() -> None:
    # A deep copy: the cached protocol is shared.
    data = copy.deepcopy(load_disease_protocol("sepsis").model_dump())
    data["course_archetypes"]["dip_then_recovery"]["treatment_modifications"]["day_2"]["start"] = {"everyone": [_NE]}
    with pytest.raises(ValueError, match="everyone"):
        DiseaseProtocol.model_validate(data)


@pytest.mark.parametrize("country", ["US"])
def test_septic_shock_archetype_gives_norepinephrine_from_the_shock_day(country: str, stay_factory) -> None:
    # Whether the shock day records a mean arterial pressure below the target depends on the patient's
    # baseline blood pressure (a draw of the person), so the claim is stated over six forced stays: the
    # vasopressor of every stay that records the hypotension on day 0 is ordered on day 0 and given on the
    # admission date, and the stays make that case at least once.
    records = stay_factory(
        "sepsis",
        country=country,
        severity="severe",
        archetype="sudden_deterioration",
        count=6,
        expect=["response.vasopressor.started"],
    )
    shock_day = 0
    for record in records:
        # Issue #3332: the vasopressor starts from the recorded hypotension of the
        # shock day (``-VASO-D0-``), not from the archetype's fixed day.
        starts = [o for o in record.orders if o.drug_id == "norepinephrine" and "-VASO-D0-" in o.order_id]
        if not starts:
            continue
        shock_day += 1
        given = [
            m
            for m in record.medication_administrations
            if m.status == "given" and "vasopressor" in drug_classes(m.drug_id or m.drug_name)
        ]
        # The order of the shock day may be written late in the evening, so the first dose is checked against
        # the order time (within 8 hours), not against the admission date.
        assert given
        first_dose = min((m.actual_datetime or m.scheduled_datetime) for m in given)
        assert timedelta(0) <= first_dose - min(o.ordered_datetime for o in starts) <= timedelta(hours=8)
    assert shock_day, "no stay of six ordered norepinephrine on the shock day"
