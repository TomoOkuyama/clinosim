"""Reads the manifest of the external terminologies and standards that clinosim bundles, fetches or
only points at (owner, countries, edition, licence and attribution). It does not change generated
patient data; it keeps edition, URL and checksum facts in one place.

The manifest is the single place where editions, URLs and checksums of external sources are written
(Issue #4813).

``clinosim/codes/sources.yaml`` lists every external source clinosim bundles an
extract of, fetches, or only points at: its owner, countries, handling class,
edition, the registry files and snapshots it feeds, the package pins of a
fetched source, its license facts and attribution. An edition, a URL or a
checksum is written there and nowhere else; the other places that name one
(``coding_package.py``, ``.github/*-pins.env``, the gate workflow) are checked
against it by ``tests/unit/codes/test_terminology_sources_4813.py``.

The format and the rules are in
``docs/design-guides/terminology-sources-spec.md``. This module imports only
``clinosim.datafiles``, so every layer may read it.
"""

from __future__ import annotations

import datetime
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from clinosim.datafiles import data_metadata, load_data_yaml

__all__ = [
    "Feed",
    "FixedField",
    "License",
    "Mirror",
    "Package",
    "RollingFile",
    "Source",
    "SourceManifest",
    "Statement",
    "UpdateCheck",
    "UpstreamFile",
    "UpstreamMember",
    "load_sources",
    "package",
    "source",
]

SOURCES_PATH = Path(__file__).resolve().parent / "sources.yaml"

Handling = Literal[
    "bundled-registry",  # codes and displays copied into codes/data/*.yaml
    "bundled-snapshot",  # verified extract kept in codes/authoritative/*.json (also feeds a registry)
    "fetched-package",  # a package the user fetches; never bundled
    "fetched-file",  # a plain file (xlsx, zip, csv) the user fetches from the owner's site; never bundled
    "user-imported",  # a master the user obtains under their own license and imports
    "reference-only",  # only a URL / identifier is used; nothing is copied
    "bundled-upstream",  # the owner's file ships unmodified and is read at run time (spec upstream-files-spec)
]

Distribution = Literal[
    "bundled",  # a copy (or an extract) ships with clinosim; the owner's terms allow it
    "fetch-required",  # never shipped: the user fetches it before generation (spec fetched-terminology-spec)
]

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Feed(_Model):
    """A registry file (``codes/data/``) or snapshot (``codes/authoritative/``) the source feeds.

    ``version`` (registry files) is what the file's ``metadata.version`` must be;
    omitted, it is the source's ``edition``; ``null`` means the file has none.
    ``edition_text`` (snapshots) is text the snapshot's ``metadata`` must contain;
    omitted, it is the source's ``edition``.
    """

    file: str
    version: str | None = Field(default="<edition>")
    edition_text: str | None = None
    note: str | None = None

    @field_validator("version", mode="before")
    @classmethod
    def _version_as_str(cls, v: object) -> object:
        return v if v is None or isinstance(v, str) else str(v)


class Mirror(_Model):
    """A second URL that serves the same package version with different bytes."""

    url: str
    sha256: str
    note: str | None = None

    @field_validator("sha256")
    @classmethod
    def _check_sha(cls, v: str) -> str:
        if not _SHA256.match(v):
            raise ValueError("sha256 must be 64 lowercase hex digits")
        return v


class Package(_Model):
    """A downloadable package or artifact and its pins."""

    id: str
    version: str
    url: str | None = None
    sha256: str | None = None
    role: str
    required_files: list[str] = Field(default_factory=list)
    alias_id: str | None = None
    alias_version: str | None = None
    mirrors: list[Mirror] = Field(default_factory=list)
    # SHA256 of earlier builds the owner served at ``url`` before republishing it. Never downloaded
    # (a fetch verifies ``sha256`` only); a cache already verified against one of them keeps counting
    # as installed (spec section 4).
    accepted_sha256: list[str] = Field(default_factory=list)
    # Environment variable naming a directory that holds this package's files (a loader's
    # explicit override, spec section 4); omitted when the package has none.
    env_dir_var: str | None = None
    # How the FHIR validator takes this package (spec section 4b): "ig" = passed as ``-ig``,
    # "dependency" = only placed in the validator's package cache (an IG depends on it);
    # omitted = the validators do not use it.
    validator: Literal["ig", "dependency"] | None = None
    # Packages (``id: version``, as the validator knows them) this IG needs but its package.json
    # does not declare; added to the package.json of the validator's copy only (spec section 4b).
    validator_dependencies: dict[str, str] = Field(default_factory=dict)
    note: str | None = None

    @field_validator("version", "alias_version", mode="before")
    @classmethod
    def _as_str(cls, v: object) -> object:
        return v if v is None or isinstance(v, str) else str(v)

    @field_validator("sha256")
    @classmethod
    def _check_sha(cls, v: str | None) -> str | None:
        if v is not None and not _SHA256.match(v):
            raise ValueError("sha256 must be 64 lowercase hex digits")
        return v

    @field_validator("accepted_sha256")
    @classmethod
    def _check_accepted(cls, v: list[str]) -> list[str]:
        if any(not _SHA256.match(x) for x in v):
            raise ValueError("accepted_sha256 entries must be 64 lowercase hex digits")
        return v

    @model_validator(mode="after")
    def _sha_needs_url(self) -> Package:
        if self.sha256 and not self.url:
            raise ValueError("a package with a sha256 needs a url")
        return self


