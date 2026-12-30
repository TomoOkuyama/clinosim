"""Add a short generated narrative (``Resource.text``) to a FHIR resource that has none.

The FHIR R4 rule dom-6 (a best-practice warning, "A resource should have
narrative for robust management") fires on every DomainResource without a
``text`` element. This module gives such a resource a one-line summary, so a
reader who sees only the rendered text still learns what the resource is:
its type, its main code or name, whom it is about, one date and its status.

Affects the generated FHIR output only: each resource without ``text`` gains
``text: {status: "generated", div: "<div xmlns=...>...</div>"}``. A resource
that already carries ``text`` (CarePlan, Goal, documents, ...) is never
changed. The summary is built from fields the resource already holds, with
no randomness, so the same resource always gets the same narrative.

The summary is in English because it is made of FHIR element names and the
codes' own displays; which countries receive it is decided by the caller.
"""

from __future__ import annotations

import html
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from clinosim.datafiles import load_validated_yaml

_COUNTRIES_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "generated_narrative.yaml"


class _NarrativeCountries(BaseModel):
    """Shape of ``reference_data/generated_narrative.yaml``."""

    model_config = ConfigDict(extra="forbid")

    countries: list[str]


@cache
def load_narrative_countries() -> frozenset[str]:
    """Upper-case codes of the countries whose resources get a generated narrative."""
    table = _NarrativeCountries.model_validate(load_validated_yaml(_COUNTRIES_YAML, _NarrativeCountries))
    return frozenset(c.upper() for c in table.countries)


# The XHTML namespace FHIR requires on the root div of Narrative.div (FHIR R4 narrative page).
XHTML_NAMESPACE = "http://www.w3.org/1999/xhtml"

# Resource types that are not DomainResources: they carry no ``text`` element.
_NOT_DOMAIN_RESOURCES = frozenset({"Bundle", "Binary", "Parameters"})

# Elements that name what the resource is about, in the order they are tried.
_CODE_ELEMENTS = ("code", "vaccineCode", "medicationCodeableConcept", "type", "category", "serviceType")

# Elements that hold the resource's reference to its patient, in the order they are tried.
_SUBJECT_ELEMENTS = ("subject", "patient", "beneficiary", "individual")

# Elements that hold the resource's main date, in the order they are tried (FHIR date or dateTime strings).
_DATE_ELEMENTS = (
    "effectiveDateTime",
    "issued",
    "authoredOn",
    "onsetDateTime",
    "occurrenceDateTime",
    "performedDateTime",
    "recordedDate",
    "created",
    "date",
    "birthDate",
)

# Elements that hold a Period whose start is the main date when no single date exists.
_PERIOD_ELEMENTS = ("period", "effectivePeriod", "performedPeriod")


def _concept_label(value: Any) -> str:
    """Text of a CodeableConcept (or the first of a list of them): its ``text``, else a display, else a code."""
    if isinstance(value, list):
        value = value[0] if value else None
    if not isinstance(value, dict):
        return ""
    if value.get("text"):
        return str(value["text"])
    for coding in value.get("coding") or []:
        if isinstance(coding, dict) and (coding.get("display") or coding.get("code")):
            return str(coding.get("display") or coding.get("code"))
    return ""


def _name_label(resource: dict) -> str:
    """Display name of a person (HumanName list) or an organisation / location / device (a string name)."""
    name = resource.get("name")
    if isinstance(name, str):
        return name
    if isinstance(name, list) and name and isinstance(name[0], dict):
        first = name[0]
        if first.get("text"):
            return str(first["text"])
        parts = [*(first.get("given") or []), first.get("family") or ""]
        return " ".join(str(p) for p in parts if p)
    device_names = resource.get("deviceName")
    if isinstance(device_names, list) and device_names and isinstance(device_names[0], dict):
        return str(device_names[0].get("name") or "")
    return ""


def _subject_ref(resource: dict) -> str:
    for element in _SUBJECT_ELEMENTS:
        ref = resource.get(element)
        if isinstance(ref, dict) and ref.get("reference"):
            return str(ref["reference"])
    return ""


def _main_date(resource: dict) -> str:
    for element in _DATE_ELEMENTS:
        if isinstance(resource.get(element), str) and resource[element]:
            return str(resource[element])
    for element in _PERIOD_ELEMENTS:
        period = resource.get(element)
        if isinstance(period, dict) and period.get("start"):
            return str(period["start"])
    return ""


def narrative_summary(resource: dict) -> str:
    """One-line plain-text summary of a resource: type, name or code, subject, date, status.

    Each part is left out when the resource does not hold it, so the summary is
    never padded with a made-up value.
    """
    label = _name_label(resource)
    if not label:
        for element in _CODE_ELEMENTS:
            label = _concept_label(resource.get(element))
            if label:
                break
    parts = [str(resource.get("resourceType", ""))]
    if label:
        parts.append(label)
    subject = _subject_ref(resource)
    if subject:
        parts.append(f"subject {subject}")
    date = _main_date(resource)
    if date:
        parts.append(date)
    status = resource.get("status")
    if isinstance(status, str) and status:
        parts.append(f"status {status}")
    return "; ".join(parts)


def add_generated_narrative(resource: dict) -> bool:
    """Give ``resource`` a generated ``text`` when it has none; return True when it was added.

    The div is one escaped paragraph in the XHTML namespace, the form the FHIR
    narrative rules (txt-1, txt-2) require. An existing ``text`` is never replaced.
    """
    if resource.get("text") or resource.get("resourceType") in _NOT_DOMAIN_RESOURCES:
        return False
    summary = html.escape(narrative_summary(resource), quote=True)
    resource["text"] = {"status": "generated", "div": f'<div xmlns="{XHTML_NAMESPACE}"><p>{summary}</p></div>'}
    return True
