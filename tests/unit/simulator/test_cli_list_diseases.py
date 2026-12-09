"""``clinosim list-diseases`` lists every inpatient protocol and every ED /
outpatient condition. Chief complaints are language maps ({en, ja}), so the
listing shows the English text instead of failing on the slice."""

from __future__ import annotations

import argparse

import pytest

from clinosim.modules.encounter.protocol import load_all_encounter_conditions
from clinosim.simulator import cli_list_diseases
from clinosim.simulator.helpers import load_all_disease_protocols


@pytest.mark.unit
def test_list_diseases_prints_every_protocol_and_condition(capsys):
    cli_list_diseases.run(argparse.Namespace(), argparse.ArgumentParser())
    out = capsys.readouterr().out
    protocols = load_all_disease_protocols()
    conditions = load_all_encounter_conditions()
    assert f"{len(protocols)} inpatient disease protocols:" in out
    assert f"{len(conditions)} ED/outpatient encounter conditions:" in out
    for name in list(protocols) + list(conditions):
        assert f"  {name} " in out
    assert "{'en'" not in out