class FixedField(_Model):
    """One column of a fixed-width text: ``name`` and the character positions it occupies on each line.

    ``start`` and ``end`` count characters from 1 and are both inclusive, the way the owner's layout document gives
    them ("columns 7-13"); an ``end`` that is omitted runs to the end of the line. Blanks the owner adds to align a
    column are not part of its value.
    """

    name: str
    start: int = Field(ge=1)
    end: int | None = None

    @model_validator(mode="after")
    def _order(self) -> FixedField:
        if self.end is not None and self.end < self.start:
            raise ValueError(f"field {self.name}: end {self.end} is before start {self.start}")
        return self


class UpstreamMember(_Model):
    """One file inside an archive that clinosim reads (``zip-member``, ``fhir-package``).

    ``format`` is how the member is parsed: ``tsv``, ``csv`` or ``psv`` (tab-, comma- or ``|``-separated; a header row,
    then one row per line, or no header row when ``columns`` names the columns), ``fixed-width`` (no header row, no
    separator: ``fields`` gives the character positions of each column) or ``json``.
    ``key`` is the name of the column that identifies a row (tabular members).
    ``encoding`` is how the text of a delimited or fixed-width member is encoded as published (``utf-8-sig``, the
    default, or ``cp932``). ``positions`` reads a delimited member that has no header row and many columns by place:
    it maps the name of each column that is kept to its 0-based position, and ``width`` is the number of fields every
    row has (a row of another width is an error, so a shifted file is noticed); the other columns are dropped.
    """

    name: str
    format: Literal["tsv", "csv", "psv", "fixed-width", "json"]
    key: str | None = None
    columns: list[str] = Field(default_factory=list)
    positions: dict[str, int] = Field(default_factory=dict)
    width: int | None = Field(default=None, ge=1)
    fields: list[FixedField] = Field(default_factory=list)
    encoding: Literal["utf-8-sig", "cp932"] = "utf-8-sig"
    note: str | None = None

    @model_validator(mode="after")
    def _key_for_tables(self) -> UpstreamMember:
        if self.format in ("tsv", "csv", "psv", "fixed-width") and not self.key:
            raise ValueError(f"member {self.name}: a table member names its key column")
        if self.positions:
            if self.format not in ("tsv", "csv", "psv") or self.columns or not self.width:
                raise ValueError(
                    f"member {self.name}: positions belong to a delimited member with a width and no columns"
                )
            if self.key not in self.positions or any(at >= self.width for at in self.positions.values()):
                raise ValueError(
                    f"member {self.name}: the key must be a position, and every position is below the width"
                )
        elif self.width is not None:
            raise ValueError(f"member {self.name}: a width goes with positions")
        if self.format == "fixed-width":
            if not self.fields or self.columns:
                raise ValueError(f"member {self.name}: a fixed-width member lists its fields and no columns")
            if self.key not in {f.name for f in self.fields}:
                raise ValueError(f"member {self.name}: the key column {self.key!r} is not among its fields")
        elif self.fields:
            raise ValueError(f"member {self.name}: only a fixed-width member lists fields")
        return self


