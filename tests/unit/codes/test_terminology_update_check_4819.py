"""``clinosim terminology update --check``: version comparison, per-source failures and the CLI, with HTTP mocked."""

from __future__ import annotations

import json
import urllib.error

import pytest

from clinosim.codes import update_check as uc
from clinosim.codes.sources import License, Source, SourceManifest, UpdateCheck, load_sources
from clinosim.simulator.cli import main

pytestmark = pytest.mark.unit


def _source(sid: str, edition: str | None, check: UpdateCheck | None) -> Source:
    return Source(
        id=sid,
        name=sid,
        owner="x",
        countries=["us"],
        handling="bundled-registry",
        edition=edition,
        update_check=check,
        license=License(name="not confirmed"),
    )


REGISTRY = UpdateCheck(kind="fhir-package-registry", package_id="p.core")
RXNAV = UpdateCheck(
    kind="url-regex",
    scheme="date",
    url="https://rxnav.example/version.json",
    pattern='"version":\\s*"([^"]+)"',
    date_format="%d-%b-%Y",
)
ICD = UpdateCheck(kind="url-regex", scheme="year", url="https://cms.example/icd", pattern="(\\d{4}) ICD-10-CM files")


def _serve(monkeypatch: pytest.MonkeyPatch, bodies: dict[str, str | Exception]) -> list[str]:
    seen: list[str] = []

    def fake(url: str, timeout: float) -> str:
        seen.append(url)
        body = bodies[url]
        if isinstance(body, Exception):
            raise body
        return body

    monkeypatch.setattr(uc, "_http_get", fake)
    return seen


def test_semver_registry_newer_and_prerelease_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    body = json.dumps({"versions": {"9.0.0": {}, "10.0.0": {}, "11.0.0-ballot": {}, "9.0.0-ballot": {}}})
    seen = _serve(monkeypatch, {"https://packages.fhir.org/p.core": body})
    r = uc.check_source(_source("a", "9.0.0", REGISTRY))
    assert (r.status, r.latest) == (uc.NEWER, "10.0.0")
    assert seen == ["https://packages.fhir.org/p.core"]  # one request, no retry


def test_semver_up_to_date_and_prerelease_order(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, {"https://packages.fhir.org/p.core": json.dumps({"versions": {"9.0.0": {}, "8.0.1": {}}})})
    assert uc.check_source(_source("a", "9.0.0", REGISTRY)).status == uc.UP_TO_DATE
    assert uc.compare_editions("1.0.0-ballot", "1.0.0", REGISTRY) == "newer"
    assert uc.compare_editions("1.10.0", "1.9.0", REGISTRY) == "same"  # numeric, not text, order


def test_date_scheme_with_listing_format(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, {RXNAV.url or "": '{"version":"07-Dec-2026","apiVersion":"3"}'})
    r = uc.check_source(_source("rx", "2026-10-28", RXNAV))
    assert (r.status, r.latest) == (uc.NEWER, "07-Dec-2026")
    r = uc.check_source(_source("rx", "2026-12-07", RXNAV))
    assert r.status == uc.UP_TO_DATE


def test_year_scheme_takes_the_maximum_fiscal_year(monkeypatch: pytest.MonkeyPatch) -> None:
    page = "2025 ICD-10-CM files 2027 ICD-10-CM files 2026 ICD-10-CM files"
    _serve(monkeypatch, {ICD.url or "": page})
    assert uc.check_source(_source("icd", "FY2027", ICD)).status == uc.UP_TO_DATE
    assert uc.check_source(_source("icd", "FY2026", ICD)).status == uc.NEWER


@pytest.mark.parametrize(
    "failure",
    [
        urllib.error.URLError("no route"),
        TimeoutError("timed out"),
        OSError("HTTP 503"),
        ValueError("only https listings are read"),
    ],
)
def test_network_failure_is_unknown_not_fatal(monkeypatch: pytest.MonkeyPatch, failure: Exception) -> None:
    _serve(monkeypatch, {"https://packages.fhir.org/p.core": failure})
    r = uc.check_source(_source("a", "9.0.0", REGISTRY))
    assert r.status == uc.UNKNOWN and r.reason and r.reason.startswith("listing unavailable")


