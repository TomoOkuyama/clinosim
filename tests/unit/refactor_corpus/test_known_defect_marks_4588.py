"""A corpus expectation silenced by an open bug is marked, not dropped (Issue #4588).

``expect.xfail`` maps an expected path to the issue that tracks why it does not
fire. ``run_corpus.py check`` prints it as a known defect and does not fail on
it while it stays silent; it fails once the path fires (the mark is stale) and
when a mark names a path the scenario does not expect or has no issue reference.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4588", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

_SCENARIO = {
    "id": "alpha",
    "expect": {"all": ["a.fired", "b.silent"], "US": ["c.silent"], "xfail": {"b.silent": "#4000"}},
}


def _sidecar(tmp_path: Path, fired: dict[str, int]) -> Path:
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"country": "US", "scenarios": {"alpha": fired}}), encoding="utf-8")
    return path


@pytest.mark.unit
def test_a_marked_path_that_stays_silent_is_known_not_a_failure(tmp_path):
    failures, known = runner.classify([_sidecar(tmp_path, {"a.fired": 1, "c.silent": 2})], [_SCENARIO])
    assert failures == []
    assert known == ["US/alpha: b.silent (#4000)"]


@pytest.mark.unit
def test_an_unmarked_silent_path_still_fails(tmp_path):
    failures, known = runner.classify([_sidecar(tmp_path, {"a.fired": 1})], [_SCENARIO])
    assert failures == ["US/alpha: c.silent"]
    assert known == ["US/alpha: b.silent (#4000)"]
    assert runner.check([_sidecar(tmp_path, {"a.fired": 1})], [_SCENARIO]) == failures


@pytest.mark.unit
def test_a_marked_path_that_fires_fails_so_the_mark_is_removed(tmp_path):
    failures, known = runner.classify([_sidecar(tmp_path, {"a.fired": 1, "b.silent": 3, "c.silent": 1})], [_SCENARIO])
    assert failures == ["US/alpha: b.silent fired although marked xfail #4000: remove the mark"]
    assert known == []


def _write(directory: Path, xfail: str) -> Path:
    directory.mkdir()
    (directory / "010_alpha.yaml").write_text(
        f"id: alpha\ndisease: bacterial_pneumonia\nexpect:\n  all: [a.fired]\n  xfail: {xfail}\n", encoding="utf-8"
    )
    return directory


@pytest.mark.unit
@pytest.mark.parametrize(
    ("xfail", "message"),
    [
        ("{b.silent: '#4000'}", "not an expected path"),
        ("{a.fired: bug}", "needs an issue reference"),
        ("{a.fired: ''}", "needs an issue reference"),
    ],
)
def test_the_loader_rejects_a_malformed_mark(tmp_path, xfail, message):
    with pytest.raises(ValueError, match=message):
        runner.load_scenarios(_write(tmp_path / "scenarios", xfail))


@pytest.mark.unit
def test_the_loader_accepts_a_mark_on_an_expected_path(tmp_path):
    (scenario,) = runner.load_scenarios(_write(tmp_path / "scenarios", "{a.fired: '#4000'}"))
    assert runner.known_defects(scenario) == {"a.fired": "#4000"}
