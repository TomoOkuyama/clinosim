"""Tests of the DELETE entries and of --delete-after-load in ``clinosim load``."""

from __future__ import annotations

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from clinosim.simulator import cli_load, fhir_load, load_cleanup

OK_DELETE = "204 No Content"


class FakeFhir:
    """A FHIR endpoint that answers every Bundle with a matching response Bundle.

    ``fail`` holds resource URLs (``Type/id``) that are refused; a transaction with one of them fails as a whole.
    ``absent`` holds URLs a single DELETE answers with 404.
    """

    def __init__(self, fail: set[str] = frozenset(), absent: set[str] = frozenset(), body: Any = None) -> None:
        self.bundles: list[dict[str, Any]] = []
        self.deletes: list[str] = []
        self.fail, self.absent, self.body = set(fail), set(absent), body
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, status: int, payload: Any) -> None:
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/fhir+json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self) -> None:  # noqa: N802
                bundle = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.bundles.append(bundle)
                if outer.body is not None:
                    return self._answer(200, outer.body)
                refused = [e for e in bundle["entry"] if e["request"]["url"] in outer.fail]
                if refused and bundle["type"] == "transaction":
                    return self._answer(409, {"resourceType": "OperationOutcome", "issue": [{"diagnostics": "no"}]})
                entries = []
                for e in bundle["entry"]:
                    status = "409 Conflict" if e["request"]["url"] in outer.fail else OK_DELETE
                    entries.append({"response": {"status": status}})
                self._answer(200, {"resourceType": "Bundle", "type": "transaction-response", "entry": entries})

            def do_DELETE(self) -> None:  # noqa: N802
                url = self.path.removeprefix("/fhir/")
                outer.deletes.append(url)
                if url in outer.absent:
                    return self._answer(404, {})
                if url in outer.fail:
                    return self._answer(409, {"resourceType": "OperationOutcome", "issue": [{"diagnostics": "no"}]})
                self._answer(200, {})

            def log_message(self, *a: Any) -> None:
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/fhir"

    def __enter__(self) -> FakeFhir:
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def sent(self, method: str) -> list[str]:
        return [e["request"]["url"] for b in self.bundles for e in b["entry"] if e["request"]["method"] == method]


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fhir_load, "_sleep", lambda _s: None)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _output(root: Path, types: tuple[str, ...] = ("Patient", "Observation"), deleted: list[str] | None = None) -> Path:
    """A small output directory with the layout of a run: fhir_r4/, cif/, csv/ and the files beside them."""
    for rtype in types:
        _write(root / "fhir_r4" / f"{rtype}.ndjson", json.dumps({"resourceType": rtype, "id": "a"}) + "\n")
    manifest = {"request": "clinosim generate (country=US)", "output": [{"type": t} for t in types]}
    _write(root / "fhir_r4" / "manifest.json", json.dumps(manifest))
    _write(root / "fhir_r4" / "_generator_metadata.json", "{}")
    if deleted:
        lines = [json.dumps(dict(zip(("resourceType", "id"), d.split("/")))) for d in deleted]
        _write(root / "fhir_r4" / "_deleted.ndjson", "\n".join(lines) + "\n")
    _write(root / "cif" / "metadata.json", json.dumps({"clinosim_version": "x", "cif_schema_version": 1}))
    _write(root / "cif" / "hospital.json", "{}")
    _write(root / "cif" / "structural" / "patients" / "E1.json", "{}")
    _write(root / "cif" / "structural" / "_deleted_records.txt", "E0\n")
    _write(root / "cif" / "narratives" / "current_version.txt", "template")
    _write(root / "cif" / "narratives" / "template" / "manifest.json", "{}")
    _write(root / "cif" / "narratives" / "template" / "documents" / "E1" / "note.json", "{}")
    _write(root / "csv" / "patients.csv", "patient_id,record_id\np,E1\n")
    _write(root / "csv" / "_replaced_records.csv", "record_id\n")
    _write(root / "catalog" / "codes-used.ndjson", "")
    return root


def _files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() or p.is_symlink()}


