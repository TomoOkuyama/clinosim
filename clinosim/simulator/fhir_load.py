"""Send a generated FHIR cohort to a FHIR server through the standard REST interface (``clinosim load``).

The loader streams ``<output dir>/fhir_r4/*.ndjson`` one line at a time, groups the resources of each type into
Bundles of ``PUT <type>/<id>`` entries (ids and references stay as generated), and POSTs them to the server base in
the load order of ``clinosim/config/fhir_load.yaml``. With the method ``import`` it instead hands the server the URLs
of the files (``fhir_import.py``, the FHIR Bulk Data ``$import`` operation). It uses only ``httpx`` and the standard
library. Header values and tokens are never written to the output or to an error message.
"""

from __future__ import annotations

import email.utils
import json
import os
import re
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml

__all__ = [
    "LoadError",
    "LoadSettings",
    "TypeSummary",
    "build_headers",
    "iter_bundles",
    "load_config",
    "load_cohort",
    "ordered_types",
    "parse_header",
]

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "fhir_load.yaml"
_REFERENCE_ERROR = re.compile(r"HAPI-1094|Invalid reference|not found, specified in path|no such resource", re.I)

# Replaced in tests so the retry backoff does not wait.
_sleep: Callable[[float], None] = time.sleep


class LoadError(Exception):
    """A usage problem (a bad header, a missing directory, an empty token variable). The message is safe to print."""


def load_config() -> dict[str, Any]:
    """Read the ``clinosim/config/fhir_load.yaml`` settings."""
    with open(_CONFIG_PATH, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    return dict(cfg)


@dataclass
class LoadSettings:
    """What one ``clinosim load`` run was asked to do."""

    server: str | None
    batch_size: int
    method: str
    headers: dict[str, str]
    timeout: float
    max_retries: int
    backoff_initial: float
    backoff_max: float
    retry_statuses: frozenset[int]
    continue_on_error: bool
    dry_run_dir: Path | None
    types: list[str] | None
    error_messages_per_type: int
    error_message_max_chars: int
    secrets: list[str] = field(default_factory=list)
    # Only used by method "import" (fhir_import.py).
    source_base_url: str | None = None
    import_timeout: float = 3600.0
    import_poll_max: float = 300.0


@dataclass
class TypeSummary:
    """Counts of one resource type: entries sent, accepted and rejected, and the first error messages."""

    sent: int = 0
    succeeded: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def parse_header(text: str) -> tuple[str, str]:
    """Split a ``Name: value`` command-line header; the error never repeats the value."""
    name, sep, value = text.partition(":")
    name = name.strip()
    if not sep or not name or re.search(r"[\s]", name):
        raise LoadError("--header must look like 'Name: value'")
    return name, value.strip()


def build_headers(header_args: Iterable[str], bearer_env: str | None) -> tuple[dict[str, str], list[str]]:
    """Collect the request headers and the list of secret values to keep out of any message.

    Every ``--header`` value counts as secret; the bearer token is read from the named environment variable.
    """
    headers: dict[str, str] = {}
    secrets: list[str] = []
    for text in header_args:
        name, value = parse_header(text)
        headers[name] = value
        if value:
            secrets.append(value)
    if bearer_env:
        token = os.environ.get(bearer_env, "").strip()
        if not token:
            raise LoadError(f"environment variable {bearer_env} is not set or is empty")
        headers["Authorization"] = f"Bearer {token}"
        secrets.extend([token, headers["Authorization"]])
    return headers, secrets


def ordered_types(src: Path, order: list[str], wanted: list[str] | None) -> list[str]:
    """The resource types to send, in load order: listed types first, then any other file in sorted order."""
    present = {p.name[: -len(".ndjson")] for p in src.glob("*.ndjson") if not p.name.startswith("_")}
    names = [t for t in order if t in present] + sorted(present - set(order))
    if wanted is not None:
        names = [t for t in names if t in wanted]
    return names


def _bundle(entries: list[dict[str, Any]], method: str) -> dict[str, Any]:
    """Wrap entries in a ``transaction`` or ``batch`` Bundle."""
    return {"resourceType": "Bundle", "type": method, "entry": entries}


def iter_bundles(
    path: Path, rtype: str, batch_size: int, method: str, bad_lines: list[str] | None = None
) -> Iterator[tuple[dict[str, Any], int]]:
    """Stream one NDJSON file as ``(Bundle, entry count)`` pairs of at most ``batch_size`` PUT entries.

    The file is read line by line; only one Bundle is held in memory. A line that is not a JSON object with an
    ``id`` is skipped and described in ``bad_lines``.
    """
    entries: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                resource = json.loads(line)
                rid = resource["id"]
                if not isinstance(rid, str) or not rid:
                    raise ValueError("id")
            except (ValueError, KeyError, TypeError):
                if bad_lines is not None:
                    bad_lines.append(f"{path.name} line {number}: not a FHIR resource with an id, skipped")
                continue
            entries.append({"resource": resource, "request": {"method": "PUT", "url": f"{rtype}/{rid}"}})
            if len(entries) >= batch_size:
                yield _bundle(entries, method), len(entries)
                entries = []
    if entries:
        yield _bundle(entries, method), len(entries)


def _scrub(text: str, secrets: list[str], limit: int) -> str:
    """Remove every secret from ``text`` and cut it to ``limit`` characters."""
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "***")
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _outcome_text(body: Any) -> str:
    """The messages of an OperationOutcome (or the raw text when it is not one)."""
    if isinstance(body, dict) and body.get("resourceType") == "OperationOutcome":
        parts = [
            i.get("diagnostics") or (i.get("details") or {}).get("text") or i.get("code", "")
            for i in body.get("issue", [])
        ]
        return "; ".join(p for p in parts if p)
    return ""


