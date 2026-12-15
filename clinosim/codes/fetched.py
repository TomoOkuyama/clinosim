"""The one place that decides whether a fetch-required source is installed, tells the user what is missing,
records the licence acknowledgement, and gives emitters the text of such a source from the local cache.

A source whose owner's terms do not allow free redistribution is marked ``distribution: fetch-required`` in
``clinosim/codes/sources.yaml`` and is never shipped. The user fetches it before generating
(``clinosim terminology fetch --country us|jp``). Before a command writes codes for a country,
:func:`check_fetched_content` lists every fetch-required source of that country that is missing and
:func:`enforce_fetched_content` stops the command with guidance; there is no fallback to bundled text.
Emitters read such a source only through :func:`content_dir`, :func:`load_table` and :func:`display`.

The rules are in ``docs/design-guides/fetched-terminology-spec.md``. Imports ``clinosim.codes.sources``,
``terminology_cache``, ``clinosim.countries`` and ``clinosim.datafiles`` only.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, NoReturn

from clinosim.codes import sources as _sources
from clinosim.codes.sources import Source
from clinosim.codes.terminology_cache import cache_dir, locate_package
from clinosim.countries import lang_for, normalize_lang
from clinosim.datafiles import load_data_yaml

__all__ = [
    "ACK_ENV",
    "ACK_FILE",
    "FetchedContentMissingError",
    "Missing",
    "acknowledgement",
    "check_fetched_content",
    "codesystem_entries",
    "content_dir",
    "display",
    "enforce_fetched_content",
    "fetch_command",
    "is_installed",
    "load_table",
    "message",
    "message_language",
    "missing_sources",
    "record_acknowledgement",
    "render_missing",
    "required_sources",
    "snomed_codes_only",
    "snomed_displays",
    "snomed_edition",
]

ACK_FILE = "acknowledgements.json"
ACK_ENV = "CLINOSIM_ACCEPT_LICENSE"  # comma-separated source ids, for scripts and CI
LANG_ENV = "CLINOSIM_LANG"
MESSAGES_PATH = Path(__file__).resolve().parent / "fetched_messages.yaml"
EXIT_STATUS = 2

# SNOMED CT (spec section 9): clinosim ships no SNOMED CT description; the user installs the preferred terms of the
# concepts clinosim uses from their own licensed release or terminology server. One file in the source's own directory.
SNOMED_SOURCE = "snomed-ct"
SNOMED_FILE = "displays.json"
TEST_CODES_ONLY_ENV = "CLINOSIM_TEST_SNOMED_CODES_ONLY"

Reason = Literal["not-installed", "not-acknowledged"]


@dataclass(frozen=True)
class Missing:
    """One fetch-required source a country needs and why it cannot be used."""

    source: Source
    reason: Reason


class FetchedContentMissingError(RuntimeError):
    """A fetch-required source is not installed (or not acknowledged); the text says how to fetch it."""

    def __init__(self, text: str, missing: list[Missing]) -> None:
        super().__init__(text)
        self.missing = missing


# --------------------------------------------------------------------------- #
# Messages


@lru_cache(maxsize=1)
def _messages() -> dict[str, dict[str, str]]:
    return load_data_yaml(MESSAGES_PATH)["messages"]


def message_language(country: str | None) -> str:
    """The language of the messages: ``$CLINOSIM_LANG``, else the country's language, else English."""
    return normalize_lang(os.environ.get(LANG_ENV) or (lang_for(country) if country else "en"))


def message(key: str, lang: str = "en", **values: object) -> str:
    """The text of ``key`` in ``lang``; English when that language has no text for it."""
    entry = _messages()[key]
    return (entry.get(lang) or entry["en"]).format(**values)


# --------------------------------------------------------------------------- #
# Which sources, and are they there


def required_sources(country: str) -> list[Source]:
    """The fetch-required sources that generation for ``country`` (ISO alpha-2, any case) needs."""
    cc = country.strip().lower()
    return [
        s
        for s in _sources.load_sources().sources
        if s.distribution == "fetch-required" and (cc in s.required_for or "*" in s.required_for)
    ]


