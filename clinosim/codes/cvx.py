"""Resolves the English name of a CVX code (a vaccine code of CDC) from CDC's own file.

CDC publishes the CVX list as one text file. clinosim bundles it as published (``clinosim/codes/upstream/cvx.txt``,
source ``cvx``) and reads it through :mod:`clinosim.codes.upstream`; the name shown next to a CVX code in US output is
the file's Short Description. clinosim's own registry (``codes/data/cvx.yaml``) lists only the codes clinosim uses,
with clinosim's own Japanese wording of each; it holds no CDC text. The rules are in
``docs/design-guides/upstream-files-spec.md``.
"""

from __future__ import annotations

from collections.abc import Iterable

from clinosim.codes import sources as _sources
from clinosim.codes import upstream

__all__ = ["SOURCE", "edition", "english_names"]

SOURCE = "cvx"
_DISPLAY_COLUMN = "Short Description"


def english_names(codes: Iterable[str]) -> dict[str, dict[str, str]]:
    """``{code: {"en": Short Description}}`` of those ``codes`` that the CDC file lists (one parse per process)."""
    rows = upstream.table(SOURCE, keys=codes)
    return {code: {"en": row[_DISPLAY_COLUMN]} for code, row in rows.items() if row.get(_DISPLAY_COLUMN)}


def edition() -> str:
    """The edition of the bundled CDC file (the newest value of its Last Updated column)."""
    return str(_sources.source(SOURCE).edition)
