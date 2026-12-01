"""The ``stay_followup`` corpus kind follows a forced stay through its visits (Issue #4351).

The loader accepts the kind with its own keys and rejects a key of another
kind; the scenarios of the kind name a real disease and follow-up condition,
dated in order, and expect counters of the held-medication path.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

from clinosim.locale.loader import load_chronic_followup
from clinosim.modules.disease.protocol import load_disease_protocol

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4351", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

pytestmark = pytest.mark.unit

STAY = [s for s in runner.load_scenarios() if s.get("kind") == "stay_followup"]


def test_the_corpus_has_stay_followup_scenarios_that_expect_the_held_path() -> None:
    assert len(STAY) >= 2
    for s in STAY:
        for country in runner.scenario_countries(s):
            assert any(p.startswith("held_medication.") for p in runner.expected_paths(s, country)), s["id"]


@pytest.mark.parametrize("scenario", STAY, ids=lambda s: s["id"])
def test_scenario_names_a_real_disease_and_followup_and_has_only_its_keys(scenario) -> None:
    assert set(scenario) <= runner.SCENARIO_KEYS["stay_followup"]
    assert load_disease_protocol(scenario["disease"])
    assert scenario["followup_condition"] in load_chronic_followup()
    assert int(scenario["followup_every_days"]) > 0
    assert datetime.fromisoformat(str(scenario["until"])) > datetime(2025, 1, 1)


def test_a_key_of_another_kind_is_rejected(tmp_path) -> None:
    d = tmp_path / "scenarios"
    d.mkdir()
    (d / "010_x.yaml").write_text(
        "id: x\nkind: stay_followup\ndisease: hemorrhagic_stroke\nvisits: []\nexpect:\n  all: [a.b]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"010_x.yaml.*unknown key.*visits.*stay_followup"):
        runner.load_scenarios(d)
