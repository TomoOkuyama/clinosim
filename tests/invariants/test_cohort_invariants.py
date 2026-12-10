"""Record invariants over the corpus and the US and JP cohorts, CIF and FHIR (Issues #3983, #4043; nightly).

Generates the inputs once per session (about 1.5 minutes on one core; set
``CLINOSIM_INVARIANTS_OUTPUT`` to a directory that ``python -m tests.invariants
--out DIR`` filled to reuse it) and fails when the violation total of any
``<source>/<rule>`` rises above ``baseline.json``. A fall passes; lower the
stored totals with ``python -m tests.invariants --write``.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from tests.invariants import registry, run


@pytest.fixture(scope="session")
def invariant_outputs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    given = os.environ.get("CLINOSIM_INVARIANTS_OUTPUT")
    if given:
        return Path(given)
    out = tmp_path_factory.mktemp("invariants")
    run.generate(out)
    return out


@pytest.fixture(scope="session")
def findings(invariant_outputs: Path) -> run.Findings:
    return run.scan(invariant_outputs)


def test_every_source_was_generated(invariant_outputs: Path) -> None:
    for source in run.SOURCES:
        dirs = run.cif_dirs(invariant_outputs, source)
        assert dirs and all((d / "structural" / "patients").is_dir() for d in dirs), source
        assert len(run.fhir_dirs(invariant_outputs, source)) == len(dirs), f"{source}: a CIF tree has no FHIR export"


@pytest.mark.parametrize("rule", registry.rule_ids())
def test_no_rule_has_more_violations_than_the_baseline(findings: run.Findings, rule: str) -> None:
    r = run.ratchet()
    verdict = r.compare(r.load_baseline(), findings.scan)
    raised = {k: v for k, v in verdict.raised.items() if k.endswith(f"/{rule}")}
    new = [k for k in verdict.new_keys if f"/{rule}::" in k]
    assert not raised, f"{rule}: violations rose (found, stored) {raised}; new entries: {new[:20]}"


def _corpus_runner():
    path = Path(__file__).resolve().parents[1] / "refactor_corpus" / "run_corpus.py"
    spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4588", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_path_the_corpus_expects_fired(invariant_outputs: Path) -> None:
    """The forced-scenario corpus proves a refactoring only while each path it expects fires (Issue #4588).

    The corpus generated above wrote its fired counters (``counters_<country>_0.json``); the
    expectations of ``tests/refactor_corpus/scenarios/`` are checked against them, at no extra
    generation, so a pull request that silences an expected path fails here and not only in
    ``scripts/refactor-diff.sh`` (which runs on the ``refactoring`` label). A path whose
    scenario marks it ``expect.xfail`` with an issue is a known defect and does not fail.
    """
    runner = _corpus_runner()
    files = sorted(invariant_outputs.glob("counters_*_0.json"))
    assert {f.name for f in files} == {"counters_US_0.json", "counters_JP_0.json"}, files
    failures, _known = runner.classify(files, runner.load_scenarios())
    assert not failures, (
        "expected corpus paths that did not fire (re-target the scenario so it reaches the path, "
        "or mark the path expect.xfail with the bug issue):\n" + "\n".join(failures)
    )


@pytest.mark.parametrize("source", run.SOURCES)
def test_no_two_encounters_of_a_patient_overlap(invariant_outputs: Path, source: str) -> None:
    """A patient is in one place at a time (Issue #4763): across the records of one patient, no two
    encounters overlap in time (an admission from the ED is not a pair, see ``encounter_overlap``)."""
    from tests.invariants.cif import read_cif
    from tests.invariants.encounter_overlap import overlapping_pairs

    pairs = [
        pair for cif_dir in run.cif_dirs(invariant_outputs, source) for pair in overlapping_pairs(read_cif(cif_dir)[1])
    ]
    assert not pairs, f"{source}: overlapping encounters of one patient (patient, encounter, encounter): {pairs[:10]}"
