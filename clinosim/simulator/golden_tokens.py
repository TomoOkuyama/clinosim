"""Keeps the owners' names out of the reference narratives (goldens) that are stored in the repository.

The Japanese ICD-10 names (the Ministry's table), the WHO ICD-10 titles and the procedure master names are the owners'
text; the owners' files reach a user only through ``clinosim terminology fetch``. A golden that stored such a name would
put it in the repository, the source archive and the documentation site. So a golden stores the name's *system and
code* instead (``{icd-10-mhlw:J18.9}``), and the same step is applied to freshly generated output before it is compared
with the golden: a change of the code, or of where the name appears, still shows up as a difference.

Which names are owner text is decided from the user's fetched files, read at run time (this module holds no text):
every name of those three tables that is long enough (``reference_data/owner_text_policy.yaml``; a short name is an
ordinary word) and does not also appear in a bundled file that its owner allows to redistribute (the CDC ICD-10-CM
descriptions and the price list of the Ministry of Health, Labour and Welfare). Rules and the guard test:
``docs/design-guides/fetched-terminology-spec.md``, section 8.
"""

from __future__ import annotations

import json
from collections import defaultdict
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from clinosim.codes import fetched, icd10_text, mhlw_price_list, snomed_gps, ssk, upstream
from clinosim.codes import sources as _sources
from clinosim.datafiles import load_validated_yaml

__all__ = [
    "SOURCES",
    "bundled_texts",
    "is_inside_bundled_text",
    "is_long_enough",
    "normalize",
    "ordinary_terms",
    "owner_text_sets",
    "owner_tokens",
]

_POLICY = Path(__file__).resolve().parent / "reference_data" / "owner_text_policy.yaml"

#: ``(token system, source id)`` in priority order: a text that two tables both hold is tokenised as the first one.
SOURCES: tuple[tuple[str, str], ...] = (
    ("icd-10-mhlw", icd10_text.MHLW_SOURCE),
    ("icd-10", icd10_text.WHO_SOURCE),
    ("ssk", ssk.SOURCE),
)


class OwnerTextPolicy(BaseModel):
    """Shape of ``reference_data/owner_text_policy.yaml``: the two minimum lengths and the ordinary terms."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_length_japanese: int = Field(ge=1)
    min_length_english: int = Field(ge=1)
    ordinary_terms: list[str]


@cache
def _load_policy() -> OwnerTextPolicy:
    """The policy file (``reference_data/owner_text_policy.yaml``), read once and checked against its model."""
    return OwnerTextPolicy.model_validate(load_validated_yaml(_POLICY, OwnerTextPolicy))


def is_long_enough(text: str) -> bool:
    """True when ``text`` is long enough to count as an owner's name rather than an ordinary word: the policy's
    minimum length, one for Japanese (any non-ASCII character) and one for English."""
    policy = _load_policy()
    japanese = not text.isascii()
    return len(text) >= (policy.min_length_japanese if japanese else policy.min_length_english)


@cache
def ordinary_terms() -> frozenset[str]:
    """The plain textbook terms the policy lists: long enough to be counted, but not an owner's text."""
    return frozenset(_load_policy().ordinary_terms)


@cache
def bundled_texts() -> frozenset[str]:
    """Texts that clinosim bundles from files whose owners allow redistribution (CDC ICD-10-CM long descriptions, the
    SNOMED CT Global Patient Set preferred terms of the concepts clinosim uses, and the Ministry's price list product
    names): such a text is never an owner text to remove."""
    texts = {r["LongDescription"].strip() for r in upstream.table("icd10cm").values() if r.get("LongDescription")}
    texts |= {d["en"].strip() for d in snomed_gps.gps_displays().values() if d.get("en")}
    for name in mhlw_price_list.files():
        rows = upstream.table(mhlw_price_list.SOURCE, file=name)
        texts |= {r[mhlw_price_list.NAME_COLUMN].strip() for r in rows.values() if r.get(mhlw_price_list.NAME_COLUMN)}
    return frozenset(texts)


