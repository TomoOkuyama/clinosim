"""A continued home drug the label does not hold for renal function
(ACE inhibitors and ARBs, not on the renal list of ``renal_medication_rules.yaml``)
is ordered at the home dose, and its order
intent states no dose change (Issue #4307): no label read gives a reduced
maintenance dose of a continued home drug, and the static renal reserve
decides nothing."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.drug_safety.admission_holds import load_renal_medication_rules
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit


def _home_orders(patient, *, renal_function: float, reserve: float):
    patient.physiological_profile.renal_reserve = reserve
    return _generate_home_medication_orders(
        patient,
        encounter_id="ENC-1",
        admission_datetime=datetime(2026, 1, 1, 8, 0),
        attending_id="PR-1",
        rng=np.random.default_rng(0),
        state=SimpleNamespace(renal_function=renal_function),
        country_key="us",
    )[0]


@pytest.mark.parametrize("reserve", [0.2, 0.45, 0.9])
@pytest.mark.parametrize("home", ["Enalapril 5mg", "Candesartan 8mg"])
def test_reduce_drug_order_states_the_home_dose_it_carries(patient_factory, home, reserve):
    drug, dose = home.split()
    assert drug.lower() not in load_renal_medication_rules()  # Issue #4431: not on the renal list
    p = patient_factory(chronic_icds=["N18.4"])
    p.current_medications = [HomeMedication(drug_name=drug, dose=dose, route="PO", frequency="daily")]
    (order,) = [o for o in _home_orders(p, renal_function=0.2, reserve=reserve) if drug in o.display_name]
    assert f"{order.dose_quantity:g}{order.dose_unit}" == dose
    assert "reduced" not in order.clinical_intent.lower()
    assert "減量" not in order.clinical_intent_ja
