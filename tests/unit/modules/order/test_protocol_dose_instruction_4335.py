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
                if isinstance(entry, dict) and (entry.get("drug_id") or entry.get("drug_name")):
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
        (disease, country_key, entry.get("drug_id") or entry.get("drug_name"), entry.get("dose"))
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


@pytest.mark.parametrize(("country_key", "frequency"), [("us", "bid"), ("japan", "daily")])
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
        if d == disease and o.supportive_type == "IV_fluid" and o.display_name.startswith("NS")
    ]
    assert order.dose_quantity is None
    assert order.dose_text_en and order.dose_text_ja


def test_electrical_injury_orders_no_urine_alkalinization() -> None:
    # AAST consensus (2022): sodium bicarbonate for prevention of AKI in
    # rhabdomyolysis is not recommended; the protocol stated no dose for it.
    drugs = load_disease_protocol("electrical_injury").drugs
    for country_key in _COUNTRIES:
        assert "sodium_bicarbonate" not in {e.get("drug_id") for e in drugs["first_line"][country_key]}


# --- Every protocol medication entry an order path reaches (Issue #4335) ---
#
# The guards above cover the first-line and admission supportive paths. The
# daily loop also orders from the other ``drugs`` blocks (escalation, the
# antithrombotic plan, complication treatments and antibiotics, the
# ketoacidosis subcutaneous transition), from the course archetypes'
# ``treatment_modifications.day_N.start`` entries, and from the regimens of
# ``complication_actions.yaml``. ``drugs.discharge_oral`` is a discharge
# prescription (its dose is resolved by ``resolve_entry_dose`` and it is never
# administered in the stay), so it is not scanned here.

_DISCHARGE_PRESCRIPTION_BLOCK = "discharge_oral"

# Entries that state no dose and that no order path places. Each stays listed
# only while it still states no dose (``test_known_exceptions_are_still_unordered_and_undosed``).
_UNORDERED_WITHOUT_DOSE: dict[tuple[str, str, str], str] = {
    # No path reads ``drugs.reversal_agents``. Issue #4306 orders the per-country
    # ``anticoagulant_reversal`` block of the hemorrhagic stroke protocol only;
    # the gastrointestinal bleeding list (no country split, no prothrombin
    # complex, no dose for andexanet alfa) is left for a later change.
    ("gi_bleeding", "reversal_agents", "andexanet_alfa"): "#4306",
    # The ketoacidosis transition places the basal insulin only
    # (``basal_regimen_entry``); the prandial entry is never ordered (#4335).
    ("diabetic_ketoacidosis", "transition_to_subcutaneous", "insulin_aspart"): "#4335",
    ("diabetic_ketoacidosis", "transition_to_subcutaneous", "insulin_lispro"): "#4335",
}


def _drug_block_entries() -> list[tuple[str, str, str, dict]]:
    """(disease, block, country, entry) of every drug entry of every ``drugs``
    block but the discharge prescription; a block without country keys is a
    list both countries order from."""
    out = []
    for path in sorted(_DISEASES.glob("*.yaml")):
        for block, value in (load_disease_protocol(path.stem).drugs or {}).items():
            if block == _DISCHARGE_PRESCRIPTION_BLOCK:
                continue
            if isinstance(value, dict):
                by_country = [(c, value.get(k)) for k, c in _COUNTRIES.items()]
            else:
                by_country = [(c, value) for c in _COUNTRIES.values()]
            for country, entries in by_country:
                for entry in [entries] if isinstance(entries, dict) else entries or []:
                    if isinstance(entry, dict) and (entry.get("drug_id") or entry.get("drug_name")):
                        out.append((path.stem, block, country, entry))
    return out


def _protocol_orders(entry: dict, country: str) -> list[Order]:
    return [
        enrich_medication_order(o)
        for o in protocol_medication_orders(
            entry,
            order_id="ORD-4335",
            encounter_id="ENC-4335",
            patient_id="POP-4335",
            country=country,
            ordered_datetime=datetime(2025, 7, 1, 10, 0),
            ordered_by="DR-1",
        )
    ]


