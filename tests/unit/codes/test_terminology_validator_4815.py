"""The FHIR validator takes its jar and packages from the terminology cache (Issue #4815).

Spec: ``docs/design-guides/terminology-sources-spec.md`` section 4b. No network: tarballs
are built in ``tmp_path`` and served by ``file://`` URLs.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

from clinosim.codes import terminology_cache as tc
from clinosim.codes.sources import Package, Source, SourceManifest, load_sources
from clinosim.simulator import cli_terminology
from clinosim.simulator.cli import main

pytestmark = pytest.mark.unit

_LOINC_FRAGMENT = {
    "filename": "CodeSystem-loinc.json",
    "resourceType": "CodeSystem",
    "url": "http://loinc.org",
    "content": "fragment",
}
_KEEP = {
    "filename": "CodeSystem-keep.json",
    "resourceType": "CodeSystem",
    "url": "http://example.org/cs",
    "content": "complete",
}


def _tgz(path: Path, name: str, version: str) -> str:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:

        def add(member: str, data: bytes) -> None:
            info = tarfile.TarInfo(member)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

        add("package/package.json", json.dumps({"name": name, "version": version}).encode())
        add("package/.index.json", json.dumps({"files": [_LOINC_FRAGMENT, _KEEP]}).encode())
        add("package/.index.db", b"db")
        add("package/CodeSystem-loinc.json", b"{}")
        add("package/CodeSystem-keep.json", b"{}")
    path.write_bytes(buf.getvalue())
    return hashlib.sha256(buf.getvalue()).hexdigest()


@pytest.fixture
def world(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv(tc.CACHE_ENV, str(cache))
    packages = {}
    for pid, version, kind, alias in (
        ("ig.pkg", "1.0.0", "ig", None),
        ("dep.pkg", "2.2606.0", "dependency", ("dep.r4", "2.0.0")),
    ):
        archive = tmp_path / f"{pid}.tgz"
        sha = _tgz(archive, pid, version)
        packages[pid] = Package(
            id=pid,
            version=version,
            url=archive.as_uri(),
            sha256=sha,
            role="test",
            validator=kind,
            alias_id=alias[0] if alias else None,
            alias_version=alias[1] if alias else None,
        )
    jar = tmp_path / "validator_cli.jar"
    jar.write_bytes(b"jar")
    jar_pkg = Package(
        id="validator_cli",
        version="7.0.9",
        url=jar.as_uri(),
        sha256=hashlib.sha256(b"jar").hexdigest(),
        role="validator",
    )
    manifest = SourceManifest(
        schema_version=1,
        sources=[
            Source(
                id="fake-jp",
                name="x",
                owner="x",
                countries=["jp"],
                handling="fetched-package",
                edition="1",
                packages=list(packages.values()),
                license={"name": "x"},
            ),
            Source(
                id="fake-validator",
                name="x",
                owner="x",
                countries=["*"],
                handling="fetched-package",
                edition="7.0.9",
                packages=[jar_pkg],
                license={"name": "x"},
            ),
        ],
        internal_files=[],
    )
    monkeypatch.setattr(cli_terminology, "load_sources", lambda: manifest)
    return manifest, cache


def _run(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", *argv])
    main()


def test_install_for_validator_uses_the_alias_and_drops_the_loinc_fragment(world, tmp_path):
    manifest, _ = world
    dep = manifest.sources[0].packages[1]
    tc.fetch_package(dep)
    home = tmp_path / "home"
    assert tc.install_for_validator(dep, home) == "dep.r4#2.0.0"
    pkg_dir = home / ".fhir" / "packages" / "dep.r4#2.0.0" / "package"
    assert (pkg_dir / "CodeSystem-keep.json").is_file()
    assert not (pkg_dir / "CodeSystem-loinc.json").exists()
    assert not (pkg_dir / ".index.db").exists()
    assert [e["filename"] for e in json.loads((pkg_dir / ".index.json").read_text())["files"]] == [
        "CodeSystem-keep.json"
    ]


def test_a_complete_loinc_codesystem_is_dropped_too(tmp_path):
    """jpfhir-terminology 2.2608.0 marks its LOINC CodeSystem complete; tx.fhir.org refuses it either way (#4920)."""
    pkg = tmp_path / "package"
    pkg.mkdir()
    loinc = dict(_LOINC_FRAGMENT, content="complete")
    (pkg / ".index.json").write_text(json.dumps({"files": [loinc, _KEEP]}))
    (pkg / "CodeSystem-loinc.json").write_text("{}")
    assert tc._drop_loinc_fragment(pkg) == ["CodeSystem-loinc.json"]
    assert not (pkg / "CodeSystem-loinc.json").exists()
    assert [e["filename"] for e in json.loads((pkg / ".index.json").read_text())["files"]] == ["CodeSystem-keep.json"]


def test_a_loinc_codesystem_is_dropped_from_a_package_without_an_index(tmp_path):
    """jpfhir-terminology 2.2608.0 ships no .index.json; its LOINC file is found by reading the CodeSystems (#4920)."""
    pkg = tmp_path / "package"
    pkg.mkdir()
    (pkg / "CodeSystem-loinc.json").write_text(json.dumps({"resourceType": "CodeSystem", "url": "http://loinc.org"}))
    (pkg / "CodeSystem-keep.json").write_text(
        json.dumps({"resourceType": "CodeSystem", "url": "http://example.org/cs"})
    )
    assert tc._drop_loinc_fragment(pkg) == ["CodeSystem-loinc.json"]
    assert (pkg / "CodeSystem-keep.json").is_file()
    assert not (pkg / "CodeSystem-loinc.json").exists()


def test_undeclared_dependencies_are_added_to_the_validator_copy_only(world, tmp_path):
    """jp-eCSCLINS.r4 declares only r4.core; the validator must still load JP Core and the terminology with it."""
    manifest, _ = world
    ig = manifest.sources[0].packages[0]
    needs = ig.model_copy(update={"validator_dependencies": {"dep.r4": "2.0.0"}})
    cached = tc.fetch_package(needs)[0] / "package" / "package.json"
    before = cached.read_text(encoding="utf-8")
    home = tmp_path / "home"
    name = tc.install_for_validator(needs, home)
    copied = json.loads((home / ".fhir" / "packages" / name / "package" / "package.json").read_text())
    assert copied["dependencies"]["dep.r4"] == "2.0.0"
    assert copied["name"] == json.loads(before)["name"]
    assert cached.read_text(encoding="utf-8") == before


def test_validator_dependencies_name_packages_the_manifest_installs():
    """A dependency under a name nothing installs would be looked up online, unpinned."""
    packages = [p for s in load_sources().sources for p in s.packages]
    installed = {tc.validator_package_name(p) for p in packages if p.validator}
    declared = {f"{i}#{v}" for p in packages for i, v in p.validator_dependencies.items()}
    assert declared and declared <= installed


def test_install_for_validator_needs_a_fetched_package(world, tmp_path):
    manifest, _ = world
    with pytest.raises(tc.FetchError, match="clinosim terminology fetch"):
        tc.install_for_validator(manifest.sources[0].packages[0], tmp_path / "home")


def test_validator_command_prints_the_jar_and_installs_the_packages(world, tmp_path, monkeypatch, capsys):
    _run(monkeypatch, "fetch", "fake-jp", "fake-validator")
    capsys.readouterr()
    _run(monkeypatch, "validator", "--country", "jp", "--jar")
    assert Path(capsys.readouterr().out.strip()).name == "validator_cli.jar"
    home = tmp_path / "home"
    _run(monkeypatch, "validator", "--country", "jp", "--home", str(home))
    lines = [ln.split("\t") for ln in capsys.readouterr().out.splitlines()]
    assert lines == [["ig", "fake-jp", "ig.pkg#1.0.0"], ["dependency", "fake-jp", "dep.r4#2.0.0"]]
    assert (home / ".fhir" / "packages" / "ig.pkg#1.0.0" / "package" / "package.json").is_file()


def test_validator_command_without_a_fetch_names_the_fetch_command(world, tmp_path, monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, "validator", "--country", "jp", "--jar")
    assert exc.value.code == 1
    assert "clinosim terminology fetch" in capsys.readouterr().err


def test_fetch_with_validation_includes_the_validator_jar(world, monkeypatch, capsys):
    _run(monkeypatch, "fetch", "--country", "jp", "--with-validation")
    assert "validator_cli#7.0.9" in capsys.readouterr().out


def test_validator_args_come_from_the_manifest_for_us(monkeypatch, capsys):
    """Every US validator run passes the English locale and the SNOMED CT US Edition (Issue #4836)."""
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", "validator", "--country", "us", "--args"])
    main()
    assert capsys.readouterr().out.split() == ["-locale", "en-US", "-sct", "us"]


def test_validator_args_for_jp_set_the_english_locale(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", "validator", "--country", "jp", "--args"])
    main()
    assert capsys.readouterr().out.split() == ["-locale", "en-US"]


def test_validator_args_are_empty_for_a_country_without_flags(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", "validator", "--country", "zz", "--args"])
    main()
    assert capsys.readouterr().out == ""


def _rebuild_package(tmp_path, accepted_old: bool):
    """A package republished at the same URL: the pin is the rebuild, the earlier build stays accepted."""
    old_archive = tmp_path / "old.tgz"
    old_sha = _tgz(old_archive, "re.pkg", "1.0.0")
    new_archive = tmp_path / "new.tgz"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = json.dumps({"name": "re.pkg", "version": "1.0.0", "date": "rebuilt"}).encode()
        info = tarfile.TarInfo("package/package.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    new_archive.write_bytes(buf.getvalue())
    new_sha = hashlib.sha256(buf.getvalue()).hexdigest()
    pkg = Package(
        id="re.pkg",
        version="1.0.0",
        url=new_archive.as_uri(),
        sha256=new_sha,
        accepted_sha256=[old_sha] if accepted_old else [],
        role="test",
    )
    return pkg, old_sha, new_sha


def test_a_marker_with_the_new_or_the_accepted_earlier_checksum_counts_as_installed(tmp_path, monkeypatch):
    monkeypatch.setenv(tc.CACHE_ENV, str(tmp_path / "cache"))
    pkg, old_sha, new_sha = _rebuild_package(tmp_path, accepted_old=True)
    target, downloaded = tc.fetch_package(pkg)
    assert downloaded
    marker = json.loads((target / ".clinosim-package.json").read_text())
    assert marker["sha256"] == new_sha  # a fetch verified the pinned (new) checksum
    assert tc._is_installed(target, pkg)
    marker["sha256"] = old_sha
    (target / ".clinosim-package.json").write_text(json.dumps(marker))
    assert tc._is_installed(target, pkg)
    assert tc.fetch_package(pkg) == (target, False)  # not downloaded again
    marker["sha256"] = "0" * 64
    (target / ".clinosim-package.json").write_text(json.dumps(marker))
    assert not tc._is_installed(target, pkg)


def test_an_earlier_checksum_that_is_not_accepted_does_not_count_and_is_never_fetched(tmp_path, monkeypatch):
    monkeypatch.setenv(tc.CACHE_ENV, str(tmp_path / "cache"))
    pkg, old_sha, _ = _rebuild_package(tmp_path, accepted_old=False)
    target, _ = tc.fetch_package(pkg)
    marker = json.loads((target / ".clinosim-package.json").read_text())
    marker["sha256"] = old_sha
    (target / ".clinosim-package.json").write_text(json.dumps(marker))
    assert not tc._is_installed(target, pkg)
    # The earlier build served at the URL is refused: only the pinned checksum is verified on download.
    old_pkg = pkg.model_copy(update={"sha256": "1" * 64, "accepted_sha256": [old_sha]})
    with pytest.raises(tc.FetchError, match="SHA256 mismatch"):
        tc.fetch_package(old_pkg, force=True)


def test_accepted_sha256_must_be_a_checksum():
    with pytest.raises(ValueError, match="accepted_sha256"):
        Package(id="x", version="1", role="t", accepted_sha256=["nope"])
