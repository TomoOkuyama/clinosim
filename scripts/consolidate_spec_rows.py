"""Pending specification rows: one fragment file per row, consolidated into the tables later (Issue #4357).

A pull request that adds a row to a shared table (a specification table under
``docs/design-guides/``, the shared-helpers catalog) or a line to an
append-only README section writes the row as a fragment file in
``docs/design-guides/pending-rows/`` instead of editing the shared table, so
two pull requests that add rows to the same table never conflict. The format
is described in ``docs/design-guides/pending-rows/README.md``.

This module is both the reader and the consolidation tool:

* :func:`read_document` returns a document's text with its pending fragments
  applied: the text the document will have after the next consolidation. The
  guard tests that require a row read documents through it, so a row counts
  whether it is already in the table or still a fragment.
* ``python scripts/consolidate_spec_rows.py`` writes every pending fragment
  into its document (English and Japanese) in the order of the fragment file
  names and deletes the fragment files; ``--check`` only prints what it would
  do.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
#: The directory of the pending fragments, relative to the repository root.
PENDING_DIR = Path("docs/design-guides/pending-rows")
#: Files of the pending directory that are not fragments.
NOT_FRAGMENTS = frozenset({"README.md", "README.ja.md"})
#: A fragment file name: ``<issue number>-<lowercase slug>.md``.
FRAGMENT_NAME = re.compile(r"^\d+-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
#: The kinds of text a fragment carries.
KINDS = ("row", "item", "paragraph")
LANGS = ("en", "ja")

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.S)
_LANG_HEADING = re.compile(r"^## (en|ja)[ \t]*$", re.M)
_HEADING = re.compile(r"^(#{1,6}) +\S")
_FENCE = re.compile(r"^\s*(```|~~~)")
_KEYS = {"target", "section", "section_ja", "kind", "table"}
_REQUIRED = {"target", "section", "section_ja", "kind"}


class FragmentError(ValueError):
    """A fragment file is malformed or does not fit its target document."""


@dataclass(frozen=True)
class Fragment:
    """One pending row (or README line / paragraph) in both languages."""

    path: Path
    target: str  # the English document, relative to the repository root
    sections: dict[str, str]  # language -> heading line of the section
    kind: str
    table: int | None  # 1-based table of the section (kind ``row``); None: the only table
    text: dict[str, str]  # language -> the exact text to append

    def target_for(self, lang: str) -> str:
        return self.target if lang == "en" else ja_counterpart(self.target)


def ja_counterpart(target: str) -> str:
    """``docs/x.md`` -> ``docs/x.ja.md``."""
    return target[: -len(".md")] + ".ja.md"


def _check_text(kind: str, lang: str, text: str, where: str) -> None:
    if not text:
        raise FragmentError(f"{where}: the '## {lang}' text is empty")
    lines = text.split("\n")
    if kind == "row":
        if len(lines) != 1 or not (text.startswith("|") and text.endswith("|")):
            raise FragmentError(f"{where}: a row is exactly one line that starts and ends with '|' ({lang})")
    elif kind == "item":
        if len(lines) != 1 or not re.match(r"^(?:[-*]|\d+\.) \S", text):
            raise FragmentError(f"{where}: an item is exactly one list line ('- ...') ({lang})")
    else:
        for block in text.split("\n\n"):
            if "\n" in block.strip("\n") or not block.strip():
                raise FragmentError(
                    f"{where}: a paragraph is one physical line; separate paragraphs by one blank line ({lang})"
                )


def parse_fragment(path: Path) -> Fragment:
    """Parse and check the format of one fragment file (not its fit to the target)."""
    where = path.name
    if not FRAGMENT_NAME.match(path.name):
        raise FragmentError(f"{where}: the file name must be '<issue>-<lowercase-slug>.md'")
    raw = path.read_text(encoding="utf-8")
    match = _FRONT_MATTER.match(raw)
    if match is None:
        raise FragmentError(f"{where}: no YAML front matter between '---' lines at the top")
    meta = yaml.safe_load(match.group(1))
    if not isinstance(meta, dict):
        raise FragmentError(f"{where}: the front matter is not a mapping")
    if set(meta) - _KEYS or _REQUIRED - set(meta):
        raise FragmentError(
            f"{where}: front matter keys must be {sorted(_REQUIRED)} (+ optional 'table'), got {sorted(meta)}"
        )
    target, kind, table = meta["target"], meta["kind"], meta.get("table")
    if not (isinstance(target, str) and target.endswith(".md") and not target.endswith(".ja.md")):
        raise FragmentError(f"{where}: 'target' is the English document's path, relative to the repository root")
    if kind not in KINDS:
        raise FragmentError(f"{where}: 'kind' is one of {KINDS}, got {kind!r}")
    if table is not None and (kind != "row" or not isinstance(table, int) or isinstance(table, bool) or table < 1):
        raise FragmentError(f"{where}: 'table' is a 1-based table number, for kind 'row' only")
    sections = {"en": meta["section"], "ja": meta["section_ja"]}
    for lang, heading in sections.items():
        if not (isinstance(heading, str) and _HEADING.match(heading)):
            raise FragmentError(f"{where}: the section of '{lang}' is a full heading line ('## ...'), got {heading!r}")
    body = match.group(2)
    parts = _LANG_HEADING.split(body)
    if parts[0].strip() or parts[1::2] != list(LANGS):
        raise FragmentError(f"{where}: the body is '## en' followed by '## ja', each with its text, and nothing else")
    text = {lang: chunk.strip("\n") for lang, chunk in zip(parts[1::2], parts[2::2], strict=True)}
    for lang in LANGS:
        if text[lang] != text[lang].strip():
            raise FragmentError(f"{where}: the '## {lang}' text has leading or trailing spaces")
        _check_text(kind, lang, text[lang], where)
    return Fragment(path, target, sections, kind, table, text)


def fragment_files(root: Path = ROOT) -> list[Path]:
    """The fragment files of the pending directory, in consolidation order (by file name)."""
    pending = root / PENDING_DIR
    if not pending.is_dir():
        return []
    return sorted((p for p in pending.iterdir() if p.name not in NOT_FRAGMENTS), key=lambda p: p.name)


def load_fragments(root: Path = ROOT) -> list[Fragment]:
    """Every pending fragment, parsed, in consolidation order. Raises on the first malformed file."""
    out = []
    for path in fragment_files(root):
        if path.is_dir() or path.suffix != ".md":
            raise FragmentError(f"{path.name}: only fragment .md files (no subdirectories) go in {PENDING_DIR}")
        out.append(parse_fragment(path))
    return out


def _section_bounds(lines: list[str], heading: str, where: str) -> tuple[int, int]:
    """``(first, end)`` line indexes of the section body under ``heading`` (up to the next heading of any level)."""
    in_fence = False
    headings: list[int] = []
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence and _HEADING.match(line):
            headings.append(i)
    found = [i for i in headings if lines[i].rstrip() == heading.rstrip()]
    if len(found) != 1:
        raise FragmentError(f"{where}: the heading {heading!r} occurs {len(found)} times in the target (need 1)")
    start = found[0]
    end = next((i for i in headings if i > start), len(lines))
    return start + 1, end


def _tables(lines: list[str], first: int, end: int) -> list[tuple[int, int]]:
    """``(header line, last row line)`` of each table in ``lines[first:end]``."""
    tables: list[tuple[int, int]] = []
    in_fence = False
    i = first
    while i < end:
        if _FENCE.match(lines[i]):
            in_fence = not in_fence
        elif not in_fence and lines[i].startswith("|"):
            j = i
            while j + 1 < end and lines[j + 1].startswith("|"):
                j += 1
            tables.append((i, j))
            i = j
        i += 1
    return tables


def _cells(row: str) -> int:
    """The number of cells of a table row (escaped pipes and pipes inside code spans are not separators)."""
    body = re.sub(r"`[^`]*`", "", row.replace("\\|", ""))
    return body.strip().strip("|").count("|") + 1


def apply_fragment(text: str, fragment: Fragment, lang: str) -> str:
    """``text`` (the target document in ``lang``) with the fragment's text appended where it belongs."""
    where = f"{fragment.path.name} -> {fragment.target_for(lang)}"
    lines = text.split("\n")
    first, end = _section_bounds(lines, fragment.sections[lang], where)
    new = fragment.text[lang].split("\n")
    if fragment.kind == "row":
        tables = _tables(lines, first, end)
        if not tables:
            raise FragmentError(f"{where}: the section has no table")
        if fragment.table is None and len(tables) > 1:
            raise FragmentError(f"{where}: the section has {len(tables)} tables; name one with 'table: <n>'")
        number = fragment.table or 1
        if number > len(tables):
            raise FragmentError(f"{where}: the section has {len(tables)} table(s), not {number}")
        header, last = tables[number - 1]
        if _cells(new[0]) != _cells(lines[header]):
            raise FragmentError(f"{where}: the row has {_cells(new[0])} cells, the table has {_cells(lines[header])}")
        return "\n".join(lines[: last + 1] + new + lines[last + 1 :])
    last = end - 1
    while last >= first and not lines[last].strip():
        last -= 1
    if last < first:
        raise FragmentError(f"{where}: the section is empty; nothing to append to")
    if fragment.kind == "paragraph":
        new = [""] + new
    return "\n".join(lines[: last + 1] + new + lines[last + 1 :])


