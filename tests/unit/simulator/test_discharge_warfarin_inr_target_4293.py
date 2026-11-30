"""Issue #4293: a discharge item states what its protocol entry states.

An entry's ``instruction`` (a language map: the INR target of warfarin) is the
note of the inpatient order (``protocol_medication_orders``). The discharge
prescription built its item from the same entry but read only the dose, so the
warfarin a patient took home had a starting dose and no target. The item now
carries the instruction as ``instruction`` (English, the base field) and
``instruction_ja`` (code-mapping spec 5.2), and the discharge MedicationRequest
states it in the country's language as its note, as the order's note is stated.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from clinosim.locale.localized import localized_field
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.output.fhir_r4.medications.medications import _build_discharge_medication_request
from clinosim.simulator.discharge_rx import (
    ComplicationDischargeEffects,
    _append_item,
    _DischargeDraft,
    build_discharge_rx,
)
from tests.unit.simulator.test_complication_treatment_3864 import ADMIT
from tests.unit.simulator.test_stroke_plan_anticoagulant_gate_4265 import _af_stroke

pytestmark = pytest.mark.unit

_DISEASES = Path(__file__).resolve().parents[3] / "clinosim" / "modules" / "disease" / "reference_data"
_COUNTRY = {"JP": "japan", "US": "us"}
_TARGET = {"JP": "INR 2.0-3.0 に調整（70歳以上は 1.6-2.6）", "US": "Titrate to INR 2.0-3.0"}


def _stroke_discharge(country: str):
    stay = _af_stroke(country, "warfarin")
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
    return item


def _mr(item: dict, country: str) -> dict:
    return _build_discharge_medication_request(
        item,
        patient_id="P1",
        country=country,
        encounter_id="ENC1",
        encounter_type="inpatient",
        seq=1,
        authored_on="2026-08-01T09:00:00Z",
    )


@pytest.mark.parametrize("country", ["JP", "US"])
def test_the_stroke_plan_warfarin_item_carries_the_inr_target(country: str) -> None:
    item = _stroke_discharge(country)
    assert item["instruction"] == "Titrate to INR 2.0-3.0" + (" (1.6-2.6 if age >= 70)" if country == "JP" else "")
    assert localized_field(item, "instruction", "ja" if country == "JP" else "en") == _TARGET[country]
    # The target is not the dose: the starting dose stays what it was.
    assert (item["dose_ja"], item["dose_en"]) == ("", "")


@pytest.mark.parametrize("country", ["JP", "US"])
def test_the_discharge_medication_request_states_the_target_in_the_country_language(country: str) -> None:
    mr = _mr(_stroke_discharge(country), country)
    assert [n["text"] for n in mr["note"]] == [_TARGET[country]]
    # The dosage text is unchanged: it states no authored text.
    assert "text" not in mr["dosageInstruction"][0] or _TARGET[country] not in mr["dosageInstruction"][0]["text"]


def test_an_item_without_an_instruction_has_no_note() -> None:
    mr = _mr({"drug_name": "Furosemide", "dose": "20mg PO daily", "route": "PO", "duration_days": 28}, "US")
    assert "note" not in mr


def test_a_missing_japanese_target_falls_back_to_english() -> None:
    mr = _mr(
        {"drug_name": "Warfarin", "dose": "1mg PO daily", "route": "PO", "instruction": "Titrate to INR 2.0-3.0"}, "JP"
    )
    assert [n["text"] for n in mr["note"]] == ["Titrate to INR 2.0-3.0"]


def _entries_with_instruction():
    for path in sorted(_DISEASES.glob("*.yaml")):
        protocol = load_disease_protocol(path.stem)
        for block_name, block in (protocol.drugs or {}).items():
            if not isinstance(block, dict):
                continue
            for country, key in _COUNTRY.items():
                entries = block.get(key) or []
                for entry in entries if isinstance(entries, list) else [entries]:
                    if isinstance(entry, dict) and entry.get("instruction"):
                        yield f"{path.stem}.{block_name}.{key}", country, protocol, entry


def test_no_discharge_item_of_an_entry_with_an_instruction_lacks_it() -> None:
    """Guard over every protocol entry with an ``instruction``: the item
    ``_append_item`` builds from it states the instruction in both languages."""
    found = list(_entries_with_instruction())
    assert len(found) >= 6
    for name, country, protocol, entry in found:
        stay = _af_stroke(country, "warfarin")
        state = _DischargeDraft(
            patient=stay.patient,
            disease_id=protocol.disease_id,
            protocol=protocol,
            admission_time=ADMIT,
            encounter_id=stay.encounter_id,
            country_key=_COUNTRY[country],
            final_renal_function=1.0,
            ordered_drugs=(),
            aki_active=False,
            lactate_high=False,
            complication_effects=ComplicationDischargeEffects(),
            renal=None,
            severity="moderate",
            taken=frozenset(),
            protocol_held=set(),
            home_meds=[],
        )
        _append_item(state, entry)
        assert len(state.items) == 1, name
        item = state.items[0]
        assert localized_field(item, "instruction", "en") == entry["instruction"]["en"], name
        assert localized_field(item, "instruction", "ja") == entry["instruction"]["ja"], name


@pytest.mark.parametrize("country", ["JP", "US"])
def test_the_discharge_summary_line_states_the_target_in_the_output_language(country: str) -> None:
    from clinosim.modules.document.narrative._prescription_line import prescription_bits

    bits = prescription_bits(_stroke_discharge(country), "ja" if country == "JP" else "en", drug_name="Warfarin")
    assert bits[-1] == _TARGET[country]
