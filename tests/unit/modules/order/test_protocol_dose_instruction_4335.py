"""Every medication a protocol orders states a dose amount or a dose
instruction (Issue #4335).

Four protocol items stated neither: the administrations of silver sulfadiazine
("topical BID"), the trauma normal saline ("NS wide open, titrate to MAP > 65"),
the alcohol withdrawal normal saline ("NS with thiamine given first") and the
electrical injury sodium bicarbonate ("as needed") were charted with an empty
dose. An entry whose dose is not an amount carries the authored instruction
``dose_text: {en, ja}``; the order, the administrations and the FHIR dosage text
state it.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

import clinosim
from clinosim.datafiles import load_data_yaml
from clinosim.locale.free_text import localize_dose_text
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import (
    enrich_medication_order,
    place_admission_orders,
    protocol_medication_orders,
)
from clinosim.types.encounter import Order, OrderType

pytestmark = pytest.mark.unit

_DISEASES = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"
_COUNTRIES = {"japan": "JP", "us": "US"}


def _first_line_entries() -> list[tuple[str, str, dict]]:
    out = []
    for path in sorted(_DISEASES.glob("*.yaml")):
        block = (load_disease_protocol(path.stem).drugs or {}).get("first_line") or {}
        for country_key, entries in block.items():
            if country_key not in _COUNTRIES:
                continue
            for entry in [entries] if isinstance(entries, dict) else entries or []:
                if isinstance(entry, dict) and (entry.get("drug_id") or entry.get("drug")):
                    out.append((path.stem, country_key, entry))
    return out


def _first_line_orders(entry: dict, country_key: str) -> list[Order]:
    orders = protocol_medication_orders(
        entry,
        order_id="ORD-4335",
        encounter_id="ENC-4335",
        patient_id="POP-4335",
        country=_COUNTRIES[country_key],
        ordered_datetime=datetime(2025, 7, 1, 10, 0),
        ordered_by="DR-1",
    )
    return [enrich_medication_order(o) for o in orders]


def _admission_medication_orders(country: str) -> list[tuple[str, Order]]:
    out = []
    for path in sorted(_DISEASES.glob("*.yaml")):
        protocol = load_data_yaml(path)
        if not (protocol.get("order_protocols") or {}).get("admission_orders", {}).get("supportive"):
            continue
        country_key = {v: k for k, v in _COUNTRIES.items()}[country]
        orders = place_admission_orders(
            protocol, "P1", "E1", datetime(2025, 3, 1, 9), country_key, np.random.default_rng(0), patient_weight_kg=70.0
        )
        out += [(path.stem, o) for o in orders if o.order_type == OrderType.MEDICATION]
    return out


def _states_a_dose(order: Order) -> bool:
    return (order.dose_quantity is not None and bool(order.dose_unit)) or bool(order.dose_text_en.strip())


def test_every_first_line_order_states_a_dose_or_an_instruction() -> None:
    missing = [
        (disease, country_key, entry.get("drug_id") or entry.get("drug"), entry.get("dose"))
        for disease, country_key, entry in _first_line_entries()
        for o in _first_line_orders(entry, country_key)
        if not _states_a_dose(o)
    ]
    assert missing == []


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_admission_medication_order_states_a_dose_or_an_instruction(country: str) -> None:
    missing = [
        (disease, o.display_name) for disease, o in _admission_medication_orders(country) if not _states_a_dose(o)
    ]
    assert missing == []


@pytest.mark.parametrize("country", ["US", "JP"])
def test_an_instruction_is_in_both_languages_and_reads_the_same_in_the_administration(country: str) -> None:
    # The order states the instruction in each language; an administration
    # records the English text and the FHIR export renders it in Japanese, which
    # must be the order's Japanese instruction, not a word-by-word mix.
    orders = [o for _, o in _admission_medication_orders(country)]
    with_text = [o for o in orders if o.dose_text_en or o.dose_text_ja]
    assert with_text
    bad = [
        (o.display_name, o.dose_text_en, o.dose_text_ja, localize_dose_text(o.dose_text_en, "ja"))
        for o in with_text
        if not (o.dose_text_en and o.dose_text_ja and localize_dose_text(o.dose_text_en, "ja") == o.dose_text_ja)
    ]
    assert bad == []


@pytest.mark.parametrize(("country_key", "frequency"), [("us", "BID"), ("japan", "DAILY")])
def test_silver_sulfadiazine_states_the_label_application(country_key: str, frequency: str) -> None:
    # US label: "applied once to twice daily to a thickness of approximately one
    # sixteenth of an inch"; JP insert (Geben Cream 1%): once a day, about 2-3 mm.
    drugs = load_disease_protocol("industrial_burn_severe").drugs
    (entry,) = [e for e in drugs["first_line"][country_key] if e.get("drug_id") == "silver_sulfadiazine"]
    (order,) = _first_line_orders(entry, country_key)
    assert (order.frequency, order.route, order.dose_quantity) == (frequency, "TOPICAL", None)
    assert ("1/16 inch" if country_key == "us" else "2-3 mm") in order.dose_text_en
    assert ("1/16 インチ" if country_key == "us" else "約2～3mm") in order.dose_text_ja


@pytest.mark.parametrize(
    ("disease", "country"),
    [
        ("traffic_accident_severe", "US"),
        ("traffic_accident_severe", "JP"),
        ("fall_from_height", "US"),
        ("fall_from_height", "JP"),
        # Issue #4398: the saline line is saline (not thiamine, which the US
        # protocol orders on its own), so both countries order it.
        ("alcohol_withdrawal", "US"),
        ("alcohol_withdrawal", "JP"),
    ],
)
def test_the_supportive_saline_carries_its_instruction(disease: str, country: str) -> None:
    (order,) = [
        o
        for d, o in _admission_medication_orders(country)
        if d == disease and o.display_name.startswith("IV_fluid: NS")
    ]
    assert order.dose_quantity is None
    assert order.dose_text_en and order.dose_text_ja


def test_electrical_injury_orders_no_urine_alkalinization() -> None:
    # AAST consensus (2022): sodium bicarbonate for prevention of AKI in
    # rhabdomyolysis is not recommended; the protocol stated no dose for it.
    drugs = load_disease_protocol("electrical_injury").drugs
    for country_key in _COUNTRIES:
        assert "sodium_bicarbonate" not in {e.get("drug_id") for e in drugs["first_line"][country_key]}
