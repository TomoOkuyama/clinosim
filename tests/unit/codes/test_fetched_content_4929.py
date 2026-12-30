"""Issue #4929: the names of the Japanese procedure fee codes are the 医科診療行為マスター, the owner's file that the
user fetches; none of its text is in the tree or the package, the codes and clinosim's own wording stay, and a
Japanese run without the master stops with guidance. The owner keeps only its newest edition at a stable page, so the
file is a *rolling* one: it is checked by its structure, not a pinned hash.

Spec: ``docs/design-guides/upstream-files-spec.md`` section 13 and ``docs/design-guides/fetched-terminology-spec.md``
section 4a. The fixtures hold no text of the owner: a synthetic archive with the layout of the master, and a page with
only the link markup.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.codes import fetched, loader, notices, sources, ssk, terminology_cache, upstream
from clinosim.codes.loader import code_system, display
from clinosim.codes.sources import load_sources
from clinosim.codes.ssk import MasterNameError, check_master, japanese_names, row_codes, strip_groups
from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit

_CLINOSIM = Path(__file__).resolve().parents[3] / "clinosim"
_SOURCE = "ssk-medical-procedures"
_REGISTRY = _CLINOSIM / "codes" / "data" / "k-codes.yaml"
_PAGE = "https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html"


@pytest.fixture(autouse=True)
def _fresh_caches() -> object:
    """Every test starts and ends with empty upstream and registry caches (each xdist worker has its own)."""
    upstream.clear_cache()
    loader._load_system.cache_clear()
    yield
    upstream.clear_cache()
    loader._load_system.cache_clear()


# ---------------------------------------------------------------- the synthetic master


def _fields(code: str, row_id: str, name: str) -> list[str]:
    """One 150-field row of the master's layout that belongs to ``code`` (position 2 the receipt code, 112 the name,
    84 / 91 / 92 the section letter, number and branch, 116 the point-table key)."""
    fields = [""] * 150
    fields[2], fields[112] = row_id, name
    section = re.fullmatch(r"([A-Z])(\d{3})(?:-(\d+))?", code)
    if section:
        letter, number, branch = section.groups()
        fields[84], fields[91], fields[92] = letter, number, f"{int(branch):02d}" if branch else "00"
    else:
        fields[116] = code  # a point-table key such as K0463
    return fields


def _synthetic_name(code: str) -> str:
    return f"合成名{code}（甲）（乙）（丙）"


def _master(
    path: Path,
    edition: str = "20261201",
    *,
    drop: str | None = None,
    member: str | None = None,
    width: int = 150,
    blank_name: str | None = None,
    wrong_row: str | None = None,
    raw: bytes | None = None,
) -> Path:
    """A zip archive with the layout of the master and synthetic text; ``drop`` leaves one code's row out,
    ``blank_name`` gives one a blank name, ``wrong_row`` moves one off its code, ``width`` changes the field count and
    ``raw`` replaces the whole CSV text."""
    rows = []
    for code, (row_id, _strip) in ssk._load_selectors().items():
        if code == drop:
            continue
        fields = _fields(
            "Z999" if code == wrong_row else code, row_id, "" if code == blank_name else _synthetic_name(code)
        )
        rows.append(fields[:width] + [""] * (width - len(fields)))
    rows += [_fields(f"X{n:03d}", f"9{n:08d}", f"filler {n}") for n in range(30)]
    text = "\r\n".join(",".join(f'"{f}"' for f in r) for r in rows) + "\r\n"
    body = raw if raw is not None else text.encode("cp932")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(member or f"s_ALL{edition}.csv", body)
    return path


def _install(cache: Path, edition: str = "20261201") -> Path:
    """The synthetic master as the cache holds a fetched edition (``<source id>#<edition>/<file>``)."""
    target = cache / f"{_SOURCE}#{edition}" / f"s_ALL{edition}.zip"
    return _master(target, edition)


# ---------------------------------------------------------------- the manifest, the tree and the registry


def test_the_master_is_a_rolling_fetch_required_source_for_japan_only() -> None:
    """Required for ``jp`` (no acknowledgement), never for ``us``; it feeds no bundled snapshot, and its entry names the
    owner's page, the link pattern and the structural check instead of requiring a hash."""
    source = sources.source(_SOURCE)
    assert source.handling == "fetched-file" and source.distribution == "fetch-required"
    assert source.required_for == ["jp"] and not source.licence_acknowledgement_required
    assert not source.registry and not source.snapshots
    rolling = source.rolling
    assert rolling is not None and rolling.page_url == _PAGE and rolling.verifier == "clinosim.codes.ssk:check_master"
    assert re.fullmatch(rolling.link_pattern, f"s_ALL{rolling.known_edition}.zip")
    (entry,) = source.upstream_files
    (member,) = entry.members
    assert entry.file == f"s_ALL{rolling.known_edition}.zip" and member.name == f"s_ALL{rolling.known_edition}.csv"
    assert member.encoding == "cp932" and member.width == 150 and member.key == "receipt_code"


def test_a_rolling_source_is_a_fetched_file_with_one_file_named_as_its_link() -> None:
    """The manifest rejects a rolling entry that is not a fetched-file source, lists two files or names a file that
    the link pattern does not describe."""
    base = load_sources().sources
    source = next(s for s in base if s.id == _SOURCE)
    data = source.model_dump(mode="json")
    sources.Source.model_validate(data)
    bad_pattern = json.loads(json.dumps(data))
    bad_pattern["rolling"]["known_edition"] = "20260101"
    with pytest.raises(ValueError, match="known edition"):
        sources.Source.model_validate(bad_pattern)
    two_files = json.loads(json.dumps(data))
    two_files["upstream_files"] *= 2
    with pytest.raises(ValueError, match="one upstream file"):
        sources.Source.model_validate(two_files)
    no_group = json.loads(json.dumps(data))
    no_group["rolling"]["link_pattern"] = r"s_ALL\d{8}\.zip"
    with pytest.raises(ValueError, match="one capture group"):
        sources.Source.model_validate(no_group)


def test_the_snapshot_of_the_master_is_not_in_the_package() -> None:
    """The removed snapshot and any other file of that name are gone from clinosim/."""
    found = [p for p in _CLINOSIM.rglob("*") if p.name.startswith("shinryo_koui")]
    assert not found, found


def test_every_fee_code_has_exactly_one_source_of_its_japanese_name() -> None:
    """A code's Japanese name is the master row ``master_names`` selects, or a wording of clinosim's own in the registry
    (``ja``): never both, never neither; the four own wordings are listed here so a new one is a decision."""
    doc = load_data_yaml(_REGISTRY)
    codes, chosen = doc["codes"], doc["master_names"]
    own = sorted(c for c, e in codes.items() if e.get("ja"))
    assert own == ["D206", "E001", "E200", "K920"]
    assert set(chosen) | set(own) == set(codes) and not set(chosen) & set(own)
    assert all(re.fullmatch(r"\d{9}", spec["row"]) for spec in chosen.values())


# ---------------------------------------------------------------- the rules of a row and a heading


def test_a_row_belongs_to_its_point_table_key_and_to_its_section_with_branch() -> None:
    """``K164-2`` is section letter, number and branch ``02``; branch ``00`` is no branch; the point-table key is a code
    too."""
    assert row_codes({"section_letter": "K", "section_number": "164", "section_branch": "02"}) == {"K164-2"}
    assert row_codes({"section_letter": "J", "section_number": "063", "section_branch": "00"}) == {"J063"}
    assert row_codes(
        {"point_table_key": "K0463", "section_letter": "K", "section_number": "046", "section_branch": "00"}
    ) == {
        "K0463",
        "K046",
    }
    assert row_codes({"section_letter": "", "section_number": "", "section_branch": ""}) == set()


def test_trailing_groups_come_off_a_heading_with_their_nested_groups() -> None:
    """``strip_groups`` drops whole （…） groups from the end, nested ones with the group that holds them."""
    name = "甲（乙）（丙（丁）戊）"
    assert strip_groups(name, 0) == name
    assert strip_groups(name, 1) == "甲（乙）"
    assert strip_groups(name, 2) == "甲"
    with pytest.raises(ValueError, match="does not end"):
        strip_groups("甲", 1)


# ---------------------------------------------------------------- the structural check (no pinned hash)


def test_a_master_with_the_layout_passes_the_check(tmp_path: Path) -> None:
    check_master(_master(tmp_path / "s_ALL20261201.zip"), "20261201")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"member": "other.csv"}, "no member"),
        ({"width": 149}, "149 fields"),
        ({"raw": b"\xff\xfe\xfa not cp932 \x81"}, "cp932"),
        ({"drop": "K0004"}, "K0004"),
        ({"blank_name": "J063"}, "J063"),
        ({"wrong_row": "G004"}, "G004"),
        ({"raw": b""}, "no rows"),
    ],
)
def test_a_master_that_does_not_have_the_layout_is_refused(
    tmp_path: Path, changes: dict[str, Any], message: str
) -> None:
    """Each way a file can differ from the structure the manifest describes is named."""
    path = _master(tmp_path / "s_ALL20261201.zip", **changes)
    with pytest.raises(ValueError, match=message):
        check_master(path, "20261201")


