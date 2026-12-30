"""Resolves the display of a SNOMED CT code for US output: the bundled Global Patient Set, or the user's own content.

The Global Patient Set (GPS) is SNOMED International's file of every International Edition concept with its active
flag, fully specified name and US English preferred term. clinosim bundles the package as published
(``clinosim/codes/upstream/``, source ``snomed-gps``) and reads the one TSV member through
:mod:`clinosim.codes.upstream`; the US preferred term is the display. Content the user installed under their own
licence (``clinosim terminology fetch snomed-ct``, optional) takes precedence. A concept the GPS does not list (the US
Edition extension concepts, a concept retired before the move to RF2) and a concept the GPS marks inactive get no
display from the GPS: the coding then carries the code only, so a retired concept's term is never shown as if it
were current. Only the concepts clinosim uses (``codes/data/snomed-ct.yaml``) are kept in memory.

clinosim uses no other part of SNOMED CT: no hierarchy, no relationship, no definition. The rules are in
``docs/design-guides/upstream-files-spec.md`` and ``docs/design-guides/fetched-terminology-spec.md``.
"""

from __future__ import annotations

from functools import cache

from clinosim.codes import fetched, upstream
from clinosim.codes import sources as _sources
from clinosim.codes.snomed_content import load_used_ids

__all__ = ["GPS_SOURCE", "displays", "edition_label", "gps_displays", "gps_edition"]

GPS_SOURCE = "snomed-gps"
_ACTIVE = "1"
_DISPLAY_COLUMN = "USPreferredTerm"


@cache
def _wanted() -> frozenset[str]:
    """The concept identifiers clinosim uses (the only rows of the GPS kept in memory)."""
    return frozenset(load_used_ids())


def gps_displays() -> dict[str, dict[str, str]]:
    """``{concept id: {"en": US preferred term}}`` of the active concepts clinosim uses that the GPS lists.

    One parse of the bundled zip per process (the table is cached by :func:`clinosim.codes.upstream.table`)."""
    rows = upstream.table(GPS_SOURCE, keys=_wanted())
    return {
        ident: {"en": entry[_DISPLAY_COLUMN]}
        for ident, entry in rows.items()
        if entry.get("Active") == _ACTIVE and entry.get(_DISPLAY_COLUMN)
    }


def gps_edition() -> str:
    """The GPS release (the dependent International Edition date, for example ``20260101``)."""
    return str(_sources.source(GPS_SOURCE).edition)


def displays(*, cache: str | None = None) -> dict[str, dict[str, str]]:
    """``{concept id: {"en": preferred term}}`` for US output: the GPS, overridden per concept by installed content."""
    merged = gps_displays()
    merged.update(fetched.snomed_displays(cache=cache))
    return merged


def edition_label(*, cache: str | None = None) -> str:
    """The SNOMED CT edition the display texts come from, for the output notice: the user's installed content when
    there is some (its edition label, with the GPS for the rest), else the GPS release."""
    installed = fetched.snomed_edition(cache=cache)
    gps = f"Global Patient Set {gps_edition()}"
    return f"{installed}; {gps} for concepts it does not cover" if installed else gps
