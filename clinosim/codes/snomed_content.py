"""Installs the SNOMED CT preferred terms clinosim writes next to SNOMED CT codes, from content the user may use.

clinosim ships no SNOMED CT description. ``clinosim terminology fetch snomed-ct`` reads the preferred US English term of
each concept clinosim uses (``clinosim/codes/data/snomed-ct.yaml`` lists the identifiers) from a SNOMED CT release
the user downloaded (``--snomed-rf2``: the International Edition, or the US Edition from the U.S. National Library of
Medicine) or from a terminology server the user is licensed to use (``--tx-server``; no server is a default). The result
is one file in the terminology cache, ``snomed-ct#user/displays.json``, with the edition it came from. Generation reads
it through ``clinosim.codes.fetched.snomed_displays``.

The rules are in ``docs/design-guides/fetched-terminology-spec.md`` (section on SNOMED CT). Imports ``clinosim.codes``
modules for the cache and the manifest only; standard library otherwise.
"""

from __future__ import annotations

import csv
import datetime
import http
import io
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from clinosim.codes import fetched
from clinosim.codes import sources as _sources
from clinosim.codes.terminology_cache import cache_dir
from clinosim.datafiles import load_data_yaml

__all__ = [
    "SnomedContentError",
    "install",
    "lookup_tx_server",
    "read_rf2",
    "load_used_ids",
]

_REGISTRY = Path(__file__).resolve().parent / "data" / "snomed-ct.yaml"
SYSTEM = "http://snomed.info/sct"

# SNOMED CT RF2 constants (the release format's own identifiers).
_SYNONYM = "900000000000013009"
_FSN = "900000000000003001"
_PREFERRED = "900000000000548007"
_US_ENGLISH = "900000000000509007"
_GB_ENGLISH = "900000000000508004"

_USER_AGENT = "clinosim-terminology-fetch"


class SnomedContentError(RuntimeError):
    """The SNOMED CT content could not be read or fetched; the message says why."""


def load_used_ids() -> list[str]:
    """The SNOMED CT concept identifiers clinosim uses (the keys of ``codes/data/snomed-ct.yaml``), in numeric order."""
    return sorted((str(c) for c in (load_data_yaml(_REGISTRY).get("codes") or {})), key=int)


# --------------------------------------------------------------------------- #
# A release the user downloaded (RF2)


def _open_rf2_files(root: Path) -> Iterator[tuple[str, io.TextIOBase]]:
    """Yield ``(file name, text stream)`` of each Description and Language snapshot file in a directory or zip."""
    wanted = re.compile(r"(sct2_Description_Snapshot|der2_cRefset_LanguageSnapshot)[^/]*\.txt$")
    if root.is_file() and root.suffix.lower() == ".zip":
        with zipfile.ZipFile(root) as zf:
            for name in sorted(zf.namelist()):
                if wanted.search(name):
                    with zf.open(name) as raw:
                        yield name, io.TextIOWrapper(raw, encoding="utf-8", newline="")
        return
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*.txt") if wanted.search(p.as_posix()))
    for path in files:
        with path.open(encoding="utf-8", newline="") as stream:
            yield path.as_posix(), stream


def _rows(stream: io.TextIOBase) -> Iterator[dict[str, str]]:
    yield from csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE)


def read_rf2(path: str | os.PathLike[str], ids: list[str] | None = None) -> tuple[str, dict[str, dict[str, str]]]:
    """``(edition label, {concept id: {"en": preferred term, "fsn": fully specified name}})`` from an RF2 release.

    ``path`` is the release directory, a zip of it, or one Description snapshot file; the Description and Language
    refset snapshots under it are read. The preferred term is the active synonym that the US English language refset
    marks preferred (the British English one when the US refset does not); the fully specified name is the active FSN.
    A concept absent from the release is left out (the caller reports it). The edition label is built from the file
    names (for example ``INT 20250201``), the same label the output notice prints.

    Raises :class:`SnomedContentError` when the path holds no Description snapshot or no language refset.
    """
    root = Path(path).expanduser()
    if not root.exists():
        raise SnomedContentError(f"{root} does not exist")
    wanted = set(ids if ids is not None else load_used_ids())
    descriptions: dict[str, tuple[str, str, str, str]] = {}  # description id -> (effective time, concept, type, term)
    refsets: dict[
        str, dict[str, tuple[str, str]]
    ] = {}  # description id -> {refset id: (effective time, acceptability)}
    editions: set[str] = set()
    seen_description = seen_language = False
    for name, stream in _open_rf2_files(root):
        label = re.search(r"_([A-Z0-9]+)_(\d{8})\.txt$", name)
        if "Description" in name:
            seen_description = True
            if label:
                editions.add(f"{label.group(1)} {label.group(2)}")
            for row in _rows(stream):
                if row["active"] != "1" or row["conceptId"] not in wanted:
                    continue
                known = descriptions.get(row["id"])
                if known is None or known[0] <= row["effectiveTime"]:
                    descriptions[row["id"]] = (row["effectiveTime"], row["conceptId"], row["typeId"], row["term"])
        else:
            seen_language = True
            for row in _rows(stream):
                if row["active"] == "1":
                    per = refsets.setdefault(row["referencedComponentId"], {})
                    known_ref = per.get(row["refsetId"])
                    if known_ref is None or known_ref[0] <= row["effectiveTime"]:
                        per[row["refsetId"]] = (row["effectiveTime"], row["acceptabilityId"])
    if not seen_description:
        raise SnomedContentError(f"no Description snapshot file (sct2_Description_Snapshot*.txt) found in {root}")
    if not seen_language:
        raise SnomedContentError(f"no language refset snapshot (der2_cRefset_LanguageSnapshot*.txt) found in {root}")
    out: dict[str, dict[str, str]] = {}
    rank_of: dict[str, int] = {}
    for desc_id in sorted(descriptions):
        _time, concept, kind, term = descriptions[desc_id]
        entry = out.setdefault(concept, {})
        if kind == _FSN:
            entry["fsn"] = term
        elif kind == _SYNONYM:
            per = refsets.get(desc_id, {})
            for rank, refset in enumerate((_US_ENGLISH, _GB_ENGLISH)):
                if per.get(refset, ("", ""))[1] == _PREFERRED and rank < rank_of.get(concept, 9):
                    entry["en"] = term
                    rank_of[concept] = rank
                    break
    found = {c: v for c, v in out.items() if "en" in v}
    return ", ".join(sorted(editions)) or "unknown", found


