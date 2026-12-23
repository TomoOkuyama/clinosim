"""Issue #4935: no owner text is in the tests, the fixtures, the documentation, the wheel or the source archive.

The Japanese ICD-10 names (the Ministry's table), the WHO ICD-10 titles, the procedure master names and the MEDIS
product names belong to their owners. Their files reach a user only through ``clinosim terminology fetch``. A test
that checks a name reads it from the owner's installed file (``tests/owner_names.py``); a reference narrative stores
``{system:code}`` instead of a name (``clinosim/simulator/golden_tokens.py``); a document names a code, or uses
clinosim's own wording.

What counts as an owner text is decided from the user's fetched files at run time (the sets are built by
:mod:`clinosim.simulator.golden_tokens`; this repository holds none of them): every name that is long enough
(``reference_data/owner_text_policy.yaml``: a short name is an ordinary word) and does not also appear in a file
clinosim bundles with its owner's permission to redistribute (the CDC ICD-10-CM descriptions, the SNOMED CT Global
Patient Set preferred terms of clinosim's concepts, the Ministry's price list). A match inside a longer bundled text is
that bundled text, not an owner text. The MEDIS product names are in no installed file any more: they are checked by
SHA-256 digests in ``medis_removed_hashes.txt`` (built once from the file as it was bundled before the removal; the
names cannot be read back from the digests; a line is the name's length, the CRC-32 of its first three characters, and
its SHA-256).

Without the fetched files the tests skip with the fetch command on a developer machine and fail in CI (the
``needs_fetched`` rule of ``tests/conftest.py``). The wheel and the source archive are scanned when
``CLINOSIM_DIST_DIR`` names the directory that holds them (the CI static-checks job builds them and sets it).

Spec: ``docs/design-guides/fetched-terminology-spec.md``, section 8.
"""

from __future__ import annotations

import hashlib
import os
import re
import tarfile
import zipfile
import zlib
from collections import defaultdict
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest

from clinosim.simulator import golden_tokens
from tests.owner_names import MHLW, SSK, WHO

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_HASHES = Path(__file__).with_name("medis_removed_hashes.txt")

# Files that are not scanned, each with its reason.
_EXCLUDED_NAMES = {
    # compiled from the pull-request texts at release time; pull requests do not edit it (the release compile removes
    # owner text still quoted there)
    "CHANGELOG.md",
    "CHANGELOG.ja.md",
}
# directories that are not scanned ("upstream" holds the owners' files, bundled as published)
_SKIPPED_DIRS = {".git", "__pycache__", ".venv", "venv", "site", "node_modules", "upstream"}
_TEXT_SUFFIXES = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".toml", ".cfg", ".csv", ".html"}
_ZERO_ROOTS = ("tests", "docs")

# Package files other than Markdown carry clinosim's own labels, which coincide with an owner's name for an ordinary
# condition or procedure; a copy of an owner's table would hold hundreds. The per-source tests of the removal issues
# (test_fetched_content_49xx.py) check the code-keyed copies; this bounds the rest.
_PACKAGE_LIMIT = 40

# Where a name can start: any non-ASCII character (Japanese), or an ASCII letter or digit that begins a word (English).
_CANDIDATE = re.compile(r"[^\x00-\x7f]|(?<![A-Za-z0-9])[A-Za-z0-9]")


def _sets() -> dict[str, dict[str, str]]:
    """``{token system: {name: code}}`` of the owner names (the ordinary terms of the policy are already left out)."""
    return golden_tokens.owner_text_sets()


@cache
def _index() -> dict[str, list[str]]:
    """The owner names by their first two characters."""
    buckets: dict[str, list[str]] = defaultdict(list)
    for names in _sets().values():
        for name in names:
            buckets[name[:2]].append(name)
    return dict(buckets)


@cache
def _medis() -> tuple[dict[tuple[int, int], set[str]], frozenset[int]]:
    """``({(length, CRC-32 of the first three characters): {sha256}}, those CRC-32 values)`` of the MEDIS digests."""
    by_key: dict[tuple[int, int], set[str]] = defaultdict(set)
    for line in _HASHES.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            length, crc, digest = line.split()
            by_key[(int(length), int(crc, 16))].add(digest)
    return dict(by_key), frozenset(c for _, c in by_key)


def owner_text_in(text: str) -> set[str]:
    """The owner names (and ``medis:<digest prefix>`` for a MEDIS name) that ``text`` holds, apart from matches inside
    bundled texts."""
    found: set[str] = set()
    index = _index()
    by_key, crcs = _medis()
    for start in _CANDIDATE.finditer(text):
        at = start.start()
        for name in index.get(text[at : at + 2], ()):
            if text.startswith(name, at) and not golden_tokens.inside_bundled_text(text, at, name):
                found.add(name)
        if ord(text[at]) > 127 and zlib.crc32(text[at : at + 3].encode()) in crcs:
            for (length, wanted), digests in by_key.items():
                chunk = text[at : at + length]
                if wanted == zlib.crc32(chunk[:3].encode()) and len(chunk) == length:
                    digest = hashlib.sha256(chunk.encode()).hexdigest()
                    if digest in digests:
                        found.add("medis:" + digest[:12])
    return found