def _retry_delay(response: httpx.Response | None, attempt: int, s: LoadSettings, cap: float | None = None) -> float:
    """Seconds to wait before the next attempt: Retry-After if the server gave one, else exponential backoff.

    The backoff is capped at ``backoff_max``; so is Retry-After, unless ``cap`` sets a longer limit for it.
    """
    delay = s.backoff_initial * (2**attempt)
    value = response.headers.get("Retry-After") if response is not None else None
    if value:
        try:
            delay = float(value)
        except ValueError:
            when = email.utils.parsedate_to_datetime(value) if email.utils.parsedate_tz(value) else None
            if when is not None:
                delay = max(0.0, when.timestamp() - time.time())
        return min(delay, s.backoff_max if cap is None else cap)
    return min(delay, s.backoff_max)


def _post(client: httpx.Client, server: str, bundle: dict[str, Any], s: LoadSettings) -> tuple[int | None, Any, str]:
    """POST one Bundle with retry; return ``(status or None, parsed body, transport error text)``."""
    payload = json.dumps(bundle, ensure_ascii=False).encode("utf-8")
    last: tuple[int | None, Any, str] = (None, None, "")
    for attempt in range(s.max_retries + 1):
        response: httpx.Response | None = None
        try:
            response = client.post(server, content=payload)
            try:
                body = response.json()
            except ValueError:
                body = response.text[: s.error_message_max_chars * 2]
            last = (response.status_code, body, "")
            if response.status_code not in s.retry_statuses:
                return last
        except httpx.TransportError as exc:
            last = (None, None, f"{type(exc).__name__}: connection problem")
        if attempt < s.max_retries:
            _sleep(_retry_delay(response, attempt, s))
    return last


def _record_errors(summary: TypeSummary, message: str, s: LoadSettings) -> None:
    """Keep the first few distinct error messages of a type."""
    message = _scrub(message, s.secrets, s.error_message_max_chars)
    if message and message not in summary.errors and len(summary.errors) < s.error_messages_per_type:
        summary.errors.append(message)


