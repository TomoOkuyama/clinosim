"""Tracked files carry no maintainer-local paths or private-memory pointers.

A public checkout must not leak the maintainer's home directory, username or
the location of their private AI-assistant notes. Use repo-relative paths in
docs and scripts. ``CHANGELOG.md`` is the only allow-listed file: it records
history verbatim and one released entry quotes a removed local path.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]

# Built from fragments so this file does not match itself.
_PATTERN = re.compile("/" + "Users" + r"/[^/\s]+/|" + "tokuy" + "ama|" + r"\." + "claude" + "/projects")

_ALLOWED = {"CHANGELOG.md"}


def _tracked_files() -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=_ROOT, capture_output=True, check=True, text=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [name for name in out.split("\0") if name and name not in _ALLOWED]


def test_tracked_files_have_no_private_paths() -> None:
    hits: list[str] = []
    for name in _tracked_files():
        path = _ROOT / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            match = _PATTERN.search(line)
            if match:
                hits.append(f"{name}:{lineno}: {match.group(0)}")
    assert hits == []
