"""The scheduled update watch: which issues it wants, never duplicating or touching foreign issues (no network)."""

from __future__ import annotations

import datetime
import json
import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.codes import update_watch as uw
from clinosim.codes.sources import License, Source, UpdateCheck, load_sources

pytestmark = pytest.mark.unit


def _source(sid: str, check: UpdateCheck | None, edition: str = "1.0.0") -> Source:
    return Source(
        id=sid,
        name=f"Name {sid}",
        owner="Owner",
        countries=["us"],
        handling="bundled-registry",
        edition=edition,
        update_check=check,
        license=License(name="not confirmed"),
    )


REGISTRY = UpdateCheck(kind="fhir-package-registry", package_id="p.core")
MANUAL = UpdateCheck(kind="none", expected_months=[1, 7], note="no listing")


def _row(sid: str, status: str, latest: str | None = None, reason: str | None = None) -> dict[str, str | None]:
    return {"source_id": sid, "current": "1.0.0", "latest": latest, "status": status, "reason": reason}


def test_newer_issue_per_source_and_edition() -> None:
    srcs = {"a": _source("a", REGISTRY), "b": _source("b", REGISTRY)}
    rows = [_row("a", "newer available", "2.0.0"), _row("b", "up-to-date", "1.0.0")]
    issues = uw.newer_issues(rows, srcs)
    assert [i.title for i in issues] == ["chore(terminology): a 2.0.0 is available"]
    body = issues[0].body
    for needle in (
        "`1.0.0`",
        "`2.0.0`",
        "packages.fhir.org/p.core",
        "upstream-files-spec.md",
        "versioning.md",
        "PATCH",
        "MINOR",
    ):
        assert needle in body


def test_unknown_results_open_no_issue_but_reach_the_summary() -> None:
    srcs = {"a": _source("a", REGISTRY)}
    rows = [_row("a", "unknown", None, "listing unavailable: HTTP 503")]
    assert uw.newer_issues(rows, srcs) == []
    assert "unknown: listing unavailable: HTTP 503" in uw.summary(rows)


def test_reminder_only_in_expected_months() -> None:
    srcs = [_source("m", MANUAL), _source("r", REGISTRY)]
    jan = uw.reminder_issues(srcs, datetime.date(2027, 1, 4))
    assert [i.title for i in jan] == ["chore(terminology): check m by hand (2027-01)"]
    assert uw.reminder_issues(srcs, datetime.date(2027, 2, 1)) == []
    assert uw.reminder_issues(srcs, datetime.date(2027, 7, 30))[0].title.endswith("(2027-07)")


def _have(title: str, state: str = "OPEN", author: str = "github-actions", body: str = "old", number: int = 7):
    return uw.ExistingIssue(number, title, state, author, body)


def test_plan_creates_once_and_never_duplicates() -> None:
    want = [uw.WatchIssue("t1", "b"), uw.WatchIssue("t1", "b"), uw.WatchIssue("t2", "b")]
    create, update = uw.plan(want, [_have("t2", body="b")])
    assert [w.title for w in create] == ["t1"] and update == []


def test_plan_closed_issue_records_a_decision() -> None:
    create, update = uw.plan([uw.WatchIssue("t", "new")], [_have("t", state="CLOSED")])
    assert create == [] and update == []


def test_plan_updates_only_own_open_issue() -> None:
    want = [uw.WatchIssue("t", "new")]
    assert uw.plan(want, [_have("t")])[1] == [(7, want[0])]
    assert uw.plan(want, [_have("t", author="alice")]) == ([], [])
    assert uw.plan(want, [_have("t", author="app/github-actions")])[1] == [(7, want[0])]


def test_manifest_schedules_the_three_manual_sources() -> None:
    by_id = {s.id: s for s in load_sources().sources}
    assert by_id["snomed-gps"].update_check.expected_months == [1, 7]  # type: ignore[union-attr]
    assert by_id["cao-national-holidays"].update_check.expected_months == [2]  # type: ignore[union-attr]
    assert by_id["cvx"].update_check.expected_months  # type: ignore[union-attr]


def test_expected_months_must_be_calendar_months() -> None:
    with pytest.raises(ValueError):
        UpdateCheck(kind="none", note="x", expected_months=[13])


def test_script_dry_run_lists_wanted_without_gh(tmp_path: Path) -> None:
    results = tmp_path / "r.json"
    results.write_text(json.dumps({"sources": [_row("us-core", "newer available", "99.0.0")]}), encoding="utf-8")
    root = Path(__file__).resolve().parents[3]
    out = subprocess.run(
        [sys.executable, str(root / "scripts/terminology_update_watch.py"), "--results", str(results), "--dry-run"],
        check=True,
        capture_output=True,
        text=True,
        cwd=root,
        env={"PYTHONPATH": str(root), "PATH": "/usr/bin:/bin"},
    ).stdout
    assert "wanted: chore(terminology): us-core 99.0.0 is available" in out
