"""A ``stay_followup`` corpus scenario may force a complication of its stay (Issue #4337).

The held-medication path of a bleed complication starts from a complication that fires about once
per hundred stays; the followed stay forces it as a ``forced`` scenario does
(``forced_complication_protocol``). Without the key the stay is simulated from the protocol as
before.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4337", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

pytestmark = pytest.mark.unit

FORCED_STAYS = [s for s in runner.load_scenarios() if s.get("kind") == "stay_followup" and s.get("force_complications")]


def test_the_kind_accepts_forced_complications() -> None:
    assert "force_complications" in runner.SCENARIO_KEYS["stay_followup"]
    assert FORCED_STAYS, "the corpus follows a stay with a forced complication"


@pytest.mark.parametrize("scenario", FORCED_STAYS, ids=lambda s: s["id"])
def test_each_forced_complication_is_one_of_the_stay(scenario) -> None:
    known = {str(c.get("name")) for c in load_disease_protocol(scenario["disease"]).complications}
    for forced in scenario["force_complications"]:
        assert forced["name"] in known
        assert int(forced["day"]) >= 1
