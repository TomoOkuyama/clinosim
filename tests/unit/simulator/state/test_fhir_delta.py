"""The FHIR delta: only new and changed resources, the dropped ids, the manifest and the catalog."""

from __future__ import annotations

import json
from pathlib import Path

from clinosim.simulator.state.delta import ChangedResources, write_fhir_delta
from clinosim.simulator.state.ledger import LEDGER_FILE, Ledger, create_ledger, open_ledger, resource_hash


def _export(directory: Path, resources: list[dict], changed: ChangedResources) -> None:
    """What the FHIR export of a resume leaves in ``directory``: the resources that ``changed`` says are."""
    resources = [r for r in resources if changed(r)]
    directory.mkdir(parents=True)
    types: list[str] = []
    for r in resources:
        if r["resourceType"] not in types:
            types.append(r["resourceType"])
    for t in types:
        lines = [json.dumps(r, ensure_ascii=False) for r in resources if r["resourceType"] == t]
        (directory / f"{t}.ndjson").write_text("\n".join(lines) + "\n", encoding="utf-8")
    manifest = {
        "transactionTime": "2026-12-25T00:00:00Z",
        "request": "x",
        "output": [{"type": t, "url": f"{t}.ndjson"} for t in types],
    }
    (directory / "manifest.json").write_text(json.dumps(manifest))
    (directory / "_generator_metadata.json").write_text(json.dumps({"v": 1}))


def _previous(directory: Path, digests: dict[tuple[str, str], bytes]) -> Path:
    """A ledger directory holding ``digests`` by ``(type, id)``."""
    directory.mkdir(parents=True)
    with create_ledger(directory) as ledger:
        for (rtype, rid), digest in digests.items():
            ledger.set_resource_digest(rtype, rid, digest)
    return directory


def _delta(
    resources: list[dict],
    digests: dict[tuple[str, str], bytes],
    out: Path,
    *,
    base_end: str = "a",
    end: str = "b",
):
    """Write the delta of ``resources`` against ``digests``; returns the run's ledger directory and the counts."""
    scratch = out.parent / f"scratch-{out.name}"
    previous = _previous(scratch / "previous", digests)
    run = _previous(scratch / "run", {})
    with open_ledger(previous) as before, Ledger(run / LEDGER_FILE) as current:
        changed = ChangedResources(before, current)
        _export(scratch / "fhir", resources, changed)
    return run, write_fhir_delta(scratch / "fhir", previous, run, out, changed, base_end=base_end, end=end)


P1 = {"resourceType": "Patient", "id": "p1", "gender": "male"}
P2 = {"resourceType": "Patient", "id": "p2", "gender": "female"}
P2_NEW = {"resourceType": "Patient", "id": "p2", "gender": "other"}
P3 = {"resourceType": "Patient", "id": "p3", "gender": "male"}
E1 = {"resourceType": "Encounter", "id": "e1", "status": "finished"}


def test_fhir_delta_new_changed_deleted(tmp_path: Path):
    previous = {
        ("Patient", "p1"): resource_hash(P1),
        ("Patient", "p2"): resource_hash(P2),
        ("Encounter", "e1"): resource_hash(E1),
        ("Encounter", "e0"): b"gone",
    }
    out = tmp_path / "out"
    run, counts = _delta([P1, P2_NEW, P3, E1], previous, out, base_end="2026-01-01", end="2026-02-01")
    assert (counts.new, counts.changed, counts.deleted) == (1, 1, 1)
    lines = [json.loads(x) for x in (out / "Patient.ndjson").read_text().splitlines()]
    assert lines == [P2_NEW, P3]
    assert not (out / "Encounter.ndjson").exists()
    assert [json.loads(x) for x in (out / "_deleted.ndjson").read_text().splitlines()] == [
        {"resourceType": "Encounter", "id": "e0"}
    ]
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["output"] == [{"type": "Patient", "url": "Patient.ndjson"}]
    assert manifest["transactionTime"] == "2026-12-25T00:00:00Z"
    assert manifest["incremental"] == {
        "base_end": "2026-01-01",
        "end": "2026-02-01",
        "new": 1,
        "changed": 1,
        "deleted": 1,
    }
    assert (out / "_generator_metadata.json").read_text() == '{"v": 1}'
    with open_ledger(run) as ledger:
        assert {(t, i): h for t, i, _, h in ledger.fhir_rows()} == {
            (r["resourceType"], r["id"]): resource_hash(r) for r in (P1, P2_NEW, P3, E1)
        }


def test_no_deletions_writes_no_deleted_file(tmp_path: Path):
    out = tmp_path / "out"
    _, counts = _delta([P1], {("Patient", "p1"): resource_hash(P1)}, out)
    assert (counts.new, counts.changed, counts.deleted) == (0, 0, 0)
    assert not (out / "_deleted.ndjson").exists()
    assert json.loads((out / "manifest.json").read_text())["output"] == []


def test_catalog_from_delta_only_counts_delta_resources(tmp_path: Path):
    def cond(i: str, code: str) -> dict:
        return {
            "resourceType": "Condition",
            "id": i,
            "code": {"coding": [{"system": "http://snomed.info/sct", "code": code, "display": "d"}]},
        }

    fhir_old, fhir_new = cond("c1", "111"), cond("c2", "222")
    out = tmp_path / "run" / "fhir_r4"
    _delta([fhir_old, fhir_new], {("Condition", "c1"): resource_hash(fhir_old)}, out)
    text = (tmp_path / "run" / "catalog" / "codes-used.ndjson").read_text()
    codes = {json.loads(x)["code"] for x in text.splitlines()}
    assert "222" in codes and "111" not in codes
