"""The one manifest of external terminologies and standards (Issue #4813).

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
    "License",
    "Mirror",
    "Package",
    "Source",
    "SourceManifest",
    "Statement",
    "load_sources",
    "package",
    "source",
]

SOURCES_PATH = Path(__file__).resolve().parent / "sources.yaml"

Handling = Literal[
    "bundled-registry",  # codes and displays copied into codes/data/*.yaml
    "bundled-snapshot",  # verified extract kept in codes/authoritative/*.json (also feeds a registry)
    "fetched-package",  # a package the user fetches; never bundled
    "user-imported",  # a master the user obtains under their own license and imports
    "reference-only",  # only a URL / identifier is used; nothing is copied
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
    # Environment variable naming a directory that holds this package's files (a loader's
    # explicit override, spec section 4); omitted when the package has none.
    env_dir_var: str | None = None
    # How the FHIR validator takes this package (spec section 4b): "ig" = passed as ``-ig``,
    # "dependency" = only placed in the validator's package cache (an IG depends on it);
    # omitted = the validators do not use it.
    validator: Literal["ig", "dependency"] | None = None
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

    @model_validator(mode="after")
    def _sha_needs_url(self) -> Package:
        if self.sha256 and not self.url:
            raise ValueError("a package with a sha256 needs a url")
        return self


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


class Source(_Model):
    id: str
    name: str
    owner: str
    countries: list[str]  # ISO 3166-1 alpha-2 in lower case, or "*" for every country
    handling: Handling
    edition: str | None = None
    registry: list[Feed] = Field(default_factory=list)
    snapshots: list[Feed] = Field(default_factory=list)
    packages: list[Package] = Field(default_factory=list)
    refresh_script: str | None = None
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
        return self


class SourceManifest(_Model):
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
