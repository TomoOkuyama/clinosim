"""Issue #4878: a chemotherapy visit is given the antiemetic premedication its
regimen's emetic risk calls for.

Sources (see ``chemo_regimens.yaml``): ASCO antiemetic guideline (moderate-risk
agents: a 5-HT3 antagonist and dexamethasone on Day 1; carboplatin AUC 4 or
more: plus an NK1 antagonist; low risk: a single dose of dexamethasone) and the
Japanese Society of Clinical Oncology antiemesis guideline (the same classes,
with the Japanese doses). The premedication is ordered and given before the
first antineoplastic drug of the visit; a regimen of minimal risk has none.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.codes.drugs import is_same_drug
from clinosim.locale.loader import load_chemo_regimens
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 2, 11, 10, 0)
# regimen -> (day, risk class in US, risk class in JP)
_EXPECTED = {
    "FOLFOX": ("moderate", "moderate"),
    "CarboPem": ("moderate_nk1", "moderate_nk1"),
    "GemNabP": ("low", "moderate"),
    "Trastuzumab_q3w": ("minimal", "minimal"),
    "LHRH_q28d": ("minimal", "minimal"),
    "BCG_intravesical": ("minimal", "minimal"),
    "Temozolomide_stupp": ("oral_moderate", "oral_moderate"),
}


def _visit(regimen: str, country: str, day: int = 1):
    patient = PatientProfile(patient_id="POP-000001", sex="M", age=64, height_cm=170.0, weight_kg=70.0)
    return _simulate_outpatient_visit(
        patient=patient,
        visit_type="chemo_visit",
        visit_date=_VISIT,
        roster=StaffRoster(),
        rng=determinism.default_rng(42),
        chronic_code="C18",
        followup_spec=chemo_visit_spec(f"chemo_regimens:{regimen}", 1, day),
        country=country,
    )


def _premed(rec) -> list:
    return [o for o in rec.orders if "-CHEMO-A" in o.order_id]


def test_every_regimen_states_its_emetic_risk_per_country() -> None:
    from clinosim.locale.loader import regimen_emetic_risk

    regimens = load_chemo_regimens()["regimens"]
    assert set(regimens) == set(_EXPECTED)
    for name, (us, jp) in _EXPECTED.items():
        assert regimen_emetic_risk(regimens[name], "US") == us, name
        assert regimen_emetic_risk(regimens[name], "JP") == jp, name


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("regimen", sorted(_EXPECTED))
def test_a_visit_has_the_premedication_of_its_risk_class(regimen: str, country: str) -> None:
    risk = _EXPECTED[regimen][0 if country == "US" else 1]
    rec = _visit(regimen, country)
    names = [o.display_name for o in _premed(rec)]
    if risk == "minimal":
        assert names == []
        return
    assert names, (regimen, country)
    if risk in ("moderate", "moderate_nk1"):
        assert any(is_same_drug(n, "palonosetron") for n in names) and any(
            is_same_drug(n, "dexamethasone") for n in names
        )
    if risk == "moderate_nk1":
        assert any(is_same_drug(n, "aprepitant" if country == "US" else "fosaprepitant") for n in names)
    if risk == "low":
        assert [n.lower() for n in names] == ["dexamethasone"]
    if risk == "oral_moderate":
        assert any(is_same_drug(n, "ondansetron") for n in names)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_premedication_has_dose_route_and_comes_before_the_first_antineoplastic(country: str) -> None:
    rec = _visit("FOLFOX", country)
    premed = _premed(rec)
    for o in premed:
        assert o.dose_quantity and o.dose_unit and o.route
    mars = {m.order_id: m for m in rec.medication_administrations}
    first_chemo = min(m.actual_datetime for oid, m in mars.items() if "-CHEMO-M" in oid)
    for o in premed:
        assert o.order_id in mars and mars[o.order_id].status == "given"
        assert mars[o.order_id].actual_datetime < first_chemo
        assert mars[o.order_id].actual_datetime >= _VISIT


def test_jp_premedication_uses_the_japanese_doses() -> None:
    doses = {o.display_name: (o.dose_quantity, o.dose_unit) for o in _premed(_visit("FOLFOX", "JP"))}
    assert doses["Palonosetron"] == (0.75, "mg")
    assert doses["Dexamethasone"] == (9.9, "mg")
    us = {o.display_name: (o.dose_quantity, o.dose_unit) for o in _premed(_visit("FOLFOX", "US"))}
    assert us["Palonosetron"] == (0.25, "mg") and us["Dexamethasone"] == (8.0, "mg")


def test_day_two_of_folfox_has_no_premedication_and_gem_nab_p_has_it_each_day() -> None:
    assert _premed(_visit("FOLFOX", "US", day=2)) == []
    for day in (1, 8, 15):
        assert _premed(_visit("GemNabP", "US", day=day)), day


def test_the_visit_note_plan_lists_the_premedication_and_the_drug_list_is_the_chemotherapy_only() -> None:
    from types import SimpleNamespace

    from clinosim.modules.document.narrative._visit_reason import _chemo_given, _chemo_values, kind_values

    rec = _visit("FOLFOX", "US")
    ctx = SimpleNamespace(
        medications=rec.medication_administrations, orders=rec.orders, target_lang="en", chemo_cycle=1, patient=None
    )
    assert not any(n.lower() in ("palonosetron", "dexamethasone") for _i, n, _d in _chemo_given(ctx))
    values: dict = {}
    _chemo_values(ctx, values)
    assert "premedication" in values and "Palonosetron" in values["premedication"]
    assert "alonosetron" not in values["drugs"]
    assert callable(kind_values)
