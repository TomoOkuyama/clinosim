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
        units_digest="",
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


def test_old_state_layout_refused(tmp_path: Path) -> None:
    """A state of the first layout says so and how to start again."""
    path = tmp_path / CHECKPOINT_FILE
    path.write_text(json.dumps({"schema": 1}), encoding="utf-8")
    with pytest.raises(StateError, match="older state layout.*--save-state"):
        cp.read_checkpoint(tmp_path)


def test_missing_checkpoint_refused(tmp_path: Path) -> None:
    """A directory without the file is refused."""
    with pytest.raises(StateError):
        cp.read_checkpoint(tmp_path)


def test_version_mismatch_refused() -> None:
    """Another clinosim version is refused with both versions in the message."""
    with pytest.raises(StateError) as err:
        cp.check_build(_make(clinosim_version="0.0.0"))
    assert "0.0.0" in str(err.value) and clinosim.__version__ in str(err.value)
    assert "only by the clinosim version and commit that saved it" in str(err.value)


def test_commit_mismatch_refused_only_when_both_known(monkeypatch: pytest.MonkeyPatch) -> None:
    """A commit differs only matters when the saved and the current commit are both known."""
    monkeypatch.setattr(cp, "source_commit", lambda: "a" * 40)
    with pytest.raises(StateError, match="commit") as err:
        cp.check_build(_make(commit="b" * 40))
    assert "only by the clinosim version and commit that saved it" in str(err.value)
    cp.check_build(_make(commit=None))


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
    first = cp.class_fingerprint(["clinosim.m:A"])
    monkeypatch.setattr(cp, "_resolve_class", lambda qualname: B)
    assert cp.class_fingerprint(["clinosim.m:A"]) != first


def test_unknown_class_refused() -> None:
    """A class name that no longer imports is refused."""
    with pytest.raises(StateError):
        cp.class_fingerprint(["clinosim.nope:Missing"])


