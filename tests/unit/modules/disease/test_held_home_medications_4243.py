"""The home medications a disease protocol holds at discharge (Issue #4243).

``discharge_hold_drug_keys`` is the rule the discharge prescription applies
(``medication_holds`` entries with ``applies_at_discharge``, by drug identity),
and ``held_home_medications`` names the home medications it kept off a
discharge prescription: the record of the hold and the discharge documents
read the same list.
"""

from __future__ import annotations

import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules.disease.discharge_holds import discharge_hold_drug_keys, held_home_medications
from clinosim.modules.disease.protocol import load_all_disease_protocols, load_disease_protocol
from clinosim.simulator.discharge_rx import _protocol_discharge_holds
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit


def _home(*names: str) -> list[HomeMedication]:
    return [HomeMedication(drug_name=n, dose="5mg", route="PO", frequency="daily") for n in names]


def test_keys_are_those_the_discharge_prescription_holds_for_every_protocol() -> None:
    for disease_id, protocol in load_all_disease_protocols().items():
        assert discharge_hold_drug_keys(protocol) == frozenset(_protocol_discharge_holds(protocol)), disease_id


def test_the_discharge_prescription_reads_the_one_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    """``_protocol_discharge_holds`` delegates to ``discharge_hold_drug_keys``
    rather than computing the rule a second time (Issue #4287)."""
    from clinosim.simulator import discharge_rx

    sentinel = frozenset({"sentinel-drug"})
    monkeypatch.setattr(discharge_rx, "discharge_hold_drug_keys", lambda protocol: sentinel)
    assert _protocol_discharge_holds(load_disease_protocol("hemorrhagic_stroke")) == set(sentinel)


def test_an_admission_only_hold_is_not_a_discharge_hold() -> None:
    protocol = load_disease_protocol("hemorrhagic_stroke")
    assert drug_key("Apixaban") in discharge_hold_drug_keys(protocol)
    assert drug_key("Aspirin") in discharge_hold_drug_keys(protocol)
    assert not discharge_hold_drug_keys(load_disease_protocol("bacterial_pneumonia"))


def test_a_held_home_anticoagulant_off_the_prescription_is_named_once() -> None:
    protocol = load_disease_protocol("hemorrhagic_stroke")
    home = _home("Apixaban", "Atorvastatin", "Apixaban")
    held = held_home_medications(protocol, home, ["Atorvastatin", "Levetiracetam"])
    assert [m.drug_name for m in held] == ["Apixaban"]


def test_a_drug_on_the_prescription_is_not_held() -> None:
    protocol = load_disease_protocol("acute_kidney_injury")
    held = held_home_medications(protocol, _home("Metformin", "Lisinopril"), ["Metformin"])
    assert [m.drug_name for m in held] == ["Lisinopril"]


def test_no_protocol_or_no_home_medication_holds_nothing() -> None:
    assert held_home_medications(None, _home("Apixaban"), []) == []
    assert held_home_medications(load_disease_protocol("hemorrhagic_stroke"), [], []) == []


def test_dict_shaped_home_medications_are_read() -> None:
    protocol = load_disease_protocol("subdural_hematoma")
    held = held_home_medications(protocol, [{"drug_name": "Warfarin", "dose": "3mg"}], [])
    assert [m["drug_name"] for m in held] == ["Warfarin"]