class UpstreamFile(_Model):
    """An upstream file used exactly as the owner published it (docs/design-guides/upstream-files-spec.md).

    ``file`` is the file name (kept as published). ``sha256`` is the digest of the published bytes and is checked on
    the first read in every process. ``format`` is ``tsv``, ``csv`` or ``psv`` (a plain table; ``key`` names the key
    column; ``columns`` names the columns of a file the owner published without a header row),
    ``encoding`` is how the text of a plain table is encoded as published (``utf-8-sig``, the default, or ``cp932``,
    the Shift-JIS variant Japanese publishers use); the bytes are never re-encoded on disk.
    A ``csv`` file follows RFC 4180 (a field may be quoted and then may hold the separator and line breaks); a ``tsv``
    or ``psv`` file is read as is. ``document`` is a text that ships beside the data files (the owner's licence): its
    hash is pinned, it is never parsed.
    ``json`` (one JSON resource, for example a FHIR CodeSystem the owner publishes as its own file; no ``members``),
    ``zip-member`` (an archive; ``members`` lists what is read) or ``fhir-package`` (a ``.tgz`` FHIR package;
    ``members`` lists the JSON files read).
    ``xlsx`` is an Excel workbook: ``sheet`` names the worksheet that is read, ``header_row`` (counted from 1,
    default 1) is the row of column names, ``key`` names the key column and a row is read as
    ``{column name: cell text}``.
    """

    file: str
    sha256: str
    url: str
    retrieved: datetime.date
    format: Literal["tsv", "csv", "psv", "json", "zip-member", "fhir-package", "document", "xlsx"]
    key: str | None = None
    columns: list[str] = Field(default_factory=list)
    members: list[UpstreamMember] = Field(default_factory=list)
    encoding: Literal["utf-8-sig", "cp932"] = "utf-8-sig"
    sheet: str | None = None
    header_row: int = Field(default=1, ge=1)
    text_column: str | None = None
    note: str | None = None

    @field_validator("sha256")
    @classmethod
    def _check_sha(cls, v: str) -> str:
        if not _SHA256.match(v):
            raise ValueError("sha256 must be 64 lowercase hex digits")
        return v

    @model_validator(mode="after")
    def _shape(self) -> UpstreamFile:
        if self.format == "xlsx":
            if not self.key or not self.sheet or self.members or self.columns:
                raise ValueError(f"{self.file}: an xlsx file names its sheet and key column and lists no members")
        elif self.sheet or self.header_row != 1:
            raise ValueError(f"{self.file}: only an xlsx file names a sheet or a header row")
        if self.format in ("tsv", "csv", "psv"):
            if not self.key or self.members:
                raise ValueError(f"{self.file}: a {self.format} file names its key column and lists no members")
            if self.columns and self.key not in self.columns:
                raise ValueError(f"{self.file}: the key column {self.key!r} is not among its columns")
        elif self.format == "xlsx":
            pass  # checked above
        elif self.format in ("json", "document"):
            if self.members or self.key or self.columns:
                raise ValueError(f"{self.file}: a {self.format} file lists no members, key or columns")
        elif not self.members:
            raise ValueError(f"{self.file}: a {self.format} file lists the members that are read")
        return self


class RollingFile(_Model):
    """A fetch-required file whose owner keeps only the newest edition at a stable page but changes the file's name
    (and so its address and bytes) at each update (docs/design-guides/upstream-files-spec.md, "A rolling owner file").

    A hash pinned in the manifest would break at the owner's next update, so ``fetch`` reads ``page_url``, takes the
    one link whose address matches ``link_pattern`` (one capture group: the edition, written ``YYYYMMDD``), downloads
    it, and checks it with ``verifier`` (``module:function``, called as ``function(path, edition)``; it raises
    ``ValueError`` saying what is wrong) instead of a hash. The file is stored unmodified in
    ``<source id>#<edition>/``. The one ``upstream_files`` entry of the source describes the edition clinosim was last
    checked with, ``known_edition``; its file and member names carry that edition, and another edition's are those
    names with the edition replaced. Its ``sha256`` is information, not a requirement.
    """

    page_url: str
    link_pattern: str
    known_edition: str
    verifier: str

    @field_validator("link_pattern")
    @classmethod
    def _one_group(cls, v: str) -> str:
        if re.compile(v).groups != 1:
            raise ValueError("link_pattern needs exactly one capture group (the edition)")
        return v

    @field_validator("known_edition")
    @classmethod
    def _date_edition(cls, v: str) -> str:
        if not re.fullmatch(r"\d{8}", v):
            raise ValueError("known_edition is a date written YYYYMMDD")
        return v

    @field_validator("verifier")
    @classmethod
    def _dotted(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z_][a-z0-9_.]*:[a-z_][a-z0-9_]*", v):
            raise ValueError("verifier is written module:function")
        return v


class Statement(_Model):
    """A license or copyright statement read verbatim from one place."""

    where: str
    text: str
    url: str | None = None


class License(_Model):
    """License facts as read on ``read_on``. ``name`` is the license the owner names, or
    ``not confirmed``. No field is a legal conclusion."""

    name: str
    url: str | None = None
    read_on: datetime.date | None = None
    statements: list[Statement] = Field(default_factory=list)
    # The handling clinosim applies where the facts conflict or the license is not confirmed
    # (a maintainer decision, not a legal conclusion), e.g. "CC-BY-ND-4.0".
    handled_as: str | None = None
    note: str | None = None