def _content_dir_name(source: Source) -> str:
    return f"{source.id}#{source.edition or 'user'}"


def _locate(source: Source, package_id: str | None, cache: str | os.PathLike[str] | None) -> Path | None:
    if source.packages:
        if package_id is None and len(source.packages) > 1:
            raise ValueError(f"{source.id} has several packages; name one with package_id")
        chosen = [p for p in source.packages if package_id in (None, p.id)]
        if not chosen:
            raise KeyError(f"source {source.id!r} has no package {package_id!r}")
        loc = locate_package(chosen[0], cache=cache)
        return loc.path if loc else None
    target = cache_dir(cache) / _content_dir_name(source)
    return target if target.is_dir() and any(target.iterdir()) else None


def content_dir(source_id: str, package_id: str | None = None, *, cache: str | os.PathLike[str] | None = None) -> Path:
    """The directory that holds the fetched content of ``source_id`` (a package's ``package/`` directory, or
    the source's own directory in the cache). Raises :class:`FetchedContentMissingError` when it is absent.

    ``package_id`` picks one package of a source that has several; it may be omitted otherwise.
    """
    source = _sources.source(source_id)
    found = _locate(source, package_id, cache)
    if found is None:
        raise FetchedContentMissingError(
            message(
                "absent_content",
                message_language(None),
                source=source_id,
                cache=cache_dir(cache),
                command=fetch_command(source, ""),
            ),
            [Missing(source, "not-installed")],
        )
    return found


def is_installed(source: Source, *, cache: str | os.PathLike[str] | None = None) -> bool:
    """True when every package of ``source`` (or its own directory, when it has none) is in the cache."""
    if source.packages:
        return all(locate_package(p, cache=cache) for p in source.packages)
    return _locate(source, None, cache) is not None


def _ack_path(cache: str | os.PathLike[str] | None) -> Path:
    return cache_dir(cache) / ACK_FILE


def _read_acks(cache: str | os.PathLike[str] | None) -> dict[str, Any]:
    try:
        data = json.loads(_ack_path(cache).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data.get("acknowledgements", {}) if isinstance(data, dict) else {}


def acknowledgement(source_id: str, *, cache: str | os.PathLike[str] | None = None) -> dict[str, Any] | None:
    """The recorded licence acknowledgement of ``source_id`` in the cache, or None."""
    entry = _read_acks(cache).get(source_id)
    return entry if isinstance(entry, dict) else None


def record_acknowledgement(
    source: Source, how: str, *, cache: str | os.PathLike[str] | None = None, now: datetime.datetime | None = None
) -> Path:
    """Record that the user holds the owner's licence for ``source`` (``how``: ``flag``, ``env`` or
    ``interactive``) in the cache; return the file. Replaces an earlier record of the same source."""
    acks = _read_acks(cache)
    stamp = (now or datetime.datetime.fromtimestamp(time.time(), datetime.UTC)).isoformat(timespec="seconds")
    acks[source.id] = {
        "acknowledged_at": stamp,
        "how": how,
        "edition": source.edition,
        "licence_url": source.licence_url,
    }
    path = _ack_path(cache)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"acknowledgements": acks}, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)
    return path


def missing_sources(country: str, *, cache: str | os.PathLike[str] | None = None) -> list[Missing]:
    """Every fetch-required source of ``country`` that is not installed, or installed without the licence
    acknowledgement it needs."""
    out: list[Missing] = []
    codes_only = snomed_codes_only()
    for s in required_sources(country):
        if codes_only and s.id == SNOMED_SOURCE:
            continue
        if not is_installed(s, cache=cache):
            out.append(Missing(s, "not-installed"))
        elif s.licence_acknowledgement_required and acknowledgement(s.id, cache=cache) is None:
            out.append(Missing(s, "not-acknowledged"))
    return out


# --------------------------------------------------------------------------- #
# Guidance and the preflight


