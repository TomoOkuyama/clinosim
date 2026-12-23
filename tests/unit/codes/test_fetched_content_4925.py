"""Issue #4925: fetch-required sources, the preflight before generation, the licence acknowledgement and the
resolver. Spec: ``docs/design-guides/fetched-terminology-spec.md``.

The end-to-end test uses a stub fetch-required source whose package is a local ``file://`` archive, so no
network is touched and no real source is switched.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from clinosim.codes import fetched
from clinosim.codes.sources import Package, Source, SourceManifest, load_sources
from clinosim.datafiles import load_data_yaml
from clinosim.simulator import cli, cli_terminology

pytestmark = pytest.mark.unit

STUB_ID = "zz-stub-fetched"


def _archive(path: Path) -> str:
    """A package.tgz with package/package.json (version 1.0.0) and package/displays.json; returns its SHA256."""
    files = {
        "package/package.json": json.dumps({"name": "stub", "version": "1.0.0"}),
        "package/displays.json": json.dumps({"X1": {"en": "Stub one", "ja": "スタブ1"}, "X2": "Stub two"}),
    }
    with tarfile.open(path, "w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stub(url: str, sha: str, *, ack: bool = False, countries: list[str] | None = None) -> Source:
    return Source.model_validate(
        {
            "id": STUB_ID,
            "name": "Stub terminology",
            "owner": "Nobody",
            "countries": ["us"],
            "handling": "fetched-package",
            "distribution": "fetch-required",
            "required_for": countries or ["US"],
            "licence_url": "https://example.org/licence",
            "licence_acknowledgement_required": ack,
            "edition": "1",
            "packages": [
                {
                    "id": "stub",
                    "version": "1.0.0",
                    "url": url,
                    "sha256": sha,
                    "role": "test",
                    "required_files": ["displays.json"],
                }
            ],
            "license": {"name": "stub"},
        }
    )


@pytest.fixture
def stub_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A cache directory plus a manifest that adds the stub source; returns a builder taking ``ack``."""
    cache = tmp_path / "cache"
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    monkeypatch.delenv(fetched.ACK_ENV, raising=False)
    monkeypatch.delenv(fetched.LANG_ENV, raising=False)
    archive = tmp_path / "stub.tgz"
    sha = _archive(archive)

    def build(ack: bool = False) -> Path:
        real = load_sources()
        manifest = SourceManifest(
            schema_version=real.schema_version,
            sources=[*real.sources, _stub(archive.as_uri(), sha, ack=ack)],
            internal_files=real.internal_files,
        )
        monkeypatch.setattr("clinosim.codes.sources.load_sources", lambda: manifest)
        monkeypatch.setattr(cli_terminology, "load_sources", lambda: manifest)
        return cache

    return build


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> None:
    monkeypatch.setattr(sys, "argv", ["clinosim", *argv])
    cli.main()


def test_the_fetch_required_sources_are_the_jamis_and_jlac10() -> None:
    """The JAMI packages and JLAC10 are fetch-required for Japan (issue 4927) and need no licence acknowledgement;
    the user's own SNOMED CT content is an optional fetch-required source that no country needs (issues 4926, 4950)
    and needs a licence acknowledgement."""
    required = [s for s in load_sources().sources if s.distribution == "fetch-required"]
    assert sorted(s.id for s in required) == [
        "icd10-mhlw-ja",
        "icd10-who",
        "jlac10",
        "jp-clins",
        "jp-core",
        "jp-echeckup",
        "jpfhir-terminology",
        "snomed-ct",
        "ssk-medical-procedures",
    ]
    jp = [s for s in required if s.id not in {"snomed-ct", "icd10-who"}]
    assert all(s.required_for == ["jp"] and not s.licence_acknowledgement_required for s in jp)
    snomed = next(s for s in required if s.id == "snomed-ct")
    assert snomed.optional and snomed.required_for == [] and snomed.licence_acknowledgement_required


def test_manifest_rules_for_fetch_required() -> None:
    ok = _stub("file:///x", "0" * 64)
    assert ok.required_for == ["us"]
    base = ok.model_dump()
    for change in (
        {"required_for": []},
        {"licence_url": None},
        {"registry": [{"file": "loinc.yaml"}]},
        {"snapshots": [{"file": "x.json"}]},
        {"handling": "bundled-registry"},
    ):
        with pytest.raises(ValidationError):
            Source.model_validate({**base, **change})
    bundled = {**base, "distribution": "bundled"}
    with pytest.raises(ValidationError):
        Source.model_validate(bundled)  # required_for on a bundled source


def test_messages_have_english_and_japanese_with_the_same_placeholders() -> None:
    import string

    messages = load_data_yaml(fetched.MESSAGES_PATH)["messages"]
    for key, texts in messages.items():
        assert texts.get("en"), key
        assert texts.get("ja"), key
        fields = {lang: {f for _, f, _, _ in string.Formatter().parse(t) if f} for lang, t in texts.items()}
        assert fields["en"] == fields["ja"], key
    assert fetched.message("missing_footer", "xx") == fetched.message("missing_footer", "en")  # English fallback


