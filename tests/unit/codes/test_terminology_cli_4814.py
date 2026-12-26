"""``clinosim terminology`` and the cache resolution of fetched packages (Issue #4814).

No network: packages are tiny tarballs built in ``tmp_path`` and served by ``file://`` URLs.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import sys
import tarfile
from pathlib import Path

import pytest

from clinosim.codes import terminology_cache as tc
from clinosim.codes.sources import Package, Source, SourceManifest
from clinosim.simulator import cli_terminology
from clinosim.simulator.cli import main

pytestmark = pytest.mark.unit

PKG_ID, PKG_VERSION, REQUIRED = "fake.pkg", "1.2.3", "CodeSystem-x.json"


def _tgz(
    path: Path, *, version: str = PKG_VERSION, extra: tarfile.TarInfo | None = None, with_file: bool = True
) -> str:
    """Write an npm-style package tarball; return its SHA256."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:

        def add(name: str, data: bytes) -> None:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

        add("package/package.json", json.dumps({"name": PKG_ID, "version": version}).encode())
        if with_file:
            add(f"package/{REQUIRED}", b"{}")
        if extra is not None:
            tar.addfile(extra, io.BytesIO(b"x" * extra.size) if extra.isfile() else None)
    path.write_bytes(buf.getvalue())
    return hashlib.sha256(buf.getvalue()).hexdigest()


def _pkg(tmp_path: Path, archive: Path, sha: str, **kw) -> Package:
    return Package(
        id=PKG_ID,
        version=PKG_VERSION,
        url=archive.as_uri(),
        sha256=sha,
        role="test",
        required_files=[REQUIRED],
        **kw,
    )


@pytest.fixture
def cache(tmp_path, monkeypatch):
    c = tmp_path / "cache"
    monkeypatch.setenv(tc.CACHE_ENV, str(c))
    monkeypatch.setattr(tc, "_FHIR_CACHE", tmp_path / "fhir-home")
    monkeypatch.delenv("FAKE_PKG_DIR", raising=False)
    return c


# ------------------------------------------------------------------ fetch


def test_fetch_extracts_to_cache_and_is_idempotent(tmp_path, cache):
    archive = tmp_path / "p.tgz"
    pkg = _pkg(tmp_path, archive, _tgz(archive))
    target, downloaded = tc.fetch_package(pkg)
    assert downloaded and target == cache / f"{PKG_ID}#{PKG_VERSION}"
    assert (target / "package" / REQUIRED).is_file()
    archive.unlink()  # a second fetch must not need the source
    assert tc.fetch_package(pkg) == (target, False)


def test_force_downloads_again(tmp_path, cache):
    archive = tmp_path / "p.tgz"
    pkg = _pkg(tmp_path, archive, _tgz(archive))
    tc.fetch_package(pkg)
    assert tc.fetch_package(pkg, force=True)[1] is True


def test_sha_mismatch_fails_and_leaves_nothing(tmp_path, cache):
    archive = tmp_path / "p.tgz"
    _tgz(archive)
    pkg = _pkg(tmp_path, archive, "0" * 64)
    with pytest.raises(tc.FetchError, match="SHA256 mismatch"):
        tc.fetch_package(pkg)
    assert not (cache / f"{PKG_ID}#{PKG_VERSION}").exists()
    assert [p.name for p in cache.iterdir()] == []


def test_version_mismatch_fails(tmp_path, cache):
    archive = tmp_path / "p.tgz"
    pkg = _pkg(tmp_path, archive, _tgz(archive, version="9.9.9"))
    with pytest.raises(tc.FetchError, match="version mismatch"):
        tc.fetch_package(pkg)


def test_missing_required_file_fails(tmp_path, cache):
    archive = tmp_path / "p.tgz"
    pkg = _pkg(tmp_path, archive, _tgz(archive, with_file=False))
    with pytest.raises(tc.FetchError, match="lacks the files"):
        tc.fetch_package(pkg)


@pytest.mark.parametrize(
    "info",
    [
        tarfile.TarInfo("../escape.txt"),
        tarfile.TarInfo("/abs.txt"),
        tarfile.TarInfo("package/../../escape.txt"),
    ],
)
def test_unsafe_member_path_is_rejected(tmp_path, cache, info):
    info.size = 1
    archive = tmp_path / "p.tgz"
    pkg = _pkg(tmp_path, archive, _tgz(archive, extra=info))
    with pytest.raises(tc.FetchError, match="unsafe archive member"):
        tc.fetch_package(pkg)
    assert not (tmp_path / "escape.txt").exists()


def test_link_member_is_rejected(tmp_path, cache):
    link = tarfile.TarInfo("package/link")
    link.type = tarfile.SYMTYPE
    link.linkname = "/etc/passwd"
    archive = tmp_path / "p.tgz"
    pkg = _pkg(tmp_path, archive, _tgz(archive, extra=link))
    with pytest.raises(tc.FetchError, match="link or special file"):
        tc.fetch_package(pkg)