@pytest.mark.parametrize(
    "spec", ["os:PathLike", "os.path:sep", "clinosimx.a:B", "clinosim.types.patient.PatientProfile"]
)
def test_class_outside_clinosim_refused_without_import(spec: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A name outside the clinosim package, or not written module:qualname, is refused before any import."""

    def no_import(name: str) -> None:
        raise AssertionError(f"imported {name}")

    monkeypatch.setattr(cp.importlib, "import_module", no_import)
    with pytest.raises(StateError):
        cp.class_fingerprint([spec])


def test_nested_class_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """A class nested in another is found by walking its qualified name, and a wrong name is refused."""

    @dataclasses.dataclass
    class Inner:
        x: int

    class Outer:
        pass

    Outer.Inner = Inner  # type: ignore[attr-defined]
    monkeypatch.setattr(cp, "_NestedProbe", Outer, raising=False)
    spec = f"{cp.__name__}:_NestedProbe.Inner"
    assert cp._resolve_class(spec) is Inner
    assert cp.class_fingerprint([spec])
    with pytest.raises(StateError):
        cp._resolve_class(f"{cp.__name__}:_NestedProbe.Missing")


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


def _patch_manifest(monkeypatch: pytest.MonkeyPatch, sources: list[object]) -> None:
    """Make the source manifest list ``sources``; fake sources get the fields the identity reads."""
    from types import SimpleNamespace

    from clinosim.codes import sources as source_manifest

    def load() -> object:
        """The fake manifest, with defaults filled in for fake sources."""
        for s in sources:
            for name, default in (("distribution", "fetch-required"), ("required_for", ["*"])):
                if not hasattr(s, name):
                    setattr(s, name, default)
        return SimpleNamespace(sources=sources)

    monkeypatch.setattr(source_manifest, "load_sources", load)


def _install_package(base: Path, package: object, version: str) -> None:
    """Lay a fake installed package out as the real code expects it, declaring ``version``."""
    directory = base / f"{package.id}#{package.version}" / "package"  # type: ignore[attr-defined]
    directory.mkdir(parents=True, exist_ok=True)
    for name in package.required_files:  # type: ignore[attr-defined]
        (directory / name).write_text("{}", encoding="utf-8")
    (directory / "package.json").write_text(
        json.dumps({"name": package.id, "version": version}),  # type: ignore[attr-defined]
        encoding="utf-8",
    )


def test_terminology_identity_follows_installed_package_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Two installed versions of a package give different identities; an absent package is missing."""
    from clinosim.codes import fetched, terminology_cache

    source = next(s for s in fetched.required_sources("JP") if s.packages)
    assert source.required_for
    for package in source.packages:
        if package.env_dir_var:
            monkeypatch.delenv(package.env_dir_var, raising=False)
    monkeypatch.setattr(terminology_cache, "_FHIR_CACHE", tmp_path / "no-fhir-cache")
    monkeypatch.setenv(terminology_cache.CACHE_ENV, str(tmp_path / "cache"))
    _patch_manifest(monkeypatch, [source])
    monkeypatch.setattr(fetched, "rolling_record", lambda s: None)

    assert set(cp.terminology_identity("JP").values()) == {"missing"}
    for package in source.packages:
        _install_package(tmp_path / "cache", package, "1.0.0")
    first = cp.terminology_identity("JP")
    for package in source.packages:
        _install_package(tmp_path / "cache", package, "2.0.0")
    second = cp.terminology_identity("JP")
    assert first != second
    assert all("1.0.0" in v for v in first.values()) and all("2.0.0" in v for v in second.values())


def test_terminology_identity_rolling_and_plain_sources(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A rolling source gives edition:sha, another its directory, an absent one missing; other errors propagate."""
    from types import SimpleNamespace

    from clinosim.codes import fetched

    sources = [
        SimpleNamespace(id="roll", rolling=object(), packages=[]),
        SimpleNamespace(id="plain", rolling=None, packages=[]),
        SimpleNamespace(id="gone", rolling=None, packages=[]),
    ]
    _patch_manifest(monkeypatch, sources)
    monkeypatch.setattr(
        fetched,
        "rolling_record",
        lambda s: {"edition": "20240101", "sha256": "ab", "origin": "cache"} if s.id == "roll" else None,
    )

    def _dir(source_id: str, *a: object, **k: object) -> Path:
        """Fake content directory lookup."""
        if source_id == "gone":
            raise fetched.FetchedContentMissingError("absent", [])
        if source_id == "bad":
            raise PermissionError(source_id)
        return tmp_path / "plain#user"

    monkeypatch.setattr(fetched, "content_dir", _dir)
    assert cp.terminology_identity("JP") == {"roll": "20240101:ab", "plain": "plain#user", "gone": "missing"}
    sources.append(SimpleNamespace(id="bad", rolling=None, packages=[]))
    with pytest.raises(PermissionError):
        cp.terminology_identity("JP")


def test_source_commit_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing git yields None rather than an exception."""

    def boom(*a: object, **k: object) -> None:
        """Always fail."""
        raise OSError("no git")

    monkeypatch.setattr(cp.subprocess, "run", boom)
    assert cp.source_commit() is None


def test_terminology_identity_includes_optional_and_excludes_other_countries(monkeypatch: pytest.MonkeyPatch) -> None:
    """An optional source (empty required_for) is in every country's identity; another country's is not."""
    from types import SimpleNamespace

    from clinosim.codes import fetched

    sources = [
        SimpleNamespace(id="opt", rolling=None, packages=[], required_for=[]),
        SimpleNamespace(id="jp-only", rolling=None, packages=[], required_for=["jp"]),
        SimpleNamespace(id="bundled", rolling=None, packages=[], required_for=[], distribution="bundled"),
    ]
    _patch_manifest(monkeypatch, sources)
    monkeypatch.setattr(fetched, "rolling_record", lambda s: None)
    monkeypatch.setattr(fetched, "content_dir", lambda source_id, *a, **k: Path(f"{source_id}#2024"))
    assert cp.terminology_identity("US") == {"opt": "opt#2024"}
    assert set(cp.terminology_identity("JP")) == {"opt", "jp-only"}
