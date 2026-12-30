"""Issue #4930: the WHO ICD-10 English titles and the MHLW Japanese ICD-10 names are the owners' files that the user
fetches; no text of either is in the tree or the package, the codes stay, and a Japanese run without the ministry's
table stops with guidance.

Spec: ``docs/design-guides/fetched-terminology-spec.md``, sections 4a and 8.
"""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.codes import fetched, icd10_text, loader, sources, terminology_cache, upstream
from clinosim.codes.loader import code_system, display
from clinosim.codes.sources import Source, load_sources
from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit

_CLINOSIM = Path(__file__).resolve().parents[3] / "clinosim"
_MHLW = "icd10-mhlw-ja"
_WHO = "icd10-who"


@pytest.fixture(autouse=True)
def _fresh_caches() -> object:
    """Every test starts and ends with empty upstream, registry and title caches (each xdist worker has its own)."""
    upstream.clear_cache()
    loader._load_system.cache_clear()
    icd10_text._titles.cache_clear()
    yield
    upstream.clear_cache()
    loader._load_system.cache_clear()
    icd10_text._titles.cache_clear()


# ---------------------------------------------------------------- the manifest and the tree


def test_the_two_sources_are_fetch_required_and_not_bundled() -> None:
    """The ministry's table is required for Japan (a plain file, no acknowledgement); WHO's titles are optional."""
    mhlw = sources.source(_MHLW)
    assert mhlw.handling == "fetched-file" and mhlw.distribution == "fetch-required"
    assert mhlw.required_for == ["jp"] and not mhlw.licence_acknowledgement_required
    (entry,) = mhlw.upstream_files
    assert entry.format == "xlsx" and entry.sheet == "基本分類表データ" and entry.key == "コード"
    assert entry.url.startswith("https://www.mhlw.go.jp/") and len(entry.sha256) == 64
    who = sources.source(_WHO)
    assert who.handling == "fetched-package" and who.distribution == "fetch-required"
    assert who.optional and who.required_for == [] and not who.licence_acknowledgement_required
    (package,) = who.packages
    assert package.id == "fhir.tx.support.r4" and package.required_files == ["CodeSystem-icd-10.json"]
    assert not mhlw.registry and not mhlw.snapshots and not who.registry and not who.snapshots


def test_the_removed_snapshots_are_not_in_the_package() -> None:
    """The two snapshot files and any other file of those names are gone from clinosim/."""
    found = [p for p in _CLINOSIM.rglob("*") if p.name in {"icd10_who_tx.json", "icd10_mhlw_2013_ja.json"}]
    assert not found, found


def test_icd10_registry_holds_codes_only() -> None:
    """Every entry of icd-10.yaml is empty: the 497 codes stay, no owner text and no other field."""
    codes = load_data_yaml(_CLINOSIM / "codes" / "data" / "icd-10.yaml")["codes"]
    assert len(codes) >= 497
    assert {k: v for k, v in codes.items() if v} == {}


def test_the_icd10_code_check_needs_no_fetched_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Whether a code exists is answered from the bundled codes; with an empty cache the WHO system builds without
    text (and the US system never reaches WHO text)."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "empty"))
    who = code_system("icd-10")
    assert who is not None and who.code_exists("I50.9", exact=True) and who.codes["I50.9"] == {}
    cm = code_system("icd-10-cm")
    assert cm is not None and "icd-10" not in cm.siblings
    assert display("icd-10-cm", "I50.9", "ja") == display("icd-10-cm", "I50.9", "en")  # never an MHLW name


def test_without_the_ministry_table_no_country_needs_it_to_check_a_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With no ministry table and no WHO package in the cache the Japanese and WHO systems still answer whether a code
    exists (a US run does this when it checks the rules), and give no text: nothing stands in for the missing file."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "empty"))
    for key in ("icd-10-mhlw", "icd-10"):
        system = code_system(key)
        assert system is not None and system.code_exists("I50.9", exact=True)
        assert system.display("I50.9", "ja") in (None, display("icd-10-cm", "I50.9", "en"))
    assert display("icd-10-mhlw", "F00", "ja") is None and display("icd-10", "F00", "en") is None


