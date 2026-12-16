"""The one place that reads an upstream file exactly as its owner published it, once per process.

When a source's terms allow redistribution, clinosim bundles the owner's file unmodified (under
``clinosim/codes/upstream/``) and reads it at run time; otherwise the user fetches it into the terminology cache. A
source lists such files as ``upstream_files`` in ``clinosim/codes/sources.yaml`` (file name, SHA-256, format, the
archive members read). This module locates the file, checks its SHA-256 on the first read, parses it by format
without writing an extracted copy, and keeps the parsed table in memory for the life of the process, so every caller
shares one parse. Nothing is rewritten: no extract, no re-encoding, no subset file.

Canonical functions: :func:`table` (the parsed rows), :func:`row` (one row by key), :func:`value` (one column of a
row), :func:`file_path` (where the file is), :func:`release` (drop a parse a caller has reduced), :func:`clear_cache`
(tests) and :func:`parse_count` (a test asserts one parse per process). The rules are in
``docs/design-guides/upstream-files-spec.md``. Imports ``clinosim.codes.sources`` and ``clinosim.codes.fetched`` only,
plus the standard library.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import tarfile
import threading
import zipfile
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import IO, Any, Literal

from clinosim.codes import fetched
from clinosim.codes import sources as _sources
from clinosim.codes.sources import FixedField, UpstreamFile, UpstreamMember

__all__ = [
    "UPSTREAM_DIR",
    "UpstreamFileError",
    "clear_cache",
    "file_path",
    "manifest_entry",
    "parse_count",
    "release",
    "row",
    "table",
    "value",
]

UPSTREAM_DIR = Path(__file__).resolve().parent / "upstream"
_CHUNK = 1 << 20

Row = dict[str, str]
_DELIMITERS = {"tsv": "\t", "csv": ",", "psv": "|"}
# A csv file follows RFC 4180 (a field may be quoted, and then may hold the delimiter); a tsv or psv file is read as is.
_QUOTING: dict[str, Literal[0, 3]] = {"tsv": csv.QUOTE_NONE, "csv": csv.QUOTE_MINIMAL, "psv": csv.QUOTE_NONE}
_Key = tuple[str, str, frozenset[str] | None]

_lock = threading.RLock()
_tables: dict[_Key, Any] = {}
_verified: set[Path] = set()
_parses: Counter[tuple[str, str]] = Counter()


class UpstreamFileError(RuntimeError):
    """An upstream file does not match the manifest (hash, member or format); the message says which."""


def clear_cache() -> None:
    """Forget every parsed table, every verified hash and the parse counts. Tests call it before and after a test
    that replaces a file or the manifest; each process (each xdist worker) has its own cache."""
    with _lock:
        _tables.clear()
        _verified.clear()
        _parses.clear()


def parse_count(source_id: str | None = None, member: str | None = None) -> int:
    """How many times the process parsed an upstream file: of one ``source_id`` (and ``member``), or in total.
    A test asserts that reading the same table again does not raise it."""
    with _lock:
        return sum(
            n
            for (src, mem), n in _parses.items()
            if (source_id is None or src == source_id) and (member is None or mem == member)
        )


def manifest_entry(source_id: str, file: str | None = None) -> UpstreamFile:
    """The ``upstream_files`` entry of ``source_id`` named ``file`` (the only one when ``file`` is omitted)."""
    entries = _sources.source(source_id).upstream_files
    if not entries:
        raise KeyError(f"source {source_id!r} lists no upstream_files in clinosim/codes/sources.yaml")
    if file is None:
        if len(entries) > 1:
            raise ValueError(
                f"source {source_id!r} lists several upstream files; name one: {[e.file for e in entries]}"
            )
        return entries[0]
    for entry in entries:
        if entry.file == file:
            return entry
    raise KeyError(f"source {source_id!r} has no upstream file {file!r}; known: {[e.file for e in entries]}")


def file_path(source_id: str, file: str | None = None, *, cache: str | Path | None = None) -> Path:
    """Where the upstream file is: under ``clinosim/codes/upstream/`` for a bundled source, in the terminology cache
    for a fetch-required one. A fetch-required file that is not in the cache raises
    :class:`clinosim.codes.fetched.FetchedContentMissingError` (the same guidance as any fetched source). The path
    is not checked against the hash; :func:`table` does that on the first read."""
    source = _sources.source(source_id)
    entry = manifest_entry(source_id, file)
    if source.distribution == "bundled":
        return UPSTREAM_DIR / entry.file
    path = fetched.content_dir(source_id, cache=cache) / entry.file
    if not path.is_file():
        raise fetched.FetchedContentMissingError(
            fetched.message(
                "absent_content",
                fetched.message_language(None),
                source=source_id,
                cache=path.parent,
                command=fetched.fetch_command(source, ""),
            ),
            [fetched.Missing(source, "not-installed")],
        )
    return path


def _verify(path: Path, entry: UpstreamFile) -> None:
    """Check the SHA-256 of ``path`` against the manifest once per process."""
    with _lock:
        if path in _verified:
            return
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(_CHUNK):
                digest.update(chunk)
    except FileNotFoundError as exc:
        raise UpstreamFileError(f"{path} is missing; the manifest lists {entry.file}") from exc
    if digest.hexdigest() != entry.sha256:
        raise UpstreamFileError(
            f"{path.name} does not match the SHA-256 in clinosim/codes/sources.yaml "
            f"(expected {entry.sha256}, found {digest.hexdigest()}); an upstream file is used exactly as published"
        )
    with _lock:
        _verified.add(path)


def _read_rows(
    lines: Iterable[str],
    format_: str,
    key: str,
    keys: frozenset[str] | None,
    label: str,
    columns: list[str] | None = None,
) -> dict[str, Row]:
    """The rows of a delimited text, by key column; only the keys in ``keys`` when it is given. ``columns`` names
    the columns of a text the owner published without a header row; the key column's padding (blanks the owner
    adds to align a column) is not part of the key."""
    reader = csv.reader(lines, delimiter=_DELIMITERS[format_], quoting=_QUOTING[format_])
    header = list(columns) if columns else next(reader, None)
    if not header or key not in header:
        raise UpstreamFileError(f"{label}: the header has no column {key!r}")
    at = header.index(key)
    out: dict[str, Row] = {}
    for fields in reader:
        if len(fields) != len(header):
            continue  # a blank line, as the owner's file may end with one
        ident = fields[at].strip()
        if keys is None or ident in keys:
            out[ident] = dict(zip(header, fields, strict=True))
    return out


def _read_fixed(
    lines: Iterable[str], fields: list[FixedField], key: str, keys: frozenset[str] | None, label: str
) -> dict[str, Row]:
    """The rows of a fixed-width text (no header row, no separator), by key column; only the keys in ``keys`` when it
    is given. Each field is cut at the character positions the manifest gives (counted from 1, both ends inclusive,
    the last field may run to the end of the line); blanks the owner adds to align a column are not part of a value.
    The line end is not part of the last field. A line whose key is blank (a blank line) is skipped."""
    spans = [(f.name, f.start - 1, f.end) for f in fields]
    key_span = next(((s, e) for name, s, e in spans if name == key), None)
    if key_span is None:
        raise UpstreamFileError(f"{label}: the fields have no column {key!r}")
    key_start, key_end = key_span
    out: dict[str, Row] = {}
    for line in lines:
        line = line.rstrip("\r\n")
        ident = line[key_start:key_end].strip()
        if not ident or (keys is not None and ident not in keys):
            continue
        out[ident] = {name: line[start:end].strip() for name, start, end in spans}
    return out


def _parse_member(stream: IO[bytes], member: UpstreamMember, keys: frozenset[str] | None, label: str) -> Any:
    if member.format == "json":
        return json.load(stream)
    text = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    if member.format == "fixed-width":
        return _read_fixed(text, member.fields, str(member.key), keys, label)
    return _read_rows(text, member.format, str(member.key), keys, label, member.columns)


def _parse(path: Path, entry: UpstreamFile, member: str | None, keys: frozenset[str] | None) -> Any:
    label = f"{entry.file}:{member}" if member else entry.file
    if entry.format == "document":
        raise ValueError(f"{entry.file} is a document that ships beside the data files; it is not a table")
    if entry.format == "json":
        with path.open("rb") as stream:
            return json.load(stream)
    if entry.format in _DELIMITERS:
        with path.open(encoding=entry.encoding, newline="") as text:
            return _read_rows(text, entry.format, str(entry.key), keys, label, entry.columns)
    wanted = [m for m in entry.members if member in (None, m.name)]
    if member is None and len(entry.members) > 1:
        raise ValueError(f"{entry.file} lists several members; name one: {[m.name for m in entry.members]}")
    if not wanted:
        raise KeyError(f"{entry.file} has no member {member!r}; known: {[m.name for m in entry.members]}")
    chosen = wanted[0]
    if entry.format == "zip-member":
        with zipfile.ZipFile(path) as archive:
            try:
                handle = archive.open(chosen.name)
            except KeyError as exc:
                raise UpstreamFileError(f"{entry.file} has no member {chosen.name!r}") from exc
            with handle:
                return _parse_member(handle, chosen, keys, label)
    with tarfile.open(path, "r:*") as package:
        extracted = package.extractfile(chosen.name)
        if extracted is None:
            raise UpstreamFileError(f"{entry.file} has no member {chosen.name!r}")
        with extracted:
            return _parse_member(extracted, chosen, keys, label)


def table(
    source_id: str,
    member: str | None = None,
    *,
    file: str | None = None,
    keys: Iterable[str] | None = None,
    cache: str | Path | None = None,
) -> Any:
    """The parsed upstream file (or its ``member``) of ``source_id``, read once per process.

    A ``tsv``/``csv``/``psv`` file or member, or a ``fixed-width`` member, gives ``{key: {column: text}}`` by the
    manifest's key column; a ``json``
    file or member gives the parsed JSON. ``keys`` keeps only the rows of those keys (a caller that needs a few
    thousand of hundreds of thousands of rows holds only those); the same ``keys`` give the same cached table, so
    every caller passes the one set it needs. The first read checks the file's SHA-256 against the manifest and raises
    :class:`UpstreamFileError` on a mismatch. A fetch-required file that is not installed raises
    :class:`clinosim.codes.fetched.FetchedContentMissingError`. The returned object is shared: do not change it.
    """
    entry = manifest_entry(source_id, file)
    wanted = None if keys is None else frozenset(str(k) for k in keys)
    name = member or ""
    cache_key: _Key = (source_id, f"{entry.file}:{name}", wanted)
    with _lock:
        if cache_key in _tables:
            return _tables[cache_key]
        path = file_path(source_id, entry.file, cache=cache)
        _verify(path, entry)
        parsed = _parse(path, entry, member, wanted)
        _tables[cache_key] = parsed
        _parses[(source_id, name or entry.file)] += 1
        return parsed


def release(source_id: str, member: str | None = None, *, file: str | None = None) -> None:
    """Drop the cached parse of an upstream file (or its ``member``) that a caller has reduced to what it needs, so
    the full parse is not kept in memory. The file is read again if asked for again."""
    entry = manifest_entry(source_id, file)
    name = f"{entry.file}:{member or ''}"
    with _lock:
        for key in [k for k in _tables if k[0] == source_id and k[1] == name]:
            del _tables[key]


def row(
    source_id: str,
    key: str,
    member: str | None = None,
    *,
    file: str | None = None,
    keys: Iterable[str] | None = None,
    cache: str | Path | None = None,
) -> Row | None:
    """The row of ``key`` in a table of an upstream file, or ``None`` when the file has no such row."""
    found: Row | None = table(source_id, member, file=file, keys=keys, cache=cache).get(str(key))
    return found


def value(
    source_id: str,
    key: str,
    column: str,
    member: str | None = None,
    *,
    file: str | None = None,
    keys: Iterable[str] | None = None,
    cache: str | Path | None = None,
) -> str | None:
    """One column of the row of ``key`` (for example a display), or ``None`` when the row or the column is absent."""
    found = row(source_id, key, member, file=file, keys=keys, cache=cache)
    return None if found is None else found.get(column)
