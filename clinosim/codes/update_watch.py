"""Turn the update check into the issues the scheduled update watch opens (no network, no ``gh`` here).

The weekly workflow ``.github/workflows/terminology-update-watch.yml`` runs
``clinosim terminology update --check --json`` and hands the result to ``scripts/terminology_update_watch.py``.
This module holds the decisions, so they can be tested with a stub checker result:

* one issue per source and newer edition (``newer_issues``), found again by its exact title;
* one "check by hand" reminder per source and scheduled month for a source whose owner publishes no
  machine-readable listing (``reminder_issues``, from ``update_check.expected_months`` in the manifest);
* ``plan`` compares those issues with the issues that already exist: it never opens a duplicate (an existing
  issue of the title in any state counts, a closed one records the maintainer's decision), updates only an open
  issue the bot itself created, and never touches an issue somebody else wrote;
* ``summary`` is the job-summary text, including the sources whose check was ``unknown``.

The rules are in ``docs/design-guides/upstream-files-spec.md`` section 5.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from clinosim.codes.sources import Source
from clinosim.codes.update_check import NEWER, UNKNOWN

__all__ = [
    "LABEL",
    "ExistingIssue",
    "WatchIssue",
    "newer_issues",
    "newer_title",
    "plan",
    "reminder_issues",
    "reminder_title",
    "summary",
]

LABEL = "terminology-update"
DEFAULT_REPOSITORY = "TomoOkuyama/clinosim"
_FOOTER = (
    "This issue was opened by the scheduled terminology update watch. "
    "The watch never closes or edits issues it did not create."
)
_FOOTER = (
    "This issue was opened by the scheduled terminology update watch. "
    "The watch never closes or edits issues it did not create."
)
_BOT_LOGINS = frozenset({"github-actions", "app/github-actions", "github-actions[bot]"})


@dataclass(frozen=True)
class WatchIssue:
    """An issue the watch wants to exist: its stable title and its body."""

    title: str
    body: str


@dataclass(frozen=True)
class ExistingIssue:
    """An issue that already exists in the repository (any state), as ``gh issue list --json`` reports it."""

    number: int
    title: str
    state: str  # OPEN or CLOSED
    author: str
    body: str

    @property
    def is_by_bot(self) -> bool:
        """Whether the Actions bot created it (only those may be edited by the watch)."""
        return self.author in _BOT_LOGINS


def newer_title(source_id: str, latest: str) -> str:
    """The stable title of the issue for a newer edition of a source."""
    return f"chore(terminology): {source_id} {latest} is available"


def reminder_title(source_id: str, year: int, month: int) -> str:
    """The stable title of the monthly check-by-hand reminder of a source."""
    return f"chore(terminology): check {source_id} by hand ({year}-{month:02d})"


def _spec_links(repository: str) -> str:
    base = f"https://github.com/{repository}/blob/master/docs"
    spec = f"[upstream files specification]({base}/design-guides/upstream-files-spec.md)"
    policy = f"[versioning policy]({base}/getting-started/versioning.md)"
    return (
        f"The update procedure is section 5 of the {spec}: replace the file byte for byte, update the file name, "
        "`sha256`, `edition` and `retrieval_date` in `clinosim/codes/sources.yaml`, update the notices, and re-run the "
        f"display comparison. Release versioning follows the {policy}: an update that only changes displays or "
        "notices is a PATCH, an update that changes CIF values (for example a retired code that must be remapped) "
        "is a MINOR; the pull request's Changelog states the old and new edition. "
        "Close this issue with the decision (move or stay) once it is taken."
    )


def _where(source: Source) -> str:
    """Where the newest edition was read from, as a sentence fragment."""
    check = source.update_check
    if check is None:
        return "the manifest declares no listing"
    if check.kind == "fhir_package_registry":
        return f"{check.registry_url.rstrip('/')}/{check.package_id} (FHIR package registry listing)"
    if check.kind == "url_regex":
        return str(check.url)
    return "no machine-readable listing"


def newer_issues(
    results: Iterable[Mapping[str, Any]], sources: Mapping[str, Source], repository: str = DEFAULT_REPOSITORY
) -> list[WatchIssue]:
    """One issue per source whose check reported a newer edition (``results`` are ``CheckResult.to_dict()`` rows)."""
    issues: list[WatchIssue] = []
    for row in results:
        source = sources.get(str(row.get("source_id")))
        latest = row.get("latest")
        if row.get("status") != NEWER or source is None or not latest:
            continue
        body = (
            f"A newer edition of **{source.name}** (`{source.id}`) is available.\n\n"
            f"- Source: `{source.id}` ({source.owner})\n"
            f"- Edition pinned in `clinosim/codes/sources.yaml`: `{row.get('current')}`\n"
            f"- Newest edition found: `{latest}`\n"
            f"- Found at: {_where(source)}\n\n"
            f"{_spec_links(repository)}\n\n"
            f"{_FOOTER}"
        )
        issues.append(WatchIssue(newer_title(source.id, str(latest)), body))
    return issues


def reminder_issues(
    sources: Iterable[Source], today: datetime.date, repository: str = DEFAULT_REPOSITORY
) -> list[WatchIssue]:
    """One reminder per source whose ``update_check.expected_months`` contains this month."""
    issues: list[WatchIssue] = []
    for source in sources:
        check = source.update_check
        if check is None or today.month not in check.expected_months:
            continue
        months = ", ".join(str(m) for m in check.expected_months)
        body = (
            f"Check by hand whether **{source.name}** (`{source.id}`) has published a newer edition.\n\n"
            f"- Source: `{source.id}` ({source.owner})\n"
            f"- Edition pinned in `clinosim/codes/sources.yaml`: `{source.edition}`\n"
            f"- Months in which a release is expected (calendar months): {months}\n"
            f"- Why by hand: {' '.join((check.note or '').split())}\n\n"
            f"{_spec_links(repository)}\n\n"
            f"{_FOOTER}"
        )
        issues.append(WatchIssue(reminder_title(source.id, today.year, today.month), body))
    return issues


def plan(
    wanted: Iterable[WatchIssue], existing: Iterable[ExistingIssue]
) -> tuple[list[WatchIssue], list[tuple[int, WatchIssue]]]:
    """Split the wanted issues into the ones to create and the ``(number, issue)`` bodies to update.

    An issue whose title exists in any state is not created again. An existing issue is updated only when it
    is open, was created by the bot and its body differs; anything else is left alone.
    """
    by_title: dict[str, ExistingIssue] = {}
    for issue in existing:
        by_title.setdefault(issue.title, issue)
    create: list[WatchIssue] = []
    update: list[tuple[int, WatchIssue]] = []
    seen: set[str] = set()
    for want in wanted:
        if want.title in seen:
            continue
        seen.add(want.title)
        have = by_title.get(want.title)
        if have is None:
            create.append(want)
        elif have.state == "OPEN" and have.is_by_bot and have.body.strip() != want.body.strip():
            update.append((have.number, want))
    return create, update


def summary(results: Iterable[Mapping[str, Any]]) -> str:
    """The job-summary markdown: every checked source with its status; unknown results carry their reason."""
    lines = ["## Terminology update watch", "", "| source | pinned | newest | status |", "| --- | --- | --- | --- |"]
    for row in results:
        status = str(row.get("status"))
        if status == UNKNOWN and row.get("reason"):
            status = f"{status}: {row['reason']}"
        lines.append(
            f"| {row.get('source_id')} | {row.get('current') or '-'} | {row.get('latest') or '-'} | {status} |"
        )
    return "\n".join(lines) + "\n"
