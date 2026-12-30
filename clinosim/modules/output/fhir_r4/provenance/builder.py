"""Builds the US Core ``Provenance`` resources of one patient's FHIR bundle.

A Provenance says who authored a record, when, and on behalf of which
organization. After every other resource of a patient's bundle is built and
the death and snapshot gates have run, this module walks the bundle once and
adds Provenance resources, so a Provenance can only name resources that are
in the export and only Practitioners that are on the hospital roster. It
affects only ``Provenance.ndjson`` of a US cohort (JP output is untouched).

What it decides (details in ``provenance/README.md``):

* **Author** of a resource: the Practitioner the resource itself names
  (``requester``, ``recorder``, ``performer`` ... per
  ``reference_data/provenance_authorship.yaml``). A resource with no such
  Practitioner gets no Provenance: an unknown author is left unknown, never
  invented. The facility registers the Patient, Coverage and RelatedPerson, so
  for those the author is the facility Organization.
* **Author time** (``Provenance.recorded``): a timestamp the resource already
  carries (the time the order was authored, the time a result was issued, the
  start of the encounter ...), never a new draw. It is at most the end of the
  snapshot day, and a date without a time of day is lifted to the start of the
  resource's Encounter when that Encounter starts on that day.
* **Author organization**: the Organization of the author's PractitionerRole
  (``agent.onBehalfOf``; US Core constraint ``provenance-1`` requires it when
  the author is a Practitioner). **Author role**: the PractitionerRole code
  (``agent.role``).
* **Batching**: the records one author wrote in one act (same encounter, same
  resource type, same author, same time) are the targets of one Provenance, as
  a real EHR audit trail logs one transaction. Resources with no encounter
  (patient-level records) get one Provenance each.
* **Ids** are hashes of those stable facts (``prov-`` + 12 hex), never of list
  position, so adding or dropping another record does not rename a Provenance.

Nothing here draws a random number or reads the RNG, so the output is a pure
function of the bundle (the same options give the same Provenance).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from clinosim.countries import lang_for
from clinosim.datafiles import load_validated_yaml
from clinosim.modules._shared import practitioner_name
from clinosim.modules.output.fhir_r4.demographics.practitioner import _build_practitioner_role
from clinosim.modules.output.fhir_r4.lib.common import system_coding
from clinosim.modules.output.fhir_r4.lib.fhir_time import truncate_fraction, tz_suffix_for_country
from clinosim.modules.output.fhir_r4.lib.ids import derive_opaque_id
from clinosim.modules.output.fhir_r4.lib.profile_meta import profile_meta
from clinosim.next_change import report
from clinosim.timeutil import parse_iso_date, parse_iso_datetime

__all__ = ["build_provenance_resources"]

_AUTHORSHIP_YAML = Path(__file__).resolve().parents[1] / "reference_data" / "provenance_authorship.yaml"
_PARTICIPANT_TYPE_SYSTEM = "hl7-provenance-participant-type"
_TZ_TAIL = re.compile(r"(Z|[+-]\d{2}:\d{2})$")


class _TypeAuthorship(BaseModel):
    """Where one resource type records its author and its authoring time."""

    model_config = ConfigDict(extra="forbid")

    author: list[str]
    recorded: list[str]
    batch_by_encounter: bool


class _AuthorshipTable(BaseModel):
    """Shape of ``reference_data/provenance_authorship.yaml``."""

    model_config = ConfigDict(extra="forbid")

    facility_organization: str
    authorship: dict[str, _TypeAuthorship]
    organization_authored: list[str]


@cache
def _load_authorship() -> _AuthorshipTable:
    """The authorship table, shape-checked once at first use."""
    return _AuthorshipTable.model_validate(load_validated_yaml(_AUTHORSHIP_YAML, _AuthorshipTable))


def _walk(node: Any, path: str) -> Iterator[Any]:
    """Every value at the dotted ``path`` of ``node``; a list on the way is
    walked element by element."""
    parts = path.split(".")

    def go(cur: Any, rest: list[str]) -> Iterator[Any]:
        if isinstance(cur, list):
            for item in cur:
                yield from go(item, rest)
            return
        if not rest:
            if cur not in (None, "", {}):
                yield cur
            return
        if isinstance(cur, dict) and rest[0] in cur:
            yield from go(cur[rest[0]], rest[1:])

    yield from go(node, parts)


def _author_staff_id(resource: dict, paths: list[str]) -> str:
    """Staff id of the first Practitioner reference at the ordered ``paths``
    (``""`` when the resource names none)."""
    for path in paths:
        for value in _walk(resource, path):
            ref = value.get("reference") if isinstance(value, dict) else None
            if isinstance(ref, str) and ref.startswith("Practitioner/"):
                return ref[len("Practitioner/") :]
    return ""


def _instant(value: Any, tz: str) -> str:
    """``value`` as a full ``YYYY-MM-DDTHH:MM:SS<tz>`` instant (``""`` if it is
    no timestamp). A date gets midnight, a time without a zone gets ``tz``."""
    if not isinstance(value, str) or parse_iso_date(value) is None:
        return ""
    if "T" not in value and " " not in value:
        value = f"{value}T00:00:00"
    value = truncate_fraction(value.replace(" ", "T", 1))
    if not _TZ_TAIL.search(value):
        value += tz
    if value.count(":") < 2 and not value.endswith("Z"):
        return ""
    return value if parse_iso_datetime(value) is not None else ""


def _recorded(
    resource: dict, paths: list[str], tz: str, ceiling: datetime | None, enc_start: str, patient_key: str = ""
) -> str:
    """The author time of ``resource``: the first candidate at ``paths`` that is
    not after ``ceiling``; a date-only candidate is lifted to ``enc_start`` when
    that encounter starts on the same day (``""`` when no candidate fits)."""
    for path in paths:
        for raw in _walk(resource, path):
            instant = _instant(raw, tz)
            if not instant:
                continue
            if isinstance(raw, str) and "T" not in raw and enc_start and enc_start.startswith(raw):
                instant = enc_start
            moment = parse_iso_datetime(instant)
            if moment is not None and (ceiling is None or moment <= ceiling):
                return instant
            if moment is not None:
                report(patient_key, moment)  # this time is recorded once the end date reaches it
    return ""


def _practitioner_reference(staff_id: str, roster_map: dict[str, dict]) -> dict[str, str]:
    """Reference to Practitioner ``staff_id`` named like every other reference
    to that Practitioner in the export (the roster name as ``display``)."""
    reference = {"reference": f"Practitioner/{staff_id}"}
    name = practitioner_name(staff_id, roster_map)
    if name:
        reference["display"] = name
    return reference


def _author_agent(staff_id: str, roster_map: dict[str, dict], country: str, cache_: dict[str, Any]) -> dict | None:
    """The ``author`` agent of Practitioner ``staff_id`` (role + organization),
    ``None`` when the roster does not know the staff member (no organization
    could be named, which ``provenance-1`` requires)."""
    if staff_id not in cache_:
        role = _build_practitioner_role(staff_id, roster_map, country)
        agent: dict[str, Any] | None = None
        if role and role.get("organization"):
            agent = {
                "type": {"coding": [system_coding(_PARTICIPANT_TYPE_SYSTEM, "author", lang_for(country))]},
                "who": _practitioner_reference(staff_id, roster_map),
                "onBehalfOf": {"reference": role["organization"]["reference"]},
            }
            if role.get("code"):
                agent["role"] = role["code"]
        cache_[staff_id] = agent
    found = cache_[staff_id]
    return dict(found) if found else None


def _target_ref(resource: dict) -> str:
    return f"{resource['resourceType']}/{resource['id']}"


def _provenance(
    key: str, targets: list[str], recorded: str, author: dict, transmitter_ref: str, country: str
) -> dict[str, Any]:
    """One Provenance resource: the ``author`` agent and the facility as ``transmitter``."""
    lang = lang_for(country)
    return {
        "resourceType": "Provenance",
        "id": derive_opaque_id("prov-", key),
        **profile_meta("Provenance", country, "us_core"),
        "target": [{"reference": ref} for ref in sorted(targets)],
        "recorded": recorded,
        "agent": [
            author,
            {
                "type": {"coding": [system_coding(_PARTICIPANT_TYPE_SYSTEM, "transmitter", lang)]},
                "who": {"reference": transmitter_ref},
            },
        ],
    }


def build_provenance_resources(
    entries: list[dict],
    *,
    country: str,
    roster_map: dict[str, dict],
    snapshot_date: str | None,
    first_contact: str | None = None,
    patient_key: str = "",
) -> list[dict]:
    """The Provenance resources of one patient's bundle.

    Args:
        entries: the bundle entries (``{"resource": ...}``) after all builders
            and gates; not modified.
        country: ``"US"`` (the caller applies this only where the country
            profile uses US Core).
        roster_map: staff id -> roster row; gives each author's organization and role.
        snapshot_date: ``YYYY-MM-DD`` end of the data; no Provenance is recorded
            after the end of that day. ``None`` sets no ceiling.
        first_contact: the patient's first Encounter start; the author time of
            the records the facility itself registers (Patient, Coverage,
            RelatedPerson). Those get no Provenance when it is unknown.
        patient_key: the patient's CIF id, under which a time after the end date is reported as a next change.

    Returns:
        Provenance resources, one per authoring act, sorted by id.
    """
    table = _load_authorship()
    tz = tz_suffix_for_country(country)
    ceiling = parse_iso_datetime(f"{snapshot_date}T23:59:59{tz}") if snapshot_date else None
    resources = [e["resource"] for e in entries if isinstance(e, dict) and isinstance(e.get("resource"), dict)]
    encounter_start = {
        r["id"]: _instant((r.get("period") or {}).get("start"), tz)
        for r in resources
        if r.get("resourceType") == "Encounter" and r.get("id")
    }
    facility_ref = table.facility_organization
    registered_at = _instant(first_contact, tz) if first_contact else ""
    agent_cache: dict[str, Any] = {}
    batches: dict[str, tuple[list[str], str, dict]] = {}
    for resource in resources:
        rtype, rid = resource.get("resourceType", ""), resource.get("id", "")
        if not rid:
            continue
        if rtype in table.organization_authored:
            if registered_at:
                author = {
                    "type": {"coding": [system_coding(_PARTICIPANT_TYPE_SYSTEM, "author", lang_for(country))]},
                    "who": {"reference": facility_ref},
                }
                batches[f"{rtype}|{rid}"] = ([_target_ref(resource)], registered_at, author)
            continue
        rule = table.authorship.get(rtype)
        if rule is None:
            continue
        staff_id = _author_staff_id(resource, rule.author)
        if not staff_id:
            continue
        author = _author_agent(staff_id, roster_map, country, agent_cache) or {}
        if not author:
            continue
        enc_ref = (resource.get("encounter") or {}).get("reference", "") or (
            f"Encounter/{rid}" if rtype == "Encounter" else ""
        )
        enc_id = enc_ref[len("Encounter/") :] if enc_ref.startswith("Encounter/") else ""
        recorded = _recorded(resource, rule.recorded, tz, ceiling, encounter_start.get(enc_id, ""), patient_key)
        if not recorded:
            continue
        # Records of one encounter written by one author at one time are one act
        # (types a bundle emits once per encounter). A record the export
        # re-emits in every encounter bundle of the patient but writes once, from
        # the first bundle (problem-list Condition, allergy, immunization), is
        # keyed by the record alone: the later bundles' Provenance then carry the
        # same id and are dropped with it instead of piling up beside it.
        key = (
            f"{enc_ref}|{rtype}|Practitioner/{staff_id}|{recorded}"
            if enc_ref and rule.batch_by_encounter
            else f"{rtype}|{rid}"
        )
        if key in batches:
            batches[key][0].append(_target_ref(resource))
        else:
            batches[key] = ([_target_ref(resource)], recorded, author)
    return [
        _provenance(key, targets, recorded, author, facility_ref, country)
        for key, (targets, recorded, author) in sorted(batches.items(), key=lambda kv: derive_opaque_id("prov-", kv[0]))
    ]
