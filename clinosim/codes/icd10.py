"""Looks up ICD-10 diagnosis codes: the code system to output for a country, the official display
name, the short clinical name and, for Japan, the MEDIS disease management number. These names and
codes appear on every Condition and diagnosis in the generated FHIR output.

ICD-10 accessor — diagnosis code system, display names and the MEDIS crosswalk (Issue #2257).

Internal diagnosis codes are ICD-10-CM (AD-30); the output code system is
ICD-10-CM for the US and the MHLW ICD-10 (``icd-10-mhlw``, same data as WHO
``icd-10``) for JP. Every consumer resolves the system, the official display,
the clinical short name and the MEDIS 病名管理番号 through these functions
instead of re-coding the country choice or reading the data YAMLs.

Display resolution follows :func:`clinosim.codes.loader.display`: exact code,
its category (:class:`Icd10CodeSystem`) in the system, then its declared sibling (``icd-10`` /
``icd-10-mhlw`` ↔ ``icd-10-cm``), in ``lang`` then English. A miss is ``None``.
"""

from __future__ import annotations

import re

from clinosim.codes.loader import CodeSystem, display, system_key_for
from clinosim.codes.medis import medis_disease_keyno as medis_disease_keyno

__all__ = [
    "Icd10CodeSystem",
    "condition_label",
    "condition_short_name",
    "icd10_display",
    "icd10_system",
    "is_icd10_shaped",
    "medis_disease_keyno",
]


_ICD10_SHAPE = re.compile(r"^[A-Z][0-9]{2}(\.[0-9A-Z]{1,4})?$")


def is_icd10_shaped(code: str) -> bool:
    """``True`` when ``code`` has the ICD-10 / ICD-10-CM shape: a letter, two
    digits, then an optional ``.`` and up to four characters (``I50``,
    ``E11.9``, ``O60.10X0``). A disease key or an empty string is not."""
    return bool(_ICD10_SHAPE.match(code or ""))


class Icd10CodeSystem(CodeSystem):
    """ICD-10 and ICD-10-CM: a code generalizes to its category, the code
    without its decimal part (``E11.9`` → ``E11``; spec §2.3, Issue #2470)."""

    def parents(self, code: str) -> tuple[str, ...]:
        category = code.split(".", 1)[0]
        return (category,) if category != code else ()


def icd10_system(country: str) -> str:
    """Registry key of the ICD-10 system a country emits: ``icd-10-cm`` (US),
    ``icd-10-mhlw`` (JP)."""
    return system_key_for("diagnosis", country)


def icd10_display(code: str, country: str, lang: str) -> str | None:
    """Official display of ``code`` in the country's ICD-10 system, in ``lang``
    (then English); ``None`` when the code is not registered."""
    return display(icd10_system(country), code, lang) if code else None


def condition_short_name(code: str, lang: str) -> str | None:
    """Clinical short name of a diagnosis (``COPD``, 「高血圧」) from
    ``codes/data/condition-short-name.yaml``: the most specific key that
    prefixes the code — the code itself, then the code with trailing
    characters dropped down to its 3-character category (``E11.311`` →
    ``E11.31`` → ``E11.3`` → ``E11``; Issue #3259). ``None`` when no key
    matches."""
    code = (code or "").strip()
    if not code:
        return None
    category = code.split(".")[0]
    key = code
    while len(key) > len(category):
        if name := display("condition-short-name", key, lang):
            return name
        key = key[:-1].rstrip(".")
    return display("condition-short-name", category, lang)


def condition_label(code: str, country: str, lang: str) -> str | None:
    """Name of a diagnosis in prose and in ``Condition.code.text``: the clinical
    short name, then the official display; ``None`` when neither exists.
    Narrative and the FHIR Condition use the same label (Issue #2360)."""
    return condition_short_name(code, lang) or icd10_display(code, country, lang)
