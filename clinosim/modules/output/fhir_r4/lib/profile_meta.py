"""Returns the `meta.profile` URLs a builder declares for the FHIR profiles a country applies.

Whether a profile's structure is emitted is decided by the country profile
(`docs/design-guides/country-profile-spec.md`); the URLs are data in
`clinosim/codes/data/fhir-profiles-<name>.yaml`, with `variants` for a variant a builder declares itself (for
example a lab result Observation).

``docs/design-guides/country-profile-spec.md`` §5: whether a profile's
structure is emitted is decided by the country profile
(``profile.uses(name)``); the profile URLs are data, read from
the table the family declares in
``clinosim/locale/_root/fhir_profile_families.yaml`` (``profiles``: resource
type → URL list), the same tables the post-process profile stacking reads, plus
their ``variants`` (``<ResourceType>/<variant>`` → URL list, Issue #3201) for
a profile variant a builder declares itself (``Observation/LabResult``).

Background: see Issue #3145 for the discussion behind this module.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from clinosim.codes import data_table
from clinosim.country_profile import country_profile


@cache
def _profile_urls(registry: str | None) -> dict[str, tuple[str, ...]]:
    raw = data_table(registry) if registry else {}
    table = {**(raw.get("profiles") or {}), **(raw.get("variants") or {})}
    return {str(key): tuple(str(u) for u in urls) for key, urls in table.items()}


def declared_profiles(resource_type: str, country: str, *fhir_profiles: str) -> list[str]:
    """The profile URLs of ``resource_type`` (a resource type or a
    ``<ResourceType>/<variant>`` key) for those of ``fhir_profiles`` that
    ``country``'s output applies, in the order given (a new list each call)."""
    profile = country_profile(country)
    return [
        url
        for name in fhir_profiles
        if profile.uses(name)
        for url in _profile_urls(profile.profile_family(name).registry).get(resource_type, ())
    ]


def profile_meta(resource_type: str, country: str, *fhir_profiles: str) -> dict[str, Any]:
    """``{"meta": {"profile": [...]}}`` for ``resource_type`` under
    ``fhir_profiles`` (default: JP Core) when the country applies any of them,
    else ``{}`` — spread into a resource literal where ``meta`` belongs."""
    urls = declared_profiles(resource_type, country, *(fhir_profiles or ("jp_core",)))
    return {"meta": {"profile": urls}} if urls else {}


_VITAL_SIGN_GENERIC_VARIANT = "Observation/VitalSigns"


@cache
def _vital_sign_variant_by_loinc() -> dict[str, str]:
    raw = data_table("fhir-profiles-us-core")
    return {str(code): str(key) for code, key in (raw.get("vital_sign_variant_by_loinc") or {}).items()}


def vital_sign_profile_meta(loinc: str, country: str) -> dict[str, Any]:
    """``meta.profile`` of a vital-sign Observation coded ``loinc`` (Issue #4825).

    The JP Core profile where the country applies it (``Observation``), then the
    US Core profile of that vital sign where it applies US Core: the dedicated
    profile (heart rate, pulse oximetry, ...) or, for a vital sign with none
    (pain score, level of consciousness, inhaled oxygen flow rate), the generic
    ``us-core-vital-signs``. A country applying neither gets no ``meta``.
    """
    variant = _vital_sign_variant_by_loinc().get(loinc, _VITAL_SIGN_GENERIC_VARIANT)
    urls = declared_profiles("Observation", country, "jp_core") + declared_profiles(variant, country, "us_core")
    return {"meta": {"profile": urls}} if urls else {}