# --------------------------------------------------------------------------- #
# A terminology server the user is licensed to use


def _get_json(url: str, timeout: float, retries: int = 4) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/fhir+json", "User-Agent": _USER_AGENT})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310  (the user names the server)
                data = json.loads(response.read().decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except urllib.error.HTTPError as exc:
            if (
                exc.code in (http.HTTPStatus.TOO_MANY_REQUESTS, http.HTTPStatus.SERVICE_UNAVAILABLE)
                and attempt < retries
            ):
                wait = exc.headers.get("Retry-After", "")
                time.sleep(float(wait) if wait.isdigit() else 2.0 * (attempt + 1))
                continue
            if exc.code == http.HTTPStatus.NOT_FOUND:
                return {}
            raise SnomedContentError(f"{url}: HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
            if attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            raise SnomedContentError(f"{url}: {exc}") from exc
    return {}


def _parameter(parameters: dict[str, Any], name: str) -> str:
    for item in parameters.get("parameter", []):
        if item.get("name") == name:
            return str(item.get("valueString") or item.get("valueCode") or "")
    return ""


def lookup_tx_server(
    base_url: str, ids: list[str] | None = None, *, delay: float = 0.3, timeout: float = 30.0
) -> tuple[str, dict[str, dict[str, str]]]:
    """``(edition label, {concept id: {"en": preferred term}})`` read with ``CodeSystem/$lookup`` of a server.

    The server is one the user is licensed to use.

    One request per concept, one after another, ``delay`` seconds apart; a ``429`` or ``503`` answer is waited out
    (``Retry-After``). A concept the server does not know is left out. The edition label is the version the
    server reports.
    """
    base = base_url.rstrip("/")
    if not base.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        raise SnomedContentError("--tx-server needs an https:// address (http:// only for localhost)")
    out: dict[str, dict[str, str]] = {}
    versions: set[str] = set()
    for i, code in enumerate(ids if ids is not None else load_used_ids()):
        if i:
            time.sleep(delay)
        query = urllib.parse.urlencode({"system": SYSTEM, "code": code, "displayLanguage": "en-US", "_format": "json"})
        data = _get_json(f"{base}/CodeSystem/$lookup?{query}", timeout)
        shown = _parameter(data, "display")
        if shown:
            out[code] = {"en": shown}
            version = _parameter(data, "version")
            if version:
                versions.add(version)
    return ", ".join(sorted(versions)) or "unknown", out


# --------------------------------------------------------------------------- #
# Install


def install(
    edition: str,
    origin: str,
    concepts: dict[str, dict[str, str]],
    *,
    cache: str | os.PathLike[str] | None = None,
    now: datetime.datetime | None = None,
) -> tuple[Path, list[str]]:
    """Write the preferred terms into the terminology cache; return ``(directory, ids clinosim uses that are absent)``.

    Only the concepts clinosim uses are written, and only their preferred term (``en``). The file records the edition
    and where it came from. The old content is replaced as a whole, and an empty result is refused.
    """
    wanted = load_used_ids()
    kept = {c: {"en": concepts[c]["en"]} for c in wanted if concepts.get(c, {}).get("en")}
    if not kept:
        raise SnomedContentError("none of the SNOMED CT concepts clinosim uses was found; nothing was installed")
    source = _sources.source(fetched.SNOMED_SOURCE)
    target = cache_dir(cache) / f"{source.id}#{source.edition or 'user'}"
    stamp = (now or datetime.datetime.fromtimestamp(time.time(), datetime.UTC)).isoformat(timespec="seconds")
    payload = {"edition": edition, "origin": origin, "installed_at": stamp, "concepts": kept}
    staging = target.with_name(target.name + ".tmp")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    (staging / fetched.SNOMED_FILE).write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True), "utf-8"
    )
    if target.exists():
        shutil.rmtree(target)
    staging.replace(target)
    return target, [c for c in wanted if c not in kept]
