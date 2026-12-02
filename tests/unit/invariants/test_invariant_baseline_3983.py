"""The shrink-only baseline of the record invariants (Issue #3983).

``python -m tests.invariants`` scans an output tree (``corpus_<C>/<scenario>/cif``,
``cohort_<C>/cif``) and compares the violation total of every
``<source>/<rule>`` with ``tests/invariants/baseline.json``: a rise fails, a
fall passes, ``--write`` lowers the stored totals and lets a rule the baseline
does not hold yet enter at its current total.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.invariants import run
from tests.invariants.cif import sample_order, sample_record


def _tree(root: Path, records: dict[str, list[dict[str, Any]]]) -> Path:
    """An output tree with ``records`` per source (a corpus source gets one scenario)."""
    for source in run.SOURCES:
        cif = root / source / ("scenario" if source.startswith("corpus_") else "") / "cif"
        patients = cif / "structural" / "patients"
        patients.mkdir(parents=True, exist_ok=True)
        (cif / "metadata.json").write_text(json.dumps({"snapshot_date": "2026-06-30"}), encoding="utf-8")
        for i, rec in enumerate(records.get(source, [])):
            (patients / f"r{i}.json").write_text(json.dumps(rec), encoding="utf-8")
    return root


def _early_order_record() -> dict[str, Any]:
    rec = sample_record()
    rec["orders"].append(sample_order("L2", "2025-08-01T09:55:00"))
    return rec


@pytest.fixture
def baseline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "baseline.json"
    monkeypatch.setattr(run, "BASELINE", path)
    return path


def test_the_baseline_holds_a_total_per_source_and_rule(baseline: Path, tmp_path: Path) -> None:
    out = _tree(tmp_path / "out", {"cohort_US": [_early_order_record()], "corpus_JP": [sample_record()]})
    assert run.main(["--from", str(out), "--write"]) == 0
    stored = json.loads(baseline.read_text(encoding="utf-8"))
    assert set(stored["totals"]) == {"cohort_US/window.before_start"}
    assert stored["totals"]["cohort_US/window.before_start"] == 1
    assert stored["entries"]["cohort_US/window.before_start"] == {
        "cohort_US/window.before_start::ENC-1::order.lab L2": 1
    }
    assert sum(stored["totals"].values()) == 1


def test_a_new_violation_fails_and_a_fixed_one_passes(baseline: Path, tmp_path: Path) -> None:
    out = _tree(tmp_path / "base", {"cohort_US": [_early_order_record()]})
    assert run.main(["--from", str(out), "--write"]) == 0
    assert run.main(["--from", str(out)]) == 0
    worse = _tree(tmp_path / "worse", {"cohort_US": [_early_order_record(), _early_order_record()]})
    assert run.main(["--from", str(worse)]) == 1
    fixed = _tree(tmp_path / "fixed", {"cohort_US": [sample_record()]})
    assert run.main(["--from", str(fixed)]) == 0


def test_writing_never_raises_a_stored_total(baseline: Path, tmp_path: Path) -> None:
    assert run.main(["--from", str(_tree(tmp_path / "a", {})), "--write"]) == 0
    assert run.main(["--from", str(_tree(tmp_path / "b", {"cohort_JP": [_early_order_record()]})), "--write"]) == 1
    assert json.loads(baseline.read_text(encoding="utf-8"))["totals"].get("cohort_JP/window.before_start", 0) == 0


def _stored() -> dict:
    return json.loads(run._HERE.joinpath("baseline.json").read_text(encoding="utf-8"))


def test_every_committed_key_is_a_known_source_and_rule() -> None:
    """Issue #4401: a rule absent from the baseline means 0, so the file only has to avoid stale keys."""
    known = set(run.kinds())
    stored = _stored()
    assert set(stored["totals"]) <= known
    assert set(stored["entries"]) <= known


def test_the_committed_baseline_stores_only_what_is_not_zero() -> None:
    stored = _stored()
    assert all(total > 0 for total in stored["totals"].values())
    assert all(entries for entries in stored["entries"].values())


def test_a_rule_missing_from_the_baseline_reads_as_zero(baseline: Path) -> None:
    baseline.write_text(json.dumps({"totals": {}, "entries": {}}), encoding="utf-8")
    stored = run.stored_baseline(run.ratchet())
    assert set(stored["totals"]) == set(run.kinds())
    assert set(stored["totals"].values()) == {0}


def test_a_missing_rule_with_violations_fails_and_without_passes(baseline: Path, tmp_path: Path) -> None:
    baseline.write_text(json.dumps({"totals": {}, "entries": {}}), encoding="utf-8")
    assert run.main(["--from", str(_tree(tmp_path / "clean", {"cohort_US": [sample_record()]}))]) == 0
    dirty = _tree(tmp_path / "dirty", {"cohort_US": [_early_order_record()]})
    assert run.main(["--from", str(dirty)]) == 1


def test_writing_stores_only_non_zero_totals(baseline: Path, tmp_path: Path) -> None:
    out = _tree(tmp_path / "out", {"cohort_US": [_early_order_record()]})
    assert run.main(["--from", str(out), "--write"]) == 0
    stored = json.loads(baseline.read_text(encoding="utf-8"))
    assert stored["totals"] == {"cohort_US/window.before_start": 1}
    assert list(stored["entries"]) == ["cohort_US/window.before_start"]


def test_a_rule_enters_a_present_baseline_only_when_named(baseline: Path, tmp_path: Path) -> None:
    baseline.write_text(json.dumps({"totals": {}, "entries": {}}), encoding="utf-8")
    out = _tree(tmp_path / "out", {"cohort_US": [_early_order_record()]})
    assert run.main(["--from", str(out), "--write"]) == 1
    assert run.main(["--from", str(out), "--write", "--enter", "window.before_start"]) == 0
    assert json.loads(baseline.read_text(encoding="utf-8"))["totals"] == {"cohort_US/window.before_start": 1}