def test_bad_json_and_changed_page_are_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, {"https://packages.fhir.org/p.core": "<html>", ICD.url or "": "nothing here"})
    assert uc.check_source(_source("a", "9.0.0", REGISTRY)).status == uc.UNKNOWN
    r = uc.check_source(_source("icd", "FY2027", ICD))
    assert r.status == uc.UNKNOWN and "no edition" in (r.reason or "")


def test_unparseable_current_edition_and_missing_declarations() -> None:
    assert uc.compare_editions("5.18-fragment-seed", "5.19.0", REGISTRY) is None
    assert uc.check_source(_source("n", "1", None)).status == uc.UNKNOWN
    assert uc.check_source(_source("n", "1", UpdateCheck(kind="none", note="x"))).status == uc.UNKNOWN
    assert uc.check_source(_source("n", None, REGISTRY)).status == uc.UNKNOWN


def test_http_get_refuses_plain_http() -> None:
    with pytest.raises(ValueError, match="https"):
        uc._http_get("http://example.org/x", 1.0)


def test_user_agent_is_versioned_and_anonymous(monkeypatch: pytest.MonkeyPatch) -> None:
    import clinosim

    captured = {}

    class _Resp:
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def read(self, n: int) -> bytes:
            return b"{}"

    def fake_urlopen(request: object, timeout: float) -> _Resp:
        captured["ua"] = request.get_header("User-agent")  # type: ignore[attr-defined]
        captured["timeout"] = timeout
        return _Resp()

    monkeypatch.setattr(uc.urllib.request, "urlopen", fake_urlopen)
    uc._http_get("https://example.org/x", 3.0)
    assert captured == {"ua": f"clinosim/{clinosim.__version__}", "timeout": 3.0}


def test_manifest_declarations_are_valid_and_scoped() -> None:
    checks = {s.id: s.update_check for s in load_sources().sources if s.update_check}
    assert checks["us-core"] and checks["us-core"].kind == "fhir-package-registry"
    assert checks["rxnorm"] and checks["rxnorm"].scheme == "date"
    assert checks["icd10cm-cms"] and checks["icd10cm-cms"].scheme == "year"
    for bad in (
        {"kind": "fhir-package-registry"},
        {"kind": "url-regex", "url": "https://x"},
        {"kind": "url-regex", "url": "https://x", "pattern": "a(b)(c)"},
        {"kind": "none"},
        {"kind": "none", "note": "n", "typo": 1},
    ):
        with pytest.raises(ValueError):
            UpdateCheck(**bad)  # type: ignore[arg-type]


def _manifest(monkeypatch: pytest.MonkeyPatch, sources: list[Source]) -> None:
    from clinosim.simulator import cli_terminology

    manifest = SourceManifest(schema_version=1, sources=sources, internal_files=[])
    monkeypatch.setattr(cli_terminology, "load_sources", lambda: manifest)


def test_cli_table_json_and_exit_codes(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _manifest(monkeypatch, [_source("newer", "9.0.0", REGISTRY), _source("plain", "1", None)])
    _serve(monkeypatch, {"https://packages.fhir.org/p.core": json.dumps({"versions": {"10.0.0": {}}})})
    monkeypatch.setattr("sys.argv", ["clinosim", "terminology", "update", "--check"])
    main()  # exit 0 by default
    out = capsys.readouterr().out
    assert "newer available" in out and "10.0.0" in out and "plain" in out

    monkeypatch.setattr("sys.argv", ["clinosim", "terminology", "update", "--check", "--json"])
    main()
    data = json.loads(capsys.readouterr().out)
    assert [(r["source_id"], r["status"]) for r in data["sources"]] == [
        ("newer", "newer available"),
        ("plain", "unknown"),
    ]

    monkeypatch.setattr("sys.argv", ["clinosim", "terminology", "update", "--check", "--fail-on-newer"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1


def test_cli_fail_on_newer_is_quiet_when_current(monkeypatch: pytest.MonkeyPatch) -> None:
    _manifest(monkeypatch, [_source("same", "10.0.0", REGISTRY)])
    _serve(monkeypatch, {"https://packages.fhir.org/p.core": json.dumps({"versions": {"10.0.0": {}}})})
    monkeypatch.setattr("sys.argv", ["clinosim", "terminology", "update", "--check", "--fail-on-newer"])
    main()
