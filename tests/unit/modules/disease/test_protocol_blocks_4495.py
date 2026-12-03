"""Typed drugs block of disease protocols (Issue #4495).

``load_disease_protocol`` checks ``drugs`` against the models of
``disease/protocol_blocks.py``: a drug block is a list of entries or a mapping
of country lists (``japan`` / ``us``) beside its settings, and an unknown key
in a block or an entry fails at load naming the file and the key path. The
hand-written drug validators of ``disease/protocol.py`` run first and keep
their messages.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinosim.modules.disease.protocol import alternatives_by_indication, load_disease_protocol
from clinosim.modules.disease.protocol_blocks import drugs_problems, validate_blocks
from tests.unit.modules.disease.protocol_block_helpers import rejects

pytestmark = pytest.mark.unit


def _first_entry(data: dict[str, Any]) -> dict[str, Any]:
    return data["drugs"]["first_line"]["us"][0]


def test_a_misspelled_entry_key_fails_at_load_naming_file_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        _first_entry(data)["duraton_days"] = 5

    message = rejects(monkeypatch, "acute_appendicitis", edit)
    assert message.startswith("acute_appendicitis.yaml: invalid protocol blocks: ")
    assert "drugs.first_line.us[0].duraton_days: Extra inputs are not permitted" in message


def test_a_misspelled_block_key_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        block = data["drugs"]["alternative_penicillin_allergy"]
        block["indication_tag"] = block.pop("_indication_tag")

    message = rejects(monkeypatch, "acute_appendicitis", edit)
    assert "drugs.alternative_penicillin_allergy.indication_tag: Extra inputs are not permitted" in message


def test_a_misspelled_country_slot_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["drugs"]["first_line"]["jp"] = data["drugs"]["first_line"].pop("japan")

    assert "drugs.first_line.jp: Extra inputs are not permitted" in rejects(monkeypatch, "acute_appendicitis", edit)


def test_an_earlier_validator_keeps_its_message(monkeypatch: pytest.MonkeyPatch) -> None:
    def edit(data: dict[str, Any]) -> None:
        _first_entry(data)["dose_jp"] = "1g"

    message = rejects(monkeypatch, "acute_appendicitis", edit)
    assert "did you mean 'dose_text.ja'" in message


@pytest.mark.parametrize(
    ("drugs", "fragment"),
    [
        ({"first_line": {"us": [{"drug_id": "x", "dose": 1}]}}, "drugs.first_line.us[0].dose"),
        ({"first_line": {"us": [{"drug_id": "x", "duration_days": 0}]}}, "duration_days: Input should be greater"),
        ({"first_line": {"select": "any"}}, "drugs.first_line.select"),
        ({"escalation": {"us": [{"procedure": "x", "type": "proc"}]}}, "drugs.escalation.us[0].type"),
        ({"x": {"us": [{"drug_id": "y", "renal_adjustment": {"eGFR_under_30": "avoid"}}]}}, "renal_adjustment"),
        ({"x": {"us": [{"drug_id": "y", "home_dose": "keep"}]}}, "drugs.x.us[0].home_dose"),
        ({"x": {"us": [{"drug_id": "y", "start_dose": {"doses": "5mg"}}]}}, "drugs.x.us[0].start_dose.doses"),
        ({"x": [{"drug_id": "y", "eligibility": {"window": 4}}]}, "drugs.x[0].eligibility.window"),
        ({"x": "y"}, "drugs.x: a drug block is a list"),
    ],
)
def test_a_wrong_value_names_the_key_path(drugs: dict[str, Any], fragment: str) -> None:
    assert any(fragment in problem for problem in drugs_problems(drugs)), drugs_problems(drugs)
    with pytest.raises(ValueError, match=r"^custom\.yaml: invalid protocol blocks: "):
        validate_blocks("x", {"drugs": drugs}, source="custom.yaml")


def test_a_valid_block_passes() -> None:
    assert (
        drugs_problems(
            {
                "first_line": {"select": "one_of", "us": [{"drug_id": "a", "renal_adjustment": {"eGFR_15_50": "x"}}]},
                "alt": {"_indication_tag": "t", "japan": [{"drug_id": "b"}]},
                "reversal": [{"procedure": "p", "type": "procedure"}],
            }
        )
        == []
    )


@pytest.mark.parametrize("country", ["JP", "jp", "japan"])
def test_alternatives_use_the_country_slot(country: str) -> None:
    protocol = load_disease_protocol("acute_appendicitis")
    jp = alternatives_by_indication(protocol, "antimicrobial_penicillin_class", country)
    assert jp == protocol.drugs["alternative_penicillin_allergy"]["japan"]
    us = alternatives_by_indication(protocol, "antimicrobial_penicillin_class", "US")
    assert us == protocol.drugs["alternative_penicillin_allergy"]["us"]