def test_a_master_with_the_wrong_edition_in_its_member_or_two_members_is_refused(tmp_path: Path) -> None:
    path = _master(tmp_path / "s_ALL20261201.zip", "20261201")
    with pytest.raises(ValueError, match="no member"):
        check_master(path, "20270101")
    two = tmp_path / "two.zip"
    with zipfile.ZipFile(two, "w") as archive:
        archive.writestr("s_ALL20261201.csv", zipfile.ZipFile(path).read("s_ALL20261201.csv"))
        archive.writestr("note.txt", "x")
    with pytest.raises(ValueError, match="exactly one member"):
        check_master(two, "20261201")
    not_a_zip = tmp_path / "plain.zip"
    not_a_zip.write_bytes(b"not an archive")
    with pytest.raises(ValueError, match="zip"):
        check_master(not_a_zip, "20261201")


# ---------------------------------------------------------------- link discovery in the owner's page


def _page(*hrefs: str) -> str:
    """A page with only link markup (no text of the owner's page)."""
    return "<html><body>" + "".join(f'<a href="{h}">link</a>' for h in hrefs) + "</body></html>"


def test_the_one_matching_link_of_the_page_gives_the_address_and_the_edition() -> None:
    source = sources.source(_SOURCE)
    html = _page("../index.html", "kihonmasta_01.files/s_ALL20261201.zip", "kihonmasta_01.files/other.csv", "#top")
    address, edition = terminology_cache.find_rolling_link(source, html)
    assert address == "https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.files/s_ALL20261201.zip"
    assert edition == "20261201"
    same_twice = _page("kihonmasta_01.files/s_ALL20261201.zip", "kihonmasta_01.files/s_ALL20261201.zip?x=1")
    assert terminology_cache.find_rolling_link(source, same_twice)[1] == "20261201"


