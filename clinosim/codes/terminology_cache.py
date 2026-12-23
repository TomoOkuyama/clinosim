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

import hashlib
import json
import logging
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from clinosim.codes.sources import Package, Source, UpstreamFile

__all__ = [
    "CACHE_ENV",
    "FetchError",
    "Location",
    "cache_dir",
    "content_dir_name",
    "fetch_file",
    "fetch_package",
    "install_for_validator",
    "locate_artifact",
    "locate_package",
    "package_dir_name",
]

_log = logging.getLogger(__name__)

CACHE_ENV = "CLINOSIM_TERMINOLOGY_DIR"
_MARKER = ".clinosim-package.json"
_FHIR_CACHE = Path("~/.fhir/packages")
_CHUNK = 1 << 20


class FetchError(RuntimeError):
    """A package could not be fetched, verified or extracted; the message says why."""


@dataclass(frozen=True)
class Location:
    """Where a package was found: its ``package/`` directory, the origin and the version it declares."""

    path: Path
    origin: str  # "env" | "cache" | "fhir-cache"
    version: str | None  # package.json version, None when there is no package.json


def package_dir_name(pkg: Package) -> str:
    return f"{pkg.id}#{pkg.version}"


def content_dir_name(source: Source) -> str:
    """A source's own directory in the cache: ``<source id>#<edition>`` (``user`` when it has no edition)."""
    return f"{source.id}#{source.edition or 'user'}"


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


def _installed(target: Path, pkg: Package) -> bool:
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
    if not force and _installed(target, pkg):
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
    return target / pkg.url.rsplit("/", 1)[-1] if _installed(target, pkg) else None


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


def install_for_validator(
    pkg: Package, home: str | os.PathLike[str], *, cache: str | os.PathLike[str] | None = None
) -> str:
    """Copy a fetched package into the validator's package cache ``<home>/.fhir/packages`` and
    return the ``<id>#<version>`` it is installed under (:func:`validator_package_name`).

    The copy comes from the clinosim cache only; a package that is not fetched raises ``FetchError``
    naming the fetch command. An older copy under the same name is replaced.
    """
    target = cache_dir(cache) / package_dir_name(pkg)
    if not _installed(target, pkg):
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
    return name
