"""``clinosim load --method import`` against a local fake server: kick-off, polling, time limit, outcome per type."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from clinosim.simulator import cli_load, fhir_import, fhir_load

FILES = "http://files.example:9000/cohort"


class FakeImport:
    """A tiny FHIR endpoint: records requests and answers from a script of (status, headers, body)."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.script: list[tuple[int, dict[str, str], Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                outer.requests.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "headers": dict(self.headers),
                        "body": self.rfile.read(length).decode(),
                    }
                )
                status, headers, payload = outer.script.pop(0)
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                for k, v in headers.items():
                    self.send_header(k, v.replace("BASE", outer.url))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _answer  # noqa: N815

            def log_message(self, *a: Any) -> None:
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/fhir"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> FakeImport:
        self.thread.start()
        return self

    def __exit__(self, *a: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture(autouse=True)
def _waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Sleeping advances a fake clock instead of waiting."""
    waits: list[float] = []
    monkeypatch.setattr(fhir_load, "_sleep", waits.append)
    monkeypatch.setattr(fhir_import, "_clock", lambda: sum(waits))
    return waits


def _cohort(tmp_path: Path, counts: dict[str, int]) -> Path:
    src = tmp_path / "out" / "fhir_r4"
    src.mkdir(parents=True)
    for rtype, n in counts.items():
        lines = [json.dumps({"resourceType": rtype, "id": f"{rtype.lower()}-{i}"}) for i in range(n)]
        (src / f"{rtype}.ndjson").write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return tmp_path / "out"


def _run(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    import argparse

    parser = argparse.ArgumentParser()
    cli_load.register(parser.add_subparsers(dest="command"))
    ns = parser.parse_args(["load", *args])
    code = 0
    try:
        ns.handler(ns, parser)
    except SystemExit as exc:
        code = int(exc.code or 0)
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def _args(out: Path, srv: FakeImport, *extra: str) -> list[str]:
    return [str(out), "--server", srv.url, "--method", "import", "--source-base-url", FILES + "/", *extra]


ACCEPTED = (202, {"Content-Location": "BASE/$import-poll-status?_jobId=j1"}, {})


def _outcome(severity: str, *texts: str) -> dict[str, Any]:
    return {"resourceType": "OperationOutcome", "issue": [{"severity": severity, "diagnostics": t} for t in texts]}


def _report(sources: dict[str, tuple[dict[str, int], list[str]]]) -> str:
    """A HAPI bulk import report, wrapped in JSON as HAPI stores it."""
    text = "Bulk Import Report\n------\nStorage Actions : 1 (1/sec)\n------\n"
    for rtype, (codes, errors) in sources.items():
        text += f"Source: {FILES}/{rtype}.ndjson\n"
        if codes:
            text += "  Outcomes:\n" + "".join(f"    * {c}: {n}\n" for c, n in codes.items())
        if errors:
            text += "  Errors:\n" + "".join(f"    * {e}\n" for e in errors)
    return json.dumps({"reportMsg": text})


def test_kickoff_poll_and_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str], _waits: list[float]) -> None:
    out = _cohort(tmp_path, {"Observation": 3, "Patient": 2, "Encounter": 0})
    (out / "fhir_r4" / "_notes.ndjson").write_text('{"id": "x"}\n', encoding="utf-8")
    report = _report(
        {
            "Observation": ({"SUCCESSFUL_UPDATE_AS_CREATE": 2, "SUCCESSFUL_UPDATE_NO_CHANGE": 1}, []),
            "Patient": ({"SUCCESSFUL_UPDATE_AS_CREATE": 2}, []),
        }
    )
    with FakeImport() as srv:
        srv.script = [
            ACCEPTED,
            (202, {"Retry-After": "120"}, {}),
            (202, {}, {}),
            (200, {}, _outcome("information", report)),
        ]
        code, stdout, _ = _run(_args(out, srv), capsys)
    assert code == 0, stdout
    kickoff = srv.requests[0]
    assert kickoff["method"] == "POST" and kickoff["path"] == "/fhir/$import"
    assert kickoff["headers"]["Prefer"] == "respond-async"
    # only the file URLs built from the base URL are sent, in load order; empty and "_" files are left out
    assert json.loads(kickoff["body"]) == fhir_import.build_kickoff(
        [("Patient", f"{FILES}/Patient.ndjson"), ("Observation", f"{FILES}/Observation.ndjson")]
    )
    assert [r["path"] for r in srv.requests[1:]] == ["/fhir/$import-poll-status?_jobId=j1"] * 3
    # first wait is the initial backoff; Retry-After beats the backoff cap of 60 s
    assert _waits[:2] == [1.0, 120.0]
    assert "total entries: 5, failed: 0" in stdout


def test_deletions_are_sent_after_the_import_completed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    (out / "fhir_r4" / "_deleted.ndjson").write_text(
        '{"resourceType": "Observation", "id": "gone"}\n', encoding="utf-8"
    )
    report = _report({"Patient": ({"SUCCESSFUL_UPDATE_AS_CREATE": 1}, [])})
    with FakeImport() as srv:
        srv.script = [ACCEPTED, (200, {}, _outcome("information", report)), (200, {}, {"resourceType": "Bundle"})]
        code, stdout, _ = _run(_args(out, srv), capsys)
    assert code == 0, stdout
    assert [r["method"] for r in srv.requests] == ["POST", "GET", "POST"]
    last = json.loads(srv.requests[-1]["body"])
    assert last["type"] == "transaction"
    assert last["entry"] == [{"request": {"method": "DELETE", "url": "Observation/gone"}}]


def test_failed_job_reports_per_type_and_hides_secrets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    out = _cohort(tmp_path, {"Patient": 2, "Observation": 3})
    monkeypatch.setenv("MY_TOKEN", "tok-SECRET-123")
    report = _report(
        {
            "Patient": ({"SUCCESSFUL_UPDATE_AS_CREATE": 2}, []),
            "Observation": ({"SUCCESSFUL_UPDATE_AS_CREATE": 1, "FAILURE": 2}, ["bad code tok-SECRET-123"]),
        }
    )
    with FakeImport() as srv:
        srv.script = [ACCEPTED, (500, {}, _outcome("error", "Job is in FAILED state with 2 error count", report))]
        code, stdout, stderr = _run(_args(out, srv, "--bearer-token-env", "MY_TOKEN"), capsys)
    assert code == 1
    assert [r["headers"]["Authorization"] for r in srv.requests] == ["Bearer tok-SECRET-123"] * 2
    assert "SECRET" not in stdout + stderr and "bad code ***" in stdout
    assert "Job is in FAILED state" in stdout and "total entries: 5, failed: 2" in stdout


def test_completed_job_with_missing_outcome_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 2, "Observation": 1})
    report = _report({"Patient": ({"SUCCESSFUL_UPDATE_AS_CREATE": 1}, [])})
    with FakeImport() as srv:
        srv.script = [ACCEPTED, (200, {}, _outcome("information", report))]
        code, stdout, _ = _run(_args(out, srv), capsys)
    assert code == 1 and "1 of 2 resources" in stdout and "no outcome for this file" in stdout


def test_time_limit(tmp_path: Path, capsys: pytest.CaptureFixture[str], _waits: list[float]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with FakeImport() as srv:
        srv.script = [ACCEPTED] + [(202, {"Retry-After": "120"}, {})] * 3
        code, stdout, _ = _run(_args(out, srv, "--import-timeout", "150"), capsys)
    assert code == 1 and "did not finish within 150 s" in stdout and "_jobId=j1" in stdout
    assert sum(_waits) == 150.0


def test_poll_gives_up_after_repeated_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with FakeImport() as srv:
        srv.script = [(503, {}, {}), ACCEPTED, (503, {}, {}), (502, {}, {}), (504, {}, {})]
        code, stdout, _ = _run(_args(out, srv, "--max-retries", "2"), capsys)
    assert code == 1 and "kept failing" in stdout and "total entries: 1, failed: 1" in stdout


def test_kickoff_rejected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with FakeImport() as srv:
        srv.script = [(400, {}, _outcome("error", "not supported"))]
        code, _, err = _run(_args(out, srv), capsys)
    assert code == 2 and "HTTP 400: not supported" in err and len(srv.requests) == 1


def test_status_url_on_another_host_is_not_requested(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with FakeImport() as srv:
        srv.script = [(202, {"Content-Location": "http://elsewhere.example/s"}, {})]
        code, _, err = _run(_args(out, srv, "--header", "X-Api-Key: k"), capsys)
    assert code == 2 and "another scheme, host or port" in err and len(srv.requests) == 1


@pytest.mark.parametrize(
    "url",
    [
        None,
        "",
        "files.example/x",
        "ftp://files.example/x",
        "file:///tmp/x",
        "http://user:pw-SECRET@files.example/x",
        "http://files.example/x?sig=SECRET",
        "http://files.example/x#f",
        "http://files.example/a b",
        "http://",
    ],
)
def test_bad_source_base_url(tmp_path: Path, capsys: pytest.CaptureFixture[str], url: str | None) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    args = [str(out), "--server", "http://127.0.0.1:9/fhir", "--method", "import"]
    code, stdout, err = _run(args + (["--source-base-url", url] if url is not None else []), capsys)
    assert code == 2 and "--source-base-url" in err and "SECRET" not in stdout + err


def test_import_options_need_import_method(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    code, _, err = _run([str(out), "--server", "http://x", "--source-base-url", FILES], capsys)
    assert code == 2 and "--method import" in err


def test_dry_run_writes_parameters(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 2})
    dry = tmp_path / "dry"
    code, _, _ = _run([str(out), "--method", "import", "--source-base-url", FILES, "--dry-run", str(dry)], capsys)
    assert code == 0
    assert json.loads((dry / "00001_import.json").read_text()) == fhir_import.build_kickoff(
        [("Patient", f"{FILES}/Patient.ndjson")]
    )