def _split(path: Path, root: Path) -> tuple[str, str]:
    """``(English target relative to root, language)`` of a document path."""
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    if rel.endswith(".ja.md"):
        return rel[: -len(".ja.md")] + ".md", "ja"
    return rel, "en"


def read_document(path: Path, root: Path = ROOT) -> str:
    """The text of the document at ``path`` with its pending fragments applied.

    This is the one reader for every guard that requires a row, a catalog
    entry or a README line: a row counts whether it is already in the
    document or still a pending fragment. The result is exactly what the
    document holds after the next consolidation.
    """
    text = path.read_text(encoding="utf-8")
    target, lang = _split(path, root)
    for fragment in load_fragments(root):
        if fragment.target == target:
            text = apply_fragment(text, fragment, lang)
    return text


def plan(root: Path = ROOT) -> dict[str, list[Fragment]]:
    """``{English target: [fragments in order]}`` of every pending fragment."""
    out: dict[str, list[Fragment]] = {}
    for fragment in load_fragments(root):
        out.setdefault(fragment.target, []).append(fragment)
    return out


def consolidate(root: Path = ROOT, *, check: bool = False) -> list[str]:
    """Append every pending fragment to its document in both languages and delete the fragment files.

    All documents are assembled before anything is written, so a fragment that
    does not fit leaves every file unchanged. With ``check`` nothing is
    written or deleted. Returns one line per action, for printing.
    """
    actions: list[str] = []
    new_texts: dict[Path, str] = {}
    for target, fragments in plan(root).items():
        for lang in LANGS:
            rel = target if lang == "en" else ja_counterpart(target)
            path = root / rel
            if not path.is_file():
                raise FragmentError(f"{fragments[0].path.name}: the target {rel} does not exist")
            new_texts[path] = read_document(path, root)
            for fragment in fragments:
                actions.append(
                    f"append {fragment.path.name} ({fragment.kind}) to {rel} under {fragment.sections[lang]}"
                )
    files = fragment_files(root)
    actions += [f"delete {(PENDING_DIR / p.name).as_posix()}" for p in files]
    if not check:
        for path, text in new_texts.items():
            path.write_text(text, encoding="utf-8")
        for p in files:
            p.unlink()
    return actions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="print what would be done; change nothing")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    args = parser.parse_args(argv)
    try:
        actions = consolidate(args.root, check=args.check)
    except FragmentError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for line in actions:
        print(("would " if args.check else "") + line)
    if not actions:
        print("no pending fragments")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
