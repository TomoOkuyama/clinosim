"""A supportive fluid is selected by a typed regimen, not by its name (Issue #4398).

The maintenance IV-fluid stop rule used to recognise the order by the text prefix
``"IV_fluid:"`` of its display name and by words in its detail ("bolus",
"titrate", "then "). A protocol line now states ``regimen`` (``maintenance``,
``bolus``, ``titrated``, ``resuscitation``, ``other``); the order carries it
(``Order.fluid_regimen``) and the rule reads it. The order of a fluid
medication is named by its fluid and rate, the category is not part of the name.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.locale.free_text import localize_drug_name
from clinosim.modules.disease import protocol as protocol_module
from clinosim.modules.order.crystalloid_course import load_crystalloid_course_rules
from clinosim.modules.order.engine import place_admission_orders, supportive_detail_raw
from clinosim.modules.order.maintenance_iv_fluid import (
    is_maintenance_iv_fluid,
    load_maintenance_iv_fluid_rules,
    stop_maintenance_iv_fluid,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_KEYS = {"JP": "japan", "US": "us"}

# The diseases whose admission fluid was a maintenance fluid under the name rule
# (prefix "IV_fluid:" and no excluded word in the detail), pinned before the
# typed field replaced it.
_MAINTENANCE_FLUID_DISEASES = {
    "acute_appendicitis",
    "acute_cholecystitis",
    "aspiration_pneumonia",
    "asthma_exacerbation",
    "bacterial_pneumonia",
    "cellulitis",
    "cerebral_infarction",
    "crush_injury_hand",
    "deep_vein_thrombosis",
    "hemorrhagic_stroke",
    "hip_fracture",
    "ileus",
    "influenza",
    "pulmonary_embolism",
    "subdural_hematoma",
    "urinary_tract_infection",
    "vertebral_compression_fracture",
}


def _fluid_lines() -> list[tuple[str, dict]]:
    out = []
    for path in sorted(_DISEASES.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for sup in ((data.get("order_protocols") or {}).get("admission_orders") or {}).get("supportive") or []:
            if sup.get("type") == "IV_fluid":
                out.append((path.stem, sup))
    return out


def _fluid_orders(disease: str, country: str) -> list[Order]:
    protocol = yaml.safe_load((_DISEASES / f"{disease}.yaml").read_text(encoding="utf-8"))
    placed = place_admission_orders(
        protocol,
        "P1",
        "E1",
        datetime(2025, 3, 1, 9),
        _KEYS[country],
        np.random.default_rng(0),
        patient_weight_kg=70.0,
    )
    return [o for o in placed if o.order_id.startswith("ORD-E1-ADM-S")]


def test_every_fluid_line_states_a_regimen() -> None:
    allowed = set(load_maintenance_iv_fluid_rules().fluid_regimens)
    assert {sup.get("regimen") for _, sup in _fluid_lines()} <= allowed


def test_the_maintenance_fluid_selection_is_the_one_of_the_name_rule() -> None:
    selected = {
        disease
        for disease, sup in _fluid_lines()
        if sup["regimen"] == load_maintenance_iv_fluid_rules().maintenance_regimen
    }
    assert selected == _MAINTENANCE_FLUID_DISEASES


@pytest.mark.parametrize("country", ["US", "JP"])
def test_the_order_carries_the_regimen_of_its_line_and_no_category_name(country: str) -> None:
    wrong = []
    checked = 0
    for disease, sup in _fluid_lines():
        detail = supportive_detail_raw(sup, country)
        placed = _fluid_orders(disease, country)
        # A line is not placed when the protocol's first-line block already orders its fluid
        # (Issue #3915), and the burn formula is not a medication.
        medication = [o for o in placed if o.order_type == OrderType.MEDICATION and o.drug_id == sup["drug_id"]]
        checked += len(medication)
        for o in medication:
            # A maintenance drip above the cap is named by the capped rate (Issue #4896).
            capped = re.sub(
                r"\d+ mL/h", f"{load_crystalloid_course_rules().maintenance_rate_cap_ml_per_hour:g} mL/h", detail
            )
            if o.display_name not in {detail, capped} or o.fluid_regimen != sup["regimen"]:
                wrong.append((disease, o.display_name, o.fluid_regimen))
        # The stop rule selects the maintenance orders and the perioperative ("other", Issue #4896) ones.
        assert {is_maintenance_iv_fluid(o) for o in medication} <= {sup["regimen"] in {"maintenance", "other"}}
    assert wrong == []
    assert checked >= 20


def test_the_rule_reads_the_field_not_the_name() -> None:
    def _order(name: str, regimen: str) -> Order:
        return Order(
            order_id="O1",
            order_type=OrderType.MEDICATION,
            display_name=name,
            drug_id="normal_saline",
            fluid_regimen=regimen,
            status=OrderStatus.PLACED,
            ordered_datetime=datetime(2025, 3, 1, 9),
        )

    assert not is_maintenance_iv_fluid(_order("IV_fluid: NS 125 mL/h", ""))
    assert not is_maintenance_iv_fluid(_order("NS 125 mL/h", "bolus"))
    assert is_maintenance_iv_fluid(_order("NS 125 mL/h", "maintenance"))
    stopped = stop_maintenance_iv_fluid([_order("NS 125 mL/h", "maintenance")], 8, None, datetime(2025, 3, 9, 0))
    assert len(stopped) == 1


def test_a_fluid_line_without_a_valid_regimen_is_rejected_at_load() -> None:
    node = {
        "admission_orders": {"supportive": [{"type": "IV_fluid", "detail": "NS 80 mL/h", "drug_id": "normal_saline"}]}
    }
    with pytest.raises(ValueError, match="regimen"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["regimen"] = "sometimes"
    with pytest.raises(ValueError, match="regimen"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["regimen"] = "maintenance"
    protocol_module._validate_supportive_drug_identity("x", node)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_fluid_name_reads_in_the_country_language(country: str) -> None:
    for disease, sup in _fluid_lines():
        for o in _fluid_orders(disease, country):
            if o.order_type != OrderType.MEDICATION or o.drug_id != sup["drug_id"]:
                continue
            shown = localize_drug_name(o.display_name, "ja" if country == "JP" else "en")
            assert "IV_fluid" not in shown, (disease, shown)
            if country == "JP":
                assert not shown.startswith("輸液:"), (disease, shown)


# Issue #4335: the cadence of a titrated infusion with no rate.
@pytest.mark.parametrize("disease", ["fall_from_height", "traffic_accident_severe"])
def test_a_titrated_trauma_infusion_runs_continuously(disease: str) -> None:
    (fluid,) = [o for o in _fluid_orders(disease, "US") if o.supportive_type == "IV_fluid"]
    assert fluid.fluid_regimen == "titrated"
    assert (fluid.frequency, fluid.frequency_per_day) == ("CONTINUOUS", 24)


def test_a_line_frequency_must_be_a_known_token() -> None:
    node = {
        "admission_orders": {
            "supportive": [
                {
                    "type": "IV_fluid",
                    "detail": "NS titrate to MAP",
                    "drug_id": "normal_saline",
                    "regimen": "titrated",
                    "frequency": "whenever",
                }
            ]
        }
    }
    with pytest.raises(ValueError, match="frequency"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["frequency"] = "CONTINUOUS"
    protocol_module._validate_supportive_drug_identity("x", node)
