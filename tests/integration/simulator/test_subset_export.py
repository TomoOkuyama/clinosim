"""Exporting the patients in disjoint subsets equals one full export (Issue #5184).

A run is saved at a first end date. The resume to the later end date is then exported in three parts, each holding
whole patients; every part's delta is applied in turn and its ledger is the base of the next one. The result has to
be the dataset of one run over the whole period.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from clinosim.modules.document.narrative.passes import TemplateNarrativePass
from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.csv_adapter import convert_cif_to_csv
from clinosim.modules.output.fhir_r4 import convert_cif_to_fhir
from clinosim.simulator import cli, cli_simulate
from clinosim.simulator.engine import finish_run, resume_forward, run_beta
from clinosim.simulator.state.checkpoint import read_checkpoint
from clinosim.simulator.state.engine_state import restore_forward_result, save_engine_state
from clinosim.simulator.state.ledger import LEDGER_FILE, open_ledger
from clinosim.simulator.state.resume import resolve_resume
from clinosim.types.config import SimulatorConfig
from tests.support.outputs import apply_delta, assert_same_dataset

PARTS = 3
SHARED = {"Organization", "Location", "Practitioner", "PractitionerRole"}


def _main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    """Run ``clinosim simulate`` in-process with ``args``."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "simulate", *args])
    cli.main()


def _split(ids: set[str]) -> list[frozenset[str]]:
    """``ids`` in three disjoint parts."""
    ordered = sorted(ids)
    return [frozenset(ordered[i::PARTS]) for i in range(PARTS)]