def fetch_command(source: Source, country: str) -> str:
    """The exact command that installs ``source`` (``country`` empty: select by source id)."""
    if source.id == SNOMED_SOURCE:
        cmd = f"clinosim terminology fetch {source.id} --snomed-rf2 PATH"
    elif source.handling == "user-imported":
        return f"clinosim terminology import {source.id} PATH"
    else:
        cmd = (
            f"clinosim terminology fetch --country {country}" if country else f"clinosim terminology fetch {source.id}"
        )
    if source.licence_acknowledgement_required:
        cmd += f" --accept-license {source.id}"
    return cmd


def render_missing(missing: list[Missing], country: str, *, cache: str | os.PathLike[str] | None = None) -> str:
    """The guidance for the missing sources: which, the fetch command, the owner's licence page."""
    lang = message_language(country)
    lines = [message("missing_header", lang, country=country.upper())]
    for m in missing:
        key = "missing_not_acknowledged" if m.reason == "not-acknowledged" else "missing_not_installed"
        lines.append(message(key, lang, source=m.source.id, name=m.source.name, cache=cache_dir(cache)))
        lines.append(message("missing_fetch_command", lang, command=fetch_command(m.source, country.lower())))
        if m.source.id == SNOMED_SOURCE:
            lines.append(message("missing_snomed_input", lang))
        lines.append(message("missing_licence", lang, url=m.source.licence_url))
    lines.append(message("missing_footer", lang))
    return "\n".join(lines)


def check_fetched_content(country: str, *, cache: str | os.PathLike[str] | None = None) -> None:
    """Raise :class:`FetchedContentMissingError` (text = the guidance) when a source the country needs is missing."""
    missing = missing_sources(country, cache=cache)
    if missing:
        raise FetchedContentMissingError(render_missing(missing, country, cache=cache), missing)


def enforce_fetched_content(country: str, *, cache: str | os.PathLike[str] | None = None) -> None:
    """The preflight of the commands that write codes: print the guidance to stderr and exit with status 2
    when a fetch-required source of ``country`` is missing; return silently otherwise."""
    try:
        check_fetched_content(country, cache=cache)
    except FetchedContentMissingError as exc:
        _stop(str(exc))


def _stop(text: str) -> NoReturn:
    print(text, file=sys.stderr)
    sys.exit(EXIT_STATUS)


# --------------------------------------------------------------------------- #
# SNOMED CT: the displays the user installed, and the test-only switch


def snomed_codes_only() -> bool:
    """True when ``$CLINOSIM_TEST_SNOMED_CODES_ONLY`` is ``1``.

    SNOMED CT codings then carry the code and no display, and the preflight does not ask for SNOMED CT content.
    This switch exists for clinosim's own tests and CI, which have no SNOMED CT licence; it is refused
    (``RuntimeError``) outside pytest and CI. It is never a way to generate US data for use: the output has no
    SNOMED CT text."""
    if os.environ.get(TEST_CODES_ONLY_ENV) != "1":
        return False
    if "pytest" in sys.modules or os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("CI"):
        return True
    raise RuntimeError(
        f"${TEST_CODES_ONLY_ENV} is for clinosim's own tests and CI only (it removes every SNOMED CT text from the "
        "output); unset it and install your own SNOMED CT content with `clinosim terminology fetch snomed-ct`."
    )


def snomed_displays(*, cache: str | os.PathLike[str] | None = None) -> dict[str, dict[str, str]]:
    """``{concept id: {"en": preferred term}}`` of the SNOMED CT content the user installed, ``{}`` when none is
    installed or when the test-only switch is on. Never raises for absent content: the preflight is what stops a US
    command; a library caller without content gets codes without displays."""
    if snomed_codes_only():
        return {}
    source = _sources.source(SNOMED_SOURCE)
    directory = _locate(source, None, cache)
    if directory is None or not (directory / SNOMED_FILE).is_file():
        return {}
    path = directory / SNOMED_FILE
    data = _load(str(path), path.stat().st_mtime_ns)
    return {str(c): {"en": str(v["en"])} for c, v in (data.get("concepts") or {}).items() if v.get("en")}


def snomed_edition(*, cache: str | os.PathLike[str] | None = None) -> str | None:
    """The edition label of the installed SNOMED CT content (for example ``INT 20250201``), or None when none is used
    (not installed, or the test-only switch is on)."""
    if snomed_codes_only():
        return None
    directory = _locate(_sources.source(SNOMED_SOURCE), None, cache)
    if directory is None or not (directory / SNOMED_FILE).is_file():
        return None
    path = directory / SNOMED_FILE
    return str(_load(str(path), path.stat().st_mtime_ns).get("edition") or "") or None