def _rows(source_id: str) -> dict[str, str]:
    """``{code or row id: name}`` of one owner's file, as it is installed."""
    if source_id == icd10_text.MHLW_SOURCE:
        column = str(upstream.manifest_entry(source_id).text_column)
        return {k: r[column].strip() for k, r in upstream.table(source_id).items() if r.get(column)}
    if source_id == icd10_text.WHO_SOURCE:
        path = fetched.content_dir(source_id, icd10_text.WHO_PACKAGE) / icd10_text.WHO_FILE
        concepts = json.loads(path.read_text(encoding="utf-8")).get("concept") or []
        return {str(c["code"]): str(c["display"]).strip() for c in concepts if c.get("display")}
    return {k: r["name"].strip() for k, r in upstream.table(source_id).items() if r.get("name", "").strip()}


def _missing() -> list[str]:
    """Ids of the three owner sources that are not in the terminology cache."""
    return [sid for _, sid in SOURCES if not fetched.is_installed(_sources.source(sid))]


@cache
def owner_text_sets() -> dict[str, dict[str, str]]:
    """``{token system: {name: code}}`` of the owner names that must not be stored: long enough, and not also in a
    bundled redistributable file. When one name belongs to several codes the smallest code is kept. Raises
    :class:`clinosim.codes.fetched.FetchedContentMissingError` when an owner's file is not installed."""
    missing = _missing()
    if missing:
        fetched.content_dir(missing[0], icd10_text.WHO_PACKAGE if missing[0] == icd10_text.WHO_SOURCE else None)
    allowed = bundled_texts()
    ordinary = ordinary_terms()
    found: dict[str, dict[str, str]] = {}
    for system, source_id in SOURCES:
        names: dict[str, str] = {}
        for code, name in sorted(_rows(source_id).items()):
            if is_long_enough(name) and name not in allowed and name not in ordinary and name not in names:
                names[name] = code
        found[system] = names
    return found


@cache
def owner_tokens() -> dict[str, str]:
    """``{name: token}`` over the three owners (the first of :data:`SOURCES` wins a shared name)."""
    tokens: dict[str, str] = {}
    for system, names in owner_text_sets().items():
        for name, code in names.items():
            tokens.setdefault(name, "{" + f"{system}:{code}" + "}")
    return tokens


@cache
def _index() -> dict[str, list[str]]:
    """The names by their first two characters, longest first, so the longest name at a position wins."""
    buckets: dict[str, list[str]] = defaultdict(list)
    for name in owner_tokens():
        buckets[name[:2]].append(name)
    return {key: sorted(names, key=len, reverse=True) for key, names in buckets.items()}


@cache
def _containing(name: str) -> tuple[str, ...]:
    """The bundled texts that contain ``name`` (looked up only for a name that was found in a text)."""
    return tuple(t for t in bundled_texts() if name in t)


def is_inside_bundled_text(text: str, at: int, name: str) -> bool:
    """True when the ``name`` found in ``text`` at ``at`` lies inside a longer bundled text that ``text`` holds there:
    the match is that bundled text, not an owner's text."""
    for bundled in _containing(name):
        start = bundled.find(name)
        while start != -1:
            if text.startswith(bundled, at - start):
                return True
            start = bundled.find(name, start + 1)
    return False


def _tokenise(text: str) -> str:
    """``text`` with each owner name replaced by its token (left to right, longest name first; a name inside a longer
    bundled text stays)."""
    index = _index()
    tokens = owner_tokens()
    out: list[str] = []
    start = at = 0
    while at < len(text):
        for name in index.get(text[at : at + 2], ()):
            if text.startswith(name, at) and not is_inside_bundled_text(text, at, name):
                out += (text[start:at], tokens[name])
                at += len(name)
                start = at
                break
        else:
            at += 1
    out.append(text[start:])
    return "".join(out)


def normalize(value: Any) -> Any:
    """``value`` (a parsed JSON document) with every owner name in its strings replaced by ``{system:code}``. Applied
    when a golden is written and to the generated output before it is compared with a golden."""
    if isinstance(value, str):
        return _tokenise(value)
    if isinstance(value, list):
        return [normalize(v) for v in value]
    if isinstance(value, dict):
        return {k: normalize(v) for k, v in value.items()}
    return value
