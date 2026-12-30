"""Find and download the external terminology packages that clinosim reads.

Some code lists and FHIR profile packages (for example the Japanese JP-CLINS
package) are not shipped with clinosim; users download them once into a local
cache. This module knows where that cache is, finds a package in it, and
downloads and checks a package. It affects which codes and displays can appear
in the generated FHIR output and which packages the validators use.

Resolution order, the cache layout and the fetch rules are in
``docs/design-guides/terminology-sources-spec.md`` (sections 4 and 10). The
package ids, versions, URLs and checksums come from the manifest
(``clinosim.codes.sources``); nothing here names an edition. Standard library
only; imports ``clinosim.codes.sources`` and nothing above it, so a loader of
any layer may call :func:`locate_package`.
"""

from __future__ import annotations

import datetime
import hashlib
import importlib
import json
import logging
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from clinosim.codes.sources import Package, Source, UpstreamFile

__all__ = [
    "CACHE_ENV",
    "FetchError",
    "Location",
    "RollingPageError",
    "cache_dir",
    "content_dir_name",
    "fetch_file",
    "fetch_package",
    "fetch_rolling_file",
    "find_rolling_link",
    "install_for_validator",
    "install_rolling_file",
    "locate_artifact",
    "locate_package",
    "package_dir_name",
    "rolling_editions",
    "rolling_file_name",
    "rolling_marker",
]

_log = logging.getLogger(__name__)

CACHE_ENV = "CLINOSIM_TERMINOLOGY_DIR"
_MARKER = ".clinosim-package.json"
_FHIR_CACHE = Path("~/.fhir/packages")
_CHUNK = 1 << 20


class FetchError(RuntimeError):
    """A package could not be fetched, verified or extracted; the message says why."""


class RollingPageError(FetchError):
    """The owner's page of a rolling file could not be read, or does not offer exactly one file of the expected name.
    ``page`` is its address and ``detail`` what went wrong; the command line turns both into guidance."""

    def __init__(self, page: str, detail: str) -> None:
        super().__init__(f"{page}: {detail}")
        self.page = page
        self.detail = detail


@dataclass(frozen=True)
class Location:
    """Where a package was found: its ``package/`` directory, the origin and the version it declares."""

    path: Path
    origin: str  # "env" | "cache" | "fhir-cache"
    version: str | None  # package.json version, None when there is no package.json


def package_dir_name(pkg: Package) -> str:
    return f"{pkg.id}#{pkg.version}"


def content_dir_name(source: Source, edition: str | None = None) -> str:
    """A source's own directory in the cache: ``<source id>#<edition>`` (``user`` when it has no edition). A rolling
    source has one directory per edition it holds, so its callers give the ``edition`` (``YYYYMMDD``)."""
    return f"{source.id}#{edition or source.edition or 'user'}"


def cache_dir(override: str | os.PathLike[str] | None = None) -> Path:
    """The clinosim terminology cache: ``override``, else ``$CLINOSIM_TERMINOLOGY_DIR``, else
    ``terminology`` inside ``clinosim`` in the platform's user cache directory."""
    if override:
        return Path(override).expanduser()
    if env := os.environ.get(CACHE_ENV):
        return Path(env).expanduser()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "clinosim" / "terminology"


def _declared(directory: Path) -> tuple[str | None, str | None]:
    """``(name, version)`` from ``directory/package.json``; ``(None, None)`` when absent or unreadable."""
    try:
        data = json.loads((directory / "package.json").read_text(encoding="utf-8"))
        return data.get("name"), data.get("version")
    except (OSError, ValueError):
        return None, None


def _has_required(directory: Path, pkg: Package) -> bool:
    return directory.is_dir() and all((directory / f).is_file() for f in pkg.required_files)


