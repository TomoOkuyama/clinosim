"""Issue #4817: each bundled source has a refresh script or manual procedure, and its edition agrees across places.

Offline: reads files only. Spec: ``docs/design-guides/terminology-sources-spec.md`` sections 4d and 8.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from clinosim.codes.refresh import RefreshRefusedError, plan_refresh
from clinosim.codes.sources import Source, load_sources

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_SNAPSHOTS = _REPO / "clinosim" / "codes" / "authoritative"
_BUNDLED = ("bundled-registry", "bundled-snapshot")
_DOCS = ("NOTICE", "THIRD_PARTY_TERMINOLOGIES.md", "THIRD_PARTY_TERMINOLOGIES.ja.md")


def _forms(edition: str) -> set[str]:
    """The ways an edition is written in file names and documents: as is, digits only, ``2_83``, without ``FY``."""
    plain = edition.removeprefix("FY")
    return {edition, plain, re.sub(r"\D", "", plain), plain.replace(".", "_"), plain.replace("-", ".")}


def _with_edition() -> list[Source]:
    return [s for s in load_sources().sources if s.edition]


def test_every_bundled_source_has_a_script_or_a_procedure() -> None:
    for s in load_sources().sources:
        if s.handling in _BUNDLED:
            assert s.refresh_script or (s.refresh_procedure and s.refresh_procedure.strip()), s.id


def test_a_script_supports_dry_run() -> None:
    for s in load_sources().sources:
        if s.refresh_script:
            assert "--dry-run" in (_REPO / s.refresh_script).read_text(encoding="utf-8"), s.id


def test_plan_refresh_follows_the_bundling_policy() -> None:
    for s in load_sources().sources:
        if s.handling in _BUNDLED and s.refresh_script:
            plan = plan_refresh(s.id)
            assert plan.script.is_file()
            assert plan.command(True, [])[-1] == "--dry-run"
        elif s.handling in _BUNDLED:
            with pytest.raises(RefreshRefusedError, match="Manual procedure"):
                plan_refresh(s.id)
        else:
            with pytest.raises(RefreshRefusedError, match=s.handling):
                plan_refresh(s.id)
    with pytest.raises(KeyError):
        plan_refresh("no-such-source")


@pytest.mark.parametrize(
    "src", [s for s in load_sources().sources if s.handling in _BUNDLED and s.edition], ids=lambda s: s.id
)
def test_attribution_documents_name_the_edition(src: Source) -> None:
    """``NOTICE`` or ``THIRD_PARTY_TERMINOLOGIES.md`` states the edition the manifest records."""
    assert src.edition
    body = "\n".join((_REPO / d).read_text(encoding="utf-8") for d in _DOCS[:2])
    assert any(f in body for f in _forms(src.edition)), (
        f"{src.id}: neither NOTICE nor THIRD_PARTY_TERMINOLOGIES.md names {src.edition}"
    )


@pytest.mark.parametrize("src", [s for s in load_sources().sources if s.later_editions], ids=lambda s: s.id)
def test_later_editions_are_recorded_in_a_snapshot_and_the_documents(src: Source) -> None:
    """A source that mixes editions says so in its snapshot metadata and in the attribution documents."""
    meta = " ".join(
        json.dumps(json.loads((_SNAPSHOTS / f.file).read_text(encoding="utf-8"))["metadata"], ensure_ascii=False)
        for f in src.snapshots
    )
    notice = (_REPO / "NOTICE").read_text(encoding="utf-8") + (_REPO / "THIRD_PARTY_TERMINOLOGIES.md").read_text(
        encoding="utf-8"
    )
    for later in src.later_editions:
        assert any(f in meta for f in _forms(later)), f"{src.id}: no snapshot metadata names {later}"
        assert any(f in notice for f in _forms(later)), f"{src.id}: NOTICE / THIRD_PARTY do not name {later}"


def test_snapshot_file_names_that_carry_an_edition_match_the_manifest() -> None:
    """``loinc_2_83_tx.json`` is only valid while the LOINC edition is 2.83: a new edition renames the file."""
    for s in _with_edition():
        for feed in s.snapshots:
            tokens = re.findall(r"\d{3,}|\d_\d+", feed.file)
            if tokens:
                assert set(tokens) & _forms(s.edition or ""), f"{s.id}: {feed.file} does not carry edition {s.edition}"


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    from clinosim.simulator.cli import main

    monkeypatch.setattr("sys.argv", ["clinosim", "terminology", "refresh", *argv])
    with pytest.raises(SystemExit) as exc:
        main()
    return int(exc.value.code or 0)


def test_refresh_command_passes_dry_run_and_script_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    seen: list[list[str]] = []

    def fake_run(command: list[str], check: bool) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert _run(monkeypatch, "snomed-ct", "--dry-run", "--", "--limit", "3") == 0
    assert seen[0][1].endswith("refresh_authoritative_tx.py")
    assert seen[0][2:] == ["--source-id", "snomed-ct", "--dry-run", "--limit", "3"]


def test_refresh_command_refuses_without_running_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("no script may run")

    monkeypatch.setattr(subprocess, "run", boom)
    assert _run(monkeypatch, "jp-clins") == 2
    assert _run(monkeypatch, "cpt") == 2