def _entry_key(disease: str, block: str, entry: dict) -> tuple[str, str, str]:
    return (disease, block, str(entry.get("drug_id") or entry.get("drug_name")))


def test_drug_block_scan_reaches_the_ordered_blocks() -> None:
    # The scan is not vacuous: it sees the blocks the daily loop orders from.
    blocks = {block for _, block, _, _ in _drug_block_entries()}
    assert {"first_line", "escalation", "post_op", "transition_to_subcutaneous", "vasopressors"} <= blocks
    assert _DISCHARGE_PRESCRIPTION_BLOCK not in blocks


def test_every_drug_block_entry_states_a_dose_or_an_instruction() -> None:
    missing = sorted(
        {
            (_entry_key(disease, block, entry), country, str(entry.get("dose")))
            for disease, block, country, entry in _drug_block_entries()
            if _entry_key(disease, block, entry) not in _UNORDERED_WITHOUT_DOSE
            for o in _protocol_orders(entry, country)
            if not _states_a_dose(o)
        }
    )
    assert missing == []


def test_known_exceptions_are_still_unordered_and_undosed() -> None:
    from clinosim.modules.metabolic.ketoacidosis_resolution import basal_regimen_entry

    seen = {
        _entry_key(disease, block, entry): [o for o in _protocol_orders(entry, country)]
        for disease, block, country, entry in _drug_block_entries()
        if _entry_key(disease, block, entry) in _UNORDERED_WITHOUT_DOSE
    }
    assert set(seen) == set(_UNORDERED_WITHOUT_DOSE)
    assert all(not _states_a_dose(o) for orders in seen.values() for o in orders)
    # No module reads the reversal block; the transition orders the basal entry only.
    sources = "\n".join(p.read_text() for p in Path(clinosim.__file__).parent.rglob("*.py"))
    assert "reversal_agents" not in sources
    drugs = load_disease_protocol("diabetic_ketoacidosis").drugs
    for country_key in _COUNTRIES:
        assert (basal_regimen_entry(drugs, country_key) or {}).get("drug_id") == "insulin_glargine"


def test_every_complication_regimen_entry_states_a_dose_or_an_instruction() -> None:
    from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules

    entries: list[tuple[str, str, dict]] = []
    for action, spec in load_complication_action_rules().treatment_actions.items():
        tables = [spec.regimen or {}]
        tables += list((spec.regimen_by_severity or {}).values())
        tables += list((spec.regimen_at_recurrence_risk or {}).values())
        for table in tables:
            for country_key, rows in table.items():
                entries += [(action, _COUNTRIES[country_key], e) for e in rows]
    assert entries
    missing = [
        (action, country, e.get("drug_id"), e.get("dose"))
        for action, country, e in entries
        for o in _protocol_orders(e, country)
        if not _states_a_dose(o)
    ]
    assert missing == []


def test_every_archetype_start_medication_states_a_dose_or_an_instruction() -> None:
    # The archetype start is ordered as "<drug> <dose>" and enriched from that
    # name (``daily_loop._start_archetype_treatments``).
    from clinosim.codes.drugs import protocol_drug_name
    from clinosim.modules.disease.localization import archetype_start_entries
    from clinosim.modules.order.treatment_classifier import classify_encounter_treatment

    checked, missing = 0, []
    for path in sorted(_DISEASES.glob("*.yaml")):
        for name, archetype in (load_disease_protocol(path.stem).course_archetypes or {}).items():
            for day, mod in ((archetype or {}).get("treatment_modifications") or {}).items():
                for country in _COUNTRIES.values():
                    for med in archetype_start_entries(mod, country):
                        drug = protocol_drug_name(med).strip() if isinstance(med, dict) else ""
                        if not drug or classify_encounter_treatment(drug) != OrderType.MEDICATION:
                            continue
                        order = enrich_medication_order(
                            Order(
                                order_id="ORD-4335",
                                patient_id="POP-4335",
                                order_type=OrderType.MEDICATION,
                                display_name=f"{drug} {med.get('dose', '')}".strip(),
                            )
                        )
                        checked += 1
                        if not _states_a_dose(order):
                            missing.append((path.stem, name, day, country, order.display_name))
    assert checked > 100
    assert missing == []
