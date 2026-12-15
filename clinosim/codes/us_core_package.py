"""Reads the US Core implementation guide package, as HL7 published it, for what clinosim declares from it.

The package (``hl7.fhir.us.core#9.0.0``, source ``us-core``) is bundled unmodified under ``clinosim/codes/upstream/``
and read through :mod:`clinosim.codes.upstream`. Two things come from it: the canonical URL of a profile (a clinosim
table names the profile by its id, for example ``us-core-patient``; the URL is the package's) and the display of a code
of its CodeSystems (``us-core-category``, ``us-core-documentreference-category``). clinosim's own mapping, resource type
to profile id, stays clinosim data (``codes/data/fhir-profiles-us-core.yaml``). The rules are in
``docs/design-guides/upstream-files-spec.md``.
"""

from __future__ import annotations

from typing import Any

from clinosim.codes import sources as _sources
from clinosim.codes import upstream

__all__ = ["SOURCE", "codesystem_displays", "edition", "profile_ids", "profile_url", "resolve_profile_urls"]

SOURCE = "us-core"
_INDEX = "package/.index.json"
_CODESYSTEM_MEMBER = "package/CodeSystem-{}.json"
_PROFILE = "StructureDefinition"


def _profile_urls() -> dict[str, str]:
    """``{id: canonical URL}`` of every StructureDefinition the package lists."""
    index = upstream.table(SOURCE, _INDEX)
    return {str(f["id"]): str(f["url"]) for f in index["files"] if f.get("resourceType") == _PROFILE and f.get("url")}


def profile_ids() -> frozenset[str]:
    """The ids of the StructureDefinitions of the package (profiles and extensions)."""
    return frozenset(_profile_urls())


def profile_url(profile_id: str) -> str:
    """The canonical URL of the StructureDefinition ``profile_id`` (for example ``us-core-patient``).

    Raises ``KeyError`` when the package has no such StructureDefinition, so a misspelt id never becomes a URL."""
    try:
        return _profile_urls()[profile_id]
    except KeyError:
        raise KeyError(f"the US Core package has no StructureDefinition {profile_id!r}") from None


def resolve_profile_urls(table: dict[str, Any]) -> dict[str, Any]:
    """``table`` (the parsed ``fhir-profiles-us-core.yaml``) with every profile id replaced by its canonical URL.

    The table names a profile by id in ``profiles``, ``condition_category_profiles``, ``dispatch[*][*].profile`` and
    ``variants``; any other key is returned as it is."""
    out = dict(table)
    for block in ("profiles", "variants"):
        out[block] = {k: [profile_url(str(i)) for i in ids] for k, ids in (table.get(block) or {}).items()}
    out["condition_category_profiles"] = {
        k: profile_url(str(i)) for k, i in (table.get("condition_category_profiles") or {}).items()
    }
    out["dispatch"] = {
        rt: [{**rule, "profile": profile_url(str(rule["profile"]))} for rule in rules]
        for rt, rules in (table.get("dispatch") or {}).items()
    }
    return out


def _codesystem(codesystem_id: str) -> dict[str, Any]:
    result: dict[str, Any] = upstream.table(SOURCE, _CODESYSTEM_MEMBER.format(codesystem_id))
    return result


def codesystem_displays(codesystem_id: str) -> dict[str, dict[str, str]]:
    """``{code: {"en": display}}`` of the CodeSystem ``codesystem_id`` of the package (for example
    ``us-core-category``)."""
    concepts = _codesystem(codesystem_id).get("concept", [])
    return {str(c["code"]): {"en": str(c["display"])} for c in concepts if c.get("display")}


def edition() -> str:
    """The edition of the bundled package."""
    return str(_sources.source(SOURCE).edition)
