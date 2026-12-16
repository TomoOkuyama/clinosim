"""Resolves the English name of an ICD-10-CM code from the file CDC/NCHS publishes.

CDC publishes the ICD-10-CM code descriptions of each fiscal year as one zip. clinosim bundles it as published
(``clinosim/codes/upstream/icd10cm-code-descriptions-2027.zip``, source ``icd10cm``) and reads the order member through
:mod:`clinosim.codes.upstream`; the name shown next to an ICD-10-CM code in US output is that file's long description.
The order member lists header codes (``E11``, ``A41``; not valid for billing) as well as the valid codes, so the
categories clinosim uses are named too. clinosim's own registry (``codes/data/icd-10-cm.yaml``) lists only the codes
clinosim uses, with clinosim's own Japanese wording of the few that exist only in ICD-10-CM; it holds no CDC text.
CDC writes a code without its dot (``E119``); clinosim writes ``E11.9``. The rules are in
``docs/design-guides/upstream-files-spec.md``.
"""

from __future__ import annotations

from collections.abc import Iterable

from clinosim.codes import sources as _sources
from clinosim.codes import upstream

__all__ = ["SOURCE", "edition", "english_names", "is_valid_code", "published_code"]

SOURCE = "icd10cm"
_LONG_COLUMN = "LongDescription"
_VALID_COLUMN = "Valid"


def published_code(code: str) -> str:
    """The code as CDC writes it in the file: without the dot (``E11.9`` -> ``E119``)."""
    return code.replace(".", "").strip()


def english_names(codes: Iterable[str]) -> dict[str, dict[str, str]]:
    """``{code: {"en": long description}}`` of those ``codes`` (written ``E11.9``) that the CDC file lists (one parse
    per process, holding only the rows asked for)."""
    wanted = {code: published_code(code) for code in codes}
    rows = upstream.table(SOURCE, keys=set(wanted.values()))
    return {
        code: {"en": rows[cdc][_LONG_COLUMN]} for code, cdc in wanted.items() if cdc in rows and rows[cdc][_LONG_COLUMN]
    }


def is_valid_code(code: str) -> bool:
    """``True`` when the file lists ``code`` as valid for HIPAA-covered transactions (billable), ``False`` for a header
    code or a code the file does not list. Reads the whole table (a test or a tool, not generation)."""
    row = upstream.row(SOURCE, published_code(code))
    return bool(row and row[_VALID_COLUMN] == "1")


def edition() -> str:
    """The edition of the bundled CDC file (``FY2027``)."""
    return str(_sources.source(SOURCE).edition)