def locate_package(pkg: Package, *, cache: str | os.PathLike[str] | None = None) -> Location | None:
    """Resolve a fetched package in the order of spec section 4, or None.

    1. the directory named by ``pkg.env_dir_var`` (a merged directory is allowed);
    2. the clinosim cache, ``<cache>/<id>#<version>/package``;
    3. the FHIR package cache, ``~/.fhir/packages/<id>#<version>/package`` (``-`` also accepted).

    A location counts when every file in ``pkg.required_files`` is present. A package
    without ``required_files`` counts when its directory exists. The first hit wins and
    is logged at debug level; an environment directory whose ``package.json`` names this
    package at another version logs a warning (the files are still used).
    """
    candidates: list[tuple[str, Path]] = []
    if pkg.env_dir_var and (env := os.environ.get(pkg.env_dir_var)):
        candidates.append(("env", Path(env).expanduser()))
    candidates.append(("cache", cache_dir(cache) / package_dir_name(pkg) / "package"))
    for sep in ("#", "-"):
        candidates.append(("fhir-cache", _FHIR_CACHE.expanduser() / f"{pkg.id}{sep}{pkg.version}" / "package"))
    for origin, directory in candidates:
        if not _has_required(directory, pkg):
            continue
        name, version = _declared(directory)
        if origin == "env" and name == pkg.id and version != pkg.version:
            _log.warning(
                "%s=%s holds %s %s; clinosim is verified against %s (spec terminology-sources section 4)",
                pkg.env_dir_var,
                directory,
                pkg.id,
                version,
                pkg.version,
            )
        _log.debug("terminology package %s#%s resolved from %s: %s", pkg.id, pkg.version, origin, directory)
        return Location(directory, origin, version)
    return None


# --------------------------------------------------------------------------- #
# Fetch


def _download(url: str, dest: Path) -> str:
    """Download ``url`` to ``dest``; return its SHA256. Raises ``FetchError`` on a network failure."""
    h = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "clinosim-terminology-fetch"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, dest.open("wb") as out:  # noqa: S310
            while chunk := response.read(_CHUNK):
                h.update(chunk)
                out.write(chunk)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise FetchError(f"cannot download {url}: {exc}") from exc
    return h.hexdigest()


def _safe_extract(archive: Path, dest: Path) -> None:
    """Extract a ``.tgz`` into ``dest``, refusing absolute paths, ``..`` and anything but files and directories."""
    root = dest.resolve()
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = tar.getmembers()
            for m in members:
                name = m.name
                if name.startswith(("/", "\\")) or (len(name) > 1 and name[1] == ":"):
                    raise FetchError(f"unsafe archive member (absolute path): {name!r}")
                if ".." in Path(name.replace("\\", "/")).parts:
                    raise FetchError(f"unsafe archive member ('..'): {name!r}")
                if not (m.isfile() or m.isdir()):
                    raise FetchError(f"unsafe archive member (link or special file): {name!r}")
                if not (root / name).resolve().is_relative_to(root):
                    raise FetchError(f"unsafe archive member (outside the target): {name!r}")
            for m in members:
                m.mode = 0o755 if m.isdir() else 0o644
                if hasattr(tarfile, "data_filter"):
                    tar.extract(m, dest, filter="data")
                else:  # pragma: no cover - interpreters older than the tarfile filters
                    tar.extract(m, dest)
    except tarfile.TarError as exc:
        raise FetchError(f"not a readable .tgz archive: {exc}") from exc


