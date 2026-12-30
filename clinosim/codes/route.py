"""Medication-route vocabulary and the load-time validator of YAML route values.

The recognized route set is a coded vocabulary: the canonical SNOMED CT-coded
routes (built from ``codes/data/snomed-maps.yaml``), the author abbreviations
that alias onto them, and the by-design text-only allowlist. ``locale``,
``disease`` and ``encounter`` validate their YAML against it at load time and
the FHIR dosage builder resolves a route coding from it, so it lives here and
not in an output module (moved from the FHIR reference-data file, Issue #4008).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from clinosim.codes.snomed import snomed_rows

__all__ = [
    "CANONICAL_ROUTES",
    "KNOWN_ROUTE_VOCABULARY",
    "ROUTE_ALIASES",
    "ROUTE_SNOMED",
    "ROUTE_TEXT_ONLY_BY_DESIGN",
    "canonical_route",
    "iter_route_values",
    "validate_yaml_route_value",
]

# Order route → SNOMED CT. Codes: codes/data/snomed-maps.yaml `route`; displays:
# the SNOMED preferred terms in codes/data/snomed-ct.yaml (Issue #2258). History:
# #311 SL = 37839007 (37161004 is the rectal one); #1265 OPH;
# #2352 INFILTRATION / INTRA-ARTICULAR.
ROUTE_SNOMED: dict[str, dict[str, str]] = snomed_rows("route")


# One token per route (Issue #5367, docs/design-guides/naming-spec.md section 2): upper case, the
# abbreviation clinicians write where one is in use (PO, IV, SC, IM, SL, PR, OPH, INH, NEB, IT, NG), else
# the word (TOPICAL, TRANSDERMAL). A YAML `route` is written as the token; the record, the display tables
# and the SNOMED map are all keyed by it.
#
# `ROUTE_ALIASES` holds the other spellings a route has been written with: the words the dose-string
# parser reads out of a dose text ("2 puffs inhaled") and the spellings of records made before the
# tokens were unified (Issue #458 measured 172 text-only route elements from an unreconciled spelling).
# The parser and the FHIR builders resolve them to the token; a YAML file may not use them.
#
# INVARIANT: every value here is a `ROUTE_SNOMED` key or a member of `ROUTE_TEXT_ONLY_BY_DESIGN`. The
# table adds no SNOMED code. A route that needs a new code stays text-only until the code is verified
# against a terminology server, never aliased onto a nearby one (the class fixed for `SL` in #311).
ROUTE_ALIASES: dict[str, str] = {
    "INHALED": "INH",
    "INHALATION": "INH",
    "NEBULIZED": "NEB",
    "INTRATHECAL": "IT",
}


# Issue #458: Recognized-but-text-only route values (upper-case). These come out
# as `{"text": VALUE}` with no SNOMED coding — either because they need a NEW
# canonical code that hasn't been authoritatively verified yet, or because the
# real fix is elsewhere (e.g. PROCEDURAL / CATHETER on procedure-shaped drug
# entries — see Issue #460 for the resource-type problem). Kept as an explicit
# allowlist so the YAML validator doesn't reject them and reviewers see the
# by-design set at a glance. Adding a value here MUST be intentional; a new
# YAML value NOT in canonical / aliases / this set fails load with ValueError.
ROUTE_TEXT_ONLY_BY_DESIGN: frozenset[str] = frozenset(
    {
        "NASAL",
        "NG",
        "LOCAL",
        "CATHETER",
        "PROCEDURAL",
        "PROCEDURE",
        "EXTRACORPOREAL",
        "NON-PHARMACOLOGIC",
        "OTHER",
        "N/A",
        # Issue #5367: written in two files no loader checked (spinal anesthesia drugs, BCG instillation).
        "IT",
        "INTRAVESICAL",
    }
)


CANONICAL_ROUTES: frozenset[str] = frozenset(ROUTE_SNOMED) | ROUTE_TEXT_ONLY_BY_DESIGN
"""The tokens a YAML ``route`` is written as (Issue #5367): the SNOMED-coded set (`ROUTE_SNOMED`) and
the text-only set (`ROUTE_TEXT_ONLY_BY_DESIGN`)."""

KNOWN_ROUTE_VOCABULARY: frozenset[str] = CANONICAL_ROUTES | frozenset(ROUTE_ALIASES)
"""Every spelling that names a route: the tokens and the aliases the parser and older records use.
`validate_yaml_route_value` accepts only the tokens and names the token for any other member."""


def canonical_route(raw_route: str | None) -> str:
    """The token of a route however it is spelled (upper-cased, alias resolved); ``""`` for none. An
    unknown spelling comes back upper-cased."""
    route = str(raw_route or "").strip().upper()
    return ROUTE_ALIASES.get(route, route)


def iter_route_values(data: Any) -> Iterator[str]:
    """Yield every ``route:`` string found anywhere in a nested YAML structure.

    Walks dicts and lists recursively and picks up only string values keyed
    exactly ``route``. The one walker feeding :func:`validate_yaml_route_value`
    for the disease, encounter and chronic-medications YAMLs (Issue #458).
    """
    if isinstance(data, dict):
        for k, v in data.items():
            if k == "route" and isinstance(v, str):
                yield v
            else:
                yield from iter_route_values(v)
    elif isinstance(data, list):
        for item in data:
            yield from iter_route_values(item)


def validate_yaml_route_value(raw_route: str, source: str) -> None:
    """Raise ValueError unless ``raw_route`` is a route token written exactly (`CANONICAL_ROUTES`).

    ``source`` names the file or entry for the message. Another spelling of a known route (lower case,
    an alias) is rejected with the token to write, so the record holds one spelling per route
    (Issue #5367). An unknown value is rejected with where a new route is declared: a value outside the
    vocabulary would come out text-only without notice (Issue #458).
    """
    if not raw_route:
        return
    written = str(raw_route)
    if not written.strip():
        return
    if written in CANONICAL_ROUTES:
        return
    token = canonical_route(written)
    if token in CANONICAL_ROUTES:
        raise ValueError(
            f"{source}: route {written!r} is not written as its token; write {token!r} "
            f"(docs/design-guides/naming-spec.md section 2)"
        )
    raise ValueError(
        f"{source}: unknown route value {written!r}; add the token to the route map of "
        f"clinosim/codes/data/snomed-maps.yaml (with a verified SNOMED code) or to "
        f"ROUTE_TEXT_ONLY_BY_DESIGN in clinosim/codes/route.py, and do not guess a code"
    )
