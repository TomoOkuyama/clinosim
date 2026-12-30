"""Builds opaque, deterministic ids for FHIR `Resource.id`: a short id derived from a compound key, with the compound
key kept as a FHIR Identifier.

FHIR defines the id as an opaque reference limited to 64 characters. Encoding structure (parent references,
subsystem tags) in the id made the limit a data-model constraint and forced consumers to parse ids, so the structure
is kept in dedicated fields and Identifiers instead.

FHIR R4 defines Resource.id as an opaque logical identifier for referencing.
Historically clinosim encoded structural metadata (parent references, subsystem
tags, intent flags) directly in id strings as compound keys — see Issue #349
for the motivating example. That pattern (a) turned FHIR R4's 64-char
Resource.id limit into a semantic constraint on the data model (PR #348
tactical fix) and (b) forced downstream consumers to string-parse ids instead
of reading dedicated FHIR fields.

This module provides the foundation helpers that later PRs will use to
refactor id-build sites:

* :func:`derive_opaque_id` — deterministic short id derived from a compound key
* :func:`wrap_as_identifier` — round-trip preservation of the compound key as
  a FHIR ``Identifier`` entry
* :func:`structural_key_system` — canonical ``Identifier.system`` URI builder

Determinism (same ``structural_key`` → same opaque id) is essential for
byte-diff reproducibility and cross-run resource resolution. SHA-256 truncation
preserves this while giving a fixed-length output.

Length rationale
----------------
Default hash length = 12 hex chars = 48 bits of entropy. Birthday-collision
threshold ≈ √(2 · 2⁴⁸ · ln 2) ≈ 19.7 M resources of the same kind before 50 %
chance of a single collision. Even at p = 100 000 patients with ~500 M total
resources, per-kind counts stay well below this threshold in realistic
clinosim runs. Callers whose expected per-kind resource count approaches
that threshold should raise ``hash_len`` to 16 (64 bits, threshold ≈ 5·10⁹).

Composed length: a short lowercase prefix such as ``"mr-"`` (3 chars) plus the
default 12-hex digest gives a 15-char Resource.id — well under FHIR R4's
64-char limit and close to Issue #349's aspirational ≤ 16-char target.

Background: see Issue #349 for the discussion behind this module.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from datetime import date, datetime
from typing import Any

from clinosim.modules._shared import get_attr_or_key, sanitize_id_token

CLINOSIM_IDENTIFIER_SYSTEM_PREFIX = "urn:clinosim:identifier:"
"""Base URI for clinosim-authored FHIR ``Identifier.system`` values.