def test_link_discovery_on_the_saved_links_of_the_owners_page() -> None:
    """The page as the owner served it on 2026-12-23 (its link markup only, saved in the fixture) offers 41 files, among
    them the monthly difference files and the revision notices; exactly one is the full file."""
    html = (_CLINOSIM.parent / "tests" / "fixtures" / "terminology" / "ssk_kihonmasta_links.html").read_text("utf-8")
    assert html.count("<a href=") == 41
    address, edition = terminology_cache.find_rolling_link(sources.source(_SOURCE), html)
    assert address.endswith("/kihonmasta_01.files/s_ALL20261201.zip") and edition == "20261201"


@pytest.mark.parametrize(
    ("html", "found"),
    [
        (_page("index.html"), "no link"),
        (_page("a/s_ALL20261201.zip", "b/s_ALL20270101.zip"), "2 links"),
    ],
)
def test_a_page_without_exactly_one_matching_link_is_an_error_naming_the_page(html: str, found: str) -> None:
    with pytest.raises(terminology_cache.RollingPageError, match=found) as caught:
        terminology_cache.find_rolling_link(sources.source(_SOURCE), html)
    assert caught.value.page == _PAGE


# ---------------------------------------------------------------- fetch, update and import


def _serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, edition: str = "20261201") -> tuple[Path, list[str]]:
    """The owner's page now offers ``edition`` (a synthetic file addressed by ``file:``); returns the file and the
    list of pages read."""
    origin = _master(tmp_path / "owner" / f"s_ALL{edition}.zip", edition)
    reads: list[str] = []

    def read(url: str) -> str:
        reads.append(url)
        return _page(origin.as_uri())

    monkeypatch.setattr(terminology_cache, "_read_page", read)
    return origin, reads


