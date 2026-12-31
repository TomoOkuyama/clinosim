"""The dose of a protocol drug entry: the home regimen resumed, else a start
dose, else the entry's own fields (Issues #3461, #3462, #4186).

``resolve_entry_dose`` is the one resolver the discharge prescription and the
ketoacidosis subcutaneous transition share; it draws nothing and reads the
weight only when the weight-based basal-insulin rule is applied.
"""

from __future__ import annotations

import pytest

from clinosim.modules.order.entry_dose import resolve_entry_dose
from clinosim.modules.order.insulin_initiation import basal_insulin_start_dose
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit


def _no_weight() -> float:
    raise AssertionError("the weight is read only for the basal-insulin rule")


def test_entry_without_start_dose_keeps_its_own_fields() -> None:
    spec = {"drug_id": "amlodipine", "dose": "5mg", "frequency": "daily", "home_dose": "resume"}
    home = [HomeMedication(drug_name="Amlodipine", route="PO", dose="10mg", frequency="daily")]
    assert resolve_entry_dose(spec, home, _no_weight) == {"dose": "5mg", "route": "PO", "frequency": "daily"}


def test_own_fields_default_route_and_empty_values() -> None:
    assert resolve_entry_dose({"dose": None, "route": "SC"}, [], _no_weight) == {
        "dose": "",
        "route": "SC",
        "frequency": "",
    }


def test_resume_continues_the_home_regimen_by_drug_key() -> None:
    spec = {
        "drug_id": "insulin_glargine",
        "dose": "",
        "route": "SC",
        "home_dose": "resume",
        "start_dose": {"rule": "basal_insulin"},
    }
    home = [
        HomeMedication(drug_name="Metformin", route="PO", dose="500mg", frequency="bid"),
        HomeMedication(drug_name="Insulin glargine", route="", dose="14U", frequency="nightly"),
    ]
    assert resolve_entry_dose(spec, home, _no_weight) == {"dose": "14U", "route": "SC", "frequency": "nightly"}


def test_resume_matches_the_japanese_name_of_the_home_drug() -> None:
    spec = {"drug_name": "Amlodipine", "home_dose": "resume", "start_dose": {"dose": "2.5mg", "frequency": "daily"}}
    home = [HomeMedication(drug_name="アムロジピン", route="PO", dose="5mg", frequency="daily")]
    assert resolve_entry_dose(spec, home, _no_weight) == {"dose": "5mg", "route": "PO", "frequency": "daily"}


def test_home_drug_without_a_dose_falls_back_to_the_start_dose() -> None:
    spec = {"drug_id": "amlodipine", "home_dose": "resume", "start_dose": {"dose": "2.5mg"}, "frequency": "daily"}
    home = [HomeMedication(drug_name="Amlodipine", route="PO")]
    assert resolve_entry_dose(spec, home, _no_weight) == {"dose": "2.5mg", "route": "PO", "frequency": "daily"}


def test_structured_start_dose_overrides_route_and_frequency() -> None:
    spec = {"drug_id": "x", "route": "PO", "frequency": "bid", "start_dose": {"dose": "1 puff", "route": "INH"}}
    assert resolve_entry_dose(spec, [], _no_weight) == {"dose": "1 puff", "route": "INH", "frequency": "bid"}


def test_basal_insulin_rule_reads_the_weight_once() -> None:
    calls: list[int] = []

    def weight() -> float:
        calls.append(1)
        return 70.0

    spec = {"drug_id": "insulin_glargine", "home_dose": "resume", "start_dose": {"rule": "basal_insulin"}}
    assert resolve_entry_dose(spec, [], weight) == basal_insulin_start_dose(70.0)
    assert calls == [1]


def test_discharge_rx_uses_the_order_resolver() -> None:
    from clinosim.simulator import discharge_rx

    assert discharge_rx.resolve_entry_dose is resolve_entry_dose
    assert not hasattr(discharge_rx, "_resolve_item_dose")