def test_mirror_is_used_when_the_primary_fails(tmp_path, cache):
    good = tmp_path / "good.tgz"
    sha = _tgz(good)
    pkg = Package(
        id=PKG_ID,
        version=PKG_VERSION,
        url=(tmp_path / "missing.tgz").as_uri(),
        sha256="1" * 64,
        role="test",
        required_files=[REQUIRED],
        mirrors=[{"url": good.as_uri(), "sha256": sha}],
    )
    assert tc.fetch_package(pkg)[1] is True


def test_network_failure_is_a_clear_error(tmp_path, cache):
    pkg = Package(id=PKG_ID, version=PKG_VERSION, url=(tmp_path / "nope.tgz").as_uri(), sha256="1" * 64, role="t")
    with pytest.raises(tc.FetchError, match="cannot download"):
        tc.fetch_package(pkg)


def test_package_without_url_is_not_fetchable(cache):
    with pytest.raises(tc.FetchError, match="no URL and checksum"):
        tc.fetch_package(Package(id="a", version="1", role="t"))


# ------------------------------------------------------------------ resolution order


def _install(directory: Path, version: str = PKG_VERSION) -> Path:
    (directory).mkdir(parents=True)
    (directory / REQUIRED).write_text("{}")
    (directory / "package.json").write_text(json.dumps({"name": PKG_ID, "version": version}))
    return directory


def _plain(**kw) -> Package:
    return Package(
        id=PKG_ID, version=PKG_VERSION, role="t", required_files=[REQUIRED], env_dir_var="FAKE_PKG_DIR", **kw
    )


def test_resolution_order_env_then_cache_then_fhir_cache(tmp_path, cache, monkeypatch):
    pkg = _plain()
    assert tc.locate_package(pkg) is None
    fhir = _install(tmp_path / "fhir-home" / f"{PKG_ID}#{PKG_VERSION}" / "package")
    assert tc.locate_package(pkg).origin == "fhir-cache"
    own = _install(cache / f"{PKG_ID}#{PKG_VERSION}" / "package")
    assert tc.locate_package(pkg).path == own
    env = _install(tmp_path / "env")
    monkeypatch.setenv("FAKE_PKG_DIR", str(env))
    loc = tc.locate_package(pkg)
    assert (loc.origin, loc.path) == ("env", env)
    assert fhir != own


def test_env_dir_missing_required_file_falls_through(tmp_path, cache, monkeypatch):
    (tmp_path / "env").mkdir()
    monkeypatch.setenv("FAKE_PKG_DIR", str(tmp_path / "env"))
    own = _install(cache / f"{PKG_ID}#{PKG_VERSION}" / "package")
    assert tc.locate_package(_plain()).path == own


def test_env_dir_with_other_version_warns(tmp_path, cache, monkeypatch, caplog):
    monkeypatch.setenv("FAKE_PKG_DIR", str(_install(tmp_path / "env", version="0.0.1")))
    with caplog.at_level(logging.WARNING, logger=tc.__name__):
        assert tc.locate_package(_plain()).origin == "env"
    assert "0.0.1" in caplog.text and PKG_VERSION in caplog.text


def test_merged_env_dir_of_another_package_does_not_warn(tmp_path, cache, monkeypatch, caplog):
    env = _install(tmp_path / "env")
    (env / "package.json").write_text(json.dumps({"name": "other", "version": "7"}))
    monkeypatch.setenv("FAKE_PKG_DIR", str(env))
    with caplog.at_level(logging.WARNING, logger=tc.__name__):
        tc.locate_package(_plain())
    assert caplog.text == ""


