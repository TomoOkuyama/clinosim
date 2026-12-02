"""The renal hold of a renal-list drug is judged by the label's clearance (Issue #4394).

The drugs of ``drug_safety/reference_data/renal_medication_rules.yaml`` were
held at discharge (and at the visit that re-evaluates a renal hold) when the
physiology's 0-1 renal state was below 0.3, whatever the Cockcroft-Gault
clearance of the charted creatinine: an 86-year-old woman of 55 kg with a
creatinine of 2.14 mg/dL (16 mL/min) kept her home drugs at a renal state of
0.35. Each drug is now decided by its label, per country: a label that names a
clearance (metformin below 30, alendronate below 35 in the US) by the clearance
at the decision (admission: the usual creatinine; discharge: the latest
resulted; visit: the visit's), the renal state only when no clearance can be
computed; a label that rules the drug out in severe renal impairment without a
clearance (the NSAIDs) by the renal state as before; a label that gives no
withhold (the ACE inhibitors and ARBs) not at all (the AKI hold still applies).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.drug_safety.admission_holds import (
    RenalMedicationRules,
    renal_list_hold,
    renal_medication_rules,
    renal_withhold_max_crcl,
)
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import Encounter, EncounterType, OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 9, 13, 0)
VISIT = datetime(2026, 2, 6, 10, 0)

METFORMIN = HomeMedication(drug_name="Metformin", dose="500mg", route="PO", frequency="bid")
CANDESARTAN = HomeMedication(drug_name="Candesartan", dose="8mg", route="PO", frequency="daily")
ENALAPRIL = HomeMedication(drug_name="Enalapril", dose="5mg", route="PO", frequency="daily")
ALENDRONATE = HomeMedication(drug_name="Alendronate", dose="35mg", route="PO", frequency="weekly")
CELECOXIB = HomeMedication(drug_name="Celecoxib", dose="200mg", route="PO", frequency="daily")


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """55 kg charted on every encounter."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: 55.0,
    )


def _woman(patient_factory, *home: HomeMedication, icds: tuple[str, ...] = ()):
    # 86 years at admission, 55 kg: (140 - 86) x 55 / (72 x Cr) x 0.85.
    # Cr 2.14 -> 16.4 mL/min; 1.2 -> 29.2; 1.15 -> 30.5; 1.05 -> 33.4; 1.0 -> 35.1.
    p = patient_factory(age=86, sex="F", date_of_birth=datetime(1939, 6, 1).date(), chronic_icds=list(icds))
    p.baseline_chronic_medications = list(home)
    p.current_medications = list(home)
    return p


def _results(final_creatinine: float) -> list[OrderResult]:
    return [
        OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")
        for at, value in ((ADMISSION + timedelta(hours=1), 1.0), (DISCHARGE - timedelta(days=1), final_creatinine))
    ]


# The country keys of the simulator (the disease protocols' slots).
_KEY = {"US": "us", "JP": "japan"}


def _discharge(patient, country: str, final_creatinine: float | None, renal_state: float) -> list[str]:
    country = _KEY[country]
    rx = build_discharge_rx(
        patient,
        "bacterial_pneumonia",
        load_disease_protocol("bacterial_pneumonia"),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        encounter_id="ENC-4394",
        country_key=country,
        final_renal_function=renal_state,
        discharge_time=DISCHARGE,
        renal=None if final_creatinine is None else RenalDoseContext(_results(final_creatinine), country),
    )
    return [drug_key(it["drug_name"]) for it in rx.items]


def _renal_holds(patient) -> list[str]:
    return sorted(drug_key(e.candidate_drug) for e in patient.safety_skip_log if e.event_type == "hold")


# --- discharge ---------------------------------------------------------------


