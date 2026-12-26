#!/usr/bin/env python3
"""Check that every YAML data file starts with the plain-language header.

The rules are in ``docs/design-guides/documentation-and-code-quality-policy.md``
(section "Comment rules for YAML data files"). A conforming file starts with
comment lines carrying seven labels: ``What it is:``, ``Affects:``, ``Read by:``,
``How to edit:``, ``Units:``, ``Source:`` and ``Terms:``, each with text. The
first three and ``Units:`` must not carry maintainer-internal labels (issue
numbers, decision ids, session labels, RNG / golden jargon), and ``Units:`` may
be ``n/a`` only when the file has no numeric value.

The check reads the comments as text. The file is parsed only to look for
numeric values (the data, never the comments).

Usage (the release step runs ``scripts/check_comments.py``, which calls this and the
Python docstring check)::

    python scripts/check_yaml_headers.py            # release check: every file conforms
    python scripts/check_yaml_headers.py --ratchet  # development check: only the allow-list may fail
    python scripts/check_yaml_headers.py PATH...    # check only the given files
    python scripts/check_yaml_headers.py --modelling-choices  # list and count the files with such values
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = ROOT / "tests" / "unit" / "repo" / "yaml_header_allowlist.txt"

LABELS = ("What it is", "Affects", "Read by", "How to edit", "Units", "Source", "Terms")
# Parts that may follow the seven labels (maintainer history is kept there).
_TAIL = ("History", "Notes")
_LABEL_RE = re.compile(r"^(" + "|".join([*LABELS, *_TAIL]) + r"):\s*(.*)$")
_PLAIN = ("What it is", "Affects", "Units")
_INTERNAL = re.compile(
    r"#\s?\d{2,}|\bIssues?\s+#?\d|\bAD-\d+|\bADR-?\d+|\b[Ss]ession\s*\d|\bs\d{2,3}\b|\bRNG\b|\bgolden\b|\bbyte-?diff\b|\.\./|\bclinosim/|\.py\b|\bMETA\b"
)
_UNITS_NA = re.compile(r"^n/?a\b", re.I)


def yaml_files(root: Path = ROOT) -> list[Path]:
    """Every YAML the standard covers: ``clinosim/**`` and ``datasets/*/spec.yaml``."""
    found = [*root.glob("clinosim/**/*.yaml"), *root.glob("clinosim/**/*.yml"), *root.glob("datasets/*/spec.yaml")]
    return sorted(p for p in found if p.is_file())


def header_sections(text: str) -> dict[str, str]:
    """The labelled parts of the leading comment block, label -> text (continuation lines joined)."""
    sections: dict[str, str] = {}
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line in ("", "---"):
            continue
        if not line.startswith("#"):
            break
        body = line.lstrip("#").strip()
        m = _LABEL_RE.match(body)
        if m:
            current = m.group(1)
            sections.setdefault(current, "")
            sections[current] = (sections[current] + " " + m.group(2)).strip()
        elif current is not None and body:
            sections[current] = (sections[current] + " " + body).strip()
    return sections


def _has_numbers(node: object) -> bool:
    if isinstance(node, bool):
        return False
    if isinstance(node, (int, float)):
        return True
    if isinstance(node, dict):
        return any(_has_numbers(v) for k, v in node.items() if k != "metadata")
    if isinstance(node, list):
        return any(_has_numbers(v) for v in node)
    return False


def has_numeric_values(text: str) -> bool:
    """True when the file's data (outside ``metadata``) holds a number."""
    try:
        return _has_numbers(yaml.safe_load(text))
    except yaml.YAMLError:
        return bool(re.search(r"^\s*(?:- )?[\w.\-]+:\s+-?\d+(?:\.\d+)?\s*(?:#.*)?$", text, re.M))


def problems(path: Path) -> list[str]:
    """The reasons ``path`` does not conform (empty when it does)."""
    text = path.read_text(encoding="utf-8")
    sections = header_sections(text)
    found: list[str] = []
    for label in LABELS:
        if label not in sections:
            found.append(f"missing '{label}:'")
        elif not sections[label]:
            found.append(f"empty '{label}:'")
    for label in _PLAIN:
        value = sections.get(label, "")
        hit = _INTERNAL.search(value)
        if hit:
            found.append(f"'{label}:' carries an internal label ({hit.group(0)!r})")
    units = sections.get("Units", "")
    if units and _UNITS_NA.match(units) and has_numeric_values(text):
        found.append("'Units:' is n/a but the file has numeric values")
    return found


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT).as_posix()


def read_allowlist() -> list[str]:
    lines = ALLOWLIST.read_text(encoding="utf-8").splitlines() if ALLOWLIST.exists() else []
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def modelling_choice_files(files: list[Path]) -> list[Path]:
    """The files whose ``metadata.sources`` has an entry of kind ``modelling_choice``."""
    found = []
    for path in files:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        meta = data.get("metadata") if isinstance(data, dict) else None
        sources = meta.get("sources") if isinstance(meta, dict) else None
        if any(s.get("kind") == "modelling_choice" for s in sources or []):
            found.append(path)
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", type=Path)
    ap.add_argument("--ratchet", action="store_true", help="files on the allow-list may fail")
    ap.add_argument(
        "--modelling-choices", action="store_true", help="list and count the files that record a modelling choice"
    )
    ns = ap.parse_args(argv)
    files = [p.resolve() for p in ns.paths] if ns.paths else yaml_files()
    if ns.modelling_choices:
        marked = modelling_choice_files(files)
        for path in marked:
            print(rel(path))
        print(f"{len(marked)} of {len(files)} files record a modelling choice")
        return 0
    allowed = set(read_allowlist()) if ns.ratchet else set()
    bad = {rel(p): problems(p) for p in files}
    bad = {k: v for k, v in bad.items() if v}
    failing = {k: v for k, v in bad.items() if k not in allowed}
    print(f"YAML header check: {len(files) - len(bad)} conforming, {len(bad)} non-conforming of {len(files)} files")
    if ns.ratchet:
        print(f"  allow-list: {len(allowed)} files; failing outside it: {len(failing)}")
    for name, why in sorted(failing.items()):
        print(f"  {name}: {'; '.join(why)}")
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