def _apply_result(
    summary: TypeSummary, count: int, status: int | None, body: Any, transport: str, method: str, s: LoadSettings
) -> bool:
    """Add the result of one Bundle to the summary; return True when every entry was accepted."""
    summary.sent += count
    if status is not None and httpx.codes.is_success(status):
        entries = body.get("entry") if isinstance(body, dict) else None
        if method == "batch" and isinstance(entries, list) and entries:
            failed = 0
            for entry in entries:
                code = str((entry.get("response") or {}).get("status", "200"))
                if not code.startswith("2"):
                    failed += 1
                    _record_errors(
                        summary, f"HTTP {code}: {_outcome_text((entry.get('response') or {}).get('outcome'))}", s
                    )
            summary.failed += failed
            summary.succeeded += count - failed
            return failed == 0
        summary.succeeded += count
        return True
    summary.failed += count
    if status is None:
        _record_errors(summary, transport or "no answer from the server", s)
    else:
        detail = _outcome_text(body) or (body if isinstance(body, str) else "")
        _record_errors(summary, f"HTTP {status}: {detail}", s)
    return False


def load_cohort(
    out_dir: Path, s: LoadSettings, order: list[str], log: Callable[[str], None] = print
) -> tuple[dict[str, TypeSummary], bool]:
    """Send (or, in a dry run, write) the whole cohort; return ``(per-type summary, every entry accepted)``."""
    src = out_dir / "fhir_r4" if (out_dir / "fhir_r4").is_dir() else out_dir
    if not src.is_dir():
        raise LoadError(f"{out_dir} is not a directory")
    types = ordered_types(src, order, s.types)
    if not types:
        raise LoadError(f"no NDJSON files to load in {src}")
    if s.types is not None:
        for missing in sorted(set(s.types) - set(types)):
            log(f"warning: no {missing}.ndjson in {src}; skipped")
    if s.method == "import":
        from clinosim.simulator import fhir_import

        return fhir_import.import_cohort(src, types, s, log)
    summaries: dict[str, TypeSummary] = {}
    ok = True
    client: httpx.Client | None = None
    number = 0
    if s.dry_run_dir is not None:
        s.dry_run_dir.mkdir(parents=True, exist_ok=True)
    else:
        assert s.server is not None
        client = httpx.Client(
            headers={"Content-Type": "application/fhir+json", "Accept": "application/fhir+json", **s.headers},
            timeout=s.timeout,
        )
    reference_hint = False
    try:
        for rtype in types:
            summary = summaries.setdefault(rtype, TypeSummary())
            bad: list[str] = []
            stop = False
            for bundle, count in iter_bundles(src / f"{rtype}.ndjson", rtype, s.batch_size, s.method, bad):
                number += 1
                if s.dry_run_dir is not None:
                    (s.dry_run_dir / f"{number:05d}_{rtype}.json").write_text(
                        json.dumps(bundle, ensure_ascii=False), encoding="utf-8"
                    )
                    summary.sent += count
                    summary.succeeded += count
                    continue
                assert client is not None and s.server is not None
                status, body, transport = _post(client, s.server, bundle, s)
                if not _apply_result(summary, count, status, body, transport, s.method, s):
                    ok = False
                    if any(_REFERENCE_ERROR.search(e) for e in summary.errors):
                        reference_hint = True
                    if not s.continue_on_error:
                        stop = True
                        break
            if bad:
                ok = False
                summary.failed += len(bad)
                for text in bad:
                    _record_errors(summary, text, s)
            if stop:
                log(f"stopped after a failed {rtype} Bundle; use --continue-on-error to keep going")
                break
    finally:
        if client is not None:
            client.close()
    if reference_hint:
        log(
            "hint: the server rejected a reference to a resource that is not loaded yet. Turn off the server's "
            "on-write reference check for the load (HAPI FHIR: "
            "hapi.fhir.enforce_referential_integrity_on_write=false); "
            "see 'Server configuration notes' in docs/fhir-server-ingestion.md."
        )
    return summaries, ok
