"""Reads the names of the Japanese procedure fee codes (K, D, G, J ... codes) from the 医科診療行為マスター that the
user fetched, and checks that file when it is fetched or imported.

The master (source ``ssk-medical-procedures``, file ``s_ALL<YYYYMMDD>.zip``) is the owner's, and clinosim never ships
a line of its text: ``codes/data/k-codes.yaml`` keeps the fee codes, clinosim's own English wording and, per code, which
master row names it (``master_names``). The owner keeps only its newest edition at a stable page, so the file is a
*rolling* file (``docs/design-guides/upstream-files-spec.md``, "A rolling owner file"): it is verified by the structure
:func:`check_master` tests instead of a hash, and the newest edition in the terminology cache is the one read.

Reading goes through :mod:`clinosim.codes.upstream` (a zip member in cp932, no header row, columns by position). The
only rule of this module is how a fee code relates to rows of the master: a row is the row of a code when the code is
the row's 点数表区分番号, or the row's section letter, number and branch written as ``K164-2``
(:func:`row_codes`), and the name of a code is the name of the row ``master_names`` selects, less trailing parenthetical
groups where the code names a section rather than an item (:func:`strip_groups`).
"""

from __future__ import annotations

import os
import zipfile
from collections.abc import Iterable
from functools import cache
from pathlib import Path

from clinosim.codes import fetched, upstream
from clinosim.codes import sources as _sources
from clinosim.datafiles import load_data_yaml

__all__ = [
    "SOURCE",
    "MasterNameError",
    "check_master",
    "is_installed",
    "japanese_names",
    "row_codes",
    "strip_groups",
]

SOURCE = "ssk-medical-procedures"
REGISTRY_FILE = Path(__file__).resolve().parent / "data" / "k-codes.yaml"
_OPEN, _CLOSE = "（", "）"


class MasterNameError(upstream.UpstreamFileError):
    """The installed master no longer names a code clinosim uses as the registry says; the message says which and how
    to get the current master."""


def row_codes(row: dict[str, str]) -> set[str]:
    """The fee codes a master row belongs to: its 点数表区分番号 (``K0463``) when it has one, and its section letter,
    number and branch written the way the fee table does (``K164-2``; branch ``00`` is no branch)."""
    codes: set[str] = set()
    if point_key := row.get("point_table_key", "").strip():
        codes.add(point_key)
    letter, number = row.get("section_letter", "").strip(), row.get("section_number", "").strip()
    if letter and number:
        branch = int(row.get("section_branch", "").strip() or 0)
        codes.add(f"{letter}{number}" + (f"-{branch}" if branch else ""))
    return codes


def strip_groups(name: str, count: int) -> str:
    """``name`` without its last ``count`` parenthetical groups (``（…）``, nested ones counted with the group that
    holds them): the section heading of an item that is written as the heading followed by qualifiers."""
    for _ in range(count):
        if not name.endswith(_CLOSE):
            raise ValueError(f"{name!r} does not end with a parenthetical group")
        depth = 0
        for at in range(len(name) - 1, -1, -1):
            depth += (name[at] == _CLOSE) - (name[at] == _OPEN)
            if depth == 0:
                name = name[:at]
                break
        else:
            raise ValueError(f"{name!r} has unbalanced parentheses")
    return name.strip()


@cache
def _load_selectors() -> dict[str, tuple[str, int]]:
    """``{fee code: (receipt code of the master row that names it, parenthetical groups to strip)}`` from the registry
    file's ``master_names``: clinosim's own choice of row, written once per code."""
    raw = load_data_yaml(REGISTRY_FILE).get("master_names") or {}
    return {str(code): (str(spec["row"]), int(spec.get("strip", 0))) for code, spec in raw.items()}


def is_installed(*, cache: str | os.PathLike[str] | None = None) -> bool:
    """True when an edition of the master is in the terminology cache."""
    return fetched.is_installed(_sources.source(SOURCE), cache=cache)


def _name(rows: dict[str, dict[str, str]], code: str, row_id: str, strip: int) -> str:
    row = rows.get(row_id)
    if row is None:
        raise MasterNameError(f"the master has no row {row_id} (the row clinosim reads for {code})")
    if code not in row_codes(row):
        raise MasterNameError(f"master row {row_id} is not a row of {code} (the master's layout or codes changed)")
    name = strip_groups(row["name"].strip(), strip) if row["name"].strip() else ""
    if not name:
        raise MasterNameError(f"master row {row_id} has no name for {code}")
    return name


def japanese_names(codes: Iterable[str], *, cache: str | os.PathLike[str] | None = None) -> dict[str, dict[str, str]]:
    """``{code: {"ja": name}}`` for those of ``codes`` whose name is read from the installed master. Raises
    :class:`clinosim.codes.fetched.FetchedContentMissingError` when the master is not installed and
    :class:`MasterNameError` when it no longer holds a row clinosim reads (fetch the current edition, or import it)."""
    chosen = {c: _load_selectors()[c] for c in {str(c) for c in codes} if c in _load_selectors()}
    if not chosen:
        return {}
    where = None if cache is None else Path(cache)
    rows = upstream.table(SOURCE, keys={row for row, _ in chosen.values()}, cache=where)
    return {code: {"ja": _name(rows, code, row, strip)} for code, (row, strip) in chosen.items()}


def check_master(path: str | os.PathLike[str], edition: str) -> None:
    """Check a file claimed to be the master of ``edition`` (called by ``fetch`` and ``import``; there is no pinned
    hash). Raises ``ValueError`` saying what is wrong: not a zip archive with exactly one member ``s_ALL<edition>.csv``,
    text that is not cp932, a row that does not have the 150 fields of the layout, or a fee code clinosim uses whose
    row is absent or no longer named."""
    where = Path(path)
    try:
        rows = upstream.read_file(SOURCE, where, edition)
    except upstream.UpstreamFileError as exc:
        raise ValueError(str(exc)) from exc
    except KeyError as exc:
        raise ValueError(f"the archive has no member s_ALL{edition}.csv") from exc
    with zipfile.ZipFile(where) as archive:
        members = archive.namelist()
    if members != [f"s_ALL{edition}.csv"]:
        raise ValueError(f"the archive must hold exactly one member s_ALL{edition}.csv, it holds {members}")
    if not rows:
        raise ValueError("the master has no rows")
    problems = []
    for code, (row, strip) in _load_selectors().items():
        try:
            _name(rows, code, row, strip)
        except (MasterNameError, ValueError) as exc:
            problems.append(f"{code}: {exc}")
    if problems:
        raise ValueError("a fee code clinosim uses does not resolve to a name: " + "; ".join(problems))
