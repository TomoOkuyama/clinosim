"""A supportive fluid is the fluid its protocol line declares (Issue #4398).

The order of an ``IV_fluid`` supportive line is named ``"IV_fluid: <detail>"``.
Its drug used to be the first catalog name found in that text, so "NS with
thiamine given first" was ordered, administered and counted as thiamine. The
line now declares ``drug_id`` and the order and its administrations carry it.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
import yaml

import clinosim
from clinosim.codes.drugs import drug_classes, drug_ref
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import place_admission_orders, supportive_detail_raw
from clinosim.modules.order.maintenance_iv_fluid import is_maintenance_iv_fluid_name
from clinosim.modules.order.mar import generate_mar
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_KEYS = {"JP": "japan", "US": "us"}

# The IV_fluid supportive lines of the protocols that name a maintenance fluid
# (unchanged by Issue #4398: the stop rule still reads the order's name).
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


def _admission_orders(disease: str, country: str) -> list[Order]:
    protocol = yaml.safe_load((_DISEASES / f"{disease}.yaml").read_text(encoding="utf-8"))
    return place_admission_orders(
        protocol,
        "P1",
        "E1",
        datetime(2025, 3, 1, 9),
        _KEYS[country],
        np.random.default_rng(0),
        patient_weight_kg=70.0,
    )


def test_there_are_fluid_lines_to_check() -> None:
    assert len(_fluid_lines()) == 27


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_supportive_fluid_line_orders_the_fluid_it_declares(country: str) -> None:
    wrong = []
    for disease, sup in _fluid_lines():
        detail = supportive_detail_raw(sup, country)
        orders = [o for o in _admission_orders(disease, country) if o.display_name == f"IV_fluid: {detail}"]
        for o in orders:
            # A line that is not a medication (a Parkland formula) has no drug.
            expected = sup["drug_id"] if o.order_type == OrderType.MEDICATION else ""
            if o.drug_id != expected or (expected and "electrolyte_solution" not in drug_classes(o.drug_id)):
                wrong.append((disease, o.display_name, o.drug_id, expected))
    assert wrong == []


def test_every_fluid_line_declares_a_catalog_fluid() -> None:
    for disease, sup in _fluid_lines():
        assert sup.get("drug_id"), (disease, sup["detail"])
        assert "electrolyte_solution" in drug_classes(sup["drug_id"]), (disease, sup["drug_id"])


def test_the_text_alone_would_name_thiamine() -> None:
    # The defect: the catalog name found in the free text is not the order's drug.
    assert drug_ref("IV_fluid: NS with thiamine given first") == "thiamine"


@pytest.mark.parametrize("country", ["US", "JP"])
def test_alcohol_withdrawal_saline_is_saline_and_thiamine_is_its_own_order(country: str) -> None:
    orders = [o for o in _admission_orders("alcohol_withdrawal", country) if o.order_type == OrderType.MEDICATION]
    (fluid,) = [o for o in orders if o.display_name.startswith("IV_fluid:")]
    assert fluid.drug_id == "normal_saline"
    thiamine = [o for o in orders if o.drug_id == "thiamine"]
    # The US protocol orders thiamine as a first-line drug; JP's has none.
    assert len(thiamine) == (1 if country == "US" else 0)
    assert all(not o.display_name.startswith("IV_fluid:") for o in thiamine)


def test_the_maintenance_fluid_selection_is_unchanged() -> None:
    selected = {
        disease for disease, sup in _fluid_lines() if is_maintenance_iv_fluid_name(f"IV_fluid: {sup['detail']}")
    }
    assert selected == _MAINTENANCE_FLUID_DISEASES


def test_an_administration_records_the_drug_of_its_order() -> None:
    order = Order(
        order_id="ORD-E1-ADM-S00",
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="IV_fluid: NS with thiamine given first",
        drug_id="normal_saline",
        ordered_datetime=datetime(2026, 3, 26, 9, 2),
        status=OrderStatus.PLACED,
        route="IV",
        frequency="DAILY",
    )

    class _Roster:
        members: list = []

        def get_by_role(self, role: str, department: str | None = None) -> list:
            return []

    mars = generate_mar(
        PatientProfile(patient_id="P1"),
        [order],
        day=0,
        admission_time=datetime(2026, 3, 26, 9, 2),
        roster=_Roster(),  # type: ignore[arg-type]
        rng=np.random.default_rng(42),
    )
    assert mars
    assert {m.drug_id for m in mars} == {"normal_saline"}


def test_a_fluid_line_without_a_fluid_is_rejected_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    from clinosim.modules.disease import protocol as protocol_module

    node = {"admission_orders": {"supportive": [{"type": "IV_fluid", "detail": "NS 80 mL/h"}]}}
    with pytest.raises(ValueError, match="declares no drug_id"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["drug_id"] = "thiamine"
    with pytest.raises(ValueError, match="not an electrolyte solution"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["drug_id"] = "no_such_drug"
    with pytest.raises(ValueError, match="not in the drug catalog"):
        protocol_module._validate_supportive_drug_identity("x", node)
    node["admission_orders"]["supportive"][0]["drug_id"] = "normal_saline"
    protocol_module._validate_supportive_drug_identity("x", node)


def test_every_protocol_loads() -> None:
    for path in sorted(_DISEASES.glob("*.yaml")):
        if not path.stem.startswith("_"):
            load_disease_protocol(path.stem)