def _run(args: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    parser = argparse.ArgumentParser()
    cli_load.register(parser.add_subparsers(dest="command"))
    ns = parser.parse_args(["load", *args])
    code = 0
    try:
        ns.handler(ns, parser)
    except SystemExit as exc:
        code = int(exc.code or 0)
    cap = capsys.readouterr()
    return code, cap.out + cap.err


def _assert_refused(target: Path, tree: Path, capsys: pytest.CaptureFixture[str], why: str, *extra: str) -> None:
    """The command exits 2 before anything is sent and no file of ``tree`` is removed."""
    before = _files(tree)
    with FakeFhir() as srv:
        code, text = _run([str(target), "--server", srv.url, "--delete-after-load", *extra], capsys)
    assert code == 2, text
    assert re.search(why, text), text
    assert not srv.bundles and not srv.deletes
    assert _files(tree) == before


# --- refusals ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["state", "state.new", "state.prev"])
def test_refuses_output_above_a_state_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str) -> None:
    out = _output(tmp_path / "out")
    _write(out / name / "checkpoint.json", "{}")
    _assert_refused(out, out, capsys, "state")


@pytest.mark.parametrize("sub", ["cif/state", "fhir_r4/state", "csv/deep/state"])
def test_refuses_output_containing_a_state_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str], sub: str) -> None:
    out = _output(tmp_path / "out")
    _write(out / sub / "core.bin", "x")
    _assert_refused(out, out, capsys, "state")


def test_refuses_output_inside_a_state_dir(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "home" / "state" / "out")
    _assert_refused(out, out, capsys, "state")


def test_refuses_a_saved_state_under_another_name(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    _write(out / "cif" / "old" / "checkpoint.json", "{}")
    _assert_refused(out, out, capsys, "saved state")


@pytest.mark.parametrize("where", ["cif/structural/patients/link.json", "fhir_r4/link.ndjson", "csv/link.csv"])
def test_refuses_a_symlinked_file(tmp_path: Path, capsys: pytest.CaptureFixture[str], where: str) -> None:
    out = _output(tmp_path / "out")
    _write(tmp_path / "precious.txt", "keep")
    (out / where).symlink_to(tmp_path / "precious.txt")
    _assert_refused(out, tmp_path, capsys, "symbolic link")


@pytest.mark.parametrize("sub", ["cif", "csv", "fhir_r4", "cif/structural"])
def test_refuses_a_symlinked_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str], sub: str) -> None:
    out = _output(tmp_path / "out")
    (out / sub).rename(tmp_path / "elsewhere")
    (out / sub).symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    _assert_refused(out, tmp_path, capsys, "symbolic link")


def test_refuses_a_symlinked_fhir_dir_named_directly(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    (out / "fhir_r4").rename(tmp_path / "elsewhere")
    (out / "fhir_r4").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    _assert_refused(out / "fhir_r4", tmp_path, capsys, "symbolic link")


@pytest.mark.parametrize(
    "manifest", [None, "{}", "not json", '{"request": "other tool", "output": []}', '{"request": "clinosim x"}']
)
def test_refuses_a_directory_that_is_not_a_clinosim_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], manifest: str | None
) -> None:
    out = _output(tmp_path / "out")
    if manifest is None:
        (out / "fhir_r4" / "manifest.json").unlink()
    else:
        _write(out / "fhir_r4" / "manifest.json", manifest)
    _assert_refused(out, out, capsys, "not a clinosim output")


def test_refuses_a_directory_without_fhir_r4(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    (out / "fhir_r4").rename(out / "ndjson")
    _assert_refused(out / "ndjson", out, capsys, "fhir_r4")


def test_refuses_an_output_with_a_missing_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    (out / "fhir_r4" / "Patient.ndjson").unlink()
    _assert_refused(out, out, capsys, "Patient.ndjson")


@pytest.mark.parametrize("extra", [["--types", "Patient"], ["--types", "Patient,Observation"]])
def test_refuses_a_partial_load(tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]) -> None:
    out = _output(tmp_path / "out")
    _assert_refused(out, out, capsys, "--types", *extra)