def test_the_preflight_lists_the_table_for_japan_in_both_languages(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``jp`` lists the ministry's table with the command, the download address and the licence page; ``us`` not."""
    cache = tmp_path / "empty"
    monkeypatch.delenv(fetched.LANG_ENV, raising=False)
    missing = fetched.missing_sources("jp", cache=cache)
    assert _MHLW in {m.source.id for m in missing} and _WHO not in {m.source.id for m in missing}
    assert not {_MHLW, _WHO} & {m.source.id for m in fetched.missing_sources("us", cache=cache)}
    text = fetched.render_missing(missing, "jp", cache=cache)
    assert "clinosim terminology fetch --country jp" in text
    assert "https://www.mhlw.go.jp/toukei/sippei/xls/kihon2013.xlsx" in text
    assert "https://www.mhlw.go.jp/chosakuken/index.html" in text
    monkeypatch.setenv(fetched.LANG_ENV, "en")
    assert "ERROR" in fetched.render_missing(missing, "jp", cache=cache)


# ---------------------------------------------------------------- the xlsx reader


_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _workbook(path: Path, *, sheet: str = "Data", header_row: int = 1) -> str:
    """A small Excel workbook written by hand (no owner text): a cover sheet, then ``sheet`` with a header row (the
    names carry a phonetic guide), sparse cells, an inline string, a number and a repeated key. Returns its SHA-256."""
    shared = (
        f'<sst xmlns="{_MAIN}">'
        '<si><t>Key</t><rPh sb="0" eb="3"><t>guide</t></rPh></si>'
        "<si><r><t>Na</t></r><r><t>me</t></r></si>"
        "<si><t>alpha</t></si>"
        "<si><t>beta one</t></si>"
        "<si><t>Cover</t></si>"
        "<si><t>beta two</t></si>"
        "</sst>"
    )
    pad = "".join(f'<row r="{n}"><c r="A{n}" t="s"><v>4</v></c></row>' for n in range(1, header_row))
    rows = (
        f'<row r="{header_row}"><c r="A{header_row}" t="s"><v>0</v></c><c r="C{header_row}" t="s"><v>1</v></c></row>'
        f'<row r="{header_row + 1}"><c r="A{header_row + 1}" t="inlineStr"><is><t>K1</t></is></c>'
        f'<c r="C{header_row + 1}" t="s"><v>2</v></c></row>'
        f'<row r="{header_row + 2}"><c r="A{header_row + 2}"><v>42</v></c></row>'
        f'<row r="{header_row + 3}"><c r="A{header_row + 3}" t="inlineStr"><is><t>K2</t></is></c>'
        f'<c r="C{header_row + 3}" t="s"><v>3</v></c></row>'
        f'<row r="{header_row + 4}"><c r="A{header_row + 4}" t="inlineStr"><is><t>K2</t></is></c>'
        f'<c r="C{header_row + 4}" t="s"><v>5</v></c></row>'
        f'<row r="{header_row + 5}"><c r="C{header_row + 5}" t="s"><v>2</v></c></row>'
    )
    parts = {
        "[Content_Types].xml": "<Types/>",
        "xl/workbook.xml": (
            f'<workbook xmlns="{_MAIN}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Cover" sheetId="1" r:id="rId1"/>'
            f'<sheet name="{sheet}" sheetId="2" r:id="rId2"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>'
        ),
        "xl/sharedStrings.xml": shared,
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{_MAIN}"><sheetData/></worksheet>',
        "xl/worksheets/sheet2.xml": f'<worksheet xmlns="{_MAIN}"><sheetData>{pad}{rows}</sheetData></worksheet>',
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _xlsx_source(sha: str, *, header_row: int = 1, sheet: str = "Data", distribution: str = "bundled") -> Source:
    base: dict[str, Any] = {
        "id": "fake-xlsx",
        "name": "Fake",
        "owner": "nobody",
        "countries": ["us"],
        "handling": "bundled-upstream" if distribution == "bundled" else "fetched-file",
        "distribution": distribution,
        "edition": "1",
        "license": {"name": "test"},
        "upstream_files": [
            {
                "file": "t.xlsx",
                "sha256": sha,
                "url": "https://example.org/t.xlsx",
                "retrieval_date": "2026-12-23",
                "format": "xlsx",
                "sheet": sheet,
                "header_row": header_row,
                "key": "Key",
            }
        ],
    }
    if distribution == "fetch-required":
        base |= {"required_for": ["us"], "licence_url": "https://example.org/licence"}
    return Source.model_validate(base)


def test_the_xlsx_reader_reads_a_sheet_with_the_standard_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Header names without the phonetic guide, sparse cells as empty text, an inline string, a number, the last of a
    repeated key, one parse per process and only the asked keys."""
    monkeypatch.setattr(upstream, "UPSTREAM_DIR", tmp_path)
    sha = _workbook(tmp_path / "t.xlsx")
    monkeypatch.setattr(sources, "source", lambda _id: _xlsx_source(sha))
    rows = upstream.table("fake-xlsx")
    assert rows["K1"] == {"Key": "K1", "Name": "alpha"}
    assert rows["42"] == {"Key": "42", "Name": ""}
    assert rows["K2"]["Name"] == "beta two"  # a key that occurs again replaces the earlier row
    assert set(rows) == {"K1", "K2", "42"}  # a row with no key cell is skipped
    assert upstream.table("fake-xlsx") is rows and upstream.parse_count("fake-xlsx") == 1
    assert upstream.value("fake-xlsx", "K1", "Name") == "alpha"
    assert set(upstream.table("fake-xlsx", keys=["K1"])) == {"K1"}


def test_the_xlsx_reader_honours_the_header_row_and_names_what_is_wrong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A header on row 3 is found; a missing sheet or key column raises an error that says so."""
    monkeypatch.setattr(upstream, "UPSTREAM_DIR", tmp_path)
    sha = _workbook(tmp_path / "t.xlsx", header_row=3)
    monkeypatch.setattr(sources, "source", lambda _id: _xlsx_source(sha, header_row=3))
    assert upstream.value("fake-xlsx", "K1", "Name") == "alpha"
    upstream.clear_cache()
    monkeypatch.setattr(sources, "source", lambda _id: _xlsx_source(sha, header_row=3, sheet="Elsewhere"))
    with pytest.raises(upstream.UpstreamFileError, match="has no sheet 'Elsewhere'"):
        upstream.table("fake-xlsx")
    upstream.clear_cache()
    monkeypatch.setattr(sources, "source", lambda _id: _xlsx_source(sha, header_row=2))
    with pytest.raises(upstream.UpstreamFileError, match="no column 'Key'"):
        upstream.table("fake-xlsx")


def test_an_xlsx_manifest_entry_needs_its_sheet_and_key() -> None:
    """The manifest rejects an xlsx file without a sheet or key, and a sheet on another format."""
    base = _xlsx_source("0" * 64).upstream_files[0].model_dump()
    for change in ({"sheet": None}, {"key": None}, {"format": "csv"}):
        with pytest.raises(ValueError):  # noqa: PT011 - pydantic's ValidationError is a ValueError
            sources.UpstreamFile.model_validate({**base, **change})


# ---------------------------------------------------------------- fetching a plain file


def _fetch_source(url: str, sha: str) -> Source:
    source = _xlsx_source(sha, distribution="fetch-required")
    entry = source.upstream_files[0].model_copy(update={"url": url})
    return source.model_copy(update={"upstream_files": [entry]})


def test_fetch_file_verifies_the_checksum_and_is_idempotent(tmp_path: Path) -> None:
    """The file lands unmodified under ``<id>#<edition>/``; a second call downloads nothing; a wrong checksum raises
    and leaves nothing behind."""
    origin = tmp_path / "origin.xlsx"
    sha = _workbook(origin)
    cache = tmp_path / "cache"
    source = _fetch_source(origin.as_uri(), sha)
    target, downloaded = terminology_cache.fetch_file(source, source.upstream_files[0], cache=cache)
    assert downloaded and target == cache / "fake-xlsx#1" / "t.xlsx" and target.read_bytes() == origin.read_bytes()
    assert fetched.is_installed(source, cache=cache)
    assert terminology_cache.fetch_file(source, source.upstream_files[0], cache=cache) == (target, False)
    assert terminology_cache.fetch_file(source, source.upstream_files[0], cache=cache, force=True)[1]

    bad_cache = tmp_path / "bad"
    bad = _fetch_source(origin.as_uri(), "0" * 64)
    with pytest.raises(terminology_cache.FetchError, match="SHA256 mismatch"):
        terminology_cache.fetch_file(bad, bad.upstream_files[0], cache=bad_cache)
    assert not (bad_cache / "fake-xlsx#1").exists()
    assert not fetched.is_installed(bad, cache=bad_cache)


def test_the_terminology_fetch_command_downloads_a_fetched_file_for_its_country(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``terminology fetch --country us`` and ``terminology fetch SOURCE_ID`` both download the file; the status
    command lists it."""
    from clinosim.simulator import cli, cli_terminology

    origin = tmp_path / "origin.xlsx"
    sha = _workbook(origin)
    cache = tmp_path / "cache"
    stub = _fetch_source(origin.as_uri(), sha)
    real = load_sources()
    manifest = sources.SourceManifest(
        schema_version=real.schema_version, sources=[*real.sources, stub], internal_files=real.internal_files
    )
    monkeypatch.setattr(cli_terminology, "load_sources", lambda: manifest)
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    for argv in (["terminology", "fetch", "--country", "us"], ["terminology", "fetch", "fake-xlsx", "--force"]):
        monkeypatch.setattr(sys, "argv", ["clinosim", *argv])
        cli.main()
        assert (cache / "fake-xlsx#1" / "t.xlsx").is_file()
    out = capsys.readouterr().out
    assert "fetched  fake-xlsx: t.xlsx" in out
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", "status", "--country", "us"])
    cli.main()
    assert "file t.xlsx: installed" in capsys.readouterr().out


# ---------------------------------------------------------------- the owners' names in the package


def _pairs(node: object, owner: dict[str, str], found: set[str]) -> None:
    """Collect each ``code: text`` pair of a parsed document where the text is the owner's text for that same code
    (the value is a string, or a mapping or list holding it)."""
    if isinstance(node, dict):
        for key, value in node.items():
            mine = owner.get(str(key))
            if mine is not None:
                values = [value] if isinstance(value, str) else list(value.values()) if isinstance(value, dict) else []
                if mine in values:
                    found.add(str(key))
            _pairs(value, owner, found)
    elif isinstance(node, list):
        for item in node:
            _pairs(item, owner, found)


# Files written by clinosim whose own short labels coincide with the owner's text for a few common conditions (a
# short label such as "Acute appendicitis" or 急性虫垂炎 is ordinary medical wording, authored here). They hold a
# handful of matches; a copy of the owner's table would hold hundreds.
_AUTHORED = frozenset(
    {
        "codes/data/condition-short-name.yaml",
        "locale/shared/single_gene_diseases.yaml",
        "codes/data/icd-10-cm.yaml",
    }
)
_AUTHORED_LIMIT = 100


def _matches_by_file(owner: dict[str, str]) -> dict[str, int]:
    """For each data file of clinosim/ (not the owners' files bundled as published), the number of codes whose text
    equals the owner's text for that code."""
    result: dict[str, int] = {}
    for path in sorted(_CLINOSIM.rglob("*")):
        if not path.is_file() or path.suffix not in {".yaml", ".json"} or "upstream" in path.parts:
            continue
        document = (
            json.loads(path.read_text(encoding="utf-8"))
            if path.suffix == ".json"
            else yaml.safe_load(path.read_text(encoding="utf-8"))
        )
        found: set[str] = set()
        _pairs(document, owner, found)
        if found:
            result[path.relative_to(_CLINOSIM).as_posix()] = len(found)
    return result


def _assert_no_copy(owner: dict[str, str]) -> None:
    """No file holds the owner's text for a code except the authored files, and those hold only a few."""
    matches = _matches_by_file(owner)
    assert {f: n for f, n in matches.items() if f not in _AUTHORED} == {}
    assert all(n < _AUTHORED_LIMIT for n in matches.values()), matches


@pytest.mark.needs_fetched(_MHLW)
def test_no_mhlw_japanese_name_is_in_the_package() -> None:
    """No data file of clinosim/ holds the ministry's name for a code against that code, apart from a few short labels
    clinosim authored itself."""
    column = str(upstream.manifest_entry(_MHLW).text_column)
    owner = {code: row[column] for code, row in upstream.table(_MHLW).items() if row.get(column)}
    assert len(owner) > 10000
    _assert_no_copy(owner)


@pytest.mark.needs_fetched(_WHO)
def test_no_who_english_title_is_in_the_package() -> None:
    """No data file of clinosim/ holds WHO's title for a code against that code, apart from a few short labels
    clinosim authored itself."""
    path = fetched.content_dir(_WHO, icd10_text.WHO_PACKAGE) / icd10_text.WHO_FILE
    owner = {
        str(c["code"]): str(c["display"])
        for c in json.loads(path.read_text(encoding="utf-8"))["concept"]
        if c.get("display")
    }
    assert len(owner) > 5000
    _assert_no_copy(owner)


# ---------------------------------------------------------------- with the owners' files installed


@pytest.mark.needs_fetched(_MHLW, _WHO)
def test_every_code_has_its_japanese_name_and_english_title() -> None:
    """The ministry's table names every code of icd-10.yaml, the WHO package titles every one, and the five codes whose
    names were once taken from a secondary transcription (S13.4, S30.0, S39.0, S40.0, S80.0) are in the table."""
    codes = list(load_data_yaml(_CLINOSIM / "codes" / "data" / "icd-10.yaml")["codes"])
    ja = icd10_text.japanese_names(codes)
    en = icd10_text.english_titles(codes)
    assert [c for c in codes if c not in ja] == [] and [c for c in codes if c not in en] == []
    for code in ("S13.4", "S30.0", "S39.0", "S40.0", "S80.0"):
        assert ja[code]["ja"] and en[code]["en"]
    assert display("icd-10-mhlw", "I50.9", "ja") == ja["I50.9"]["ja"]
    assert display("icd-10", "I50.9", "en") == en["I50.9"]["en"]
    assert display("icd-10-cm", "I50.9", "ja") != ja["I50.9"]["ja"]  # the US system never takes the MHLW name


@pytest.mark.needs_fetched(_MHLW)
def test_without_the_who_package_an_english_request_for_a_japanese_code_gets_no_who_text(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The ministry's table alone: Japanese names are there; English is the CDC sibling's text or nothing, never
    Japanese text; a code only WHO lists has no English display."""
    cache = tmp_path / "cache"
    src = fetched.content_dir(_MHLW)
    target = cache / src.name
    target.mkdir(parents=True)
    for f in src.iterdir():
        (target / f.name).write_bytes(f.read_bytes())
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    assert not icd10_text.is_who_installed()
    assert display("icd-10-mhlw", "I50.9", "ja")
    english = display("icd-10-mhlw", "I50.9", "en")
    assert english is None or english.isascii()
    only_who = "F00"  # in WHO ICD-10 and the ministry's table, not in ICD-10-CM
    assert display("icd-10-mhlw", only_who, "ja") and display("icd-10-mhlw", only_who, "en") is None


def test_the_icd10_text_module_reads_titles_through_the_package_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A synthetic WHO package in an empty cache gives titles for the codes it lists and no others; without the
    package there are none."""
    cache = tmp_path / "cache"
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    assert not icd10_text.is_who_installed() and icd10_text.english_titles(["X00"]) == {}
    package = cache / "fhir.tx.support.r4#0.37.0" / "package"
    package.mkdir(parents=True)
    (package / "package.json").write_text(json.dumps({"name": "fhir.tx.support.r4", "version": "0.37.0"}))
    (package / "CodeSystem-icd-10.json").write_text(
        json.dumps({"concept": [{"code": "X00", "display": "Stub title"}, {"code": "X01"}]})
    )
    assert icd10_text.is_who_installed()
    assert icd10_text.english_titles(["X00", "X01", "X02"]) == {"X00": {"en": "Stub title"}}


def test_a_us_run_needs_neither_icd10_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The diagnosis rules check their codes in both countries' systems when a US run starts; with an empty
    terminology cache that check passes (the Japanese file is for Japan, the WHO package is optional), and the
    preflight for ``us`` lists neither source."""
    from clinosim.simulator import diagnosis_rules

    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "empty"))
    diagnosis_rules._load_rules.cache_clear()
    try:
        assert diagnosis_rules._load_rules() is not None
    finally:
        diagnosis_rules._load_rules.cache_clear()
    assert not {_MHLW, _WHO} & {m.source.id for m in fetched.missing_sources("us", cache=tmp_path / "empty")}
    assert _WHO not in {m.source.id for m in fetched.missing_sources("jp", cache=tmp_path / "empty")}