# --------------------------------------------------------------------------- #
# The resolver: text of a fetch-required source, read from the local cache only


@lru_cache(maxsize=32)
def _load(path: str, mtime_ns: int) -> Any:
    if path.endswith(".json"):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return load_data_yaml(Path(path))


def load_table(
    source_id: str, relpath: str, package_id: str | None = None, *, cache: str | os.PathLike[str] | None = None
) -> Any:
    """The parsed JSON or YAML file ``relpath`` of a fetch-required source's cached content.

    Raises :class:`FetchedContentMissingError` when the source is not installed and ``FileNotFoundError``
    when the file is not part of the content. This is the only way an emitter reads such a source.
    """
    path = content_dir(source_id, package_id, cache=cache) / relpath
    return _load(str(path), path.stat().st_mtime_ns)


def display(
    source_id: str,
    relpath: str,
    code: str,
    lang: str = "en",
    package_id: str | None = None,
    *,
    cache: str | os.PathLike[str] | None = None,
) -> str | None:
    """The display of ``code`` in ``lang`` from a display table of the fetched content, English when that
    language has none, None when the code is not in the table.

    The table maps a code to a text or to ``{language: text}``.
    """
    entry = load_table(source_id, relpath, package_id, cache=cache).get(code)
    if entry is None or isinstance(entry, str):
        return entry
    return entry.get(normalize_lang(lang)) or entry.get("en")


_JLAC10_CODE_LENGTH = 17


def _is_ascii(text: str) -> bool:
    return text.isascii()


def _concepts(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in nodes:
        if node.get("code"):
            out.append(node)
        out.extend(_concepts(node.get("concept") or []))
    return out


def _entry(concept: dict[str, Any]) -> dict[str, str]:
    """``{ja, en}`` of one FHIR CodeSystem concept: a ``designation`` in the language when it has one, else the
    ``display`` for Japanese, and the ``display`` for English only when it is plain ASCII. A language with no text is
    left out (the caller then falls back to English, never to another language)."""
    designation = {str(d.get("language", "")).split("-")[0]: str(d["value"]) for d in concept.get("designation") or []}
    shown = str(concept.get("display") or "")
    fallback = {"ja": shown, "en": shown if _is_ascii(shown) else ""}
    entry: dict[str, str] = {}
    for lang, plain in fallback.items():
        text = designation.get(lang) or plain
        if text:
            entry[lang] = text
    return entry


def codesystem_entries(
    source_id: str,
    relpath: str,
    package_id: str | None = None,
    *,
    kind: str = "codesystem",
    cache: str | os.PathLike[str] | None = None,
) -> dict[str, dict[str, str]]:
    """``{code: {"ja": text, "en": text}}`` of a FHIR CodeSystem file of a fetched package.

    ``kind="analyte5"`` reads a JLAC10 CodeSystem as its 5-character analyte codes: the analyte's text is the one most
    of the package's concepts that start with it carry (the first in code order on a tie). Raises
    :class:`FetchedContentMissingError` when the package is not installed. This is how ``clinosim.codes.loader``
    serves the code systems listed in ``fetched_systems.yaml``.
    """
    resource = load_table(source_id, relpath, package_id, cache=cache)
    concepts = _concepts(resource.get("concept") or [])
    if kind == "analyte5":
        groups: dict[str, list[dict[str, str]]] = {}
        for concept in sorted(concepts, key=lambda c: str(c["code"])):
            code = str(concept["code"])
            if len(code) == _JLAC10_CODE_LENGTH:
                groups.setdefault(code[:5], []).append(_entry(concept))
        counted = {
            analyte: Counter(tuple(sorted(e.items())) for e in entries).most_common(1)[0][0]
            for analyte, entries in groups.items()
        }
        return {analyte: dict(items) for analyte, items in counted.items()}
    return {str(c["code"]): _entry(c) for c in concepts}
