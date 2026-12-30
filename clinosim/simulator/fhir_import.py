"""``clinosim load --method import``: load a cohort with the FHIR Bulk Data ``$import`` operation.

The server fetches the NDJSON files itself, so the only thing sent is one ``Parameters`` resource that names, per
resource type, the URL of the file: the base URL the user gave plus ``/<type>.ndjson``. The parameter format and the
status handling are those of HAPI FHIR (checked against the 8.12.0 sources); other servers may differ. The kick-off
answers with a status URL, which is polled with backoff (or as long as ``Retry-After`` asks) until the job ends or the
time limit passes. The outcome report of the job counts the stored resources per file, hence per resource type.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from clinosim.simulator import fhir_load as fl

__all__ = ["build_kickoff", "import_cohort", "parse_report", "validate_source_base_url"]

# Replaced in tests so the time limit can be reached without waiting.
_clock: Callable[[], float] = time.monotonic

_TYPE_NAME = re.compile(r"[A-Za-z]+")


def validate_source_base_url(url: str | None) -> str:
    """Check the base URL under which the server can fetch the NDJSON files; return it without a trailing slash.

    A query string or fragment is refused because a file name is appended to the URL, and a user name or password is
    refused because it would be sent to the server inside every file URL. The error never repeats the URL.
    """
    if not url:
        raise fl.LoadError("--method import needs --source-base-url, the URL under which the server finds the files")
    problem = fl.LoadError(
        "--source-base-url must be an http or https URL with a host and without user name, password, query or fragment"
    )
    if any(c.isspace() or not c.isprintable() for c in url) or "?" in url or "#" in url:
        raise problem
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, ValueError):
        raise problem from None
    if parsed.scheme not in ("http", "https") or not parsed.host or parsed.userinfo:
        raise problem
    return url.rstrip("/")


def build_kickoff(files: list[tuple[str, str]]) -> dict[str, Any]:
    """The ``Parameters`` resource of the kick-off for ``(resource type, file URL)`` pairs, in the given order."""
    parameters: list[dict[str, Any]] = [{"name": "inputFormat", "valueCode": "application/fhir+ndjson"}]
    for rtype, url in files:
        parameters.append(
            {"name": "input", "part": [{"name": "type", "valueCode": rtype}, {"name": "url", "valueUri": url}]}
        )
    return {"resourceType": "Parameters", "parameter": parameters}


def _count_lines(path: Path) -> int:
    """The number of non-blank lines (resources) of one NDJSON file, read line by line."""
    with open(path, encoding="utf-8") as fh:
        return sum(1 for line in fh if line.strip())


def _messages(body: Any) -> list[str]:
    """The diagnostics of an OperationOutcome, with HAPI's ``{"reportMsg": ...}`` wrapper removed."""
    if not isinstance(body, dict) or body.get("resourceType") != "OperationOutcome":
        return []
    texts = []
    for issue in body.get("issue", []):
        text = issue.get("diagnostics") or (issue.get("details") or {}).get("text") or ""
        if text.startswith("{"):
            try:
                text = str(json.loads(text).get("reportMsg", text))
            except (ValueError, AttributeError):
                pass
        if text:
            texts.append(text)
    return texts


def parse_report(text: str) -> dict[str, tuple[int, list[str]]]:
    """Read a HAPI bulk import report: ``{file URL: (resources stored, error messages)}``."""
    found: dict[str, tuple[int, list[str]]] = {}
    source = section = ""
    for line in text.splitlines():
        if line.startswith("Source: "):
            source = line[len("Source: ") :].strip()
            found[source] = (0, [])
        elif line.strip() in ("Outcomes:", "Errors:"):
            section = line.strip()
        elif source and line.startswith("    * "):
            item = line[len("    * ") :]
            stored, errors = found[source]
            if section == "Errors:":
                errors.append(item)
            else:
                code, _, number = item.rpartition(": ")
                if code.startswith("SUCCESSFUL") and number.strip().isdigit():
                    found[source] = (stored + int(number), errors)
    return found


def _request(
    client: httpx.Client, method: str, url: str, s: fl.LoadSettings, content: bytes | None
) -> tuple[httpx.Response | None, str]:
    """One request; return ``(response, "")`` or ``(None, error text)`` when no answer arrived."""
    headers = {"Prefer": "respond-async"} if method == "POST" else None
    try:
        return client.request(method, url, content=content, headers=headers), ""
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        return None, f"{type(exc).__name__}: connection problem"
    except httpx.TransportError as exc:
        return None, f"{type(exc).__name__}: connection lost"


def _body(response: httpx.Response, s: fl.LoadSettings) -> Any:
    """The parsed JSON body, or the start of the text when it is not JSON."""
    try:
        return response.json()
    except ValueError:
        return response.text[: s.error_message_max_chars * 2]


def _failure(response: httpx.Response, s: fl.LoadSettings) -> str:
    """A message for an unexpected answer."""
    body = _body(response, s)
    detail = "; ".join(_messages(body)) or (body if isinstance(body, str) else "")
    return f"HTTP {response.status_code}: {detail}"