def test_cache_dir_default_is_the_platform_user_cache(monkeypatch, tmp_path):
    monkeypatch.delenv(tc.CACHE_ENV, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert tc.cache_dir() == tmp_path / "clinosim" / "terminology"
    assert tc.cache_dir(tmp_path / "x") == tmp_path / "x"


def test_loader_uses_the_manifest_env_var_and_cache(tmp_path, cache, monkeypatch):
    from clinosim.modules.output.fhir_r4.labs import coding_package as cp

    assert cp._ENV_PKG_DIR == "CLINOSIM_JP_CLINS_PKG_DIR"
    monkeypatch.delenv(cp._ENV_PKG_DIR, raising=False)
    assert cp._find_pkg_files() is None
    sd = cp._ECS_SD_FILENAME
    d = cache / f"{cp._JP_CLINS_PKG_ID}#{cp._JP_CLINS_PKG_VERSION}" / "package"
    d.mkdir(parents=True)
    (d / sd).write_text("{}")
    found = cp._find_pkg_files()
    assert found is not None and found[0] == d / sd


# ------------------------------------------------------------------ CLI


@pytest.fixture
def fake_manifest(tmp_path, cache, monkeypatch):
    archive = tmp_path / "p.tgz"
    sha = _tgz(archive)
    jp = Source(
        id="fake-jp",
        name="Fake JP package",
        owner="x",
        countries=["jp"],
        handling="fetched-package",
        edition=PKG_VERSION,
        packages=[
            _pkg(tmp_path, archive, sha),
            Package(id="val", version="1.2.3", role="validator", url=archive.as_uri(), sha256=sha),
        ],
        license={"name": "CC0-1.0", "handled_as": "CC-BY-ND-4.0"},
        attribution="Owner",
    )
    manifest = SourceManifest(schema_version=1, sources=[jp], internal_files=[])
    monkeypatch.setattr(cli_terminology, "load_sources", lambda: manifest)
    return manifest


def _run(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", *argv])
    main()


def test_status_text_and_json(fake_manifest, monkeypatch, capsys):
    _run(monkeypatch, "status", "--country", "jp", "--json")
    data = json.loads(capsys.readouterr().out)
    (src,) = data["sources"]
    assert src["handling"] == "fetched-package" and src["license_handled_as"] == "CC-BY-ND-4.0"
    assert src["attribution"] == "Owner"
    assert [p["installed"] for p in src["packages"]] == [False, False]
    _run(monkeypatch, "fetch", "--country", "jp")
    capsys.readouterr()
    _run(monkeypatch, "status", "--country", "jp")
    out = capsys.readouterr().out
    assert "installed (cache)" in out and "not installed" in out  # the validation-only package is not fetched
    _run(monkeypatch, "status", "--country", "us", "--json")
    assert json.loads(capsys.readouterr().out)["sources"] == []


def test_fetch_country_skips_validation_packages_unless_asked(fake_manifest, monkeypatch, capsys, cache):
    _run(monkeypatch, "fetch", "--country", "jp")
    assert "fake.pkg#1.2.3" in capsys.readouterr().out
    assert not (cache / "val#1.2.3").exists()
    _run(monkeypatch, "fetch", "--country", "jp", "--with-validation")
    assert (cache / "val#1.2.3").exists()


def test_fetch_by_source_id_and_failure_exit_code(fake_manifest, monkeypatch, capsys, tmp_path):
    _run(monkeypatch, "fetch", "fake-jp")
    assert capsys.readouterr().out.count("fetched") == 2
    bad = Source(
        **{
            **fake_manifest.sources[0].model_dump(),
            "id": "bad",
            "packages": [Package(id="b", version="1", role="t", url=(tmp_path / "no").as_uri(), sha256="2" * 64)],
        }
    )
    monkeypatch.setattr(
        cli_terminology, "load_sources", lambda: SourceManifest(schema_version=1, sources=[bad], internal_files=[])
    )
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, "fetch", "bad")
    assert exc.value.code == 1
    assert "cannot download" in capsys.readouterr().err


def test_fetch_needs_a_selection(fake_manifest, monkeypatch):
    with pytest.raises(SystemExit):
        _run(monkeypatch, "fetch")
    with pytest.raises(SystemExit):
        _run(monkeypatch, "fetch", "nope")


def test_import_lists_importable_sources(fake_manifest, monkeypatch, capsys, tmp_path):
    with pytest.raises(SystemExit) as exc:
        _run(monkeypatch, "import", "fake-jp", str(tmp_path))
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "not an importable source" in err and "none yet" in err


def test_import_copies_a_user_imported_source(fake_manifest, monkeypatch, capsys, tmp_path, cache):
    src = Source(
        **{**fake_manifest.sources[0].model_dump(), "id": "master", "handling": "user-imported", "packages": []}
    )
    monkeypatch.setattr(
        cli_terminology, "load_sources", lambda: SourceManifest(schema_version=1, sources=[src], internal_files=[])
    )
    f = tmp_path / "master.csv"
    f.write_text("a")
    _run(monkeypatch, "import", "master", str(f))
    assert (cache / f"master#{PKG_VERSION}" / "master.csv").read_text() == "a"


def test_jp_gate_error_names_the_fetch_command(capsys, monkeypatch):
    from unittest.mock import patch

    # A local JP run of the suite sets these; either one changes what the gate does.
    monkeypatch.delenv("CLINOSIM_TERMINOLOGY_DIR", raising=False)
    monkeypatch.delenv("CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG", raising=False)

    from clinosim.modules.output.fhir_r4.labs.coding_package import MissingPackage
    from clinosim.simulator.cli_simulate import _enforce_jp_clins_pkg_gate

    with (
        patch(
            "clinosim.modules.output.fhir_r4.labs.coding_package.load_lab_coding_package", return_value=MissingPackage()
        ),
        pytest.raises(SystemExit),
    ):
        _enforce_jp_clins_pkg_gate(allow_legacy=False)
    assert "clinosim terminology fetch --country jp" in capsys.readouterr().err
