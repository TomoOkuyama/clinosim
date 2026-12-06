"""A supportive line is one order of one drug (Issue #4425).

Five pain-management lines named two drugs ("Acetaminophen 1000mg IV + Fentanyl
50mcg IV PRN"): one order was placed, coded as the first drug, with the second
drug's cadence, and the second drug was not ordered. Each line now names one
drug with its own regimen, and the protocol loader rejects a medication line
that names two catalog drugs.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.codes.drugs import drugs_named
from clinosim.modules.disease import protocol as protocol_module
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import place_admission_orders
from clinosim.types.encounter import Order, OrderType

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_KEYS = {"JP": "japan", "US": "us"}
_FIVE = ("acute_appendicitis", "acute_cholecystitis", "electrical_injury", "hip_fracture", "wrist_fracture_surgical")


def _orders(disease: str, country: str) -> list[Order]:
    protocol = yaml.safe_load((_DISEASES / f"{disease}.yaml").read_text(encoding="utf-8"))
    return place_admission_orders(
        protocol, "P1", "E1", datetime(2025, 3, 1, 9), _KEYS[country], np.random.default_rng(0), patient_weight_kg=70.0
    )


def _medications(orders: list[Order], drug_id: str) -> list[Order]:
    return [o for o in orders if o.order_type == OrderType.MEDICATION and o.drug_id == drug_id]


def test_drugs_named_counts_each_catalog_drug_once() -> None:
    assert drugs_named("Acetaminophen 1000mg IV + Fentanyl 50mcg IV PRN") == ("acetaminophen", "fentanyl")
    assert drugs_named("Acetaminophen + fentanyl PRN") == ("acetaminophen", "fentanyl")
    assert drugs_named("Acetaminophen 1000mg IV q6h") == ("acetaminophen",)
    assert drugs_named("NS 80 mL/h") == ("normal_saline",)
    assert drugs_named("") == ()


@pytest.mark.parametrize("detail", ["Acetaminophen 1000mg IV + Fentanyl 50mcg IV PRN", "Acetaminophen + fentanyl PRN"])
def test_a_medication_line_naming_two_drugs_is_rejected_at_load(detail: str) -> None:
    node = {"admission_orders": {"supportive": [{"type": "pain_management", "detail": detail}]}}
    with pytest.raises(ValueError, match="names 2 drugs"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["detail"] = "Fentanyl 50mcg IV PRN"
    protocol_module._validate_supportive_drug_identity("x", node)


def test_a_country_variant_naming_two_drugs_is_rejected_too() -> None:
    node = {
        "admission_orders": {
            "supportive": [
                {
                    "type": "pain_management",
                    "detail": "Fentanyl 50mcg IV PRN",
                    "locale_detail": {"jp": "Acetaminophen 1000mg IV + Fentanyl 50mcg IV PRN"},
                }
            ]
        }
    }
    with pytest.raises(ValueError, match="names 2 drugs"):
        protocol_module._validate_supportive_drug_identity("x", node)


def test_a_line_that_declares_its_drug_may_mention_another_in_its_instruction() -> None:
    node = {
        "admission_orders": {
            "supportive": [
                {
                    "type": "IV_fluid",
                    "detail": "NS with thiamine given first",
                    "drug_id": "normal_saline",
                    "regimen": "other",
                }
            ]
        }
    }
    protocol_module._validate_supportive_drug_identity("x", node)


def test_a_line_that_is_not_a_medication_may_name_several_drugs() -> None:
    node = {
        "admission_orders": {"supportive": [{"type": "hold_anticoagulants", "detail": "Hold warfarin, DOACs, heparin"}]}
    }
    protocol_module._validate_supportive_drug_identity("x", node)


def test_every_shipped_protocol_loads() -> None:
    for path in sorted(_DISEASES.glob("*.yaml")):
        if not path.stem.startswith("_"):
            load_disease_protocol(path.stem)


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease", _FIVE)
def test_no_pain_management_order_names_two_drugs(disease: str, country: str) -> None:
    for o in _orders(disease, country):
        if o.display_name.startswith("pain_management:"):
            assert len(drugs_named(o.display_name)) == 1, o.display_name


def test_us_appendicitis_orders_each_analgesic_with_its_own_cadence() -> None:
    orders = _orders("acute_appendicitis", "US")
    (acetaminophen,) = _medications(orders, "acetaminophen")
    (fentanyl,) = _medications(orders, "fentanyl")
    assert (acetaminophen.dose_quantity, acetaminophen.dose_unit, acetaminophen.route) == (1000.0, "mg", "IV")
    assert (acetaminophen.frequency, acetaminophen.frequency_per_day) == ("Q6H", 4)
    assert (fentanyl.dose_quantity, fentanyl.dose_unit, fentanyl.route, fentanyl.frequency) == (
        50.0,
        "mcg",
        "IV",
        "PRN",
    )
    assert acetaminophen.display_name != fentanyl.display_name


@pytest.mark.parametrize("country", ["US", "JP"])
@pytest.mark.parametrize("disease", _FIVE)
def test_an_analgesic_the_first_line_orders_is_not_ordered_twice(disease: str, country: str) -> None:
    orders = _orders(disease, country)
    for drug_id in ("acetaminophen", "fentanyl"):
        assert len(_medications(orders, drug_id)) <= 1, (disease, country, drug_id)


def test_us_cholecystitis_acetaminophen_has_the_label_cadence() -> None:
    (acetaminophen,) = _medications(_orders("acute_cholecystitis", "US"), "acetaminophen")
    assert (acetaminophen.dose_quantity, acetaminophen.frequency) == (1000.0, "Q6H")