Concrete identifier systems concatenate a kebab-case kind suffix, e.g.
``urn:clinosim:identifier:medication-request-key``. Aligns with the existing
clinosim URI convention (``urn:clinosim:staff``,
``urn:clinosim:identifier:hai-event-id``).
"""


def structural_key_system(kind: str) -> str:
    """Return the canonical ``Identifier.system`` URI for a structural-key kind.

    Args:
        kind: kebab-case slug describing the structural key's domain, e.g.
            ``"medication-request-key"``, ``"regimen-key"``,
            ``"observation-key"``. Must be non-empty and non-whitespace.

    Returns:
        ``{CLINOSIM_IDENTIFIER_SYSTEM_PREFIX}{kind}``.

    Raises:
        ValueError: if ``kind`` is empty or whitespace only.
    """
    if not kind or not kind.strip():
        raise ValueError("structural_key_system kind must be non-empty")
    return f"{CLINOSIM_IDENTIFIER_SYSTEM_PREFIX}{kind}"


def derive_opaque_id(prefix: str, structural_key: str, hash_len: int = 12) -> str:
    """Return a deterministic opaque FHIR Resource.id for ``structural_key``.

    Format: ``{prefix}{sha256(structural_key).hexdigest()[:hash_len]}``.

    Determinism is by construction — the same ``(prefix, structural_key,
    hash_len)`` triple always yields the same id, so byte-diff reproducibility
    and cross-run resource resolution are preserved.

    Args:
        prefix: short lowercase alphanumeric + hyphen prefix (typically 2-4
            chars + trailing hyphen, e.g. ``"mr-"``, ``"obs-"``, ``"cnd-"``).
            Callers must include the trailing separator if desired — no
            automatic hyphen is inserted. Must be non-empty.
        structural_key: the compound key that fully identifies the resource
            within its kind (e.g.
            ``"abx-hai-ENC-POP-000905-266868769799-vap-0-cft"``). Callers
            preserve this as an ``Identifier`` via :func:`wrap_as_identifier`.
            Must be non-empty.
        hash_len: number of leading hex chars from ``sha256(structural_key)``
            to retain. Default 12 (48 bits of entropy). Range [4, 64].

    Returns:
        Opaque id string. Length = ``len(prefix) + hash_len``.

    Raises:
        ValueError: if ``prefix`` or ``structural_key`` is empty, or
            ``hash_len`` is outside ``[4, 64]``.
    """
    if not prefix:
        raise ValueError("derive_opaque_id prefix must be non-empty")
    if not structural_key:
        raise ValueError("derive_opaque_id structural_key must be non-empty")
    if not 4 <= hash_len <= 64:
        raise ValueError(f"derive_opaque_id hash_len must be in [4, 64], got {hash_len}")
    digest = hashlib.sha256(structural_key.encode("utf-8")).hexdigest()
    return f"{prefix}{digest[:hash_len]}"


def wrap_as_identifier(structural_key: str, system: str) -> dict[str, str]:
    """Return a FHIR ``Identifier`` dict that round-trips ``structural_key``.

    Intended for appending to a Resource's ``identifier[]`` so that consumers
    can recover the original compound key from any resource whose ``.id`` has
    been made opaque by :func:`derive_opaque_id`.

    Args:
        structural_key: the same compound key passed to
            :func:`derive_opaque_id`. Must be non-empty.
        system: an ``Identifier.system`` URI. Use
            :func:`structural_key_system` to construct the canonical clinosim
            URI for a given kind. Must be non-empty.

    Returns:
        FHIR R4 ``Identifier`` dict:
        ``{"system": <system>, "value": <structural_key>}``.

    Raises:
        ValueError: if either argument is empty.
    """
    if not structural_key:
        raise ValueError("wrap_as_identifier structural_key must be non-empty")
    if not system:
        raise ValueError("wrap_as_identifier system must be non-empty")
    return {"system": system, "value": structural_key}


def vital_sign_structural_key(vs: Any, scope_id: str, index: int, suffix: str, *, occurrence: int = 0) -> str:
    """Structural key of one Observation derived from a vital-sign set (Issue #4347).

    The single place that shapes the key of the vital-sign, blood-pressure,
    consciousness, oxygen, pain, NEWS2 and GCS Observations. Shape:
    ``{scope}-{timestamp}-{suffix}`` with ``scope`` the encounter id (the
    patient id when the set has none), ``timestamp`` the set's measurement time
    as ``YYYYMMDDTHHMMSS`` and ``suffix`` the field token. A set stamped with
    the same time as another of the same scope is told apart by its
    ``data_source`` (when not ``manual``) and then by ``occurrence`` (its rank
    among the sets identical in scope, time and source, from
    :func:`vital_set_occurrences`); neither depends on the set's position among
    other sets. Only a set without a timestamp (synthetic fixtures) falls back
    to ``index``.
    """
    raw = get_attr_or_key(vs, "recorded_datetime", None)
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw)
        except ValueError:
            raw = None
    stamp = raw.strftime("%Y%m%dT%H%M%S") if isinstance(raw, datetime) else f"idx{index:04d}"
    key = f"{scope_id}-{stamp}"
    source = str(get_attr_or_key(vs, "data_source", "") or "")
    if source and source != "manual":
        key += f"-{sanitize_id_token(source)}"
    if occurrence:
        key += f"-n{occurrence}"
    return f"{key}-{suffix}"


def vital_set_occurrences(vital_signs: Sequence[Any], scope_of: Callable[[Any], str]) -> list[int]:
    """Rank of each vital-sign set among the sets identical in scope, time and source.

    ``scope_of(vs)`` is the scope id :func:`vital_sign_structural_key` is called
    with. The first of such twins has rank 0 (and no key suffix), the next 1, ...
    """
    seen: dict[tuple[str, str, str], int] = {}
    ranks: list[int] = []
    for vs in vital_signs:
        twin = (
            scope_of(vs),
            str(get_attr_or_key(vs, "recorded_datetime", "")),
            str(get_attr_or_key(vs, "data_source", "")),
        )
        ranks.append(seen.get(twin, 0))
        seen[twin] = ranks[-1] + 1
    return ranks


def _mar_scheduled_stamp(mar: Any) -> str:
    """The administration's scheduled time as ``YYYYMMDDTHHMMSS`` ("" when it has none)."""
    raw = get_attr_or_key(mar, "scheduled_datetime", None)
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw)
        except ValueError:
            raw = None
    return raw.strftime("%Y%m%dT%H%M%S") if isinstance(raw, datetime) else ""