def test_preflight_stops_generation_and_passes_after_fetch(
    stub_env: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: simulate stops with the guidance, exits non-zero, and runs once the source is fetched."""
    cache = stub_env()

    class ReachedError(Exception):
        """Generation started."""

    def _engine(*_a: object, **_k: object) -> None:
        raise ReachedError

    monkeypatch.setattr("clinosim.simulator.cli_simulate.run_beta", _engine)
    out = str(tmp_path / "out")

    with pytest.raises(SystemExit) as stopped:
        _run(monkeypatch, "simulate", "--country", "US", "-p", "5", "-o", out)
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert STUB_ID in err
    assert "clinosim terminology fetch --country us" in err
    assert "https://example.org/licence" in err
    assert "Nothing was generated" in err

    # a country the stub is not required for is stopped only by its own sources, never by the stub
    with pytest.raises(SystemExit) as stopped_jp:
        _run(monkeypatch, "simulate", "--country", "JP", "-p", "5", "-o", out)
    assert stopped_jp.value.code == 2
    err_jp = capsys.readouterr().err
    assert STUB_ID not in err_jp and "jp-clins" in err_jp

    _run(monkeypatch, "terminology", "fetch", "--country", "us")
    assert fetched.missing_sources("us", cache=cache) == []
    with pytest.raises(ReachedError):
        _run(monkeypatch, "simulate", "--country", "US", "-p", "5", "-o", out)


def test_guidance_is_japanese_for_jp_and_with_clinosim_lang(stub_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_env()
    missing = fetched.missing_sources("us")
    assert "エラー" not in fetched.render_missing(missing, "us")
    monkeypatch.setenv(fetched.LANG_ENV, "ja")
    text = fetched.render_missing(missing, "us")
    assert "エラー" in text and "clinosim terminology fetch --country us" in text


def test_fetch_refuses_without_acknowledgement_and_records_it(
    stub_env: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = stub_env(ack=True)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit) as refused:
        _run(monkeypatch, "terminology", "fetch", "--country", "us")
    assert refused.value.code == 2
    err = capsys.readouterr().err
    assert "--accept-license zz-stub-fetched" in err and "https://example.org/licence" in err
    assert not (cache / "stub#1.0.0").exists(), "nothing is downloaded without the acknowledgement"

    _run(monkeypatch, "terminology", "fetch", "--country", "us", "--accept-license", STUB_ID)
    record = fetched.acknowledgement(STUB_ID, cache=cache)
    assert record and record["how"] == "flag" and record["licence_url"] == "https://example.org/licence"
    assert fetched.missing_sources("us", cache=cache) == []

    # a second fetch needs no flag
    _run(monkeypatch, "terminology", "fetch", "--country", "us")


def test_fetch_accepts_the_environment_variable_and_the_terminal(
    stub_env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = stub_env(ack=True)
    monkeypatch.setenv(fetched.ACK_ENV, f"other, {STUB_ID}")
    _run(monkeypatch, "terminology", "fetch", "--country", "us")
    assert fetched.acknowledgement(STUB_ID, cache=cache)["how"] == "env"  # type: ignore[index]

    (cache / "acknowledgements.json").unlink()
    monkeypatch.delenv(fetched.ACK_ENV)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")
    _run(monkeypatch, "terminology", "fetch", "--country", "us")
    assert fetched.acknowledgement(STUB_ID, cache=cache)["how"] == "interactive"  # type: ignore[index]


def test_downloaded_but_not_acknowledged_is_still_missing(stub_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = stub_env(ack=True)
    _run(monkeypatch, "terminology", "fetch", "--country", "us", "--accept-license", STUB_ID)
    (cache / "acknowledgements.json").unlink()
    missing = fetched.missing_sources("us", cache=cache)
    assert [(m.source.id, m.reason) for m in missing] == [(STUB_ID, "not-acknowledged")]


def test_unknown_accept_license_is_an_error(stub_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    stub_env()
    with pytest.raises(SystemExit) as bad:
        _run(monkeypatch, "terminology", "fetch", "--country", "us", "--accept-license", "nope")
    assert bad.value.code == 2


def test_resolver_reads_the_cache_and_raises_when_absent(stub_env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = stub_env()
    with pytest.raises(fetched.FetchedContentMissingError, match="clinosim terminology fetch"):
        fetched.display(STUB_ID, "displays.json", "X1", cache=cache)
    _run(monkeypatch, "terminology", "fetch", "--country", "us")
    assert fetched.display(STUB_ID, "displays.json", "X1", cache=cache) == "Stub one"
    assert fetched.display(STUB_ID, "displays.json", "X1", "ja", cache=cache) == "スタブ1"
    assert fetched.display(STUB_ID, "displays.json", "X1", "fr", cache=cache) == "Stub one"  # English fallback
    assert fetched.display(STUB_ID, "displays.json", "X2", "ja", cache=cache) == "Stub two"
    assert fetched.display(STUB_ID, "displays.json", "ZZ", cache=cache) is None


def test_status_shows_distribution(
    stub_env: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    stub_env(ack=True)
    _run(monkeypatch, "terminology", "status", "--country", "us", "--json")
    report = {s["id"]: s for s in json.loads(capsys.readouterr().out)["sources"]}
    assert report[STUB_ID]["distribution"] == "fetch-required"
    assert report[STUB_ID]["acknowledgement_required"] is True
    assert report["loinc"]["distribution"] == "bundled"


def test_a_package_of_a_fetch_required_source_is_a_package() -> None:
    assert isinstance(_stub("file:///x", "0" * 64).packages[0], Package)


def test_no_fetch_required_source_feeds_a_bundled_file() -> None:
    """Guard: a fetch-required source owns no registry file or snapshot, and none of the files it once fed
    ships (a bundled copy would let an emitter read it instead of the resolver)."""
    root = Path(fetched.__file__).resolve().parent
    for s in load_sources().sources:
        if s.distribution == "fetch-required":
            assert not s.registry and not s.snapshots, s.id
            # snomed-ct.yaml is the list of concept identifiers (no text), listed as a clinosim-owned file
            data_files = [p for p in (root / "data").glob(f"{s.id}*") if s.id != "snomed-ct"]
            assert not data_files and not list((root / "authoritative").glob(f"{s.id}*"))
