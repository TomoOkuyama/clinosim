"""Adapter-side gaps of the cohort review rounds-up (Issues #4764, #4765)."""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from clinosim.codes.snomed import snomed_for
from clinosim.locale._io import _LOCALE_DIR
from clinosim.modules.output.fhir_r4.labs.diagnostic_report import group_lab_orders
from clinosim.modules.output.fhir_r4.lib.dosage import build_dosage_instruction, build_route_concept
from clinosim.modules.output.fhir_r4.lib.inline_bb import _is_dosed_after
from clinosim.modules.output.fhir_r4.lib.text_notation import dose_text_notation, measured_hold_reason
from clinosim.modules.output.fhir_r4.medications.medications import _order_end
from clinosim.modules.output.fhir_r4.procedures.procedures import (
    _build_procedure,
    _load_category_table,
    procedure_category_code,
)

pytestmark = pytest.mark.unit


def _surgical() -> str:
    return snomed_for("procedure_category", "surgical") or ""


@pytest.mark.parametrize(
    ("proc_type", "key"),
    [("Hemodialysis", "therapeutic"), ("Colonoscopy", "evaluation"), ("CPAP therapy", "therapeutic")],
)
@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_procedure_without_a_recorded_category_takes_its_type_s(proc_type: str, key: str, country: str) -> None:
    res = _build_procedure({"procedure_type": proc_type}, "POP-1", 0, country)
    assert res["category"]["coding"][0]["code"] == snomed_for("procedure_category", key)


def test_a_recorded_category_wins_and_a_vaginal_delivery_has_none() -> None:
    assert procedure_category_code({"procedure_type": "Hemodialysis", "category_code": "x"}) == "x"
    assert procedure_category_code({"procedure_type": "delivery", "procedure_code": "59400"}) == ""
    assert procedure_category_code({"procedure_type": "delivery", "procedure_code_jp": "K898"}) == _surgical()


def test_every_scheduled_procedure_name_has_a_category() -> None:
    """A procedure added to a follow-up or chemotherapy schedule needs a row in procedure_category.yaml."""
    names: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "procedures" and isinstance(value, list):
                    names.update(str(p["name"]["en"]) for p in value if isinstance(p, dict) and "name" in p)
                if key in ("procedure", "procedures") and isinstance(value, dict) and "procedure_type" in value:
                    names.add(str(value["procedure_type"]))
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for file_name in ("chronic_followup.yaml", "chemo_regimens.yaml"):
        walk(yaml.safe_load((_LOCALE_DIR / "shared" / file_name).read_text(encoding="utf-8")))
    assert {"CPAP therapy", "chemotherapy_administration"} <= names
    assert names <= set(_load_category_table()), sorted(names - set(_load_category_table()))


def test_a_side_without_a_site_states_no_body_site() -> None:
    assert "bodySite" not in _build_procedure({"procedure_type": "x", "laterality": "right"}, "POP-1", 0, "US")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("50 mcg", "50μg"),
        ("250.0mcg 1日2回", "250μg 1日2回"),
        ("10.0u", "10単位"),
        ("3688units", "3688単位"),
        ("10.0mL", "10mL"),
        ("10 単位", "10 単位"),
        ("2.05mg", "2.05mg"),
    ],
)
def test_japanese_dose_text_is_chart_notation(text: str, expected: str) -> None:
    assert dose_text_notation(text, "JP") == expected
    assert dose_text_notation(text, "US") == text


def test_japanese_medication_request_and_routes() -> None:
    order = {"route": "IT", "dose_quantity": 25.0, "dose_unit": "mcg", "frequency": "ONCE"}
    dosage = build_dosage_instruction(order, country="JP") or {}
    assert "mcg" not in dosage["text"] and "IT" not in dosage["text"]
    assert (build_route_concept("NASAL", "JP") or {})["text"] == "点鼻"
    assert (build_route_concept("NASAL", "US") or {})["text"] == "NASAL"


def test_measured_hold_reasons_are_worded_in_japanese_only() -> None:
    assert measured_hold_reason("SBP < 90", "JP") == "血圧低値 (収縮期血圧 90 mmHg 未満)"
    assert measured_hold_reason("K 4.6 mmol/L", "JP") == "血清カリウム値による投与見合わせ (直近 K 4.6 mmol/L)"
    assert measured_hold_reason("SBP < 90", "US") == "SBP < 90"


def test_an_order_ends_at_the_earlier_of_its_end_and_its_administer_until() -> None:
    order = {"end_datetime": "2026-01-02T12:00:00", "administration_end": "2026-01-02T02:00:00"}
    assert _order_end(order).startswith("2026-01-02T02:00:00")
    assert _order_end({"end_datetime": order["end_datetime"]}).startswith("2026-01-02T12:00:00")
    assert _order_end({}) == ""


def test_a_dose_charted_after_administer_until_keeps_the_order_s_end() -> None:
    assert _is_dosed_after("2026-01-01T10:00:00", "2026-01-01T12:00:00")
    assert not _is_dosed_after("2026-01-01T10:00:00", "2026-01-01T09:00:00")
    assert not _is_dosed_after(None, "2026-01-01T09:00:00")


def test_a_shared_analyte_stays_with_its_own_panel_report() -> None:
    def lab(panel: str, name: str) -> dict:
        return {
            "order_type": "lab",
            "panel_key": panel,
            "display_name": name,
            "ordered_datetime": "2026-01-01T06:00:00",
            "result": {"lab_name": name, "result_datetime": "2026-01-01T07:00:00"},
        }

    # The metabolic panel's bicarbonate comes first in the order list.
    orders = [lab("BMP", n) for n in ("HCO3", "Na", "K", "Cl", "BUN", "Creatinine", "Glucose", "Ca")]
    orders += [lab("ABG", n) for n in ("pH", "pCO2", "pO2", "HCO3")]
    for group in group_lab_orders(orders, "ENC-1"):
        assert {orders[i]["panel_key"] for i in group.obs_idxs} == {group.panel_name}