def test_fetch_stores_the_file_unmodified_with_its_marker_and_reads_the_page_only_when_needed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first fetch reads the page and stores the file and a marker; with an edition in the cache the next does not
    read the page (so an owner who moved on does not matter); ``update`` reads it and keeps what it holds."""
    origin, reads = _serve(monkeypatch, tmp_path)
    cache, source = tmp_path / "cache", sources.source(_SOURCE)
    path, downloaded, edition = terminology_cache.fetch_rolling_file(source, cache=cache)
    assert downloaded and edition == "20261201" and path == cache / f"{_SOURCE}#20261201" / "s_ALL20261201.zip"
    assert path.read_bytes() == origin.read_bytes()
    marker = terminology_cache.rolling_marker(source, "20261201", cache=cache)
    assert marker["sha256"] == hashlib.sha256(origin.read_bytes()).hexdigest() and marker["page_url"] == _PAGE
    assert fetched.is_installed(source, cache=cache) and len(reads) == 1

    assert terminology_cache.fetch_rolling_file(source, cache=cache) == (path, False, "20261201")
    assert len(reads) == 1
    assert terminology_cache.fetch_rolling_file(source, cache=cache, update=True) == (path, False, "20261201")
    assert len(reads) == 2
    assert terminology_cache.fetch_rolling_file(source, cache=cache, force=True)[1] is True


def test_update_downloads_a_newer_edition_and_the_newest_is_the_one_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Editions are kept side by side; the file the reader opens and the record of the run are the newest."""
    cache, source = tmp_path / "cache", sources.source(_SOURCE)
    _install(cache, "20261201")
    _serve(monkeypatch, tmp_path, "20270101")
    path, downloaded, edition = terminology_cache.fetch_rolling_file(source, cache=cache, update=True)
    assert downloaded and edition == "20270101"
    assert [e for e, _ in terminology_cache.rolling_editions(source, cache=cache)] == ["20270101", "20261201"]
    assert upstream.file_path(_SOURCE, cache=cache) == path
    record = fetched.rolling_record(source, cache=cache)
    assert record is not None and record["edition"] == "20270101" and record["origin"] == _PAGE
    names = japanese_names(["K002"], cache=cache)
    assert names == {"K002": {"ja": "合成名K002（甲）（乙）"}}  # K002 strips one group of three


def test_a_file_that_fails_the_check_is_not_stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    origin = _master(tmp_path / "owner" / "s_ALL20261201.zip", drop="K0004")
    monkeypatch.setattr(terminology_cache, "_read_page", lambda url: _page(origin.as_uri()))
    cache, source = tmp_path / "cache", sources.source(_SOURCE)
    with pytest.raises(terminology_cache.FetchError, match="K0004"):
        terminology_cache.fetch_rolling_file(source, cache=cache)
    assert not list(cache.glob(f"{_SOURCE}#*")) and not fetched.is_installed(source, cache=cache)


def test_an_unreadable_page_is_an_error_naming_the_page_and_stores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(url: str) -> str:
        raise terminology_cache.RollingPageError(url, "cannot read the page (offline)")

    monkeypatch.setattr(terminology_cache, "_read_page", broken)
    with pytest.raises(terminology_cache.RollingPageError, match="offline") as caught:
        terminology_cache.fetch_rolling_file(sources.source(_SOURCE), cache=tmp_path / "cache")
    assert caught.value.page == _PAGE and not (tmp_path / "cache").exists()


def test_import_installs_a_downloaded_file_after_the_same_check(tmp_path: Path) -> None:
    cache, source = tmp_path / "cache", sources.source(_SOURCE)
    mine = _master(tmp_path / "downloads" / "s_ALL20261201.zip")
    path, edition = terminology_cache.install_rolling_file(source, mine, cache=cache)
    assert (
        edition == "20261201" and path.read_bytes() == mine.read_bytes() and fetched.is_installed(source, cache=cache)
    )
    assert terminology_cache.rolling_marker(source, edition, cache=cache)["origin"] == "imported"
    with pytest.raises(terminology_cache.FetchError, match="not a file named like"):
        terminology_cache.install_rolling_file(source, _master(tmp_path / "downloads" / "renamed.zip"), cache=cache)
    bad = _master(tmp_path / "downloads" / "s_ALL20270101.zip", "20270101", width=140)
    with pytest.raises(terminology_cache.FetchError, match="140 fields|150"):
        terminology_cache.install_rolling_file(source, bad, cache=cache)
    assert not (cache / f"{_SOURCE}#20270101").exists()