def _kick_off(client: httpx.Client, parameters: dict[str, Any], s: fl.LoadSettings) -> str:
    """Start the job and return its status URL; raise ``LoadError`` when the server does not accept it.

    The kick-off is sent again only when the server surely did not take it (a retryable status or no connection), so
    that one run does not start two jobs.
    """
    assert s.server is not None
    payload = json.dumps(parameters).encode("utf-8")
    url = f"{s.server}/$import"
    for attempt in range(s.max_retries + 1):
        response, error = _request(client, "POST", url, s, payload)
        if response is not None and response.status_code not in s.retry_statuses:
            break
        if response is None and "connection lost" in error:
            raise fl.LoadError(f"$import kick-off: {error}; the server may or may not have started the job")
        if attempt < s.max_retries:
            fl._sleep(fl._retry_delay(response, attempt, s))
    if response is None:
        raise fl.LoadError(f"$import kick-off failed: {error}")
    if response.status_code != httpx.codes.ACCEPTED:
        raise fl.LoadError(
            fl._scrub(f"$import kick-off failed: {_failure(response, s)}", s.secrets, s.error_message_max_chars)
        )
    location = response.headers.get("Content-Location")
    if not location:
        raise fl.LoadError("$import kick-off: the server sent no Content-Location status URL")
    base = httpx.URL(url)
    status = base.join(location)
    if (status.scheme, status.host, status.port) != (base.scheme, base.host, base.port):
        raise fl.LoadError(
            "$import kick-off: the status URL the server sent is on another scheme, host or port than --server, so "
            "it is not requested (your headers would go there). Set --server to the address the server calls itself"
        )
    return str(status)


def _poll(
    client: httpx.Client, status_url: str, s: fl.LoadSettings, log: Callable[[str], None]
) -> tuple[bool, Any, str]:
    """Poll until the job ends; return ``(completed, body of the last answer, problem text)``."""
    deadline = _clock() + s.import_timeout
    attempt = failures = 0
    delay = s.backoff_initial
    while True:
        remaining = deadline - _clock()
        if remaining <= 0:
            return (
                False,
                None,
                f"the job did not finish within {s.import_timeout:g} s; it may still be running at {status_url}",
            )
        fl._sleep(min(delay, remaining))
        response, error = _request(client, "GET", status_url, s, None)
        attempt += 1
        if response is not None and response.status_code == httpx.codes.OK:
            return True, _body(response, s), ""
        if response is not None and response.status_code == httpx.codes.ACCEPTED:
            failures = 0
            progress = response.headers.get("X-Progress")
            if progress:
                log(fl._scrub(f"$import: {progress}", s.secrets, s.error_message_max_chars))
        elif response is None or response.status_code in s.retry_statuses:
            failures += 1
            if failures > s.max_retries:
                why = error if response is None else _failure(response, s)
                return False, None, f"status requests kept failing ({why}); the job may still be at {status_url}"
        else:
            return False, _body(response, s), _failure(response, s)
        delay = max(1.0, fl._retry_delay(response, min(attempt, 30), s, cap=s.max_import_poll_seconds))


def import_cohort(
    src: Path, types: list[str], s: fl.LoadSettings, log: Callable[[str], None] = print
) -> tuple[dict[str, fl.TypeSummary], bool]:
    """Import the files of ``types`` with one ``$import`` job; return ``(per-type summary, everything stored)``.

    In a dry run the kick-off ``Parameters`` are written to the dry-run directory and nothing is sent.
    """
    base = validate_source_base_url(s.source_base_url)
    summaries: dict[str, fl.TypeSummary] = {}
    files: list[tuple[str, str]] = []
    for rtype in types:
        if not _TYPE_NAME.fullmatch(rtype):
            raise fl.LoadError(f"{rtype}.ndjson: the file name is not a resource type")
        lines = _count_lines(src / f"{rtype}.ndjson")
        if lines:
            summaries[rtype] = fl.TypeSummary(sent=lines)
            files.append((rtype, f"{base}/{rtype}.ndjson"))
    if not files:
        raise fl.LoadError(f"the NDJSON files in {src} are empty")
    parameters = build_kickoff(files)

    if s.dry_run_dir is not None:
        s.dry_run_dir.mkdir(parents=True, exist_ok=True)
        (s.dry_run_dir / "00001_import.json").write_text(json.dumps(parameters), encoding="utf-8")
        for summary in summaries.values():
            summary.succeeded = summary.sent
        return summaries, True

    client = httpx.Client(
        headers={"Content-Type": "application/fhir+json", "Accept": "application/fhir+json", **s.headers},
        timeout=s.timeout,
    )
    try:
        status_url = _kick_off(client, parameters, s)
        log(f"$import started for {len(files)} file(s); status URL: {fl._scrub(status_url, s.secrets, 500)}")
        completed, body, problem = _poll(client, status_url, s, log)
    finally:
        client.close()

    report: dict[str, tuple[int, list[str]]] = {}
    for text in _messages(body):
        report.update(parse_report(text))
    if problem:
        log(fl._scrub(f"error: $import: {problem}", s.secrets, s.error_message_max_chars * 3))
    ok = completed
    for rtype, url in files:
        summary = summaries[rtype]
        stored, errors = report.get(url, (0, []))
        summary.succeeded = min(stored, summary.sent)
        summary.failed = summary.sent - summary.succeeded
        for message in errors:
            fl._record_errors(summary, message, s)
        if url not in report:
            fl._record_errors(summary, "the server reported no outcome for this file", s)
        elif summary.failed and not errors:
            fl._record_errors(summary, f"the server reported {stored} of {summary.sent} resources as stored", s)
        if s.verify_responses and stored > summary.sent:
            fl._record_errors(summary, f"the server stored {stored} resources, the local file has {summary.sent}", s)
            ok = False
        ok = ok and not summary.failed and not errors
    return summaries, ok