def _owners(ledger_dir: Path) -> dict[tuple[str, str], str]:
    """The owning patient of every FHIR resource of the ledger in ``ledger_dir`` (``""`` for none)."""
    with open_ledger(ledger_dir) as ledger:
        return {(t, i): pid for t, i, pid, _ in ledger.fhir_rows()}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_parts_of_a_resume_equal_one_run(country: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The deltas of three disjoint subsets, applied in turn, give the dataset of the long run."""
    long_dir, home, dataset = tmp_path / "long", tmp_path / "H", tmp_path / "dataset"
    base = ["--country", country, "-p", "150", "-s", "42", "--start", "2025-01-01"]
    _main(monkeypatch, *base, "--end", "2025-06-30", "--format", "fhir-r4", "csv", "-o", str(long_dir))
    _main(monkeypatch, *base, "--end", "2025-03-31", "--format", "fhir-r4", "csv", "--save-state", str(home))
    shutil.copytree(home / "deltas" / "2025-03-31", dataset)

    state = home / "state"
    settings = resolve_resume(
        read_checkpoint(state),
        end=date(2025, 6, 30),
        seed=None,
        country=None,
        population=None,
        start=None,
        formats=None,
        jp_insurance=None,
    )
    previous = state
    parts: list[frozenset[str]] = []
    for n in range(PARTS):
        forward = restore_forward_result(state, end=settings.end)
        resume_forward(forward, date(2025, 4, 1))
        if not parts:
            ids = {r.patient.patient_id for r in forward.ctx.patient_records}
            parts = _split(ids | set(_owners(state).values()) - {""})
        new_state, output, work = tmp_path / f"state{n}", tmp_path / f"delta{n}", tmp_path / f"work{n}"
        save_engine_state(forward, new_state, formats=settings.formats, end_chain=settings.end_chain)
        finished = finish_run(forward, patients=parts[n])
        assert {r.patient.patient_id for r in finished.patients} <= parts[n]
        work.mkdir()
        cli_simulate.export_delta(
            finished, settings, previous=previous, new_state=new_state, work=work, output=output, patients=parts[n]
        )

        owners = _owners(previous)
        deleted = output / "fhir_r4" / "_deleted.ndjson"
        if deleted.is_file():
            for line in deleted.read_text(encoding="utf-8").splitlines():
                item = json.loads(line)
                assert item["resourceType"] not in SHARED
                assert owners[(item["resourceType"], item["id"])] in parts[n]
        apply_delta(dataset, output)
        previous = new_state

    assert_same_dataset(long_dir, dataset)


def test_the_ledger_holds_digests_per_patient(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every ledger row of a first run has a 32-byte digest; facility and staff rows belong to no patient."""
    home = tmp_path / "H"
    args = ["--country", "US", "-p", "100", "-s", "42", "--start", "2025-01-01", "--end", "2025-03-31"]
    _main(monkeypatch, *args, "--format", "fhir-r4", "--save-state", str(home))
    assert (home / "state" / LEDGER_FILE).is_file()
    with open_ledger(home / "state") as ledger:
        rows = list(ledger.fhir_rows())
    assert rows and all(len(digest) == 32 for *_, digest in rows)
    assert all(pid == "" for rtype, _, pid, _ in rows if rtype in SHARED)
    assert {rtype for rtype, _, pid, _ in rows if pid == ""} <= SHARED | {"Device"}  # the facility's own devices


def test_finishing_subsets_equals_a_full_finish_with_checkups(tmp_path: Path) -> None:
    """With the opt-in health check-up on, the records finished per subset are those of a full finish."""
    config = SimulatorConfig(
        catchment_population=200,
        time_range=("2025-01-01", "2025-06-30"),
        snapshot_date="2025-06-30",
        random_seed=42,
        country="JP",
        modules={"health_checkup": True},
    )
    state = tmp_path / "state"
    full = run_beta(config, on_forward_done=lambda f: save_engine_state(f, state, formats=["cif"]))
    write_cif(full, str(tmp_path / "full"))
    ids = {r.patient.patient_id for r in full.patients}
    seen: dict[str, bytes] = {}
    for part in _split(ids):
        finished = finish_run(restore_forward_result(state), patients=part)
        out = tmp_path / f"part{len(seen)}"
        write_cif(finished, str(out))
        for path in (out / "structural" / "patients").glob("*.json"):
            assert path.name not in seen
            seen[path.name] = path.read_bytes()
    expected = {p.name: p.read_bytes() for p in (tmp_path / "full" / "structural" / "patients").glob("*.json")}
    assert any(name.startswith("CHK-") for name in expected)
    assert seen == expected


def _fhir(directory: Path) -> dict[tuple[str, str], str]:
    """Every resource line of an export, by (type, id)."""
    out: dict[tuple[str, str], str] = {}
    for path in directory.glob("*.ndjson"):
        for line in path.read_text(encoding="utf-8").splitlines():
            out[(path.stem, json.loads(line)["id"])] = line
    return out


def _files(directory: Path) -> dict[str, bytes]:
    """The content of every file under ``directory`` by relative path."""
    return {p.relative_to(directory).as_posix(): p.read_bytes() for p in directory.rglob("*") if p.is_file()}


def _rows(directory: Path) -> Counter[tuple[str, str]]:
    """Every CSV row of an export, with its table."""
    return Counter((p.name, line) for p in directory.glob("*.csv") for line in p.read_text("utf-8").splitlines()[1:])


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_writer_takes_a_set_of_patients(country: str, tmp_path: Path) -> None:
    """CIF, narrative, FHIR and CSV of disjoint subsets add up to the full export."""
    config = SimulatorConfig(
        catchment_population=150,
        time_range=("2025-01-01", "2025-06-30"),
        snapshot_date="2025-06-30",
        random_seed=42,
        country=country,
    )
    dataset = run_beta(config)
    full = tmp_path / "full"
    write_cif(dataset, str(full / "cif"))
    TemplateNarrativePass(str(full / "cif"), country=country, rng_seed=42).run()
    convert_cif_to_fhir(str(full / "cif"), str(full / "fhir"), country)
    convert_cif_to_csv(str(full / "cif"), str(full / "csv"), country)

    documents = "narratives/template/documents"
    fhir: dict[tuple[str, str], str] = {}
    rows: Counter[tuple[str, str]] = Counter()
    records: dict[str, bytes] = {}
    notes: dict[str, bytes] = {}
    for n, part in enumerate(_split({r.patient.patient_id for r in dataset.patients})):
        out = tmp_path / f"part{n}"
        write_cif(dataset, str(out / "cif"), patients=part)
        TemplateNarrativePass(str(out / "cif"), country=country, rng_seed=42, patients=part).run()
        # From the full CIF: the readers pick the patients.
        convert_cif_to_fhir(str(full / "cif"), str(out / "fhir"), country, patients=part)
        convert_cif_to_csv(str(full / "cif"), str(out / "csv"), country, patients=part)
        for key, line in _fhir(out / "fhir").items():
            assert fhir.setdefault(key, line) == line, key
        rows += _rows(out / "csv")
        records.update(_files(out / "cif" / "structural"))
        notes.update(_files(out / "cif" / documents))

    assert fhir == _fhir(full / "fhir")
    assert rows == _rows(full / "csv")
    assert records == _files(full / "cif" / "structural")
    assert notes == _files(full / "cif" / documents)
