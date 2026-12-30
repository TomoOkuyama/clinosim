"""Issue #4252: one edoxaban dose rule on every path of a stroke stay.

The antithrombotic plan of a cerebral infarction stay ordered the protocol's
base edoxaban dose in hospital while the discharge prescription applied the
weight / interaction reduction of the package insert (``dose_reductions``):
a 55 kg patient got 60 mg in hospital and 30 mg at discharge. The reduced
dose is also rendered from the structured dose like any other dose (FHIR
``doseAndRate``, the generated Japanese word order), not from a hand-written
text. The assertions hold whichever base dose string the stroke protocol's
edoxaban entry carries ("60mg PO daily" with or without its conditional
note), since both parse to 60 mg once daily.
"""

from __future__ import annotations

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.antithrombotic_plan import chosen_anticoagulant
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderType
from clinosim.types.patient import ChronicCondition, HomeMedication
from tests.unit.simulator.test_complication_treatment_3864 import (  # noqa: F401
    ADMIT,
    _run,
    _stay,
    _weight,
)

pytestmark = pytest.mark.unit

_STROKE = "cerebral_infarction"


def _edoxaban_encounter(protocol) -> str:
    """An encounter id whose hash-weighted anticoagulant choice is edoxaban."""
    for n in range(1, 50):
        if (
            chosen_anticoagulant(protocol, protocol.antithrombotic_plan, "japan", "P1", f"E{n}")["drug_id"]
            == "edoxaban"
        ):
            return f"E{n}"
    raise AssertionError("no encounter id picks edoxaban")


def _stroke_stay(weight: float, home: tuple[str, ...] = ()):
    """A JP moderate stroke stay of a patient with atrial fibrillation (the
    anticoagulant indication) whose anticoagulant is edoxaban."""
    stay = _stay("japan")
    stay.protocol = load_disease_protocol(_STROKE)
    stay.disease_id = _STROKE
    stay.encounter_id = _edoxaban_encounter(stay.protocol)
    stay.patient.weight_kg = weight
    stay.patient.chronic_conditions = [ChronicCondition(code="I48.91")]
    stay.patient.current_medications = [HomeMedication(drug_name=name, dose="", frequency="") for name in home]
    return stay


def _inpatient_edoxaban(weight: float, home: tuple[str, ...] = ()):
    stay, run = _stroke_stay(weight, home), _run()
    start_day = stay.protocol.antithrombotic_plan.by_country["japan"].anticoagulant_start_day["moderate"]
    dl._apply_antithrombotic_plan(stay, run, start_day)
    found = [o for o in run.orders if o.order_type == OrderType.MEDICATION and o.drug_id == "edoxaban"]
    assert len(found) == 1, [o.display_name for o in run.orders]
    return stay, found[0]


def _discharge_edoxaban(stay):
    rx = build_discharge_rx(
        stay.patient,
        _STROKE,
        stay.protocol,
        "DR1",
        ADMIT,
        np.random.default_rng(0),
        encounter_id=stay.encounter_id,
        country_key="japan",
        severity="moderate",
    )
    (item,) = [i for i in rx.items if i["drug_name"] == "Edoxaban"]
    return item


@pytest.mark.parametrize("weight", [45.0, 55.0, 60.0])
def test_inpatient_edoxaban_is_30_mg_at_60_kg_or_less_and_so_is_the_discharge_dose(weight) -> None:
    stay, order = _inpatient_edoxaban(weight)
    assert (order.dose_quantity, order.dose_unit, order.frequency_per_day) == (30.0, "mg", 1)
    item = _discharge_edoxaban(stay)
    assert item["dose"] == "30mg PO daily"


@pytest.mark.parametrize("drug", ["Verapamil", "Erythromycin", "Ciclosporin"])
def test_inpatient_edoxaban_is_30_mg_with_an_interacting_drug(drug) -> None:
    stay, order = _inpatient_edoxaban(80.0, home=(drug,))
    assert (order.dose_quantity, order.dose_unit) == (30.0, "mg")
    assert _discharge_edoxaban(stay)["dose"] == "30mg PO daily"


def test_inpatient_edoxaban_is_60_mg_over_60_kg_without_an_interacting_drug() -> None:
    stay, order = _inpatient_edoxaban(60.5)
    assert (order.dose_quantity, order.dose_unit, order.frequency_per_day) == (60.0, "mg", 1)
    assert _discharge_edoxaban(stay)["dose"].startswith("60mg PO daily")


def test_the_reduced_discharge_dose_is_rendered_like_any_other_dose() -> None:
    """No hand-written reduced text: the item carries no authored dose text, so
    the FHIR dosage is generated from the structured dose (``doseAndRate``,
    the Japanese order "30mg 経口 1日1回" of the other items)."""
    from clinosim.modules.output.fhir_r4.medications.medications import _build_discharge_rx_dosage

    stay, _ = _inpatient_edoxaban(55.0)
    item = _discharge_edoxaban(stay)
    assert (item["dose_ja"], item["dose_en"]) == ("", "")
    dosage = _build_discharge_rx_dosage(item, item["dose"], item["route"], "Edoxaban", "", "JP")
    assert dosage["doseAndRate"] == [
        {"doseQuantity": {"value": 30.0, "unit": "mg", "system": "http://unitsofmeasure.org", "code": "mg"}}
    ]
    assert dosage["text"] == "30mg 経口 1日1回"


def test_with_reduced_dose_drops_the_base_dose_text_and_asks_the_weight_only_for_a_drug_with_a_rule() -> None:
    from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules, with_reduced_dose

    assert load_complication_action_rules().dose_reductions["edoxaban"].dose_text == {}
    entry = {"drug_id": "edoxaban", "dose": "60mg PO daily", "dose_text": {"ja": "60mg 1日1回 経口"}, "route": "PO"}
    assert with_reduced_dose(entry, lambda: 55.0, []) == {"drug_id": "edoxaban", "dose": "30mg PO daily", "route": "PO"}
    assert with_reduced_dose(entry, lambda: 80.0, ["Verapamil"])["dose"] == "30mg PO daily"
    assert with_reduced_dose(entry, lambda: 80.0, []) is entry

    def no_weight() -> float:
        raise AssertionError("the weight is not needed for a drug without a rule")

    aspirin = {"drug_id": "aspirin", "dose": "100mg PO daily"}
    assert with_reduced_dose(aspirin, no_weight, []) is aspirin
