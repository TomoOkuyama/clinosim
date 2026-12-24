"""``clinosim load`` against a local fake FHIR server: Bundle shape, order, chunking, auth, retry, exit codes."""

from __future__ import annotations

import json
import threading
import tracemalloc
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from clinosim.simulator import cli_load, fhir_load


class FakeFhir:
    """A tiny FHIR endpoint: records POSTed Bundles and answers from a script of (status, headers, body)."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.script: list[tuple[int, dict[str, str], Any]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append({"headers": dict(self.headers), "bundle": json.loads(body), "path": self.path})
                status, headers, payload = (
                    outer.script.pop(0) if outer.script else (200, {}, {"resourceType": "Bundle"})
                )
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/fhir+json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a: Any) -> None:
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/fhir"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> FakeFhir:
        self.thread.start()
        return self

    def __exit__(self, *a: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr(fhir_load, "_sleep", waits.append)
    return waits


def _cohort(tmp_path: Path, counts: dict[str, int]) -> Path:
    src = tmp_path / "out" / "fhir_r4"
    src.mkdir(parents=True)
    for rtype, n in counts.items():
        lines = [json.dumps({"resourceType": rtype, "id": f"{rtype.lower()}-{i}"}) for i in range(n)]
        (src / f"{rtype}.ndjson").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (src / "manifest.json").write_text("{}", encoding="utf-8")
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


def test_bundle_shape_order_and_chunking(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Observation": 5, "Patient": 3, "Organization": 1, "Zebra": 1})
    with FakeFhir() as srv:
        code, stdout, _ = _run([str(out), "--server", srv.url, "--batch-size", "2"], capsys)
    assert code == 0
    types = [e["request"]["url"].split("/")[0] for r in srv.requests for e in r["bundle"]["entry"]]
    # load order: Organization, Patient, Observation, then an unlisted type last
    assert types == ["Organization"] + ["Patient"] * 3 + ["Observation"] * 5 + ["Zebra"]
    assert [len(r["bundle"]["entry"]) for r in srv.requests] == [1, 2, 1, 2, 2, 1, 1]
    first = srv.requests[1]["bundle"]
    assert first["resourceType"] == "Bundle" and first["type"] == "transaction"
    entry = first["entry"][0]
    assert entry["request"] == {"method": "PUT", "url": "Patient/patient-0"}
    assert entry["resource"]["id"] == "patient-0"
    assert srv.requests[0]["path"] == "/fhir"
    assert srv.requests[0]["headers"]["Content-Type"] == "application/fhir+json"
    assert "Patient" in stdout and "total entries: 10, failed: 0" in stdout


def test_types_filter_and_batch_method(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 2, "Encounter": 2})
    with FakeFhir() as srv:
        code, _, _ = _run([str(out), "--server", srv.url, "--types", "Patient", "--method", "batch"], capsys)
    assert code == 0
    assert len(srv.requests) == 1 and srv.requests[0]["bundle"]["type"] == "batch"


def test_headers_sent_and_never_printed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    monkeypatch.setenv("MY_TOKEN", "tok-SECRET-123")
    with FakeFhir() as srv:
        srv.script = [
            (400, {}, {"resourceType": "OperationOutcome", "issue": [{"diagnostics": "bad tok-SECRET-123 x"}]})
        ]
        code, stdout, stderr = _run(
            [str(out), "--server", srv.url, "--header", "X-Api-Key: key-SECRET-456", "--bearer-token-env", "MY_TOKEN"],
            capsys,
        )
    sent = srv.requests[0]["headers"]
    assert sent["Authorization"] == "Bearer tok-SECRET-123" and sent["X-Api-Key"] == "key-SECRET-456"
    assert code == 1
    for text in (stdout, stderr):
        assert "SECRET" not in text
    assert "***" in stdout


def test_missing_token_env_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    code, _, err = _run([str(out), "--server", "http://x", "--bearer-token-env", "NO_SUCH_VAR_XYZ"], capsys)
    assert code == 2 and "NO_SUCH_VAR_XYZ" in err


def test_server_required_without_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = _run([str(_cohort(tmp_path, {"Patient": 1}))], capsys)
    assert code == 2 and "--server" in err


def test_retry_then_success_honours_retry_after(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], _no_sleep: list[float]
) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with FakeFhir() as srv:
        srv.script = [(429, {"Retry-After": "7"}, {}), (503, {}, {}), (200, {}, {"resourceType": "Bundle"})]
        code, stdout, _ = _run([str(out), "--server", srv.url], capsys)
    assert code == 0 and len(srv.requests) == 3
    assert _no_sleep == [7.0, 2.0]
    assert "failed: 0" in stdout


def test_retries_exhausted_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with FakeFhir() as srv:
        srv.script = [(503, {}, {})] * 3
        code, stdout, _ = _run([str(out), "--server", srv.url, "--max-retries", "2"], capsys)
    assert code == 1 and len(srv.requests) == 3 and "HTTP 503" in stdout


def test_connection_error_is_retried_and_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    code, stdout, _ = _run([str(out), "--server", "http://127.0.0.1:9/fhir", "--max-retries", "1"], capsys)
    assert code == 1 and "connection problem" in stdout


def test_failure_stops_unless_continue_on_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Organization": 1, "Patient": 1, "Encounter": 1})
    bad = (422, {}, {"resourceType": "OperationOutcome", "issue": [{"diagnostics": "nope"}]})
    with FakeFhir() as srv:
        srv.script = [(200, {}, {}), bad]
        code, stdout, _ = _run([str(out), "--server", srv.url], capsys)
    assert code == 1 and len(srv.requests) == 2 and "nope" in stdout and "stopped after" in stdout
    with FakeFhir() as srv:
        srv.script = [(200, {}, {}), bad]
        code, stdout, _ = _run([str(out), "--server", srv.url, "--continue-on-error"], capsys)
    assert code == 1 and len(srv.requests) == 3 and "total entries: 3, failed: 1" in stdout


def test_reference_rejection_prints_the_server_setting(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Encounter": 1})
    msg = "HAPI-1094: Resource Condition/c1 not found, specified in path: Encounter.reasonReference"
    with FakeFhir() as srv:
        srv.script = [(400, {}, {"resourceType": "OperationOutcome", "issue": [{"diagnostics": msg}]})]
        code, stdout, _ = _run([str(out), "--server", srv.url], capsys)
    assert code == 1 and "enforce_referential_integrity_on_write=false" in stdout


def test_batch_entry_failures_are_counted(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 3})
    resp = {
        "resourceType": "Bundle",
        "entry": [{"response": {"status": "201"}}, {"response": {"status": "400"}}, {"response": {"status": "200"}}],
    }
    with FakeFhir() as srv:
        srv.script = [(200, {}, resp)]
        code, stdout, _ = _run([str(out), "--server", srv.url, "--method", "batch"], capsys)
    assert code == 1 and "total entries: 3, failed: 1" in stdout


def test_dry_run_writes_numbered_bundles_and_sends_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 3, "Observation": 2})
    dry = tmp_path / "dry"
    code, stdout, _ = _run([str(out), "--dry-run", str(dry), "--batch-size", "2"], capsys)
    assert code == 0
    names = sorted(p.name for p in dry.iterdir())
    assert names == ["00001_Patient.json", "00002_Patient.json", "00003_Observation.json"]
    entries = sum(len(json.loads((dry / n).read_text())["entry"]) for n in names)
    assert entries == 5 and "total entries: 5, failed: 0" in stdout


def test_bad_line_is_reported_and_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _cohort(tmp_path, {"Patient": 1})
    with open(out / "fhir_r4" / "Patient.ndjson", "a", encoding="utf-8") as fh:
        fh.write("{not json}\n")
    code, stdout, _ = _run([str(out), "--dry-run", str(tmp_path / "d")], capsys)
    assert code == 1 and "line 2" in stdout


def test_large_file_is_streamed(tmp_path: Path) -> None:
    path = tmp_path / "Observation.ndjson"
    line = json.dumps({"resourceType": "Observation", "id": "x", "note": "y" * 300})
    with open(path, "w", encoding="utf-8") as fh:
        for i in range(60000):
            fh.write(line.replace('"x"', f'"o{i}"') + "\n")
    assert path.stat().st_size > 18_000_000
    tracemalloc.start()
    count = sum(n for _, n in fhir_load.iter_bundles(path, "Observation", 100, "transaction"))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert count == 60000
    assert peak < 3_000_000
