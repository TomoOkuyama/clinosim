"""Issue #4655: a hemodialysis visit records the circuit heparin and the epoetin it gives."""

from __future__ import annotations

from datetime import datetime

import pytest

from clinosim import determinism
from clinosim.codes.drugs import resolve_drug
from clinosim.modules.encounter.protocol import load_encounter_condition
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.screening_visit import screening_visit_spec
from clinosim.types.encounter import OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_PROTOCOL = "dialysis_session"


@pytest.fixture
def patient(patient_factory) -> PatientProfile:
    p = patient_factory(patient_id="pt-4655", age=66, sex="M")
    p.bmi = 25.0
    p.weight_kg = 80.0
    return p


def _spec(country: str, patient: PatientProfile, weight: float = 80.0, seed: int = 11) -> dict:
    patient.weight_kg = weight
    return screening_visit_spec(_PROTOCOL, patient, country, determinism.default_rng(seed))


def _spec_with_heparin(country: str, patient: PatientProfile, weight: float = 80.0) -> dict:
    # the heparin entry is drawn with probability 0.7: take the first seed that gives it
    for seed in range(40):
        spec = _spec(country, patient, weight, seed)
        if any(d["drug_id"] == "heparin" for d in spec["treatment_drugs"]):
            return spec
    raise AssertionError("no seed drew the heparin")


def _by_drug(spec: dict) -> dict[str, dict]:
    return {d["drug_id"]: d for d in spec["treatment_drugs"]}


def test_the_catalog_knows_both_drugs_for_both_countries() -> None:
    for drug_id in ("heparin", "epoetin_alfa"):
        assert resolve_drug(drug_id).names["en"] and resolve_drug(drug_id).names["ja"]
    assert resolve_drug("epoetin_alfa").codes["rxnorm"] == "105694"


def test_us_doses_are_the_label_dose_per_kg_of_the_weight(patient) -> None:
    drugs = _by_drug(_spec_with_heparin("US", patient, weight=80.0))
    # heparin 25 units/kg (Extracorporeal dialysis, lower bound), epoetin 50 Units/kg (CKD on dialysis start)
    assert drugs["heparin"]["dose"] == "2000 units"
    assert drugs["epoetin_alfa"]["dose"] == "4000 units"
    assert drugs["heparin"]["dose"] != _by_drug(_spec_with_heparin("US", patient, weight=60.0))["heparin"]["dose"]


def test_jp_doses_are_the_package_insert_doses(patient) -> None:
    drugs = _by_drug(_spec_with_heparin("JP", patient, weight=80.0))
    assert drugs["heparin"]["dose"] == "1000 units"
    assert drugs["epoetin_alfa"]["dose"] == "3000 units"


def test_the_epoetin_is_gated_on_the_hemoglobin_limit_of_the_country(patient) -> None:
    assert _by_drug(_spec("US", patient))["epoetin_alfa"]["given_when"] == {"lab": "Hb", "below": 11.0}
    assert _by_drug(_spec("JP", patient))["epoetin_alfa"]["given_when"] == {"lab": "Hb", "below": 12.0}
    assert _by_drug(_spec_with_heparin("US", patient))["heparin"]["given_when"] is None


def test_the_draws_do_not_depend_on_the_drug_entries(patient) -> None:
    # one draw per protocol lab / treatment: the spec of the two countries draws alike
    assert [d["drug_id"] for d in _spec("US", patient, seed=5)["treatment_drugs"]] == [
        d["drug_id"] for d in _spec("JP", patient, seed=5)["treatment_drugs"]
    ]
    assert load_encounter_condition(_PROTOCOL)["treatment"][1]["probability"] == 0.7


def _visit(country: str, patient: PatientProfile, monkeypatch: pytest.MonkeyPatch, hb: float):
    from clinosim.modules.facility.hospital_state import load_hospital_operations
    from clinosim.modules.staff.engine import generate_roster
    from clinosim.simulator import outpatient
    from clinosim.simulator.enrichers import register_builtin_enrichers
    from clinosim.types.config import SimulatorConfig

    register_builtin_enrichers()
    real = outpatient._visit_true_labs
    monkeypatch.setattr(outpatient, "_visit_true_labs", lambda p, s, d, *m: {**real(p, s, d, *m), "Hb": hb})
    roster = generate_roster("medium", country, determinism.default_rng(7), load_hospital_operations())
    return _simulate_outpatient_visit(
        patient,
        "dialysis_visit",
        datetime(2024, 5, 14, 10, 0),
        roster,
        determinism.default_rng(3),
        chronic_code=_PROTOCOL,
        followup_spec=_spec_with_heparin(country, patient),
        country=country,
        config=SimulatorConfig(random_seed=5, country=country),
        department_id=load_encounter_condition(_PROTOCOL)["department"],
    )


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_low_hemoglobin_visit_administers_heparin_and_epoetin(country: str, patient, monkeypatch) -> None:
    rec = _visit(country, patient, monkeypatch, hb=9.5)
    mars = rec.medication_administrations
    assert {m.drug_id for m in mars} == {"heparin", "epoetin_alfa"}
    assert all(m.route == "IV" and m.status == "given" for m in mars)
    meds = {o.order_id for o in rec.orders if o.order_type == OrderType.MEDICATION}
    assert {m.order_id for m in mars} == meds
    intents = {o.display_name: o.clinical_intent for o in rec.orders if o.order_type == OrderType.MEDICATION}
    assert "circuit anticoagulation" in intents["Heparin"]
    assert "anemia management" in intents["Epoetin alfa"]
    ja = {o.display_name: o.clinical_intent_ja for o in rec.orders if o.order_type == OrderType.MEDICATION}
    assert "回路の抗凝固" in ja["Heparin"] and "腎性貧血の治療" in ja["Epoetin alfa"]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_hemoglobin_at_the_limit_gives_no_epoetin_but_the_heparin(country: str, patient, monkeypatch) -> None:
    limit = 11.0 if country == "US" else 12.0
    rec = _visit(country, patient, monkeypatch, hb=limit)
    assert {m.drug_id for m in rec.medication_administrations} == {"heparin"}
