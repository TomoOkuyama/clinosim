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
    "KNOWN_ROUTE_VOCABULARY",
    "ROUTE_ALIASES",
    "ROUTE_SNOMED",
    "ROUTE_TEXT_ONLY_BY_DESIGN",
    "iter_route_values",
    "validate_yaml_route_value",
]

# Order route → SNOMED CT. Codes: codes/data/snomed-maps.yaml `route`; displays:
# the SNOMED preferred terms in codes/data/snomed-ct.yaml (Issue #2258). History:
# #311 SL = 37839007 Sublingual route (37161004 is the rectal route); #1265 OPH;
# #2352 INFILTRATION / INTRA-ARTICULAR.
ROUTE_SNOMED: dict[str, dict[str, str]] = snomed_rows("route")


# Issue #458: YAML-authored route abbreviations → canonical `ROUTE_SNOMED`
# key.
#
# `ROUTE_SNOMED`'s keys are the token vocabulary `parse_dose_string`
# (`modules/order/engine.py`) emits — which is why `INHALED` / `NEBULIZED` / `TOPICAL`
# are spelled out while the rest are abbreviated. Disease and locale YAMLs were authored
# against a THIRD vocabulary that nobody reconciled with it, so `ROUTE_SNOMED.get(route)`
# returned None for `INH` / `NEB` / `INHALATION` and the builders fell back to
# `{"text": route}` with no coding. Measured on JP p=300 seed=42: 172 route elements
# (166 MedicationAdministration + 6 MedicationRequest) were text-only, all `NEB`.
#
# That these are real abbreviations rather than typos is corroborated by the sibling
# JP display map `_ROUTE_JA` (`fhir_r4/lib/localization.py`), which already carries
# `INH: "吸入"` — two maps over the same vocabulary disagreed.
#
# INVARIANT: every value here MUST be an existing `ROUTE_SNOMED` key. This table adds
# NO new SNOMED code, which is why the authoritative-display guard in
# `tests/unit/output/test_fhir_route_snomed_display.py` is unaffected.
#
# Deliberately NOT aliased — these need a NEW canonical code and therefore per-code
# authoritative verification (fhirserver / tx.fhir.org `$lookup`), never a guess:
#   NASAL, NG, TRANSDERMAL, LOCAL, CATHETER, PROCEDURAL, PROCEDURE, EXTRACORPOREAL,
#   NON-PHARMACOLOGIC, OTHER, N/A
# Aliasing any of them onto a nearby existing code would be a silent code substitution
# (the class fixed for `SL` in #311). They keep the honest text-only form until verified.
ROUTE_ALIASES: dict[str, str] = {
    "INH": "INHALED",
    "INHALATION": "INHALED",
    "NEB": "NEBULIZED",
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
        "TRANSDERMAL",
        "LOCAL",
        "CATHETER",
        "PROCEDURAL",
        "PROCEDURE",
        "EXTRACORPOREAL",
        "NON-PHARMACOLOGIC",
        "OTHER",
        "N/A",
    }
)


KNOWN_ROUTE_VOCABULARY: frozenset[str] = frozenset(
    set(ROUTE_SNOMED.keys()) | set(ROUTE_ALIASES.keys()) | ROUTE_TEXT_ONLY_BY_DESIGN
)
"""Every YAML-authored `route` value MUST upper-case into this set. Comprises
the canonical SNOMED-coded set (`ROUTE_SNOMED`), the author-abbreviation
aliases (`ROUTE_ALIASES`), and the by-design text-only allowlist
(`ROUTE_TEXT_ONLY_BY_DESIGN`). Consumed by `validate_yaml_route_value` — the
import-time guard added in Issue #458."""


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
    """Raise ValueError if `raw_route` is not a recognized route vocabulary token.

    `source` is a human-readable location string (e.g. disease id, file path)
    used only in the error message so the offender is trivial to locate.

    Case-insensitive: the raw value is upper-cased before lookup — matches the
    `.upper()` normalization at every runtime call site
    (`_fhir_common.build_route_concept` etc.).

    Purpose: closes the silent-no-op class documented in CLAUDE.md §
    "Import-time canonical-constants validation". A new YAML `route` value
    not on the canonical / alias / by-design set falls through to text-only
    silently — the exact drift that motivated Issue #458.
    """
    if not raw_route:
        return
    normalized = str(raw_route).upper().strip()
    if not normalized:
        return
    if normalized not in KNOWN_ROUTE_VOCABULARY:
        raise ValueError(
            f"{source}: unknown route value {raw_route!r} (normalized {normalized!r}). "
            f"Add to ROUTE_SNOMED (with a verified SNOMED code), ROUTE_ALIASES "
            f"(if it aliases an existing canonical), or ROUTE_TEXT_ONLY_BY_DESIGN "
            f"in clinosim/codes/route.py — do not guess a code."
        )
