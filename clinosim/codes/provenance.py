"""Records where every display text of the code registries comes from, and checks the claim.

``clinosim/codes/display_provenance.yaml`` says, for each registry file under ``codes/data`` and
each language, whether the display texts are copied from a bundled snapshot of the owner's list
(``snapshot``), copied from a fetched package (``package``), taken from a named authority that clinosim
holds no copy of (``authority``) or worded by clinosim itself (``clinosim``), and lists the codes that
differ from that default. This module reads the map, collects the texts a snapshot or package holds,
and finds every claim the registry no longer fits. It never changes generated patient data.

The format and the rules are in ``docs/design-guides/terminology-sources-spec.md`` section 8a. The
guard is ``tests/unit/codes/test_display_provenance_4818.py``; ``clinosim terminology provenance``
prints the map.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from clinosim.codes.sources import load_sources
from clinosim.datafiles import load_data_yaml

__all__ = [
    "PROVENANCE_PATH",
    "Exceptions",
    "FileProvenance",
    "LangProvenance",
    "Provenance",
    "TableLabels",
    "check_lang",
    "load_provenance",
    "origin_of",
    "provenance_counts",
    "provenance_table",
    "package_texts",
    "registry_displays",
    "snapshot_texts",
    "source_ids_used",
]

_CODES_DIR = Path(__file__).resolve().parent
PROVENANCE_PATH = _CODES_DIR / "display_provenance.yaml"
DATA_DIR = _CODES_DIR / "data"
AUTHORITATIVE_DIR = _CODES_DIR / "authoritative"

Origin = Literal["snapshot", "package", "authority", "clinosim"]
Match = Literal["exact", "casefold", "prefix"]

# Keys of a snapshot entry (or a package concept) that hold a text a registry display can equal.
_TEXT_KEYS = ("display", "name", "short_display", "fsn", "display_en", "abbreviation", "product", "ingredient")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Exceptions(_Model):
    """Codes whose display does not follow the default of their file and language."""

    origin: Literal["authority", "clinosim"]
    why: str = Field(min_length=10)
    codes: list[str] = Field(min_length=1)
    # authority exceptions name the authority, as ``authority`` does for a default
    authority: str | None = None
    source: str | None = None

    @model_validator(mode="after")
    def _authority_named(self) -> Exceptions:
        if self.origin == "authority" and not (self.authority and self.source):
            raise ValueError("an authority exception names its authority and its manifest source id")
        return self


class LangProvenance(_Model):
    """Where the displays of one language of one file come from."""

    origin: Origin
    # manifest source id; omitted for `clinosim`
    source: str | None = None
    # `snapshot`: the files of codes/authoritative the text is compared with (any one may hold the code)
    snapshots: list[str] = Field(default_factory=list)
    # `package`: the manifest package id and the CodeSystem url inside it
    package: str | None = None
    codesystem: str | None = None
    # how a registry display equals the source text (`prefix`: it is the start of a longer source text)
    match: Match = "exact"
    # `authority`: who the text is taken from and how that is known
    authority: str | None = None
    note: str | None = None
    exceptions: list[Exceptions] = Field(default_factory=list)

    @model_validator(mode="after")
    def _complete(self) -> LangProvenance:
        if self.origin == "snapshot" and not self.snapshots:
            raise ValueError("origin snapshot lists its snapshots")
        if self.origin == "package" and not (self.package and self.codesystem):
            raise ValueError("origin package names the package id and the CodeSystem url")
        if self.origin == "authority" and not self.authority:
            raise ValueError("origin authority names the authority")
        if self.origin != "clinosim" and not self.source:
            raise ValueError(f"origin {self.origin} names the manifest source id")
        if self.origin in ("authority", "clinosim") and self.exceptions:
            raise ValueError("only a snapshot or package default has exceptions")
        return self


class FileProvenance(_Model):
    """The provenance of one registry file: a mapping of language to ``LangProvenance``."""

    en: LangProvenance | None = None
    ja: LangProvenance | None = None
    # a file without a `codes` table of {code: {lang: text}}: one statement for the whole file
    other: LangProvenance | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> FileProvenance:
        if self.other is not None and (self.en is not None or self.ja is not None):
            raise ValueError("`other` replaces the per-language entries")
        if self.other is None and self.en is None and self.ja is None:
            raise ValueError("a file names `en` or `ja`, or `other`")
        return self

    def langs(self) -> dict[str, LangProvenance]:
        return {k: v for k, v in (("en", self.en), ("ja", self.ja)) if v is not None}


class TableLabels(_Model):
    """The words of the generated count table in one language."""

    head: list[str] = Field(min_length=4, max_length=4)
    origin: dict[Origin, str]


class Provenance(_Model):
    """The whole map: the labels of the generated table, and registry file name to its provenance."""

    labels: dict[Literal["en", "ja"], TableLabels]
    files: dict[str, FileProvenance]


@cache
def load_provenance() -> Provenance:
    """The validated map (cached). A malformed map raises ``ValueError`` naming the file."""
    try:
        return Provenance.model_validate(load_data_yaml(PROVENANCE_PATH))
    except (ValidationError, yaml.YAMLError) as exc:
        raise ValueError(f"{PROVENANCE_PATH}: invalid display provenance map: {exc}") from exc


# --------------------------------------------------------------------------- #
# Reading the registry and the sources


def _load_registry_file(file: str) -> dict[str, Any]:
    return load_data_yaml(DATA_DIR / file)


def registry_displays(file: str) -> dict[str, dict[str, str]]:
    """``{code: {lang: text}}`` of the ``codes`` table of a registry file ({} when it has none)."""
    table = _load_registry_file(file).get("codes")
    if not isinstance(table, dict):
        return {}
    out: dict[str, dict[str, str]] = {}
    for code, entry in table.items():
        texts = {k: v for k, v in entry.items() if isinstance(v, str)} if isinstance(entry, dict) else {}
        if texts:  # an identifier-only entry (SNOMED CT) has no text to claim an origin for
            out[str(code)] = texts
    return out


def _strings(node: Any) -> set[str]:
    """Every non-empty string in a nested list or dict (the names a master lists for one code)."""
    if isinstance(node, str):
        return {node} if node else set()
    if isinstance(node, list):
        return set().union(*(_strings(x) for x in node)) if node else set()
    if isinstance(node, dict):
        return set().union(*(_strings(x) for x in node.values())) if node else set()
    return set()


@cache
def snapshot_texts(filename: str) -> dict[str, frozenset[str]]:
    """``{code: every text the snapshot holds for it}`` (display, preferred term, synonyms, names)."""
    data = json.loads((AUTHORITATIVE_DIR / filename).read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {}
    concepts = data.get("concept")
    if isinstance(concepts, list):
        for entry in concepts:
            texts = {entry[k] for k in _TEXT_KEYS if isinstance(entry.get(k), str) and entry[k]}
            for des in entry.get("designation") or []:
                if isinstance(des, dict) and isinstance(des.get("value"), str):
                    texts.add(des["value"])
            out.setdefault(str(entry["code"]), set()).update(texts)
        return {k: frozenset(v) for k, v in out.items()}
    table = data.get("codes")
    if isinstance(table, dict):
        return {str(k): frozenset(_strings(v)) for k, v in table.items()}
    raise ValueError(f"{filename}: no `concept` list and no `codes` table")


def package_texts(package_dir: Path, codesystem: str) -> dict[str, frozenset[str]]:
    """``{code: display and designation texts}`` of one CodeSystem of a fetched package."""
    out: dict[str, set[str]] = {}

    def walk(concepts: list[dict[str, Any]] | None) -> None:
        for c in concepts or []:
            texts = {c["display"]} if isinstance(c.get("display"), str) else set()
            for des in c.get("designation") or []:
                if isinstance(des, dict) and isinstance(des.get("value"), str):
                    texts.add(des["value"])
            out.setdefault(str(c["code"]), set()).update(texts)
            walk(c.get("concept"))

    for path in sorted(package_dir.glob("CodeSystem-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("url") == codesystem:
            walk(data.get("concept"))
    return {k: frozenset(v) for k, v in out.items()}


def _is_equal(text: str, candidates: frozenset[str], match: Match) -> bool:
    if match == "exact":
        return text in candidates
    if match == "casefold":
        return text.casefold() in {c.casefold() for c in candidates}
    return any(c.startswith(text) for c in candidates)


def check_lang(
    file: str,
    lang: str,
    claim: LangProvenance,
    reference: dict[str, frozenset[str]],
    displays: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    """The reasons the claim of one file and language does not hold (empty when it holds).

    ``reference`` is the text each code has in the snapshot or package the claim names. A code that
    is not an exception must have a display equal to a reference text; an exception must not (a
    stale exception is an error), must exist in the file and must carry the language.
    """
    shown = displays if displays is not None else registry_displays(file)
    present = {c: e[lang] for c, e in shown.items() if lang in e}
    excepted = {c for ex in claim.exceptions for c in ex.codes}
    problems: list[str] = []
    listed = [c for ex in claim.exceptions for c in ex.codes]
    if len(listed) != len(set(listed)):
        problems.append(f"{file} {lang}: a code is listed in two exceptions")
    for code in sorted(excepted - set(present)):
        problems.append(f"{file} {lang}: exception {code!r} has no {lang} display in the file")
    for code, text in sorted(present.items()):
        holds = code in reference and _is_equal(text, reference[code], claim.match)
        if code in excepted and holds:
            problems.append(f"{file} {lang}: {code!r} now equals the {claim.origin}; remove it from the exceptions")
        elif code not in excepted and not holds:
            if code not in reference:
                where = "is not in the source"
            else:
                where = f"differs from the source ({sorted(reference[code])[:2]})"
            problems.append(f"{file} {lang}: {code!r} {text!r} {where}; add it to the exceptions or fix the display")
    return problems


def origin_of(file: str, code: str, lang: str) -> dict[str, str | None] | None:
    """Where the ``lang`` display of ``code`` in ``file`` comes from, or ``None`` when the map has no entry.

    The answer carries ``origin`` and ``source`` (the manifest source id, ``None`` for clinosim's own
    wording) and the ``authority`` or ``why`` text that explains it.
    """
    entry = load_provenance().files.get(file)
    if entry is None:
        return None
    claim = entry.other or entry.langs().get(lang)
    if claim is None:
        return None
    for ex in claim.exceptions:
        if code in ex.codes:
            return {"origin": ex.origin, "source": ex.source, "detail": ex.why}
    return {"origin": claim.origin, "source": claim.source, "detail": claim.authority or claim.note}


def source_ids_used() -> set[str]:
    """Manifest source ids the map names (as a default or an exception), every one of which must exist."""
    ids: set[str] = set()
    for entry in load_provenance().files.values():
        claims = [entry.other] if entry.other else list(entry.langs().values())
        for claim in claims:
            if claim is None:
                continue
            if claim.source:
                ids.add(claim.source)
            ids.update(ex.source for ex in claim.exceptions if ex.source)
    known = {s.id for s in load_sources().sources}
    unknown = ids - known
    if unknown:
        raise ValueError(f"display_provenance.yaml names unknown sources: {sorted(unknown)}")
    return ids


def provenance_counts() -> dict[tuple[str, Origin], dict[str, int]]:
    """``{(source id or "clinosim", origin): {lang: number of display texts}}`` over every registry table.

    A code that is an exception counts under the origin (and source) of its exception; every other
    code counts under the default of its file and language. Files without a ``codes`` table
    (``other`` entries) hold no display table and are not counted.
    """
    counts: dict[tuple[str, Origin], dict[str, int]] = {}
    for file, entry in load_provenance().files.items():
        shown = registry_displays(file)
        for lang, claim in entry.langs().items():
            by_code = {c: ex for ex in claim.exceptions for c in ex.codes}
            for code, texts in shown.items():
                if lang not in texts:
                    continue
                ex = by_code.get(code)
                origin = ex.origin if ex else claim.origin
                source_id = (ex.source if ex else claim.source) or "clinosim"
                bucket = counts.setdefault((source_id, origin), {})
                bucket[lang] = bucket.get(lang, 0) + 1
    return counts


def provenance_table(lang: Literal["en", "ja"] = "en") -> list[str]:
    """The generated count table of ``THIRD_PARTY_TERMINOLOGIES(.ja).md`` as Markdown lines.

    One row per (source, origin), sorted by source id then origin, so a change of the map or of a
    registry file changes the table; a test compares it with the document.
    """
    labels = load_provenance().labels[lang]
    head = labels.head
    rows = [f"| {' | '.join(head)} |", "|---|---|---:|---:|"]
    for (source_id, origin), per_lang in sorted(provenance_counts().items()):
        rows.append(
            f"| `{source_id}` | {labels.origin[origin]} | {per_lang.get('en', 0):,} | {per_lang.get('ja', 0):,} |"
        )
    return rows