@pytest.mark.parametrize("country", ["US", "JP"])
def test_discharge_holds_metformin_below_its_clearance_whatever_the_renal_state(patient_factory, country) -> None:
    """The issue's patient: 16 mL/min with a renal state of 0.35 (above 0.3)."""
    patient = _woman(patient_factory, METFORMIN)
    fired_counters.reset()
    items = _discharge(patient, country, 2.14, 0.35)
    fired = fired_counters.snapshot()
    fired_counters.reset()
    assert "metformin" not in items
    assert "metformin" in _renal_holds(patient)
    assert fired.get("drug_safety.renal_hold.clearance") == 1


@pytest.mark.parametrize(("creatinine", "held"), [(1.15, False), (1.2, True)])
def test_discharge_metformin_limit_is_the_rounded_clearance_29(patient_factory, creatinine, held) -> None:
    """30.5 mL/min keeps it although the renal state is 0.25; 29.2 holds it."""
    patient = _woman(patient_factory, METFORMIN)
    assert ("metformin" not in _discharge(patient, "US", creatinine, 0.25)) is held


@pytest.mark.parametrize(("renal_state", "held"), [(0.25, True), (0.35, False)])
def test_discharge_without_a_creatinine_falls_back_to_the_renal_state(patient_factory, renal_state, held) -> None:
    patient = _woman(patient_factory, METFORMIN)
    fired_counters.reset()
    items = _discharge(patient, "JP", None, renal_state)
    fired = fired_counters.snapshot()
    fired_counters.reset()
    assert ("metformin" not in items) is held
    assert fired.get("drug_safety.renal_hold.clearance_fallback") == 1


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("home", [CANDESARTAN, ENALAPRIL])
def test_discharge_keeps_a_drug_whose_label_gives_no_withhold(patient_factory, country, home) -> None:
    """ACE inhibitors and ARBs: no label read withholds them at any clearance."""
    patient = _woman(patient_factory, home)
    assert drug_key(home.drug_name) in _discharge(patient, country, 2.14, 0.2)
    assert _renal_holds(patient) == []


@pytest.mark.parametrize(("creatinine", "renal_state", "held"), [(1.0, 0.25, True), (2.14, 0.35, False)])
def test_discharge_unnumbered_contraindication_keeps_the_renal_state_rule(
    patient_factory, creatinine, renal_state, held
) -> None:
    """The JP celecoxib insert contraindicates it in "重篤な腎障害" without a
    clearance: the renal state decides, not the clearance."""
    patient = _woman(patient_factory, CELECOXIB)
    assert ("celecoxib" not in _discharge(patient, "JP", creatinine, renal_state)) is held


@pytest.mark.parametrize(
    ("country", "creatinine", "held"), [("US", 1.0, False), ("US", 1.05, True), ("JP", 2.14, False)]
)
def test_discharge_alendronate_by_the_country_label(patient_factory, country, creatinine, held) -> None:
    """US: not recommended below 35 mL/min (35.1 kept, 33.4 held); JP: the
    insert gives no withhold (16.4 kept, renal state 0.2)."""
    patient = _woman(patient_factory, ALENDRONATE)
    assert ("alendronate" not in _discharge(patient, country, creatinine, 0.2)) is held


# --- the outpatient visit that re-evaluates a renal hold ---------------------


def _visit_verdict(patient_factory, med: HomeMedication, creatinine: float, renal_function: float):
    from clinosim.simulator.outpatient import _renal_rule_at_visit

    patient = _woman(patient_factory)
    enc = Encounter(encounter_id="ENC-OPD-4394", patient_id=patient.patient_id, encounter_type=EncounterType.OUTPATIENT)
    results = [OrderResult(result_datetime=VISIT, lab_name="Creatinine", value=creatinine)]
    return _renal_rule_at_visit(med, patient, enc, VISIT, results, renal_function, "JP")


def test_visit_keeps_metformin_held_at_a_clearance_of_8_with_a_renal_function_of_0_5(patient_factory) -> None:
    # Cr 4.0 at 86 years and 55 kg: 8.8 mL/min.
    assert _visit_verdict(patient_factory, METFORMIN, 4.0, 0.5) == (True, "500mg")


