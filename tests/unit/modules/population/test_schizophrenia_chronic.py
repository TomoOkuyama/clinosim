"""Schizophrenia (F20) as a chronic condition with antipsychotic treatment (Issue #2140)."""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.codes import lookup
from clinosim.locale.loader import load_chronic_followup, load_code_mapping, load_demographics
from clinosim.modules.output.fhir_r4.medications.medications import _resolve_medication_concept
from clinosim.modules.patient.activator import derive_home_medications
from clinosim.simulator.outpatient_dept import resolve_outpatient_department
from clinosim.types.patient import ChronicCondition

pytestmark = pytest.mark.unit

_ANTIPSYCHOTICS = {
    "aripiprazole": ("89013", "1179045"),
    "risperidone": ("35636", "1179038"),
    "olanzapine": ("61381", "1179044"),
    "quetiapine": ("51272", "1179042"),
}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_prevalence_and_diagnosis_code(country: str) -> None:
    prev = load_demographics(country)["chronic_prevalence"]["F20"]
    bands = [float(v) for k, v in prev.items() if "-" in str(k)]
    assert 0.003 <= max(bands) <= 0.012
    assert load_code_mapping("diagnosis", country)["F20"] == "F20.9"
    system = "icd-10-cm" if country == "US" else "icd-10"
    assert lookup(system, "F20.9", "en")


def test_follow_up_with_psychiatry() -> None:
    assert "F20" in load_chronic_followup()
    assert resolve_outpatient_department("chronic_followup", "F20", None, None) == "psychiatry"


@pytest.mark.parametrize(("drug", "codes"), sorted(_ANTIPSYCHOTICS.items()))
@pytest.mark.parametrize("country", ["US", "JP"])
def test_antipsychotic_codes(drug: str, codes: tuple[str, str], country: str) -> None:
    concept, _ = _resolve_medication_concept(drug, order_code="", country=country, route="PO")
    code = concept["coding"][0]["code"]
    if country == "US":
        assert code == codes[0]
    else:  # a full YJ product of the ingredient (Issue #2347)
        assert code.startswith(codes[1]) and len(code) == 12


def test_most_patients_take_one_antipsychotic() -> None:
    counts = []
    for i in range(300):
        meds = derive_home_medications(
            [ChronicCondition(code="F20", severity_score=0.5)], patient_id=f"P{i}", country="US", patient_age=35
        )
        counts.append(sum(m.drug_name.lower() in _ANTIPSYCHOTICS for m in meds))
    assert max(counts) == 1  # one antipsychotic (exclusive class)
    assert 0.7 <= sum(counts) / len(counts) <= 0.95


def test_population_carries_f20_at_its_adult_prevalence() -> None:
    """The population carries F20 at about its configured adult prevalence."""
    from clinosim.modules.population import engine as pop

    registry = pop.generate_population(4000, "US", np.random.default_rng(342))
    adults = [p for p in registry.persons.values() if p.age >= 18]
    rate = sum("F20" in p.chronic_conditions for p in adults) / len(adults)
    assert 0.0015 <= rate <= 0.02, rate
