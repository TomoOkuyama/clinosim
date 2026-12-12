"""Issue #4813: the terminology manifest ``clinosim/codes/sources.yaml`` is the one
place an edition, a package URL and a checksum are written, and everything that
names one agrees with it.

Spec: ``docs/design-guides/terminology-sources-spec.md`` (guard tests, section 8).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from clinosim.codes import sources
from clinosim.codes.sources import load_sources, package, source
from clinosim.datafiles import data_metadata

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_DATA = _REPO / "clinosim" / "codes" / "data"
_SNAPSHOTS = _REPO / "clinosim" / "codes" / "authoritative"
_GH = _REPO / ".github"

_HANDLING = {"bundled-registry", "bundled-snapshot", "fetched-package", "user-imported", "reference-only"}


def _env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line.strip())
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _registry_feeds() -> list[tuple[str, str, str | None]]:
    return [(s.id, f.file, f.version) for s in load_sources().sources for f in s.registry]


def _snapshot_feeds() -> list[tuple[str, str, str]]:
    out = []
    for s in load_sources().sources:
        for f in s.snapshots:
            text = f.edition_text or s.edition
            assert text, f"{s.id}: snapshot {f.file} needs an edition_text or the source an edition"
            out.append((s.id, f.file, text))
    return out


def test_manifest_loads_and_ids_are_unique() -> None:
    m = load_sources()
    assert m.sources
    assert {s.handling for s in m.sources} <= _HANDLING
    assert source("jp-clins").handling == "fetched-package"
    with pytest.raises(KeyError):
        source("no-such-source")
    with pytest.raises(KeyError):
        package("jp-clins", "no-such-package")


def test_every_registry_file_is_listed_exactly_once() -> None:
    listed = [f for _, f, _ in _registry_feeds()] + list(load_sources().internal_files)
    assert len(listed) == len(set(listed)), (
        f"listed more than once: {sorted({f for f in listed if listed.count(f) > 1})}"
    )
    on_disk = {p.name for p in _DATA.glob("*.yaml")}
    assert on_disk - set(listed) == set(), f"registry files missing from sources.yaml: {sorted(on_disk - set(listed))}"
    assert set(listed) - on_disk == set(), (
        f"sources.yaml lists files that do not exist: {sorted(set(listed) - on_disk)}"
    )


def test_every_snapshot_is_listed_exactly_once() -> None:
    listed = [f for _, f, _ in _snapshot_feeds()]
    assert len(listed) == len(set(listed))
    on_disk = {p.name for p in _SNAPSHOTS.glob("*.json")}
    assert on_disk == set(listed), (
        f"missing: {sorted(on_disk - set(listed))}; not on disk: {sorted(set(listed) - on_disk)}"
    )


@pytest.mark.parametrize(("source_id", "file", "version"), _registry_feeds())
def test_registry_version_is_the_manifest_edition(source_id: str, file: str, version: str | None) -> None:
    got = data_metadata(_DATA / file).get("version")
    assert (None if got is None else str(got)) == version, (
        f"{file} (source {source_id}): metadata.version is {got!r}; the manifest says {version!r}"
    )


@pytest.mark.parametrize(("source_id", "file", "text"), _snapshot_feeds())
def test_snapshot_metadata_records_the_manifest_edition(source_id: str, file: str, text: str) -> None:
    meta = json.loads((_SNAPSHOTS / file).read_text(encoding="utf-8"))["metadata"]
    assert text in json.dumps(meta, ensure_ascii=False), (
        f"{file} (source {source_id}) metadata does not record {text!r}"
    )


def test_refresh_scripts_exist() -> None:
    for s in load_sources().sources:
        if s.refresh_script:
            assert (_REPO / s.refresh_script).is_file(), f"{s.id}: {s.refresh_script}"


def test_license_facts_are_dated_when_a_license_is_named() -> None:
    for s in load_sources().sources:
        if s.license.name != "not confirmed":
            assert s.license.read_on and s.license.url, (
                f"{s.id}: a named license needs the page and the date it was read"
            )
        for st in s.license.statements:
            assert st.text.strip()


def test_jami_package_license_facts_are_recorded() -> None:
    """The CC0-1.0 package.json versus CC BY-ND 4.0 resource copyright is recorded as read, with no conclusion."""
    for sid in ("jp-clins", "jp-echeckup"):
        lic = source(sid).license
        assert lic.name == "not confirmed", f"{sid}: the facts conflict; no license conclusion is drawn"
        text = " ".join(st.text for st in lic.statements)
        assert "CC0-1.0" in text
        assert "CC BY-ND 4.0" in text or "BY-ND 4.0" in text
        assert lic.read_on is not None and lic.read_on.isoformat() == "2026-12-12"
    for sid in ("jp-clins", "jpfhir-terminology", "jp-core", "jp-echeckup"):
        s = source(sid)
        assert s.license.handled_as == "CC-BY-ND-4.0", sid
        assert s.attribution and "日本医療情報学会. CC BY-ND 4.0" in s.attribution, sid
        assert s.attribution in (_REPO / "NOTICE").read_text(encoding="utf-8").replace("\n  ", " "), sid
    for name in ("NOTICE", "THIRD_PARTY_TERMINOLOGIES.md", "THIRD_PARTY_TERMINOLOGIES.ja.md"):
        body = (_REPO / name).read_text(encoding="utf-8")
        assert "CC0-1.0" in body and "BY-ND 4.0" in body, name
        assert "sources.yaml" in body or name == "NOTICE", name


def test_coding_package_reads_its_pins_from_the_manifest() -> None:
    from clinosim.modules.output.fhir_r4.labs import coding_package as cp

    clins = package("jp-clins", "clinical-information-sharing")
    term = package("jpfhir-terminology", "jpfhir-terminology")
    assert (cp._JP_CLINS_PKG_ID, cp._JP_CLINS_PKG_VERSION) == (clins.id, clins.version)
    assert (cp._JP_CLINS_TERMINOLOGY_PKG_ID, cp._JP_CLINS_TERMINOLOGY_PKG_VERSION) == (term.id, term.version)
    assert clins.required_files == [cp._ECS_SD_FILENAME]
    assert term.required_files == [
        cp._CORELABO_JLAC10_CS_FILENAME,
        cp._CORELABO_JLAC11_CS_FILENAME,
        cp._INFECTIONLABO_JLAC10_CS_FILENAME,
        cp._INFECTIONLABO_JLAC11_CS_FILENAME,
    ]


def _pins(env: dict[str, str], prefix: str) -> tuple[str, str, str, str]:
    return (
        env[f"{prefix}_PACKAGE_ID"],
        env[f"{prefix}_PACKAGE_VERSION"],
        env[f"{prefix}_PACKAGE_URL"],
        env[f"{prefix}_PACKAGE_SHA256"],
    )


def _manifest_url_sha(pkg: sources.Package) -> set[tuple[str | None, str | None]]:
    return {(pkg.url, pkg.sha256)} | {(m.url, m.sha256) for m in pkg.mirrors}


def test_jp_validator_pins_equal_the_manifest() -> None:
    env = _env(_GH / "jp-validator-pins.env")
    hapi = package("hapi-fhir-validator", "validator_cli")
    assert (env["VALIDATOR_VERSION"], env["VALIDATOR_SHA256"]) == (hapi.version, hapi.sha256)

    for prefix, (sid, pid) in {
        "JP_TERMINOLOGY": ("jpfhir-terminology", "jpfhir-terminology"),
        "JP_CORE": ("jp-core", "jpfhir.jp.core"),
        "JP_CLINS": ("jp-clins", "clinical-information-sharing"),
        "JP_ECHECKUP": ("jp-echeckup", "eCheckupReport"),
    }.items():
        pkg = package(sid, pid)
        pid_env, ver_env, url_env, sha_env = _pins(env, prefix)
        assert (url_env, sha_env) in _manifest_url_sha(pkg), f"{prefix}: URL / SHA256 differ from the manifest"
        if pkg.alias_id:  # the validator expands the package under id#version
            assert (pid_env, ver_env) == (pkg.alias_id, pkg.alias_version), prefix
        else:
            assert (pid_env, ver_env) in {("", ""), (pkg.id, pkg.version)}, prefix


def test_us_validator_pins_equal_the_manifest() -> None:
    env = _env(_GH / "us-validator-pins.env")
    hapi = package("hapi-fhir-validator", "validator_cli")
    assert (env["VALIDATOR_VERSION"], env["VALIDATOR_SHA256"]) == (hapi.version, hapi.sha256)
    us = package("us-core", "hl7.fhir.us.core")
    assert (env["US_CORE_PACKAGE_ID"], env["US_CORE_PACKAGE_VERSION"]) == (us.id, us.version)
    assert env["US_CORE_PACKAGE_URL"] == (us.url or "")
    assert env["US_CORE_PACKAGE_SHA256"] == (us.sha256 or "")


def test_jp_clins_gate_workflow_pins_equal_the_manifest() -> None:
    """The gate still writes its pins inline (moved to the manifest by Issue #4815); until then they must agree."""
    text = (_GH / "workflows" / "jp-clins-lab-compliance-gate.yml").read_text(encoding="utf-8")
    shas = {name: sha for sha, name in re.findall(r"^\s+([0-9a-f]{64})\s+(\S+\.tgz)$", text, flags=re.M)}
    urls = dict(re.findall(r'-o (\w+\.tgz)\s+"([^"]+)"', text))
    for name, (sid, pid) in {
        "clins.tgz": ("jp-clins", "clinical-information-sharing"),
        "term.tgz": ("jpfhir-terminology", "jpfhir-terminology"),
    }.items():
        assert (urls[name], shas[name]) in _manifest_url_sha(package(sid, pid)), name
