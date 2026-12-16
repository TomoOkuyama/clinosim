"""Issue #4951: three files of the LOINC 2.83 release are bundled as Regenstrief published them, and clinosim writes
no copy of their text.

``LoincTableCore.csv``, ``AnswerList.csv`` and ``Part.csv`` (byte-identical members of ``Loinc_2.83.zip``) and the
licence text ``LoincLicense_5.8.txt`` are under ``clinosim/codes/upstream/``. The English name of a LOINC code is read
from them; ``loinc.yaml`` lists the codes clinosim uses and nothing else. The guards pin the hashes, check every
registered code against the files and keep LOINC names out of clinosim's own registries (the way
``test_icd10cm_unmodified_4951.py`` does for ICD-10-CM).
"""

from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path
from typing import Any

import pytest

from clinosim.codes import loader, loinc, sources, upstream
from clinosim.codes.loader import code_system
from clinosim.datafiles import data_metadata, load_data_yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CLINOSIM = _ROOT / "clinosim"
_DATA = _CLINOSIM / "codes" / "data"
_UPSTREAM = _CLINOSIM / "codes" / "upstream"
# a LOINC name this long is not ordinary vocabulary, so finding it as a whole value in a registry is a copy
_MIN_LENGTH = 40

_RELEASE_ZIP = "Loinc_2.83.zip"
_RELEASE_ZIP_SHA = "077a0718e87d8309ffe3a673f75b836a8e783dc36a646413ef97c71c12eab27e"
_FILES = {
    "LoincTableCore.csv": "7d267bad9820cf439964b1ac59ec19bb9e0e801977236d653c7799da860f5c3e",
    "AnswerList.csv": "9ae792e331b8e45184188c82196d74643abbdef83ddbb912bae2e1e803f1f6a0",
    "Part.csv": "743dff07ad47bc5eeb4854864ebb2a5ed883112df8d49e21b0fad9bf60ad6c77",
    "LoincLicense_5.8.txt": "05eb5069f8352b0513fe8c911d8a432e8ddc2d09f999b6f153617f2afd16ad85",
}


def _registered() -> list[str]:
    return [str(code) for code in load_data_yaml(_DATA / "loinc.yaml")["codes"]]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ------------------------------------------------------------------ the bundled files


@pytest.mark.parametrize(("name", "digest"), sorted(_FILES.items()))
def test_each_file_is_bundled_byte_for_byte(name: str, digest: str) -> None:
    """The hash is the one of the member of the official release zip, in the manifest and on disk."""
    assert _sha256(_UPSTREAM / name) == digest
    listed = {f.file: f for f in sources.source("loinc").upstream_files}
    assert listed[name].sha256 == digest
    assert listed[name].url == "https://loinc.org/downloads/"
    note = listed[name].note or ""
    assert _RELEASE_ZIP in note and _RELEASE_ZIP_SHA in note, (
        f"{name}: the manifest names no {_RELEASE_ZIP} and no SHA-256 of it"
    )


def test_only_the_listed_loinc_files_exist_under_upstream() -> None:
    """No release zip, no other member of it, no extract: the four files and nothing else from LOINC."""
    on_disk = {p.name for p in _UPSTREAM.iterdir() if "loinc" in p.name.lower() or p.name in _FILES}
    assert on_disk == set(_FILES)
    listed = {f.file for f in sources.source("loinc").upstream_files}
    assert listed == set(_FILES)
    tracked = [
        p
        for p in _CLINOSIM.rglob("*")
        if p.is_file() and "loinc" in p.name.lower() and p.suffix in {".json", ".csv", ".zip", ".txt"}
    ]
    assert {p.name for p in tracked if p.parent != _UPSTREAM} == set(), "a clinosim-written LOINC extract stands apart"


def test_the_licence_text_ships_with_the_files_and_names_the_version() -> None:
    """Licence section 9: every copy includes the licence and the version number."""
    text = (_UPSTREAM / "LoincLicense_5.8.txt").read_text(encoding="utf-8")
    assert "Copyright Notice and License" in text
    assert "The contents of any fields in the Group 3" in " ".join(text.split())
    assert loinc.edition() == "2.83"
    assert data_metadata(_DATA / "loinc.yaml")["version"] == loinc.edition()
    assert upstream.manifest_entry("loinc", "LoincLicense_5.8.txt").format == "document"
    with pytest.raises(ValueError):
        upstream.table("loinc", file="LoincLicense_5.8.txt")


def test_the_csv_files_are_read_as_published() -> None:
    """Every field is quoted, the lines end CRLF and the file is UTF-8; a quoted comma stays in its field."""
    core = (_UPSTREAM / "LoincTableCore.csv").read_bytes()
    assert core.startswith(b'"LOINC_NUM","COMPONENT"') and b"\r\n" in core
    rows = upstream.table("loinc", file="LoincTableCore.csv", keys=["2345-7", "24373-3"])
    assert rows["2345-7"]["LONG_COMMON_NAME"] == "Glucose [Mass/volume] in Serum or Plasma"
    assert rows["2345-7"]["STATUS"] == "ACTIVE"
    quoted = io.StringIO('"id","text"\r\n"a","one, two ""three"""\r\n')
    assert upstream._read_rows(quoted, "csv", "id", None, "t") == {"a": {"id": "a", "text": 'one, two "three"'}}
    plain = io.StringIO('id|text\r\n"a|b\r\n')
    assert upstream._read_rows(plain, "psv", "id", None, "t") == {'"a': {"id": '"a', "text": "b"}}