_CALENDAR_MONTHS = frozenset(range(datetime.date.min.month, datetime.date.max.month + 1))


class UpdateCheck(_Model):
    """How ``clinosim terminology update --check`` finds the newest published edition of a source.

    ``kind``:

    * ``fhir-package-registry``: ask the FHIR package registry (``registry_url``, default
      ``https://packages.fhir.org``) for ``package_id``; its JSON lists every published version.
    * ``url-regex``: fetch ``url`` and read every match of ``pattern`` (one capture group) as an edition.
    * ``none``: the owner publishes no stable machine-readable listing; ``note`` says what was tried.

    ``expected_months`` (for ``kind: none``): the calendar months (1 to 12) in which the owner is expected to
    publish; the scheduled update watch opens one "check by hand" reminder issue for the source in each of them
    (``clinosim/codes/update_watch.py``).

    ``scheme`` says how editions are compared: ``semver`` (``9.0.0``, a ``-suffix`` is a pre-release),
    ``date`` (ISO ``2026-10-28``, or ``date_format`` when the listing writes dates another way, e.g.
    ``%d-%b-%Y``) or ``year`` (the first four digits, e.g. ``FY2027`` or ``2027``).
    """

    kind: Literal["fhir-package-registry", "url-regex", "none"]
    scheme: Literal["semver", "date", "year"] = "semver"
    package_id: str | None = None
    registry_url: str = "https://packages.fhir.org"
    url: str | None = None
    pattern: str | None = None
    date_format: str | None = None
    expected_months: list[int] = Field(default_factory=list)
    note: str | None = None

    @model_validator(mode="after")
    def _check_kind(self) -> UpdateCheck:
        if any(m not in _CALENDAR_MONTHS for m in self.expected_months):
            raise ValueError("update_check expected_months are calendar months, 1 to 12")
        if self.kind == "fhir-package-registry" and not self.package_id:
            raise ValueError("update_check kind fhir-package-registry needs package_id")
        if self.kind == "url-regex":
            if not self.url or not self.pattern:
                raise ValueError("update_check kind url-regex needs url and pattern")
            if re.compile(self.pattern).groups != 1:
                raise ValueError("update_check pattern needs exactly one capture group")
        if self.kind == "none" and not self.note:
            raise ValueError("update_check kind none needs a note saying what was tried")
        return self


