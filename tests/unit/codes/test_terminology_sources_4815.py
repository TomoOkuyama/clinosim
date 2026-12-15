"""Issue #4815: the manifest is the only place a package URL or checksum is written.

No workflow, composite action, script or other file under ``.github/`` restates a URL or SHA256 of a
manifest package (or of the validator jar), and the old pin files are gone. Spec:
``docs/design-guides/terminology-sources-spec.md`` section 4b.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from clinosim.codes.sources import load_sources

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]


def _ci_files() -> list[Path]:
    files = [p for p in (_REPO / ".github").rglob("*") if p.is_file()]
    files += [_REPO / "scripts" / n for n in ("validate_jp.sh", "validate_us.sh", "reproduce.sh")]
    return files


def _pinned_values() -> list[str]:
    values: list[str] = []
    for s in load_sources().sources:
        for pkg in s.packages:
            values += [v for v in (pkg.url, pkg.sha256) if v]
            for m in pkg.mirrors:
                values += [m.url, m.sha256]
    return values


def test_no_workflow_or_script_restates_a_manifest_pin() -> None:
    pinned = _pinned_values()
    assert pinned, "the manifest lists fetched packages"
    offenders = [
        f"{path.relative_to(_REPO)}: {value}"
        for path in _ci_files()
        for value in pinned
        if value in path.read_text(encoding="utf-8")
    ]
    assert not offenders, "package URL / SHA256 written outside the manifest:\n" + "\n".join(offenders)


def test_no_workflow_holds_a_package_download_or_a_checksum() -> None:
    """Even a package not in the manifest yet must not be pinned in a workflow: add it to the manifest."""
    pattern = re.compile(
        r"jpfhir\.jp/fhir/[^\s\"']*package\.tgz|hl7\.org/fhir/[^\s\"']*package\.tgz|releases/download/[^\s\"']*validator_cli\.jar|\b[0-9a-f]{64}\b"
    )
    offenders = [
        f"{p.relative_to(_REPO)}: {m.group(0)}"
        for p in _ci_files()
        if p.suffix in {".yml", ".yaml", ".sh"}
        for m in pattern.finditer(p.read_text(encoding="utf-8"))
    ]
    assert not offenders, offenders


def test_old_pin_files_are_gone() -> None:
    for name in (
        ".github/jp-validator-pins.env",
        ".github/us-validator-pins.env",
        ".github/jp-clins-package-pins.env",
        "scripts/pin_jp_validator.sh",
        "scripts/pin_us_validator.sh",
        "scripts/fetch_jp_clins_packages.sh",
    ):
        assert not (_REPO / name).exists(), name


def test_every_workflow_that_fetches_packages_uses_the_one_action() -> None:
    for name in (
        "jp-clins-lab-compliance-gate.yml",
        "nightly.yml",
        "jp-validate.yml",
        "us-validate.yml",
    ):
        text = (_REPO / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert "./.github/actions/fetch-terminology" in text, name
        assert "CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG" not in text or name == "ci.yml", name


def test_release_workflow_attaches_only_the_package() -> None:
    """Releases attach the sdist and the wheel, not dataset presets or code catalogs.

    The presets and the code catalogs carry content whose owners do not allow
    redistribution; users generate them after `clinosim terminology fetch`.
    """
    release = (_REPO / ".github/workflows/release.yml").read_text(encoding="utf-8")
    for forbidden in ("dataset build", "catalog-codes", "dataset-dist", "catalog-dist", "clinosim-codes-"):
        assert forbidden not in release, forbidden


def test_us_target_is_us_core_9() -> None:
    pkg = next(p for s in load_sources().sources if s.id == "us-core" for p in s.packages)
    assert pkg.version == "9.0.0" and pkg.url and pkg.sha256 and pkg.validator == "ig"