# ------------------------------------------------------------------ the registry and the names read from the files


def _files_for(codes: list[str]) -> dict[str, dict[str, dict[str, str]]]:
    return {
        "core": upstream.table("loinc", file="LoincTableCore.csv", keys=codes),
        "answers": upstream.table("loinc", file="AnswerList.csv", keys=codes),
        "parts": upstream.table("loinc", file="Part.csv", keys=codes),
    }


def test_the_registry_holds_codes_only() -> None:
    """No LOINC text, English or other, is written in loinc.yaml."""
    entries = load_data_yaml(_DATA / "loinc.yaml")["codes"]
    assert entries
    for code, entry in entries.items():
        assert not entry, f"LOINC {code}: the registry holds no text, found {entry}"
    assert not (_DATA / "loinc-external-copyright.yaml").exists()


def test_every_registered_code_is_in_the_files_and_its_display_is_the_files_name() -> None:
    codes = _registered()
    files = _files_for(codes)
    system = code_system("loinc")
    assert system is not None
    marked = {str(c) for c in load_data_yaml(_DATA / "loinc.yaml").get("part_display_name_codes") or []}
    assert marked <= {c for c in codes if c.startswith("LP")}
    missing: list[str] = []
    wrong: list[tuple[str, str | None, str]] = []
    for code in codes:
        if code.startswith("LA"):
            row, expected = files["answers"].get(code), "DisplayText"
        elif code.startswith("LP"):
            row, expected = files["parts"].get(code), "PartDisplayName" if code in marked else "PartName"
        else:
            row, expected = files["core"].get(code), "LONG_COMMON_NAME"
        if row is None:
            missing.append(code)
            continue
        if system.display(code, "en") != row[expected]:
            wrong.append((code, system.display(code, "en"), row[expected]))
    assert not missing, f"codes of loinc.yaml that the bundled LOINC files do not list: {missing}"
    assert not wrong, f"displays that are not the files' name: {wrong}"
    assert {c: bool(system.display(c, "en")) for c in codes} == dict.fromkeys(codes, True)


def test_every_row_of_one_answer_code_carries_the_same_display() -> None:
    """AnswerList.csv has a row per answer list that holds the answer, so an LA code repeats; the display must not."""
    wanted = {c for c in _registered() if c.startswith("LA")}
    assert wanted
    seen: dict[str, set[str]] = {}
    with (_UPSTREAM / "AnswerList.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["AnswerStringId"] in wanted:
                seen.setdefault(row["AnswerStringId"], set()).add(row["DisplayText"])
    assert set(seen) == wanted
    assert all(len(texts) == 1 for texts in seen.values()), {c: t for c, t in seen.items() if len(t) > 1}


def test_the_copyright_notices_come_from_the_table_core_and_are_in_notice() -> None:
    notices = loinc.loinc_external_copyright()
    assert len(notices) == 22
    rows = upstream.table("loinc", file="LoincTableCore.csv", keys=_registered())
    assert notices == {c: r["EXTERNAL_COPYRIGHT_NOTICE"] for c, r in rows.items() if r["EXTERNAL_COPYRIGHT_NOTICE"]}
    notice_file = " ".join((_ROOT / "NOTICE").read_text(encoding="utf-8").split())
    assert all(" ".join(text.split()) in notice_file for text in notices.values())


def test_the_files_are_parsed_once_per_process_and_only_registered_rows_are_kept() -> None:
    upstream.clear_cache()
    loinc.loinc_external_copyright.cache_clear()
    loader._load_system.cache_clear()
    try:
        code_system("loinc")
        loinc.loinc_external_copyright()
        loader._load_system.cache_clear()
        code_system("loinc")
        assert upstream.parse_count("loinc") == 3
        kept = upstream.table("loinc", file="LoincTableCore.csv", keys=_registered())
        assert set(kept) <= set(_registered()) and len(kept) < 500
    finally:
        upstream.clear_cache()
        loinc.loinc_external_copyright.cache_clear()
        loader._load_system.cache_clear()


# ------------------------------------------------------------------ no LOINC text of clinosim's own


def _strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in _strings(k) + _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return []


def test_no_loinc_long_common_name_is_written_in_a_clinosim_registry() -> None:
    """No value of a registry file of clinosim/codes/data equals a LONG_COMMON_NAME of 40 characters or more."""
    names: set[str] = set()
    with (_UPSTREAM / "LoincTableCore.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if len(row["LONG_COMMON_NAME"].strip()) >= _MIN_LENGTH:
                names.add(row["LONG_COMMON_NAME"].strip().lower())
    assert len(names) > 50000
    found: list[str] = []
    for path in sorted(_DATA.glob("*.yaml")):
        for value in _strings(load_data_yaml(path)):
            if value.strip().lower() in names:
                found.append(f"{path.name}: {value}")
    assert not found, "a LOINC name is written in a clinosim registry (read it from the file instead):\n" + "\n".join(
        found[:20]
    )
