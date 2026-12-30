"""Looks up the LOINC code and display name of each laboratory test or observation. On Japanese output
the coding keeps the English LOINC display and the Japanese label goes in the text of the concept.
It affects the codes and names of Observations in the generated FHIR output.

Every emitted LOINC code is registered and resolved through this one accessor (Issue #2260).

The English display is Regenstrief's own, read at run time from the LOINC 2.83 release files bundled unmodified under
``clinosim/codes/upstream/`` (source ``loinc``; rules in ``docs/design-guides/upstream-files-spec.md``): a test or
observation code shows the LONG_COMMON_NAME of ``LoincTableCore.csv``, an answer code (``LA``) the DisplayText of
``AnswerList.csv``, a part code (``LP``) the PartName of ``Part.csv`` (or its PartDisplayName for the codes the
registry lists). ``codes/data/loinc.yaml`` lists the codes clinosim uses and holds no LOINC text. LOINC is an
English-only CodeSystem: on JP output the coding keeps the English display and the Japanese label goes in
``CodeableConcept.text`` (spec §5.3).
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Any

from clinosim.codes import sources as _sources
from clinosim.codes import upstream
from clinosim.codes.loader import code_system, display, get_system_uri
from clinosim.datafiles import load_data_yaml

__all__ = [
    "SOURCE",
    "edition",
    "english_names",
    "loinc_coding",
    "loinc_display",
    "loinc_english_display",
    "loinc_external_copyright",
    "loinc_for",
    "load_loinc_map",
]

SOURCE = "loinc"
_TABLE_CORE = "LoincTableCore.csv"
_ANSWER_LIST = "AnswerList.csv"
_PART_FILE = "Part.csv"
_PART_NAME = "PartName"
_PART_DISPLAY_NAME = "PartDisplayName"
_REGISTRY = Path(__file__).parent / "data" / "loinc.yaml"

_MAPS = Path(__file__).parent / "data" / "loinc-maps.yaml"


@cache
def load_loinc_map(kind: str) -> dict[str, str]:
    """Internal key → LOINC code for vocabulary ``kind`` (``loinc-maps.yaml``,
    Issue #2392). Raises ``KeyError`` on an unknown kind."""
    data = load_data_yaml(_MAPS)
    if kind not in data:
        raise KeyError(f"loinc_map: unknown kind {kind!r}; expected one of {sorted(data)}")
    return {str(k): str(v) for k, v in (data[kind] or {}).items()}


def loinc_for(kind: str, key: str) -> str:
    """LOINC code for an internal ``key`` of vocabulary ``kind``. Raises
    ``KeyError`` on an unknown key: every emitted key is mapped."""
    return load_loinc_map(kind)[str(key)]


def loinc_display(code: str, lang: str) -> str | None:
    """Display of a LOINC code in ``lang`` (then English); ``None`` when the
    code is not registered."""
    return display("loinc", code, lang)


def loinc_english_display(code: str) -> str | None:
    """The English LOINC display of ``code`` (what the CIF stores); ``None`` when not registered."""
    return display("loinc", code)


def loinc_coding(code: str, lang: str) -> dict[str, Any]:
    """A LOINC ``Coding`` with the English canonical display whatever ``lang``
    is (LOINC is an English-only code system; the localized label belongs in
    ``CodeableConcept.text`` — code-mapping spec 5.3, Issue #3026). The
    display is omitted when the code is not registered (never the code itself)."""
    del lang  # the display does not depend on the output language
    entry: dict[str, Any] = {"system": get_system_uri("loinc"), "code": code}
    disp = loinc_display(code, "en")
    if disp:
        entry["display"] = disp
    return entry


def edition() -> str:
    """The LOINC release of the bundled files (``2.83``)."""
    return str(_sources.source(SOURCE).edition)


def _load_part_display_name_codes() -> set[str]:
    return {str(c) for c in load_data_yaml(_REGISTRY).get("part_display_name_codes") or []}


def english_names(codes: Iterable[str]) -> dict[str, dict[str, str]]:
    """``{code: {"en": display}}`` of those ``codes`` that the bundled LOINC files list (one parse per file per
    process, holding only the rows of ``codes``): the LONG_COMMON_NAME of a test or observation code, the DisplayText
    of an answer code (``LA``; every row of one answer code carries the same text), the PartName of a part code
    (``LP``), or its PartDisplayName for a code listed in ``part_display_name_codes`` of the registry."""
    wanted = [str(c) for c in codes]
    display_name_codes = _load_part_display_name_codes()
    core = upstream.table(SOURCE, file=_TABLE_CORE, keys=wanted)
    answers = upstream.table(SOURCE, file=_ANSWER_LIST, keys=wanted)
    parts = upstream.table(SOURCE, file=_PART_FILE, keys=wanted)
    out: dict[str, dict[str, str]] = {}
    for code in wanted:
        if code.startswith("LA"):
            name = (answers.get(code) or {}).get("DisplayText")
        elif code.startswith("LP"):
            column = _PART_DISPLAY_NAME if code in display_name_codes else _PART_NAME
            name = (parts.get(code) or {}).get(column)
        else:
            name = (core.get(code) or {}).get("LONG_COMMON_NAME")
        if name:
            out[code] = {"en": name}
    return out


@cache
def loinc_external_copyright() -> dict[str, str]:
    """``{LOINC code: third-party copyright notice}`` for the registered codes whose content belongs to a third
    party (the EXTERNAL_COPYRIGHT_NOTICE column of ``LoincTableCore.csv``). The notices go in NOTICE."""
    system = code_system(SOURCE)
    assert system is not None
    core = upstream.table(SOURCE, file=_TABLE_CORE, keys=[str(c) for c in system.codes])
    return {code: row["EXTERNAL_COPYRIGHT_NOTICE"] for code, row in core.items() if row["EXTERNAL_COPYRIGHT_NOTICE"]}