def test_refuses_a_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    _assert_refused(out, out, capsys, "--dry-run", "--dry-run", str(tmp_path / "bundles"))


# --- after a failed load ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["transaction", "batch"])
def test_a_failed_upsert_sends_no_delete_and_removes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], method: str
) -> None:
    out = _output(tmp_path / "out", deleted=["Observation/gone"])
    before = _files(out)
    with FakeFhir(fail={"Patient/a"}) as srv:
        code, text = _run(
            [str(out), "--server", srv.url, "--delete-after-load", "--method", method, "--continue-on-error"], capsys
        )
    assert code == 1, text
    assert not srv.sent("DELETE") and not srv.deletes
    assert "not sent" in text and "nothing was deleted" in text
    assert _files(out) == before


def test_a_failed_delete_removes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out", deleted=["Observation/gone", "Observation/stuck"])
    before = _files(out)
    with FakeFhir(fail={"Observation/stuck"}) as srv:
        code, text = _run([str(out), "--server", srv.url, "--delete-after-load"], capsys)
    assert code == 1, text
    assert "Observation/stuck: HTTP 409" in text and "Observation/gone: HTTP" not in text
    assert _files(out) == before


@pytest.mark.parametrize("body", [{}, {"resourceType": "Bundle"}, "<html>ok</html>"])
def test_a_200_that_does_not_acknowledge_each_entry_removes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: Any
) -> None:
    out = _output(tmp_path / "out")
    before = _files(out)
    with FakeFhir(body=body) as srv:
        code, text = _run([str(out), "--server", srv.url, "--delete-after-load"], capsys)
    assert code == 1, text
    assert _files(out) == before


def test_a_file_changed_during_the_load_removes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    plan = load_cleanup.plan_cleanup(out)
    _write(out / "fhir_r4" / "Patient.ndjson", '{"resourceType": "Patient", "id": "rewritten"}\n')
    before = _files(out)
    assert load_cleanup.run_cleanup(plan, print) is False
    assert _files(out) == before


# --- what is removed --------------------------------------------------------------------------------------------