def test_visit_restarts_metformin_above_its_clearance_with_a_renal_function_of_0_2(patient_factory) -> None:
    assert _visit_verdict(patient_factory, METFORMIN, 1.0, 0.2) == (False, "500mg")


def test_visit_restarts_a_drug_whose_label_gives_no_withhold(patient_factory) -> None:
    assert _visit_verdict(patient_factory, CANDESARTAN, 4.0, 0.1) == (False, "8mg")


# --- admission -----------------------------------------------------------------


def _admission_orders(patient, country: str, usual_creatinine: float, monkeypatch) -> list[str]:
    from clinosim.simulator.medication_pipeline import _generate_home_medication_orders

    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda p: usual_creatinine)
    orders = _generate_home_medication_orders(
        patient,
        encounter_id="ENC-4394",
        admission_time=ADMISSION,
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        state=SimpleNamespace(renal_function=0.6),
        country_key=_KEY[country],
    )[0]
    # The drugs ordered: a held drug's admission stop marker (Issue #4270) gives none.
    return [drug_key(o.display_name) for o in orders if not is_stop_marker(o)]


@pytest.mark.parametrize(
    ("country", "creatinine", "held"), [("US", 1.0, False), ("US", 2.14, True), ("JP", 2.14, False)]
)
def test_admission_alendronate_by_the_usual_creatinine_clearance(
    patient_factory, monkeypatch, country, creatinine, held
) -> None:
    """A CKD diagnosis no longer holds it by itself: the US label's limit at
    the clearance of the usual creatinine; the JP insert gives none."""
    patient = _woman(patient_factory, ALENDRONATE, icds=("N18.3",))
    assert ("alendronate" not in _admission_orders(patient, country, creatinine, monkeypatch)) is held


def test_admission_unnumbered_contraindication_still_held_under_ckd(patient_factory, monkeypatch) -> None:
    patient = _woman(patient_factory, CELECOXIB, icds=("N18.3",))
    assert "celecoxib" not in _admission_orders(patient, "JP", 1.0, monkeypatch)


# --- the rule and its table ------------------------------------------------------


def test_the_rule_reads_the_label_table() -> None:
    assert renal_withhold_max_crcl("metformin", "US") == 29
    assert renal_withhold_max_crcl("metformin", "japan") == 29
    assert renal_withhold_max_crcl("alendronate", "US") == 34
    assert renal_withhold_max_crcl("alendronate", "JP") is None
    assert renal_withhold_max_crcl("candesartan", "US") is None
    assert renal_list_hold("metformin", "US", 29.4, impaired=False)
    assert not renal_list_hold("metformin", "US", 29.5, impaired=True)
    assert renal_list_hold("metformin", "US", None, impaired=True)
    assert renal_list_hold("loxoprofen", "JP", 80.0, impaired=True)
    assert not renal_list_hold("loxoprofen", "JP", 5.0, impaired=False)
    assert not renal_list_hold("candesartan", "JP", 5.0, impaired=True)


def test_every_rule_names_a_listed_drug() -> None:
    listed = {"renal_drugs": {"metformin": "hold"}, "admission_hold_reason": "x"}
    with pytest.raises(ValueError, match="not in renal_drugs"):
        RenalMedicationRules.model_validate({**listed, "withhold_max_crcl": {"apixaban": {"US": 14}}})
    with pytest.raises(ValueError, match="not in renal_drugs"):
        RenalMedicationRules.model_validate({**listed, "renal_state_rule": {"JP": ["apixaban"]}})
    with pytest.raises(ValueError, match="clearance limit and the renal state rule"):
        RenalMedicationRules.model_validate(
            {**listed, "withhold_max_crcl": {"metformin": {"US": 29}}, "renal_state_rule": {"US": ["metformin"]}}
        )
    assert set(renal_medication_rules()) >= {"metformin", "alendronate", "candesartan"}