def test_the_fetch_and_import_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """``terminology fetch --country jp`` downloads the master (and, with no page, names the page and the import
    command in the user's language); ``terminology import`` installs a file the user downloaded."""
    from clinosim.simulator import cli

    cache = tmp_path / "cache"
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    # only the master is selected: the other Japanese sources are not what this test is about
    argv = ["terminology", "fetch", _SOURCE]
    monkeypatch.setattr(
        terminology_cache,
        "_read_page",
        lambda url: (_ for _ in ()).throw(terminology_cache.RollingPageError(url, "cannot read the page (offline)")),
    )
    for lang, expected in (("en", "Download the file named like"), ("ja", "ご自身でダウンロードし")):
        monkeypatch.setenv(fetched.LANG_ENV, lang)
        monkeypatch.setattr(sys, "argv", ["clinosim", *argv])
        with pytest.raises(SystemExit) as exit_:
            cli.main()
        err = capsys.readouterr().err
        assert exit_.value.code == 1 and _PAGE in err and expected in err
        assert f"clinosim terminology import {_SOURCE} PATH" in err

    origin, _reads = _serve(monkeypatch, tmp_path)
    monkeypatch.setattr(sys, "argv", ["clinosim", *argv])
    cli.main()
    assert "fetched  ssk-medical-procedures: s_ALL20261201.zip (edition 20261201)" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", "status", "--country", "jp"])
    cli.main()
    assert "s_ALL<YYYYMMDD>.zip: installed" in capsys.readouterr().out

    other = tmp_path / "other"
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(other))
    monkeypatch.setattr(sys, "argv", ["clinosim", "terminology", "import", _SOURCE, str(origin)])
    cli.main()
    assert "imported  ssk-medical-procedures: s_ALL20261201.zip (edition 20261201)" in capsys.readouterr().out
    assert (other / f"{_SOURCE}#20261201" / "s_ALL20261201.zip").is_file()


# ---------------------------------------------------------------- reading the names


def test_a_japanese_name_is_the_selected_row_less_its_trailing_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the (synthetic) master installed, the registry gives each code the name of its row; the codes with a wording
    of clinosim's own keep it; English stays clinosim's."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "cache"))
    _install(tmp_path / "cache")
    chosen = load_data_yaml(_REGISTRY)["master_names"]
    for code, spec in chosen.items():
        assert display("k-codes", code, "ja") == strip_groups(_synthetic_name(code), spec.get("strip", 0)), code
    assert display("k-codes", "K920", "ja") == "輸血"
    assert display("k-codes", "K0004", "en") == "Wound repair, not reaching muscle or organ, under 5 cm"


def test_an_installed_master_that_lacks_a_row_clinosim_reads_is_an_error_not_a_stand_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    # an edition the user installed by hand without checking it (a bare copy), lacking one code's row
    _master(cache / f"{_SOURCE}#20261201" / "s_ALL20261201.zip", drop="J063")
    with pytest.raises(MasterNameError, match="J063"):
        code_system("k-codes")


# ---------------------------------------------------------------- the preflight, and a US run