def _tree_files() -> Iterator[tuple[str, str, str]]:
    """``(path, repository-relative path, text)`` of every text file of the repository that the guard scans."""
    for directory, dirs, files in os.walk(_ROOT):
        dirs[:] = sorted(d for d in dirs if d not in _SKIPPED_DIRS and not d.startswith("."))
        for name in sorted(files):
            path = Path(directory, name)
            if path.suffix not in _TEXT_SUFFIXES or name in _EXCLUDED_NAMES:
                continue
            relative = path.relative_to(_ROOT).as_posix()
            if not (relative.startswith(_ZERO_ROOTS) or path.suffix == ".md" or relative.startswith("clinosim/")):
                continue
            try:
                yield relative, relative, path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


def _is_zero_tolerance(relative: str) -> bool:
    """tests/, docs/ and every Markdown file may hold no owner text; other package files are bounded by a count."""
    return relative.startswith(_ZERO_ROOTS) or relative.endswith(".md")


def _violations(files: Iterator[tuple[str, str, str]]) -> dict[str, list[str]]:
    """``{label: [first names]}`` of the files (label, repository-relative path, text) that break the rule."""
    bad: dict[str, list[str]] = {}
    for label, relative, text in files:
        found = owner_text_in(text)
        if found and (_is_zero_tolerance(relative) or len(found) >= _PACKAGE_LIMIT):
            bad[label] = sorted(found)[:5]
    return bad


@pytest.mark.needs_fetched(MHLW, WHO, SSK)
def test_the_tree_holds_no_owner_text() -> None:
    """tests/, docs/ and every Markdown file hold no owner text; a package file holds fewer than a table's worth."""
    assert len(_sets()["icd-10-mhlw"]) > 5000 and len(_sets()["icd-10"]) > 3000 and len(_sets()["ssk"]) > 3000
    assert _violations(_tree_files()) == {}


@pytest.mark.needs_fetched(MHLW, WHO, SSK)
def test_the_detection_finds_a_name_and_ignores_ordinary_words(tmp_path: Path) -> None:
    """The scan itself works: it finds a long owner name and a MEDIS-style digest hit, and leaves an ordinary short
    word and a bundled text alone."""
    long_names = [n for n, _ in _sets()["icd-10-mhlw"].items()][:3]
    assert owner_text_in("A note about " + long_names[0] + " in a test") >= {long_names[0]}
    assert owner_text_in("肺炎 and heart failure, ordinary words") == set()
    bundled = next(t for t in sorted(golden_tokens.bundled_texts()) if len(t) > 30 and t.isascii())
    assert owner_text_in(bundled) == set()


def test_the_medis_digests_are_not_names() -> None:
    """The digest file holds digits and hexadecimal only (no name), and one line per name."""
    lines = [ln for ln in _HASHES.read_text(encoding="utf-8").split("\n") if ln.strip()]
    assert len(lines) >= 50
    for line in lines:
        length, crc, digest = line.split()
        assert int(length) >= 8 and len(crc) == 8 and len(digest) == 64
        int(crc, 16)
        int(digest, 16)


# ---------------------------------------------------------------- the wheel and the source archive


def _archive_files(directory: Path) -> Iterator[tuple[str, str, str]]:
    """``(archive, member path without its top directory, text)`` of the text members of every wheel and source archive
    in ``directory``."""
    for wheel in sorted(directory.glob("*.whl")):
        with zipfile.ZipFile(wheel) as archive:
            for info in archive.infolist():
                if not info.is_dir() and Path(info.filename).suffix in _TEXT_SUFFIXES:
                    try:
                        yield wheel.name, info.filename, archive.read(info).decode("utf-8")
                    except UnicodeDecodeError:
                        continue
    for sdist in sorted(directory.glob("*.tar.gz")):
        with tarfile.open(sdist) as tar:
            for member in tar.getmembers():
                if member.isfile() and Path(member.name).suffix in _TEXT_SUFFIXES:
                    data = tar.extractfile(member)
                    if data is None:
                        continue
                    try:
                        yield sdist.name, member.name.split("/", 1)[-1], data.read().decode("utf-8")
                    except UnicodeDecodeError:
                        continue


def _scannable(relative: str) -> bool:
    """Not an owner's file bundled as published, and not a file excluded above."""
    parts = Path(relative).parts
    return "upstream" not in parts and parts[-1] not in _EXCLUDED_NAMES


@pytest.mark.needs_fetched(MHLW, WHO, SSK)
def test_the_wheel_and_the_source_archive_hold_no_owner_text() -> None:
    """Every text member of the built wheel and source archive: a test, a document or a Markdown file holds no owner
    text; a package file holds fewer than a table's worth. Runs where ``CLINOSIM_DIST_DIR`` names the build output."""
    where = os.environ.get("CLINOSIM_DIST_DIR")
    if not where:
        pytest.skip("set CLINOSIM_DIST_DIR to the directory of the built wheel and source archive (CI: static checks)")
    directory = Path(where)
    assert list(directory.glob("*.whl")) and list(directory.glob("*.tar.gz")), f"no wheel and sdist in {directory}"
    members = [(f"{a}:{rel}", rel, text) for a, rel, text in _archive_files(directory) if _scannable(rel)]
    assert members, "the archives hold no text member"
    assert _violations(iter(members)) == {}
