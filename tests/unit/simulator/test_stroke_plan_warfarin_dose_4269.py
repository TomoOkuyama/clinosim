"""Issue #4269: the stroke plan's warfarin order states a dose and a once-daily schedule.

The warfarin entry of the stroke antithrombotic plan wrote its titration target
as the dose ("Titrate to INR 2.0-3.0") and its frequency only in the entry's
``frequency`` key, which ``protocol_medication_orders`` ignored. The in-stay
order had no dose and no frequency, and the administration record charted it
three times a day (the oral default) with the drug name where the dose belongs.

Every protocol warfarin entry now writes the label's initial dose range
(US warfarin sodium label 2.3: "the initial dose ... is usually 2 to 5 mg once
daily"; PMDA ワーファリン package insert 6: "成人における初回投与量は、
ワルファリンカリウムとして、通常1～5mg1日1回である"), resolved to its lower,
starting end by the one dose-range rule (``dose_range_resolution.yaml``); the
INR target is the order's instruction (an order note), not its dose. The
plan's order, its administrations and the discharge prescription state the
same dose.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import parse_dose_string, protocol_medication_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.simulator import daily_loop as dl
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderType
from clinosim.types.staff import StaffRoster
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _weight  # noqa: F401
from tests.unit.simulator.test_stroke_plan_anticoagulant_gate_4265 import _af_stroke

pytestmark = pytest.mark.unit

_DISEASES = Path(__file__).resolve().parents[3] / "clinosim" / "modules" / "disease" / "reference_data"

# The label's initial dose range by country, and its lower (starting) end.
_LABEL_RANGE = {"japan": "1-5mg PO daily", "us": "2-5mg PO daily"}
_START_MG = {"JP": 1.0, "US": 2.0}
_INSTRUCTION = {"JP": "INR 2.0-3.0 に調整（70歳以上は 1.6-2.6）", "US": "Titrate to INR 2.0-3.0"}


def _plan_warfarin(country: str):
    stay, run = _af_stroke(country, "warfarin"), _run()
    plan = stay.protocol.antithrombotic_plan.by_country[stay.country_key]
    dl._apply_antithrombotic_plan(stay, run, plan.antiplatelet_start_day)
    dl._apply_antithrombotic_plan(stay, run, plan.anticoagulant_start_day["moderate"])
    found = [
        o
        for o in run.orders
        if o.order_type == OrderType.MEDICATION and not is_stop_marker(o) and o.drug_id == "warfarin"
    ]
    assert len(found) == 1, [o.display_name for o in run.orders]
    return stay, found[0]


@pytest.mark.parametrize("country", ["JP", "US"])
def test_the_plan_warfarin_order_has_the_label_starting_dose_once_daily(country: str) -> None:
    _, order = _plan_warfarin(country)
    assert (order.dose_quantity, order.dose_unit, order.route) == (_START_MG[country], "mg", "PO")
    assert (order.frequency, order.frequency_per_day) == ("DAILY", 1)
    # The INR target is the order's instruction, in the output language.
    assert [n["text"] for n in order.notes] == [_INSTRUCTION[country]]


@pytest.mark.parametrize("country", ["JP", "US"])
def test_every_administration_states_the_dose_once_a_day(country: str) -> None:
    stay, order = _plan_warfarin(country)
    patient = SimpleNamespace(patient_id="P1", current_medications=[], age=70, baseline_vitals=None)
    start = (order.ordered_datetime.date() - ADMIT.date()).days
    mars = []
    for day in range(start, start + 5):
        mars += generate_mar(patient, [order], day, ADMIT, roster=StaffRoster(), rng=np.random.default_rng(day))
    assert mars
    per_day: dict = {}
    for m in mars:
        assert m.dose != order.display_name, m
        assert parse_dose_string(m.dose).get("dose_quantity") == _START_MG[country], m.dose
        per_day[m.scheduled_datetime.date()] = per_day.get(m.scheduled_datetime.date(), 0) + 1
    assert set(per_day.values()) == {1}, per_day


@pytest.mark.parametrize("country", ["JP", "US"])
def test_the_discharge_prescription_carries_the_same_warfarin_dose(country: str) -> None:
    stay, order = _plan_warfarin(country)
    rx = build_discharge_rx(
        stay.patient,
        "cerebral_infarction",
        stay.protocol,
        "DR1",
        ADMIT + timedelta(days=10),
        np.random.default_rng(0),
        encounter_id=stay.encounter_id,
        country_key=stay.country_key,
        severity="moderate",
    )
    (item,) = [i for i in rx.items if i["drug_name"] == "Warfarin"]
    parsed = parse_dose_string(item["dose"])
    assert (parsed.get("dose_quantity"), parsed.get("dose_unit")) == (order.dose_quantity, order.dose_unit)
    assert parsed.get("frequency_per_day") == 1
    # No authored text replaces the dose in the prescription's dosage.
    assert (item["dose_ja"], item["dose_en"]) == ("", "")


def _warfarin_entries():
    for path in sorted(_DISEASES.glob("*.yaml")):
        protocol = load_disease_protocol(path.stem)
        for block_name, block in (protocol.drugs or {}).items():
            if not isinstance(block, dict):
                continue
            for country_key in ("japan", "us"):
                entries = block.get(country_key) or []
                for entry in entries if isinstance(entries, list) else [entries]:
                    if isinstance(entry, dict) and entry.get("drug_id") == "warfarin":
                        yield f"{path.stem}.{block_name}.{country_key}", country_key, entry


def test_every_protocol_warfarin_entry_starts_at_the_label_initial_dose() -> None:
    """One warfarin rule: every protocol entry writes the label's initial range,
    resolved to its starting end, once daily, with the INR target as its
    instruction (English and Japanese) and no authored dose text."""
    found = list(_warfarin_entries())
    assert {name for name, _, _ in found} >= {
        "cerebral_infarction.anticoagulation.japan",
        "cerebral_infarction.anticoagulation.us",
        "pulmonary_embolism.first_line.japan",
        "pulmonary_embolism.discharge_oral.japan",
    }
    for name, country_key, entry in found:
        assert entry.get("titration_range") == _LABEL_RANGE[country_key], name
        parsed = parse_dose_string(entry["dose"])
        start = _START_MG["JP" if country_key == "japan" else "US"]
        assert (parsed.get("dose_quantity"), parsed.get("dose_unit"), parsed.get("frequency_per_day")) == (
            start,
            "mg",
            1,
        ), name
        assert "dose_text" not in entry, name
        assert set(entry.get("instruction") or {}) == {"en", "ja"}, name


def _entry(**fields):
    return protocol_medication_orders(
        {"drug_id": "furosemide", "route": "PO", **fields},
        order_id="ORD-1",
        encounter_id="E1",
        patient_id="P1",
        country="us",
        ordered_datetime=datetime(2026, 1, 1, 10),
        ordered_by="D1",
    )


def test_an_entry_frequency_is_carried_when_the_dose_states_none() -> None:
    (order,) = _entry(dose="20mg", frequency="daily")
    assert (order.dose_quantity, order.frequency, order.frequency_per_day) == (20.0, "DAILY", 1)
    # A cadence written in the dose wins over the key.
    (order,) = _entry(dose="20mg PO BID", frequency="daily")
    assert (order.frequency, order.frequency_per_day) == ("BID", 2)
    (order,) = _entry(dose="20mg PO")
    assert (order.frequency, order.frequency_per_day) == ("", None)
    assert order.notes == []