def _is_installed(target: Path, pkg: Package) -> bool:
    """True when ``target`` holds this package, fetched and verified by us."""
    try:
        marker = json.loads((target / _MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    known = {pkg.sha256, *pkg.accepted_sha256, *(m.sha256 for m in pkg.mirrors)}
    if marker.get("sha256") not in known:
        return False
    if pkg.url and pkg.url.endswith(".jar"):
        return (target / pkg.url.rsplit("/", 1)[-1]).is_file()
    return _has_required(target / "package", pkg) and _declared(target / "package")[1] == pkg.version


def fetch_package(
    pkg: Package,
    *,
    cache: str | os.PathLike[str] | None = None,
    force: bool = False,
) -> tuple[Path, bool]:
    """Fetch one package into the cache; return ``(directory, downloaded)``.

    ``downloaded`` is False when the package was already present and verified (idempotent).
    Each URL (the package URL, then the mirrors) is tried in turn: its bytes must match that
    URL's SHA256, and a ``.tgz`` must be a safe archive whose ``package/package.json`` carries
    ``pkg.version``. A ``.jar`` artifact is stored as the file itself. The package lands in
    ``<cache>/<id>#<version>/`` atomically; a failed fetch leaves nothing behind.
    """
    if not pkg.url or not pkg.sha256:
        raise FetchError(f"{pkg.id}#{pkg.version} has no URL and checksum pinned in the manifest; nothing to fetch")
    root = cache_dir(cache)
    target = root / package_dir_name(pkg)
    if not force and _is_installed(target, pkg):
        return target, False
    root.mkdir(parents=True, exist_ok=True)
    sources = [(pkg.url, pkg.sha256)] + [(m.url, m.sha256) for m in pkg.mirrors]
    problems: list[str] = []
    with tempfile.TemporaryDirectory(dir=root, prefix=".fetch-") as tmp_name:
        tmp = Path(tmp_name)
        for url, expected in sources:
            archive = tmp / "download"
            try:
                actual = _download(url, archive)
                if actual != expected:
                    raise FetchError(f"SHA256 mismatch for {url}: expected {expected}, got {actual}")
                staged = tmp / "staged"
                if staged.exists():
                    shutil.rmtree(staged)
                staged.mkdir()
                if url.endswith(".jar"):
                    shutil.copyfile(archive, staged / url.rsplit("/", 1)[-1])
                else:
                    _safe_extract(archive, staged)
                    declared = _declared(staged / "package")[1]
                    if declared != pkg.version:
                        raise FetchError(
                            f"package.json version mismatch for {url}: expected {pkg.version}, got {declared}"
                        )
                    missing = [f for f in pkg.required_files if not (staged / "package" / f).is_file()]
                    if missing:
                        raise FetchError(f"{url} lacks the files clinosim reads: {missing}")
                (staged / _MARKER).write_text(
                    json.dumps({"id": pkg.id, "version": pkg.version, "url": url, "sha256": expected}, indent=2),
                    encoding="utf-8",
                )
            except FetchError as exc:
                problems.append(str(exc))
                continue
            if target.exists():
                shutil.rmtree(target)
            staged.rename(target)
            return target, True
    raise FetchError(f"could not fetch {pkg.id}#{pkg.version}:\n  " + "\n  ".join(problems))


def fetch_file(
    source: Source,
    entry: UpstreamFile,
    *,
    cache: str | os.PathLike[str] | None = None,
    force: bool = False,
) -> tuple[Path, bool]:
    """Fetch one plain file of a ``fetched-file`` source into the cache; return ``(path, downloaded)``.

    The file is the one ``entry`` (an ``upstream_files`` item of the manifest) names: it is downloaded from
    ``entry.url`` and its bytes must match ``entry.sha256``. It lands, unmodified and under the file name the manifest
    gives, in ``<cache>/<source id>#<edition>/`` atomically; a failed fetch leaves nothing behind. ``downloaded`` is
    False when the file was already there and matched (idempotent).
    """
    target_dir = cache_dir(cache) / content_dir_name(source)
    target = target_dir / entry.file
    if not force and target.is_file() and _sha256(target) == entry.sha256:
        return target, False
    cache_dir(cache).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache_dir(cache), prefix=".fetch-") as tmp_name:
        download = Path(tmp_name) / "download"
        actual = _download(entry.url, download)
        if actual != entry.sha256:
            raise FetchError(
                f"SHA256 mismatch for {entry.url}: expected {entry.sha256}, got {actual}. The owner may have "
                "published a new file; clinosim is verified against the pinned one only"
            )
        target_dir.mkdir(parents=True, exist_ok=True)
        download.replace(target)
    return target, True


_FILE_MARKER = ".clinosim-file.json"
_PAGE_LIMIT = 8 << 20
_HREF = re.compile(r"""href\s*=\s*["']([^"'#]+)""", re.IGNORECASE)


def rolling_file_name(source: Source, edition: str) -> str:
    """The file name of the rolling ``source``'s file in ``edition``: the name the manifest records for its known
    edition, with the edition replaced."""
    rolling = source.rolling
    if rolling is None:
        raise ValueError(f"{source.id} is not a rolling source")
    return source.upstream_files[0].file.replace(rolling.known_edition, edition)


def rolling_marker(source: Source, edition: str, *, cache: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """What the fetch (or the import) recorded about the file of ``edition``: ``page_url``, ``url``, ``sha256`` and
    ``retrieval_date`` (or ``origin: imported``). Empty when the directory holds a bare copy (a mirror)."""
    try:
        data = json.loads((cache_dir(cache) / content_dir_name(source, edition) / _FILE_MARKER).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def rolling_editions(source: Source, *, cache: str | os.PathLike[str] | None = None) -> list[tuple[str, Path]]:
    """Every edition of the rolling ``source`` in the cache as ``(edition, file path)``, newest first. An edition
    counts when its directory ``<source id>#<YYYYMMDD>`` holds the file."""
    root = cache_dir(cache)
    found: list[tuple[str, Path]] = []
    if root.is_dir():
        for directory in root.glob(f"{glob_escape(source.id)}#*"):
            edition = directory.name.split("#", 1)[1]
            path = directory / rolling_file_name(source, edition) if re.fullmatch(r"\d{8}", edition) else None
            if path is not None and path.is_file():
                found.append((edition, path))
    return sorted(found, reverse=True)


def glob_escape(text: str) -> str:
    """``text`` as a literal in a glob pattern."""
    return re.sub(r"([*?\[\]])", r"[\1]", text)


def _read_page(url: str) -> str:
    """The text of an HTML page. Raises :class:`RollingPageError` when it cannot be read."""
    request = urllib.request.Request(url, headers={"User-Agent": "clinosim-terminology-fetch"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            body = response.read(_PAGE_LIMIT + 1)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise RollingPageError(url, f"cannot read the page ({exc})") from exc
    if len(body) > _PAGE_LIMIT:
        raise RollingPageError(url, "the page is larger than expected")
    return body.decode("utf-8", errors="replace")


def find_rolling_link(source: Source, html: str) -> tuple[str, str]:
    """``(address, edition)`` of the one file the page ``html`` links that matches the source's ``link_pattern``.
    Raises :class:`RollingPageError` when it links none or links files of more than one address."""
    rolling = source.rolling
    if rolling is None:
        raise ValueError(f"{source.id} is not a rolling source")
    found: dict[str, str] = {}
    for href in _HREF.findall(html):
        parts = urllib.parse.urlsplit(urllib.parse.urljoin(rolling.page_url, href.strip()))
        match = re.search(rolling.link_pattern + r"$", parts.path)
        if match:  # the same file linked with another query string is the same file
            found[urllib.parse.urlunsplit(parts._replace(query="", fragment=""))] = match.group(1)
    if len(found) != 1:
        what = "no link" if not found else f"{len(found)} links ({', '.join(sorted(found))})"
        raise RollingPageError(rolling.page_url, f"expected one link matching {rolling.link_pattern}, found {what}")
    (address, edition), *_ = found.items()
    return address, edition


def _verify_rolling(source: Source, path: Path, edition: str) -> None:
    """Run the source's verifier on a downloaded or imported file; its complaint becomes a :class:`FetchError`."""
    assert source.rolling is not None
    module, _, name = source.rolling.verifier.partition(":")
    try:
        getattr(importlib.import_module(module), name)(path, edition)
    except ValueError as exc:
        raise FetchError(f"{path.name} is not the expected master file: {exc}") from exc


def _store_rolling(source: Source, staged: Path, edition: str, marker: dict[str, str], cache: Path) -> Path:
    """Move a verified file into ``<cache>/<source id>#<edition>/`` with its marker, atomically."""
    name = rolling_file_name(source, edition)
    target_dir = cache / content_dir_name(source, edition)
    with tempfile.TemporaryDirectory(dir=cache, prefix=".fetch-") as tmp_name:
        stage_dir = Path(tmp_name) / "dir"
        stage_dir.mkdir()
        shutil.copyfile(staged, stage_dir / name)
        (stage_dir / _FILE_MARKER).write_text(json.dumps(marker, indent=2, sort_keys=True), encoding="utf-8")
        if target_dir.exists():
            shutil.rmtree(target_dir)
        stage_dir.rename(target_dir)
    return target_dir / name


def fetch_rolling_file(
    source: Source,
    *,
    cache: str | os.PathLike[str] | None = None,
    force: bool = False,
    update: bool = False,
) -> tuple[Path, bool, str]:
    """Fetch the current file of a rolling source; return ``(path, downloaded, edition)``.

    An edition already in the cache is used as it is and the owner's page is not read, so a run (or CI) that holds an
    edition does not depend on the owner's site; ``update`` reads the page and downloads its edition when the cache
    does not hold it, ``force`` downloads it again. The page's one matching link is downloaded, checked by the source's
    verifier (no pinned hash) and stored unmodified with a marker recording the page, the address, the SHA-256 and the
    date. Raises :class:`RollingPageError` when the page cannot be read or offers no single matching link, and
    :class:`FetchError` for a download or a verification that fails; nothing is left behind then.
    """
    rolling = source.rolling
    if rolling is None:
        raise ValueError(f"{source.id} is not a rolling source")
    have = rolling_editions(source, cache=cache)
    if have and not (force or update):
        return have[0][1], False, have[0][0]
    address, edition = find_rolling_link(source, _read_page(rolling.page_url))
    root = cache_dir(cache)
    target = root / content_dir_name(source, edition) / rolling_file_name(source, edition)
    if target.is_file() and not force:
        return target, False, edition
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, prefix=".fetch-") as tmp_name:
        download = Path(tmp_name) / "download"
        digest = _download(address, download)
        _verify_rolling(source, download, edition)
        marker = {
            "source": source.id,
            "edition": edition,
            "page_url": rolling.page_url,
            "url": address,
            "sha256": digest,
            "retrieval_date": datetime.datetime.now(datetime.UTC).date().isoformat(),
        }
        return _store_rolling(source, download, edition, marker, root), True, edition


def install_rolling_file(
    source: Source, path: str | os.PathLike[str], *, cache: str | os.PathLike[str] | None = None
) -> tuple[Path, str]:
    """Install a file the user downloaded themselves (``clinosim terminology import``); return ``(path, edition)``.

    The edition is read from the file name as the source's link pattern describes it, and the file is checked by the
    source's verifier like a fetched one. Raises :class:`FetchError` when the name does not match or the check fails.
    """
    rolling = source.rolling
    if rolling is None:
        raise ValueError(f"{source.id} is not a rolling source")
    given = Path(path).expanduser()
    match = re.search(rolling.link_pattern + r"$", given.name)
    if not given.is_file() or match is None:
        raise FetchError(f"{given} is not a file named like {rolling.link_pattern} (the owner's file name)")
    edition = match.group(1)
    _verify_rolling(source, given, edition)
    root = cache_dir(cache)
    root.mkdir(parents=True, exist_ok=True)
    marker = {
        "source": source.id,
        "edition": edition,
        "origin": "imported",
        "sha256": _sha256(given),
        "retrieval_date": datetime.datetime.now(datetime.UTC).date().isoformat(),
    }
    return _store_rolling(source, given, edition, marker, root), edition


def _sha256(path: Path) -> str:
    """The SHA-256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------- #
# The FHIR validator (spec section 4b)


def locate_artifact(pkg: Package, *, cache: str | os.PathLike[str] | None = None) -> Path | None:
    """The file of a fetched ``.jar`` artifact (the validator) in the cache, or None when absent or unverified."""
    if not (pkg.url and pkg.url.endswith(".jar")):
        raise ValueError(f"{pkg.id}#{pkg.version} is not a single-file artifact")
    target = cache_dir(cache) / package_dir_name(pkg)
    return target / pkg.url.rsplit("/", 1)[-1] if _is_installed(target, pkg) else None


def validator_package_name(pkg: Package) -> str:
    """``<id>#<version>`` the validator expands this package under: the manifest alias when
    one is declared (an IG that depends on a package no registry serves), else the package's own."""
    return f"{pkg.alias_id or pkg.id}#{pkg.alias_version or pkg.version}"


def _drop_loinc_fragment(package_dir: Path) -> list[str]:
    """Remove a LOINC CodeSystem from a package copied for the validator (Issues #4735, #4920).

    The validator sends a loaded code system to the terminology server as a tx-resource; from
    2026-12-07 tx.fhir.org refuses LOINC sent that way, failing every LOINC-coded element.
    tx.fhir.org holds the full LOINC, so the package's copy (file, ``.index.json`` entry and the
    ``.index.db`` the validator rebuilds) is dropped and the server checks LOINC codes itself.
    This holds whether the package marks it a fragment (jpfhir-terminology 2.2606.0) or complete
    (2.2608.0 and later), and whether or not the package carries an ``.index.json``. The Japanese
    display supplement of LOINC is a different CodeSystem and stays.
    """
    index_path = package_dir / ".index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else None
    dropped = [
        e["filename"]
        for e in (index or {}).get("files", [])
        if e.get("resourceType") == "CodeSystem" and e.get("url") == "http://loinc.org"
    ]
    if index is None:
        # A package without an index (jpfhir-terminology 2.2608.0): read the CodeSystem files themselves.
        for path in sorted(package_dir.glob("CodeSystem-*.json")):
            try:
                resource = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if isinstance(resource, dict) and resource.get("url") == "http://loinc.org":
                dropped.append(path.name)
    if not dropped:
        return []
    for name in dropped:
        (package_dir / name).unlink(missing_ok=True)
    if index is not None:
        index["files"] = [e for e in index["files"] if e["filename"] not in dropped]
        index_path.write_text(json.dumps(index), encoding="utf-8")
    (package_dir / ".index.db").unlink(missing_ok=True)
    return dropped


def _add_validator_dependencies(package_dir: Path, pkg: Package) -> None:
    """Declare the manifest's ``validator_dependencies`` in the package.json of a copy made for the validator.

    The validator loads what package.json declares. An IG whose package.json omits packages its
    profiles build on (jp-eCSCLINS.r4 omits JP Core and jpfhir-terminology) would be checked
    without them. A dependency the owner declares is kept as declared.
    """
    if not pkg.validator_dependencies:
        return
    path = package_dir / "package.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["dependencies"] = {**pkg.validator_dependencies, **(data.get("dependencies") or {})}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def install_for_validator(
    pkg: Package, home: str | os.PathLike[str], *, cache: str | os.PathLike[str] | None = None
) -> str:
    """Copy a fetched package into the validator's package cache ``<home>/.fhir/packages`` and
    return the ``<id>#<version>`` it is installed under (:func:`validator_package_name`).

    The copy comes from the clinosim cache only; a package that is not fetched raises ``FetchError``
    naming the fetch command. An older copy under the same name is replaced.
    """
    target = cache_dir(cache) / package_dir_name(pkg)
    if not _is_installed(target, pkg):
        raise FetchError(
            f"{package_dir_name(pkg)} is not in the cache {cache_dir(cache)}; "
            "run `clinosim terminology fetch --country <cc> --with-validation`"
        )
    name = validator_package_name(pkg)
    dest = Path(home).expanduser() / ".fhir" / "packages" / name
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    shutil.copytree(target / "package", dest / "package")
    _drop_loinc_fragment(dest / "package")
    _add_validator_dependencies(dest / "package", pkg)
    return name
