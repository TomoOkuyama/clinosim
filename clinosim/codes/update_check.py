"""Find out whether a terminology source has published a newer edition than the one clinosim uses.

Each source in ``clinosim/codes/sources.yaml`` may declare an ``update_check`` (see
``clinosim.codes.sources.UpdateCheck``): where the owner lists its editions and how to compare them.
``check_source`` reads that listing with one short HTTP request and returns a result for the source:
``up-to-date``, ``newer available`` or ``unknown`` with the reason. A network failure, a changed page
or an edition that cannot be compared becomes ``unknown`` for that source only; it never raises, so
one broken listing does not hide the others. Standard library only, no retries, no personal data in
the request (the User-Agent is ``clinosim/<version>``).

The command that prints the results is ``clinosim terminology update --check``
(``clinosim/simulator/cli_terminology.py``); the rules are in
``docs/design-guides/terminology-sources-spec.md``.
"""

from __future__ import annotations

import datetime
import http.client
import json
import re
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass

from clinosim import __version__ as _clinosim_version
from clinosim.codes.sources import Source, UpdateCheck

__all__ = ["CheckResult", "check_source", "compare_editions"]

DEFAULT_TIMEOUT_SECONDS = 10.0
_MAX_BYTES = 8 * 1024 * 1024  # a listing larger than this is not a listing

UP_TO_DATE = "up-to-date"
NEWER = "newer available"
UNKNOWN = "unknown"

_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")


@dataclass(frozen=True)
class CheckResult:
    """The outcome for one source: its pinned edition, the newest published one and the verdict."""

    source_id: str
    current: str | None
    latest: str | None
    status: str  # up-to-date, newer available, unknown
    reason: str | None = None  # why the status is unknown

    def to_dict(self) -> dict[str, str | None]:
        """The result as a plain dict (for ``--json``)."""
        return asdict(self)


def _http_get(url: str, timeout: float) -> str:
    """One GET with a short timeout and no retry; raises ``OSError`` or ``ValueError`` on any failure."""
    request = urllib.request.Request(url, headers={"User-Agent": f"clinosim/{_clinosim_version}"})
    if not url.lower().startswith("https://"):
        raise ValueError("only https listings are read")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310  (https checked above)
            data = response.read(_MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise OSError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise OSError(str(exc.reason)) from exc
    if len(data) > _MAX_BYTES:
        raise ValueError("listing is larger than 8 MiB")
    return data.decode("utf-8", errors="replace")


def _semver_key(text: str) -> tuple[int, int, int, int, tuple[str, ...]] | None:
    """A sortable key for ``major.minor.patch[-pre]`` (a release sorts after its pre-releases); None if not semver."""
    m = _SEMVER.match(text.strip())
    if not m:
        return None
    pre = m.group(4)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, tuple(pre.split(".")) if pre else ())


def _parse(text: str, scheme: str, date_format: str | None) -> object | None:
    """The comparable value of an edition string under a scheme, or None when it does not fit the scheme."""
    text = text.strip()
    if scheme == "semver":
        return _semver_key(text)
    if scheme == "year":
        m = re.search(r"\d{4}", text)
        return int(m.group()) if m else None
    try:
        if date_format:
            return datetime.datetime.strptime(text, date_format).date()
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def compare_editions(current: str, latest: str, check: UpdateCheck) -> str | None:
    """``"newer"`` or ``"same"`` when ``latest`` is newer than / not newer than ``current`` under the scheme.

    Returns None when either edition does not fit the scheme. ``current`` is always written in the
    manifest's own form (ISO date, ``FY2027``, semver); ``latest`` may use ``check.date_format``.
    """
    cur = _parse(current, check.scheme, None)
    new = _parse(latest, check.scheme, check.date_format)
    if cur is None or new is None:
        return None
    return "newer" if new > cur else "same"  # type: ignore[operator]


def _newest(candidates: list[str], check: UpdateCheck) -> str | None:
    """The newest candidate under the scheme (pre-releases only when no release exists); None if none parse."""
    parsed = [(v, _parse(v, check.scheme, check.date_format)) for v in candidates]
    usable = [(v, k) for v, k in parsed if k is not None]
    if check.scheme == "semver":
        releases = [(v, k) for v, k in usable if "-" not in v]
        usable = releases or usable
    if not usable:
        return None
    return max(usable, key=lambda vk: vk[1])[0]  # type: ignore[arg-type,return-value]


def _discover(check: UpdateCheck, timeout: float) -> str | None:
    """The newest published edition named by the listing; None if the listing names no usable edition."""
    if check.kind == "fhir-package-registry":
        body = json.loads(_http_get(f"{check.registry_url.rstrip('/')}/{check.package_id}", timeout))
        versions = list((body.get("versions") or {}).keys()) if isinstance(body, dict) else []
        return _newest([str(v) for v in versions], check)
    assert check.pattern is not None and check.url is not None
    return _newest(re.findall(check.pattern, _http_get(check.url, timeout)), check)


def check_source(source: Source, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> CheckResult:
    """Compare the source's pinned edition with the newest published one; never raises."""
    check = source.update_check
    if check is None:
        return CheckResult(source.id, source.edition, None, UNKNOWN, "not examined (no update_check in the manifest)")
    if check.kind == "none":
        return CheckResult(
            source.id, source.edition, None, UNKNOWN, "no stable machine-readable listing (see update_check.note)"
        )
    if source.edition is None:
        return CheckResult(source.id, None, None, UNKNOWN, "the manifest records no edition to compare")
    try:
        latest = _discover(check, timeout)
    except (
        OSError,
        ValueError,
        http.client.HTTPException,
    ) as exc:  # network failure, bad JSON (JSONDecodeError is a ValueError), non-https
        return CheckResult(source.id, source.edition, None, UNKNOWN, f"listing unavailable: {exc}")
    if latest is None:
        return CheckResult(source.id, source.edition, None, UNKNOWN, "the listing names no edition (page changed?)")
    verdict = compare_editions(source.edition, latest, check)
    if verdict is None:
        return CheckResult(
            source.id, source.edition, latest, UNKNOWN, f"cannot compare {source.edition!r} with {latest!r}"
        )
    return CheckResult(source.id, source.edition, latest, NEWER if verdict == "newer" else UP_TO_DATE)