class Source(_Model):
    """One external terminology or standard: its owner, countries, how clinosim handles it (bundled
    extract, fetched or only pointed at), edition, the registry files and snapshots it feeds,
    package pins, licence and attribution.
    """

    id: str
    name: str
    owner: str
    countries: list[str]  # ISO 3166-1 alpha-2 in lower case, or "*" for every country
    handling: Handling
    # Whether the content ships with clinosim or the user fetches it before generating
    # (docs/design-guides/fetched-terminology-spec.md). ``required_for`` lists the countries (lower-case
    # ISO 3166-1 alpha-2, or "*") whose generation needs a fetch-required source; ``licence_url`` is the
    # owner's licence or permission page shown when the source is missing;
    # ``licence_acknowledgement_required`` makes ``terminology fetch`` record that the user holds the
    # owner's licence before it downloads anything.
    distribution: Distribution = "bundled"
    required_for: list[str] = Field(default_factory=list)
    licence_url: str | None = None
    licence_acknowledgement_required: bool = False
    edition: str | None = None
    registry: list[Feed] = Field(default_factory=list)
    snapshots: list[Feed] = Field(default_factory=list)
    packages: list[Package] = Field(default_factory=list)
    # The script that rebuilds the bundled extract (repository-relative), its fixed arguments, and, for a
    # bundled source without a script, the manual procedure (spec section 4d). ``later_editions`` lists
    # editions other than ``edition`` that some bundled concepts were read from.
    refresh_script: str | None = None
    # Extra command-line flags the validators pass to the FHIR validator jar, by lower-case country
    # code (`clinosim terminology validator --country CC --args`); omitted = none. Only the source of
    # the jar itself sets it.
    validator_args: dict[str, list[str]] = Field(default_factory=dict)
    refresh_args: list[str] = Field(default_factory=list)
    refresh_procedure: str | None = None
    later_editions: list[str] = Field(default_factory=list)
    # How to find the newest published edition (`clinosim terminology update --check`); omitted = not examined.
    update_check: UpdateCheck | None = None
    # Upstream files used as published (bundled under clinosim/codes/upstream/, or, for a fetch-required source, read
    # from the terminology cache). See docs/design-guides/upstream-files-spec.md.
    upstream_files: list[UpstreamFile] = Field(default_factory=list)
    # A fetched-file source whose owner replaces the file at every update (see RollingFile); omitted = the file is
    # pinned by the SHA-256 of its ``upstream_files`` entry.
    rolling: RollingFile | None = None
    # True for a source no country needs: generation never asks for it, and the user may install it to override
    # a bundled source (for example their own SNOMED CT release over the bundled Global Patient Set).
    optional: bool = False
    license: License
    attribution: str | None = None
    notes: str | None = None

    @field_validator("edition", mode="before")
    @classmethod
    def _edition_as_str(cls, v: object) -> object:
        return v if v is None or isinstance(v, str) else str(v)

    @model_validator(mode="after")
    def _resolve_feeds(self) -> Source:
        for feed in self.registry:
            if feed.version == "<edition>":
                feed.version = self.edition
        if self.handling == "fetched-package" and not self.packages:
            raise ValueError(f"{self.id}: a fetched-package source lists its packages")
        if self.handling == "fetched-file" and (self.distribution != "fetch-required" or not self.upstream_files):
            raise ValueError(f"{self.id}: a fetched-file source is fetch-required and lists upstream_files")
        if self.rolling is not None:
            if self.handling != "fetched-file" or len(self.upstream_files) != 1:
                raise ValueError(f"{self.id}: a rolling source is a fetched-file source with one upstream file")
            known = self.rolling.known_edition
            link = re.fullmatch(self.rolling.link_pattern, self.upstream_files[0].url.rsplit("/", 1)[-1])
            if link is None or link.group(1) != known or known not in self.upstream_files[0].file:
                raise ValueError(f"{self.id}: the upstream file is the known edition {known} named as the link is")
        self.required_for = [c.lower() for c in self.required_for]
        if self.distribution == "fetch-required":
            if self.handling not in ("fetched-package", "fetched-file", "user-imported"):
                raise ValueError(
                    f"{self.id}: a fetch-required source is fetched-package, fetched-file or user-imported"
                )
            if self.optional == bool(self.required_for):
                raise ValueError(f"{self.id}: a fetch-required source lists required_for, or is optional (not both)")
            if not self.licence_url:
                raise ValueError(f"{self.id}: a fetch-required source gives the owner's licence_url")
            if self.registry or self.snapshots:
                raise ValueError(f"{self.id}: a fetch-required source feeds no bundled registry file or snapshot")
        elif self.required_for or self.licence_acknowledgement_required or self.optional:
            raise ValueError(
                f"{self.id}: required_for, licence_acknowledgement_required and optional need fetch-required"
            )
        if self.handling == "bundled-upstream" and (self.distribution != "bundled" or not self.upstream_files):
            raise ValueError(f"{self.id}: a bundled-upstream source is bundled and lists upstream_files")
        if self.refresh_args and not self.refresh_script:
            raise ValueError(f"{self.id}: refresh_args needs a refresh_script")
        return self


class SourceManifest(_Model):
    """The whole manifest of external sources, plus the clinosim-authored registry files that are
    listed so that no data file escapes the check. Duplicate source ids are rejected.
    """

    schema_version: int
    sources: list[Source]
    # clinosim-authored registry files: not an external source, listed so that no data file escapes the check
    internal_files: list[str]

    @model_validator(mode="after")
    def _unique(self) -> SourceManifest:
        ids = [s.id for s in self.sources]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise ValueError(f"duplicate source ids: {dup}")
        return self


@lru_cache(maxsize=1)
def load_sources() -> SourceManifest:
    """The validated manifest (cached). A malformed manifest raises ``ValueError`` naming the file."""
    try:
        raw = load_data_yaml(SOURCES_PATH)
        raw["schema_version"] = data_metadata(SOURCES_PATH).get("schema_version")
        return SourceManifest.model_validate(raw)
    except (ValidationError, yaml.YAMLError) as exc:
        raise ValueError(f"{SOURCES_PATH}: invalid terminology source manifest: {exc}") from exc


def source(source_id: str) -> Source:
    """The source with this id. Raises ``KeyError`` listing the known ids."""
    for s in load_sources().sources:
        if s.id == source_id:
            return s
    raise KeyError(f"unknown terminology source {source_id!r}; known: {sorted(s.id for s in load_sources().sources)}")


def package(source_id: str, package_id: str) -> Package:
    """One package of a source. Raises ``KeyError`` when the source has no such package."""
    for p in source(source_id).packages:
        if p.id == package_id:
            return p
    raise KeyError(f"source {source_id!r} has no package {package_id!r}")