def test_the_preflight_lists_the_master_for_japan_in_both_languages_and_not_for_the_us(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cache = tmp_path / "empty"
    monkeypatch.delenv(fetched.LANG_ENV, raising=False)
    missing = fetched.missing_sources("jp", cache=cache)
    assert _SOURCE in {m.source.id for m in missing}
    assert _SOURCE not in {m.source.id for m in fetched.missing_sources("us", cache=cache)}
    ja = fetched.render_missing(missing, "jp", cache=cache)
    for needle in ("clinosim terminology fetch --country jp", _PAGE, f"clinosim terminology import {_SOURCE} PATH"):
        assert needle in ja
    assert "https://www.hpdx.or.jp/riyo.html" in ja and "エラー" in ja
    monkeypatch.setenv(fetched.LANG_ENV, "en")
    assert "ERROR" in fetched.render_missing(missing, "jp", cache=cache)


def test_a_us_run_and_the_us_registry_need_no_master(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """With an empty terminology cache the K-codes registry still builds (the encounter protocols check their codes in
    it when a US run starts), answers whether a code exists, and gives no Japanese name; no US preflight lists the
    master."""
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(tmp_path / "empty"))
    system = code_system("k-codes")
    assert system is not None and system.code_exists("K0463", exact=True)
    assert display("k-codes", "K0463", "ja") == display("k-codes", "K0463", "en")  # English, never a stand-in
    assert display("k-codes", "K920", "ja") == "輸血"
    from clinosim.modules.encounter import protocol

    assert protocol.VisitProcedure.model_validate(
        {
            "code": "90935",
            "jp_code": "J038",
            "snomed": "302497006",
            "name": {"en": "Hemodialysis", "ja": "血液透析"},
            "duration_minutes": 240,
        }
    )
    assert _SOURCE not in {m.source.id for m in fetched.missing_sources("us", cache=tmp_path / "empty")}


def test_the_edition_read_is_recorded_in_a_japanese_output_notice_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cache = tmp_path / "cache"
    monkeypatch.setenv("CLINOSIM_TERMINOLOGY_DIR", str(cache))
    assert "names in this output were read from edition" not in notices.render_output_notice("JP")
    path = _install(cache)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    text = notices.render_output_notice("JP")
    assert f"read from edition 20261201 (SHA-256 {sha}" in text
    assert "names in this output were read from edition" not in notices.render_output_notice("US")


# ---------------------------------------------------------------- the owner's text is not in the package


# Files written by clinosim that hold a few of the master's names because the name is an ordinary term (a laboratory
# test, an ingredient, a short procedure name). A copy of the master would hold the names of the codes by the hundred.
_AUTHORED = frozenset(
    {
        "codes/data/clinosim-observation-label.yaml",
        "codes/data/clinosim-procedure-catalog.yaml",
        "codes/data/cpt.yaml",
        "codes/data/drugs.yaml",
        "codes/data/rxnorm.yaml",
        "locale/shared/lab_display.yaml",
        "locale/shared/clinosim_procedure_phrase.yaml",
        "modules/output/fhir_r4/reference_data/clinosim_drug_dosing_conventions.yaml",
        # the plain textbook terms (a laboratory test, a drug substance, a short procedure name) that the owner-text
        # policy of Issue #4935 lists so that they are not treated as an owner's text
        "simulator/reference_data/owner_text_policy.yaml",
    }
)
_AUTHORED_LIMIT = 30
_MIN_LENGTH = 6


def _strings(node: object) -> list[str]:
    """Every string key and value of a parsed document."""
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in (str(k), *_strings(v))]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return [node] if isinstance(node, str) else []


@pytest.mark.needs_fetched(_SOURCE)
def test_no_master_name_is_in_the_package_data() -> None:
    """No data file of clinosim/ keeps the master's name against a fee code or a receipt code, and no file holds more
    than a few of the master's names (the files listed above are ordinary terms that clinosim wrote itself)."""
    rows = upstream.table(_SOURCE)
    assert len(rows) > 10000
    names = {r["name"].strip() for r in rows.values() if len(r["name"].strip()) >= _MIN_LENGTH}
    by_code: dict[str, set[str]] = {}
    for row_id, row in rows.items():
        for code in row_codes(row) | {row_id}:
            by_code.setdefault(code, set()).add(row["name"].strip())
    counts: dict[str, int] = {}
    for path in sorted(_CLINOSIM.rglob("*")):
        if not path.is_file() or path.suffix not in {".yaml", ".json"} or "upstream" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        document = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
        relative = path.relative_to(_CLINOSIM).as_posix()
        found = names & set(_strings(document))
        if found:
            counts[relative] = len(found)
        assert not _keyed_copy(document, by_code), f"{relative} keeps a master name against its code"
    assert {f: n for f, n in counts.items() if f not in _AUTHORED} == {}
    assert all(n < _AUTHORED_LIMIT for n in counts.values()), counts


def _keyed_copy(node: object, by_code: dict[str, set[str]]) -> bool:
    """True when a mapping holds, under a fee code or receipt code, the master's name for that code."""
    if isinstance(node, dict):
        for key, value in node.items():
            mine = by_code.get(str(key))
            if mine is not None:
                values = [value] if isinstance(value, str) else list(value.values()) if isinstance(value, dict) else []
                if any(v in mine for v in values if isinstance(v, str)):
                    return True
            if _keyed_copy(value, by_code):
                return True
    elif isinstance(node, list):
        return any(_keyed_copy(item, by_code) for item in node)
    return False


@pytest.mark.needs_fetched(_SOURCE)
def test_every_code_resolves_in_the_installed_master_and_gives_the_names_the_registry_expects() -> None:
    """The master the user installed names every code of ``master_names`` (the fetch checks it for each edition), and
    the registry's Japanese display is that name."""
    chosen = load_data_yaml(_REGISTRY)["master_names"]
    names = japanese_names(list(chosen))
    assert set(names) == set(chosen) and all(v["ja"] for v in names.values())
    assert display("k-codes", "K0463", "ja") == names["K0463"]["ja"]
    assert display("k-codes", "J063", "ja") == names["J063"]["ja"]