def medication_administration_structural_key(mar: Any, scope_id: str, index: int, *, occurrence: int = 0) -> str:
    """Structural key of one MedicationAdministration (Issue #4390).

    Shape: ``{scope}-{order_id}-{scheduled time as YYYYMMDDTHHMMSS}`` with
    ``scope`` the encounter id (the patient id when there is none), plus ``-n{occurrence}``
    for the second and later administrations identical in order and scheduled time
    (``occurrence`` is the rank from :func:`medication_administration_occurrences`;
    it does not depend on the position among other administrations). Only an
    administration without an order id or without a scheduled time (synthetic
    fixtures) falls back to ``index``.
    """
    order_id = str(get_attr_or_key(mar, "order_id", "") or "")
    stamp = _mar_scheduled_stamp(mar)
    if not order_id or not stamp:
        return f"{scope_id}-{index:05d}"
    key = f"{scope_id}-{order_id}-{stamp}"
    return f"{key}-n{occurrence}" if occurrence else key


def medication_administration_occurrences(mars: Sequence[Any]) -> list[int]:
    """Rank of each administration among those identical in order id and scheduled time.

    The first of such twins has rank 0 (and no key suffix), the next 1, ...
    """
    seen: dict[tuple[str, str], int] = {}
    ranks: list[int] = []
    for mar in mars:
        twin = (str(get_attr_or_key(mar, "order_id", "") or ""), _mar_scheduled_stamp(mar))
        ranks.append(seen.get(twin, 0))
        seen[twin] = ranks[-1] + 1
    return ranks


def _record_day(record: Any) -> str:
    """The record's ``date`` as ``YYYYMMDD`` (empty when it has none)."""
    raw = get_attr_or_key(record, "date", None)
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw)
        except ValueError:
            raw = None
    return raw.strftime("%Y%m%d") if isinstance(raw, date) else ""


def dated_record_structural_key(record: Any, scope_id: str, index: int, measure: str, *, occurrence: int = 0) -> str:
    """Structural key of one Observation derived from a dated record (Issue #4389).

    The single place that shapes the key of the Braden, Morse, Barthel, fluid
    intake, urine output and fluid output Observations. Shape:
    ``{scope}-{date}-{measure}`` with ``scope`` the encounter id (the patient id
    when there is none), ``date`` the record's ``date`` as ``YYYYMMDD`` and
    ``measure`` the family token. A record dated like another of the same list
    is told apart by ``occurrence`` (its rank among the records identical in
    scope and date, from :func:`dated_record_occurrences`), not by its list
    position. Only a record without a date (synthetic fixtures) falls back to
    ``index``.
    """
    key = f"{scope_id}-{_record_day(record) or f'idx{index:04d}'}"
    if occurrence:
        key += f"-n{occurrence}"
    return f"{key}-{measure}"


def dated_record_occurrences(records: Sequence[Any], scope_id: str) -> list[int]:
    """Rank of each record among the records of one list identical in scope and date.

    The first of such twins has rank 0 (and no key suffix), the next 1, ...
    """
    seen: dict[tuple[str, str], int] = {}
    ranks: list[int] = []
    for rec in records:
        twin = (scope_id, _record_day(rec))
        ranks.append(seen.get(twin, 0))
        seen[twin] = ranks[-1] + 1
    return ranks


def _stamp_of(raw: Any, fmt: str) -> str:
    """``raw`` (a date, a datetime or an ISO string) formatted with ``fmt`` ("" when it is none of these)."""
    if isinstance(raw, str):
        try:
            raw = datetime.fromisoformat(raw)
        except ValueError:
            return ""
    return raw.strftime(fmt) if isinstance(raw, date) else ""


