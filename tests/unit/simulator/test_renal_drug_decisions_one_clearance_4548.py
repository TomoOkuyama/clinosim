"""Renal drug decisions read one renal value, not a CKD code (Issue #4548).

Metformin was held at admission whenever the problem list carried any N18
code, or the unitless renal state was below 0.4, although its label limit is an
eGFR below 30 mL/min/1.73 m2; discharge and visit fell back to the renal state
without a creatinine. Every renal-list decision now reads the patient's value
at the decision, in the measure the label states (eGFR for metformin, the
Cockcroft-Gault clearance for a clearance label and for "severe renal
impairment" without a value), and a decision without a value holds nothing.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.drug_safety import admission_holds
from clinosim.modules.drug_safety.admission_holds import has_renal_list_hold, renal_hold_limit
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.physiology.egfr import estimated_gfr
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, estimated_gfr_of_creatinine
from clinosim.simulator import discharge_rx, medication_pipeline, outpatient
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 9, 13, 0)
METFORMIN = HomeMedication(drug_name="Metformin", dose="500mg", route="PO", frequency="bid")
CELECOXIB = HomeMedication(drug_name="Celecoxib", dose="200mg", route="PO", frequency="daily")
_KEY = {"US": "us", "JP": "japan"}


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """55 kg charted on every encounter."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: 55.0,
    )


def _woman(patient_factory, *home: HomeMedication, icds: tuple[str, ...] = ()):
    # 86 years at admission, 55 kg: Cockcroft-Gault (140 - 86) x 55 / (72 x Cr) x 0.85.
    p = patient_factory(age=86, sex="F", date_of_birth=datetime(1939, 6, 1).date(), chronic_icds=list(icds))
    p.baseline_chronic_medications = list(home)
    p.current_medications = list(home)
    return p


def _admitted(patient, country: str, usual_creatinine: float, monkeypatch, renal_state: float = 0.2) -> list[str]:
    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda p: usual_creatinine)
    orders = medication_pipeline._generate_home_medication_orders(
        patient,
        encounter_id="ENC-4548",
        admission_datetime=ADMISSION,
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        state=SimpleNamespace(renal_function=renal_state),
        country_key=_KEY[country],
    )[0]
    return [drug_key(o.display_name) for o in orders if not is_stop_marker(o)]


def _egfr(patient, creatinine: float, country: str) -> float:
    value = estimated_gfr_of_creatinine(patient, ADMISSION, creatinine, _KEY[country])
    assert value is not None
    return value


# --- admission ------------------------------------------------------------------


@pytest.mark.parametrize("country", ["US", "JP"])
def test_ckd_g2_patient_above_the_label_limit_keeps_metformin(patient_factory, monkeypatch, country) -> None:
    """A CKD code and a renal state of 0.2 hold nothing when the eGFR of the
    usual creatinine is above the label's limit (eGFR below 30)."""
    patient = _woman(patient_factory, METFORMIN, icds=("N18.2",))
    assert _egfr(patient, 1.0, country) >= 30
    assert "metformin" in _admitted(patient, country, 1.0, monkeypatch)
    assert [e for e in patient.safety_skip_log if e.event_type == "hold"] == []


@pytest.mark.parametrize("country", ["US", "JP"])
def test_patient_without_ckd_below_the_limit_has_metformin_held(patient_factory, monkeypatch, country) -> None:
    """No N18 code and a renal state of 0.9: the eGFR of the usual creatinine
    (below 30) holds it, logged with its admission stop marker."""
    patient = _woman(patient_factory, METFORMIN)
    assert _egfr(patient, 2.5, country) < 29.5
    fired_counters.reset()
    assert "metformin" not in _admitted(patient, country, 2.5, monkeypatch, renal_state=0.9)
    fired = fired_counters.snapshot()
    fired_counters.reset()
    assert [drug_key(e.candidate_drug) for e in patient.safety_skip_log if e.event_type == "hold"] == ["metformin"]
    assert fired.get("drug_safety.renal_hold.egfr") == 1
    assert fired.get("drug_safety.admission_hold.renal") == 1


def test_metformin_reads_the_egfr_its_label_states_not_the_clearance(patient_factory, monkeypatch) -> None:
    """Creatinine 1.2: Cockcroft-Gault 29.2 mL/min (at the old clearance
    reading, held) but an eGFR above 30: kept."""
    patient = _woman(patient_factory, METFORMIN)
    assert _egfr(patient, 1.2, "US") >= 30
    assert "metformin" in _admitted(patient, "US", 1.2, monkeypatch)


