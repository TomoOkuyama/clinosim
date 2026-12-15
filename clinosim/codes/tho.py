"""Reads the displays of HL7 Terminology (THO) CodeSystems from HL7's own files, as HL7 published them.

Each HL7-owned CodeSystem that clinosim uses is bundled unmodified, as its own JSON file
(``clinosim/codes/upstream/CodeSystem-<id>.json``, source ``hl7-terminology``), and read through
:mod:`clinosim.codes.upstream`. The English display of a code is the ``display`` of its concept in that file; clinosim
holds no copy of it. clinosim's own registry files (``codes/data/hl7-*.yaml``) list the codes clinosim uses and its
own Japanese wording. The rules are in ``docs/design-guides/upstream-files-spec.md``.

Canonical functions: :func:`display` (one code), :func:`displays` (every code of a CodeSystem), :func:`has` and
:func:`edition`.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from clinosim.codes import sources as _sources
from clinosim.codes import upstream

__all__ = ["SOURCE", "codesystem_ids", "display", "displays", "edition", "has"]

SOURCE = "hl7-terminology"
_PREFIX = "CodeSystem-"
_SUFFIX = ".json"


def codesystem_ids() -> frozenset[str]:
    """The ids of the CodeSystems bundled (for example ``v3-ActCode``)."""
    return frozenset(
        f.file[len(_PREFIX) : -len(_SUFFIX)]
        for f in _sources.source(SOURCE).upstream_files
        if f.file.startswith(_PREFIX)
    )


def has(codesystem_id: str) -> bool:
    """Whether the CodeSystem ``codesystem_id`` is bundled."""
    return codesystem_id in codesystem_ids()


def _walk(concepts: list[dict[str, Any]], out: dict[str, str]) -> None:
    for concept in concepts:
        if concept.get("display"):
            out[str(concept["code"])] = str(concept["display"])
        _walk(concept.get("concept", []), out)


@cache
def _displays(codesystem_id: str) -> dict[str, str]:
    if codesystem_id not in codesystem_ids():
        raise KeyError(
            f"HL7 Terminology CodeSystem {codesystem_id!r} is not bundled; known: {sorted(codesystem_ids())}"
        )
    resource = upstream.table(SOURCE, file=f"{_PREFIX}{codesystem_id}{_SUFFIX}")
    out: dict[str, str] = {}
    _walk(resource.get("concept", []), out)
    # only the codes and displays are kept; the full parse (the generated narrative is most of it) is not
    upstream.release(SOURCE, file=f"{_PREFIX}{codesystem_id}{_SUFFIX}")
    return out


def displays(codesystem_id: str) -> dict[str, dict[str, str]]:
    """``{code: {"en": display}}`` of every code of the CodeSystem (nested concepts included)."""
    return {code: {"en": text} for code, text in _displays(codesystem_id).items()}


def display(codesystem_id: str, code: str) -> str:
    """The English display of ``code`` in the CodeSystem ``codesystem_id``, as HL7 publishes it.

    Raises ``KeyError`` when the CodeSystem is not bundled or the code is not one of its concepts, so a misspelt code
    never becomes a made-up display."""
    try:
        return _displays(codesystem_id)[str(code)]
    except KeyError:
        raise KeyError(f"HL7 Terminology CodeSystem {codesystem_id!r} has no code {code!r}") from None


def edition() -> str:
    """The THO release the bundled files come from."""
    return str(_sources.source(SOURCE).edition)