def _ranks(twins: Sequence[tuple[str, ...]]) -> list[int]:
    seen: dict[tuple[str, ...], int] = {}
    ranks: list[int] = []
    for twin in twins:
        ranks.append(seen.get(twin, 0))
        seen[twin] = ranks[-1] + 1
    return ranks


def _immunization_twin(imm: Any) -> tuple[str, ...]:
    return (
        sanitize_id_token(str(get_attr_or_key(imm, "vaccine_cvx", "") or "")),
        _stamp_of(get_attr_or_key(imm, "occurrence_date", None), "%Y%m%d"),
    )


def immunization_structural_key(imm: Any, patient_id: str, index: int, *, occurrence: int = 0) -> str:
    """Structural key of one Immunization (Issue #4391).

    Shape: ``{patient id}-{vaccine code}-{occurrence date as YYYYMMDD}``, plus ``-n{occurrence}`` for
    the second and later immunizations identical in vaccine and date (``occurrence`` is the rank from
    :func:`immunization_occurrences`, not the position among other immunizations). Only an immunization
    without a vaccine code or a date (synthetic fixtures) falls back to ``index``.
    """
    cvx, stamp = _immunization_twin(imm)
    if not cvx or not stamp:
        return f"{patient_id}-{index}"
    key = f"{patient_id}-{cvx}-{stamp}"
    return f"{key}-n{occurrence}" if occurrence else key


def immunization_occurrences(immunizations: Sequence[Any]) -> list[int]:
    """Rank of each immunization among those identical in vaccine code and date (first = 0)."""
    return _ranks([_immunization_twin(i) for i in immunizations])


def _culture_twin(mb: Any) -> tuple[str, ...]:
    return (
        sanitize_id_token(str(get_attr_or_key(mb, "specimen", "") or "")),
        _stamp_of(get_attr_or_key(mb, "collected_datetime", None), "%Y%m%dT%H%M%S"),
    )


def culture_structural_key(mb: Any, scope_id: str, index: int, *, occurrence: int = 0) -> str:
    """Structural key of one microbiology culture (Issue #4391).

    Shape: ``{scope}-{specimen}-{collection time as YYYYMMDDTHHMMSS}`` with ``scope`` the culture's
    encounter id (the patient id when there is none), plus ``-n{occurrence}`` for the second and later
    cultures identical in specimen and collection time (``occurrence`` is the rank from
    :func:`culture_occurrences`). The culture Specimen, organism Observation, susceptibility
    Observations and DiagnosticReport all derive from this key. Only a culture without a specimen or
    a collection time falls back to ``index``.
    """
    specimen, stamp = _culture_twin(mb)
    if not specimen or not stamp:
        return f"{scope_id}-{index}"
    key = f"{scope_id}-{specimen}-{stamp}"
    return f"{key}-n{occurrence}" if occurrence else key


def culture_occurrences(cultures: Sequence[Any]) -> list[int]:
    """Rank of each culture among those identical in encounter, specimen and collection time (first = 0)."""
    return _ranks([(str(get_attr_or_key(c, "encounter_id", "") or ""), *_culture_twin(c)) for c in cultures])


def susceptibility_structural_key(culture_key: str, sus: Any, index: int, *, occurrence: int = 0) -> str:
    """Structural key of one susceptibility result: its culture's key plus the antibiotic (Issue #4391).

    ``occurrence`` ranks repeats of one antibiotic within the culture; a result without an antibiotic
    code falls back to ``index``.
    """
    abx = sanitize_id_token(str(get_attr_or_key(sus, "antibiotic_loinc", "") or ""))
    if not abx:
        return f"{culture_key}-{index}"
    key = f"{culture_key}-{abx}"
    return f"{key}-n{occurrence}" if occurrence else key


def susceptibility_occurrences(susceptibilities: Sequence[Any]) -> list[int]:
    """Rank of each susceptibility result among those of the same antibiotic in one culture (first = 0)."""
    return _ranks([(str(get_attr_or_key(s, "antibiotic_loinc", "") or ""),) for s in susceptibilities])
