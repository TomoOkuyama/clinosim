"""Issue #4247: a discharge prescription item of edoxaban states one dose.

The Japanese cerebral infarction and atrial fibrillation protocols wrote the
edoxaban dose as a condition ("60mg PO daily (30mg if CrCl 15-50 or weight <=
60kg)"), and that sentence was prescribed whenever no reduction of
``dose_reductions`` applied. The base dose is now a plain dose and the reduced
dose comes only from ``dose_reductions`` (body weight, interacting drug).
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import yaml

from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator.discharge_rx import build_discharge_rx

pytestmark = pytest.mark.unit

_PROTOCOLS = ["cerebral_infarction", "atrial_fibrillation_rvr", "pulmonary_embolism"]
_ADMIT = datetime(2026, 1, 10, 9, 0)


def _edoxaban_item(patient_factory, disease: str, weight: float, home=()) -> dict:
    """The JP discharge edoxaban item of ``disease``. A stroke patient has
    atrial fibrillation, the indication of the stroke protocol's anticoagulant;
    the stays are tried until the anticoagulant drawn is edoxaban (0.8, else
    warfarin)."""
    chronic = ["I48.9"] if disease == "cerebral_infarction" else []
    for seed in range(40):
        patient = patient_factory(age=70, current_meds=list(home), chronic_icds=chronic)
        patient.weight_kg, patient.height_cm = weight, 170.0
        rx = build_discharge_rx(
            patient,
            disease,
            load_disease_protocol(disease),
            "DR1",
            _ADMIT,
            np.random.default_rng(seed),
            encounter_id=f"E{seed}",
            country_key="japan",
        )
        found = [i for i in rx.items if i["drug_name"] == "Edoxaban"]
        if found:
            return found[0]
    raise AssertionError(f"no edoxaban discharge item for {disease}")


def _one_dose(item: dict) -> None:
    for text in (item["dose"], item["dose_ja"], item["dose_en"]):
        assert "if " not in text and "(" not in text and "（" not in text, text


@pytest.mark.parametrize("disease", _PROTOCOLS)
def test_no_reduction_prescribes_60_mg_once_daily(patient_factory, disease) -> None:
    item = _edoxaban_item(patient_factory, disease, 80.0)
    _one_dose(item)
    assert (item["dose"], item["dose_ja"], item["dose_en"]) == ("60mg PO daily", "", "")


@pytest.mark.parametrize("disease", _PROTOCOLS)
def test_weight_at_or_below_60_kg_prescribes_30_mg(patient_factory, disease) -> None:
    item = _edoxaban_item(patient_factory, disease, 55.0)
    _one_dose(item)
    assert (item["dose"], item["dose_ja"]) == ("30mg PO daily", "")  # generated text since Issue #4252


@pytest.mark.parametrize("disease", _PROTOCOLS)
def test_an_interacting_drug_prescribes_30_mg(patient_factory, disease) -> None:
    item = _edoxaban_item(patient_factory, disease, 80.0, home=["Verapamil"])
    _one_dose(item)
    assert (item["dose"], item["dose_ja"]) == ("30mg PO daily", "")  # generated text since Issue #4252


def _drug_entries(node):
    if isinstance(node, dict):
        if "drug_id" in node and "dose" in node:
            yield node
        for value in node.values():
            yield from _drug_entries(value)
    elif isinstance(node, list):
        for value in node:
            yield from _drug_entries(value)


def test_a_drug_with_dose_reductions_has_a_plain_base_dose_in_every_protocol() -> None:
    """The reduced dose of a drug lives in ``dose_reductions`` only: no disease
    protocol writes it into the drug's dose text as a condition."""
    reduced = set(load_complication_action_rules().dose_reductions)
    root = Path("clinosim/modules/disease/reference_data")
    bad = [
        (path.name, entry["dose"], (entry.get("dose_text") or {}).get("ja", ""))
        for path in sorted(root.glob("*.yaml"))
        for entry in _drug_entries(yaml.safe_load(path.read_text(encoding="utf-8")))
        if entry["drug_id"] in reduced
        and ("if " in entry["dose"] or "（" in (entry.get("dose_text") or {}).get("ja", ""))
    ]
    assert bad == []


# Issue #4251: the condition words of a dose that a rule evaluates — "if", a
# comparison, or a criterion of a counted rule (age, weight, creatinine).
_CONDITION = re.compile(r"\bif\b|>=|<=|≥|≤|\bage\b|\bweight\b|\bCr\b|creatinine", re.IGNORECASE)


def test_no_dose_of_a_drug_with_dose_reductions_states_a_condition() -> None:
    """The guard above, for every rule shape (Issue #4251, the counted
    criteria of apixaban): no condition word in the dose or its authored
    texts of any protocol entry of a drug with a ``dose_reductions`` rule."""
    reduced = set(load_complication_action_rules().dose_reductions)
    root = Path("clinosim/modules/disease/reference_data")
    bad = [
        (path.name, entry["dose"])
        for path in sorted(root.glob("*.yaml"))
        for entry in _drug_entries(yaml.safe_load(path.read_text(encoding="utf-8")))
        if entry["drug_id"] in reduced
        and any(_CONDITION.search(str(text)) for text in [entry["dose"], *(entry.get("dose_text") or {}).values()])
    ]
    assert bad == []


def test_a_protocol_scoped_rule_names_protocols_that_give_the_drug() -> None:
    """A rule limited to ``protocols`` (the label's indication) names
    protocols that list the drug, and the complication treatment protocol
    (venous thromboembolism, a caller that names no protocol) does not list
    a drug whose rule is scoped to another indication."""
    from clinosim.modules.disease.protocol import load_disease_protocol

    rules = load_complication_action_rules()
    complication_protocol = rules.treatment_actions["start_anticoagulation"].protocol
    for drug, rule in rules.dose_reductions.items():
        for protocol in rule.protocols:
            listed = [e for e in _drug_entries(load_disease_protocol(protocol).drugs) if e["drug_id"] == drug]
            assert listed, (drug, protocol)
        if rule.protocols:
            assert complication_protocol not in rule.protocols
            assert not [
                e for e in _drug_entries(load_disease_protocol(complication_protocol).drugs) if e["drug_id"] == drug
            ], (drug, complication_protocol)
