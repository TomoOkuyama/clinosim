"""Decide how a bundled terminology source is refreshed (``clinosim terminology refresh``).

Each bundled source in ``clinosim/codes/sources.yaml`` either names a ``refresh_script``
(a repository script that rebuilds its snapshots from the owner's public service or
download) or a manual ``refresh_procedure``. ``plan_refresh`` turns a source id into the
command to run, or raises ``RefreshRefusedError`` with the reason: a source that is fetched,
imported or only referenced is never rebuilt into the repository, and a bundled source
without a script has a manual procedure instead. It changes no generated data; the scripts
it names only rewrite verification snapshots and registry extracts, which a maintainer
reviews as a diff. Rules: ``docs/design-guides/terminology-sources-spec.md`` section 4d.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from clinosim.codes.sources import source

__all__ = ["RefreshPlan", "RefreshRefusedError", "plan_refresh", "repo_root"]

_BUNDLED = ("bundled-registry", "bundled-snapshot")


class RefreshRefusedError(Exception):
    """The source has no refresh script to run; the message says why and what to do instead."""


@dataclass(frozen=True)
class RefreshPlan:
    """The command that refreshes one source: the interpreter, the script and its arguments."""

    source_id: str
    script: Path
    args: tuple[str, ...]

    def command(self, dry_run: bool, extra: list[str]) -> list[str]:
        """The full argument list; ``--dry-run`` and the caller's extra arguments follow the fixed ones."""
        return [sys.executable, str(self.script), *self.args, *(["--dry-run"] if dry_run else []), *extra]


def repo_root() -> Path:
    """The repository checkout that holds ``scripts/`` (two levels above this package)."""
    return Path(__file__).resolve().parents[2]


def plan_refresh(source_id: str) -> RefreshPlan:
    """The plan for a source; raises ``KeyError`` for an unknown id and ``RefreshRefusedError`` when none applies."""
    src = source(source_id)
    if src.handling not in _BUNDLED:
        raise RefreshRefusedError(
            f"{source_id} is {src.handling}: it is not rebuilt into the repository "
            "(a fetched package is obtained with `clinosim terminology fetch`, spec section 2)."
            + (
                f"\nProcedure for the extracts clinosim bundles from it:\n{src.refresh_procedure}"
                if src.refresh_procedure
                else ""
            )
        )
    if not src.refresh_script:
        raise RefreshRefusedError(
            f"{source_id} has no refresh script (the owner publishes no stable machine-readable service). "
            f"Manual procedure:\n{src.refresh_procedure}"
        )
    script = repo_root() / src.refresh_script
    if not script.is_file():
        raise RefreshRefusedError(
            f"{source_id}: {src.refresh_script} is not in this installation; "
            "`terminology refresh` needs a repository checkout."
        )
    return RefreshPlan(source_id, script, tuple(src.refresh_args))