def test_removes_the_loaded_output_and_nothing_else(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    home = tmp_path / "home"
    out = _output(home / "deltas" / "2026-01-02")
    _write(home / "state" / "checkpoint.json", "{}")
    _write(out / "cif" / "my-notes.txt", "mine")
    _write(out / "csv" / "mine.csv", "patient_id\n")
    _write(out / "fhir_r4" / "Extra.ndjson", '{"resourceType": "Extra", "id": "a"}\n')
    _write(out / "simulator.log", "")
    (home / "deltas" / "latest").symlink_to(out, target_is_directory=True)
    with FakeFhir() as srv:
        code, text = _run([str(home / "deltas" / "latest"), "--server", srv.url, "--delete-after-load"], capsys)
    assert code == 0, text
    assert _files(out) == {
        "catalog/codes-used.ndjson",
        "cif/my-notes.txt",
        "csv/mine.csv",
        "fhir_r4/Extra.ndjson",
        "simulator.log",
    }
    assert (home / "state" / "checkpoint.json").is_file()
    assert "Patient.ndjson" in text and "my-notes.txt" in text
    assert not (out / "cif" / "structural").exists()


def test_accepts_the_fhir_dir_and_removes_its_siblings(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    with FakeFhir() as srv:
        code, text = _run([str(out / "fhir_r4"), "--server", srv.url, "--delete-after-load"], capsys)
    assert code == 0, text
    assert _files(out) == {"catalog/codes-used.ndjson"}
    assert not (out / "fhir_r4").exists() and not (out / "cif").exists() and not (out / "csv").exists()


def test_leaves_cif_and_csv_that_are_not_from_clinosim(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out")
    (out / "cif" / "metadata.json").unlink()
    with FakeFhir() as srv:
        code, text = _run([str(out), "--server", srv.url, "--delete-after-load"], capsys)
    assert code == 0, text
    assert "csv/patients.csv" in _files(out) and "cif/hospital.json" in _files(out)
    assert not (out / "fhir_r4").exists()


def test_known_csv_tables_match_the_csv_adapter() -> None:
    source = Path(load_cleanup.__file__).parents[1] / "modules" / "output" / "csv_adapter.py"
    written = set(re.findall(r'os\.path\.join\(output_dir, "([a-z_]+\.csv)"\)', source.read_text(encoding="utf-8")))
    assert written | {"_replaced_records.csv"} == set(load_cleanup.CSV_FILES)


# --- deletes ----------------------------------------------------------------------------------------------------


def test_deletes_follow_the_upserts_in_reverse_load_order(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    deleted = ["Patient/p", "Zebra/z", "Observation/o1", "Encounter/e", "Observation/o2"]
    out = _output(tmp_path / "out", deleted=deleted)
    with FakeFhir() as srv:
        code, text = _run([str(out), "--server", srv.url, "--batch-size", "2"], capsys)
    assert code == 0, text
    methods = [e["request"]["method"] for b in srv.bundles for e in b["entry"]]
    assert methods == ["PUT"] * 2 + ["DELETE"] * 5
    assert srv.sent("DELETE") == ["Zebra/z", "Observation/o1", "Observation/o2", "Encounter/e", "Patient/p"]
    assert all("resource" not in e for b in srv.bundles for e in b["entry"] if e["request"]["method"] == "DELETE")
    assert "total entries: 7, failed: 0" in text


def test_a_delta_with_deletions_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out", types=(), deleted=["Observation/o"])
    with FakeFhir() as srv:
        code, text = _run([str(out), "--server", srv.url], capsys)
    assert code == 0, text
    assert srv.sent("DELETE") == ["Observation/o"]


def test_an_already_absent_resource_counts_as_deleted(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out", types=(), deleted=["Observation/never"])
    with FakeFhir(fail={"Observation/never"}, absent={"Observation/never"}) as srv:
        code, text = _run([str(out), "--server", srv.url], capsys)
    assert code == 0, text
    assert srv.deletes == ["Observation/never"]


def test_absent_in_a_batch_entry_counts_as_deleted(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out", types=(), deleted=["Observation/never"])
    body = {"resourceType": "Bundle", "entry": [{"response": {"status": "404 Not Found"}}]}
    with FakeFhir(body=body) as srv:
        code, text = _run([str(out), "--server", srv.url, "--method", "batch"], capsys)
    assert code == 0, text


def test_a_failed_chunk_is_retried_together_then_one_by_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out", types=(), deleted=["Observation/o1", "Observation/o2", "Observation/o3"])
    with FakeFhir(fail={"Observation/o1", "Observation/o3"}) as srv:
        code, text = _run([str(out), "--server", srv.url, "--batch-size", "1"], capsys)
    assert code == 1, text
    assert [len(b["entry"]) for b in srv.bundles] == [1, 1, 1, 2]
    assert srv.deletes == ["Observation/o1", "Observation/o3"]


@pytest.mark.parametrize(
    "line", ["nonsense", '{"resourceType": "Observation"}', '{"resourceType": "Observation", "id": "a/../b"}']
)
def test_a_malformed_delete_line_stops_before_anything_is_sent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], line: str
) -> None:
    out = _output(tmp_path / "out")
    _write(out / "fhir_r4" / "_deleted.ndjson", line + "\n")
    with FakeFhir() as srv:
        code, text = _run([str(out), "--server", srv.url], capsys)
    assert code == 2 and "_deleted.ndjson line 1" in text
    assert not srv.bundles


def test_dry_run_writes_the_delete_bundles(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _output(tmp_path / "out", deleted=["Observation/o"])
    code, text = _run([str(out), "--dry-run", str(tmp_path / "bundles")], capsys)
    assert code == 0, text
    last = json.loads(sorted((tmp_path / "bundles").glob("*.json"))[-1].read_text(encoding="utf-8"))
    assert last["entry"] == [{"request": {"method": "DELETE", "url": "Observation/o"}}]
