"""Resolves the names of ICD-10 codes from the owners' files, which the user fetched and clinosim never ships.

clinosim's own list of the ICD-10 codes it uses (``codes/data/icd-10.yaml``) holds codes only. The Japanese name of
a code in Japanese output is the ``コード名`` cell of the ministry's basic classification table
(``kihon2013.xlsx``, source ``icd10-mhlw-ja``), read through :mod:`clinosim.codes.upstream`; it is required for
Japanese generation (the preflight stops a command that finds it missing). The English title of a WHO ICD-10 code is
read from the package ``fhir.tx.support.r4`` (source ``icd10-who``) when the user fetched it, and is simply absent when
the user did not: there is no stand-in text. The rules are in ``docs/design-guides/fetched-terminology-spec.md``.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import cache
from pathlib import Path

from clinosim.codes import fetched, upstream
from clinosim.codes import sources as _sources

__all__ = [
    "WHO_FILE",
    "WHO_PACKAGE",
    "WHO_SOURCE",
    "MHLW_SOURCE",
    "english_titles",
    "japanese_names",
    "is_mhlw_installed",
    "is_who_installed",
]

MHLW_SOURCE = "icd10-mhlw-ja"
WHO_SOURCE = "icd10-who"
WHO_PACKAGE = "fhir.tx.support.r4"
WHO_FILE = "CodeSystem-icd-10.json"


def japanese_names(codes: Iterable[str]) -> dict[str, dict[str, str]]:
    """``{code: {"ja": name}}`` of those ``codes`` (written ``I50.9``) that the ministry's table lists. Raises
    :class:`clinosim.codes.fetched.FetchedContentMissingError` when the table is not installed."""
    wanted = {str(c) for c in codes}
    column = str(upstream.manifest_entry(MHLW_SOURCE).text_column)
    rows = upstream.table(MHLW_SOURCE, keys=wanted)
    return {code: {"ja": rows[code][column]} for code in wanted if code in rows and rows[code][column]}


def is_mhlw_installed() -> bool:
    """True when the ministry's table (source ``icd10-mhlw-ja``) is in the terminology cache."""
    return fetched.is_installed(_sources.source(MHLW_SOURCE))


def is_who_installed() -> bool:
    """True when the WHO ICD-10 package (source ``icd10-who``) is in the terminology cache."""
    return fetched.is_installed(_sources.source(WHO_SOURCE))


def english_titles(codes: Iterable[str]) -> dict[str, dict[str, str]]:
    """``{code: {"en": title}}`` of those ``codes`` the installed WHO package lists, ``{}`` when the package is not
    installed (the English title is optional content: nothing stands in for it)."""
    if not is_who_installed():
        return {}
    path = fetched.content_dir(WHO_SOURCE, WHO_PACKAGE) / WHO_FILE
    return _titles(str(path), path.stat().st_mtime_ns, frozenset(str(c) for c in codes))


@cache
def _titles(path: str, mtime_ns: int, wanted: frozenset[str]) -> dict[str, dict[str, str]]:
    """The titles of ``wanted`` in the CodeSystem file at ``path`` (``mtime_ns`` keys the cache to the file's state)."""
    resource = json.loads(Path(path).read_text(encoding="utf-8"))
    return {
        str(c["code"]): {"en": str(c["display"])}
        for c in resource.get("concept") or []
        if str(c.get("code")) in wanted and c.get("display")
    }