@pytest.mark.parametrize(("creatinine", "held"), [(1.0, False), (2.14, True)])
def test_severe_impairment_label_reads_the_clearance_not_the_ckd_code(
    patient_factory, monkeypatch, creatinine, held
) -> None:
    """JP celecoxib ("重篤な腎障害", no value): 35.1 mL/min kept despite CKD and
    a renal state of 0.2; 16.4 mL/min held."""
    patient = _woman(patient_factory, CELECOXIB, icds=("N18.4",))
    assert ("celecoxib" not in _admitted(patient, "JP", creatinine, monkeypatch)) is held


# --- discharge --------------------------------------------------------------------


def _discharge(patient, country: str, final_creatinine: float | None, renal_state: float) -> list[str]:
    results = (
        []
        if final_creatinine is None
        else [
            OrderResult(
                result_datetime=DISCHARGE - timedelta(days=1),
                performed_by="T",
                lab_name="Creatinine",
                value=final_creatinine,
                unit="mg/dL",
                flag="",
            )
        ]
    )
    rx = build_discharge_rx(
        patient,
        "bacterial_pneumonia",
        load_disease_protocol("bacterial_pneumonia"),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        encounter_id="ENC-4548",
        country_key=_KEY[country],
        final_renal_function=renal_state,
        discharge_datetime=DISCHARGE,
        renal=RenalDoseContext(results, _KEY[country]),
    )
    return [drug_key(it["drug_name"]) for it in rx.items]


@pytest.mark.parametrize("country", ["US", "JP"])
def test_discharge_without_a_creatinine_holds_nothing_and_counts_it(patient_factory, country) -> None:
    """A renal state of 0.1 no longer holds metformin without a creatinine."""
    patient = _woman(patient_factory, METFORMIN)
    fired_counters.reset()
    items = _discharge(patient, country, None, 0.1)
    fired = fired_counters.snapshot()
    fired_counters.reset()
    assert "metformin" in items
    assert fired.get("drug_safety.renal_hold.no_value") == 1


@pytest.mark.parametrize(("creatinine", "held"), [(1.2, False), (2.5, True)])
def test_discharge_metformin_by_the_egfr_of_the_latest_creatinine(patient_factory, creatinine, held) -> None:
    patient = _woman(patient_factory, METFORMIN)
    assert ("metformin" not in _discharge(patient, "JP", creatinine, 0.9 if held else 0.1)) is held


# --- the rule, the provider, and the guard -------------------------------------------


def test_rule_table_names_the_measure_of_each_label() -> None:
    assert renal_hold_limit("metformin", "US") == ("egfr", 29)
    assert renal_hold_limit("metformin", "japan") == ("egfr", 29)
    assert renal_hold_limit("alendronate", "US") == ("crcl", 34)
    assert renal_hold_limit("loxoprofen", "JP") == ("crcl", 29)
    assert renal_hold_limit("candesartan", "US") is None
    assert has_renal_list_hold("metformin", "US", {"egfr": 29.4, "crcl": 80.0}.__getitem__)
    assert not has_renal_list_hold("metformin", "US", {"egfr": 29.5, "crcl": 5.0}.__getitem__)
    assert not has_renal_list_hold("metformin", "US", {"egfr": None, "crcl": 5.0}.__getitem__)


def test_the_egfr_provider_is_the_country_equation(patient_factory) -> None:
    patient = _woman(patient_factory)
    for country in ("US", "JP"):
        assert estimated_gfr_of_creatinine(patient, ADMISSION, 1.3, country) == estimated_gfr(
            1.3, 86, "F", patient.height_cm, country
        )
    assert estimated_gfr_of_creatinine(patient, ADMISSION, None, "US") is None


_DECISIONS = (
    medication_pipeline._generate_home_medication_orders,
    discharge_rx._has_renal_list_hold,
    outpatient._renal_rule_at_visit,
    admission_holds.has_renal_list_hold,
)


@pytest.mark.parametrize("fn", _DECISIONS, ids=lambda f: f.__name__)
def test_no_renal_drug_decision_reads_a_ckd_code_or_the_renal_state(fn) -> None:
    """Design 5.2: drug decisions never use ``has_ckd`` or ``renal_reserve``;
    Issue #4548: nor the unitless renal state."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert not names & {"renal_reserve", "renal_function", "final_renal_function", "has_ckd", "chronic_conditions"} - {
        # The home-medication path reads chronic conditions for monitoring specs only.
        *({"chronic_conditions"} if fn is medication_pipeline._generate_home_medication_orders else set())
    }
    assert not any(s.startswith("N18") for s in strings)
