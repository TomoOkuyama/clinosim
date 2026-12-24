"""Tests of the state checkpoint: round trip, refusals, class fingerprint and file hashes."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

import clinosim
from clinosim.simulator.state import checkpoint as cp
from clinosim.simulator.state.checkpoint import (
    CHECKPOINT_FILE,
    CHECKPOINT_SCHEMA,
    Checkpoint,
    StateError,
)


def _make(**over: object) -> Checkpoint:
    """A checkpoint with fixed values, overridden by ``over``."""
    base: dict[str, object] = dict(
        schema=CHECKPOINT_SCHEMA,
        clinosim_version=clinosim.__version__,
        commit=None,
        config={"seed": 1},
        catchment_population=1000,
        first_start="2020-01-01",
        end="2020-12-31",
        end_chain=[],
        hospital_config_hash="h",
        formats=["fhir"],
        terminology={"x": "y"},
        files={},
        classes=[],
        class_fingerprint=cp.class_fingerprint([]),
    )
    base.update(over)
    return Checkpoint(**base)  # type: ignore[arg-type]


def test_round_trip_json(tmp_path: Path) -> None:
    """A checkpoint written and read back is equal."""
    original = _make(commit="c" * 40, end_chain=["2019-12-31"])
    cp.write_checkpoint(original, tmp_path)
    assert cp.read_checkpoint(tmp_path) == original


def test_schema_mismatch_refused(tmp_path: Path) -> None:
    """A file with another schema number is refused."""
    cp.write_checkpoint(_make(), tmp_path)
    path = tmp_path / CHECKPOINT_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schema"] = 99
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(StateError, match="schema"):
        cp.read_checkpoint(tmp_path)


def test_missing_checkpoint_refused(tmp_path: Path) -> None:
    """A directory without the file is refused."""
    with pytest.raises(StateError):
        cp.read_checkpoint(tmp_path)


def test_version_mismatch_refused() -> None:
    """Another clinosim version is refused with both versions in the message."""
    with pytest.raises(StateError) as err:
        cp.check_compatible(_make(clinosim_version="0.0.0"))
    assert "0.0.0" in str(err.value) and clinosim.__version__ in str(err.value)


def test_commit_mismatch_refused_only_when_both_known(monkeypatch: pytest.MonkeyPatch) -> None:
    """A commit differs only matters when the saved and the current commit are both known."""
    monkeypatch.setattr(cp, "source_commit", lambda: "a" * 40)
    with pytest.raises(StateError, match="commit"):
        cp.check_compatible(_make(commit="b" * 40))
    cp.check_compatible(_make(commit=None))


def test_fingerprint_changes_with_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    """Adding a field to a class under the same name changes the fingerprint."""

    @dataclasses.dataclass
    class A:
        x: int

    @dataclasses.dataclass
    class B:
        x: int
        y: str

    monkeypatch.setattr(cp, "_resolve_class", lambda qualname: A)
    first = cp.class_fingerprint(["m.A"])
    monkeypatch.setattr(cp, "_resolve_class", lambda qualname: B)
    assert cp.class_fingerprint(["m.A"]) != first


def test_unknown_class_refused() -> None:
    """A class name that no longer imports is refused."""
    with pytest.raises(StateError):
        cp.class_fingerprint(["clinosim.nope.Missing"])


def test_verify_files_detects_change(tmp_path: Path) -> None:
    """A changed byte in a listed file is refused, naming the file."""
    target = tmp_path / "data.bin"
    target.write_bytes(b"abc")
    checkpoint = _make(files={"data.bin": cp.file_sha256(target)})
    cp.verify_files(checkpoint, tmp_path)
    target.write_bytes(b"abd")
    with pytest.raises(StateError, match="data.bin"):
        cp.verify_files(checkpoint, tmp_path)
    target.unlink()
    with pytest.raises(StateError, match="data.bin"):
        cp.verify_files(checkpoint, tmp_path)


def test_hospital_config_hash_stable_under_key_order() -> None:
    """Key order does not change the hash."""
    assert cp.hospital_config_hash({"a": 1, "b": {"c": 2, "d": 3}}) == cp.hospital_config_hash(
        {"b": {"d": 3, "c": 2}, "a": 1}
    )


def test_terminology_identity_uses_local_records(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A rolling source gives edition:sha, another its content directory name, an absent one missing."""
    from types import SimpleNamespace

    from clinosim.codes import fetched

    sources = [
        SimpleNamespace(id="roll", rolling=object()),
        SimpleNamespace(id="pkg", rolling=None),
        SimpleNamespace(id="gone", rolling=None),
    ]
    monkeypatch.setattr(fetched, "required_sources", lambda country: sources)
    monkeypatch.setattr(fetched, "rolling_record", lambda s: {"edition": "20240101", "sha256": "ab", "origin": "cache"})

    def _dir(source_id: str, *a: object, **k: object) -> Path:
        """Fake content directory lookup."""
        if source_id == "gone":
            raise FileNotFoundError(source_id)
        return tmp_path / "pkg#1"

    monkeypatch.setattr(fetched, "content_dir", _dir)
    assert cp.terminology_identity("JP") == {"roll": "20240101:ab", "pkg": "pkg#1", "gone": "missing"}


def test_source_commit_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing git yields None rather than an exception."""

    def boom(*a: object, **k: object) -> None:
        """Always fail."""
        raise OSError("no git")

    monkeypatch.setattr(cp.subprocess, "run", boom)
    assert cp.source_commit() is None
