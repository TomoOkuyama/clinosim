"""Issue #4951: the CDC ICD-10-CM release file is bundled as CDC published it, and clinosim writes no copy of it.

The English name of an ICD-10-CM code is the long description in the CDC release zip under ``clinosim/codes/upstream/``
(its order member, a fixed-width text); ``icd-10-cm.yaml`` holds the codes clinosim uses and its own Japanese wording
only. The guards keep CDC's text out of clinosim's own files (the way ``test_cvx_us_core_unmodified_4951.py`` does for
CVX) and check every registered code against the file.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import zipfile
from pathlib import Path

import pytest

from clinosim.codes import icd10cm, loader, sources, upstream
from clinosim.codes.loader import code_system
from clinosim.codes.sources import UpstreamMember
from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CLINOSIM = _ROOT / "clinosim"
_DATA = _CLINOSIM / "codes" / "data"
# a CDC name this long is not ordinary vocabulary, so finding it as a whole value in a registry is a copy
_MIN_LENGTH = 40


def _registry() -> dict[str, dict[str, str]]:
    return {str(code): dict(entry or {}) for code, entry in load_data_yaml(_DATA / "icd-10-cm.yaml")["codes"].items()}


def _cdc(code: str) -> str:
    return icd10cm.published_code(code)


def test_the_cdc_zip_is_bundled_as_published() -> None:
    entry = sources.source("icd10cm").upstream_files[0]
    path = upstream.file_path("icd10cm")
    assert path.name == entry.file == "icd10cm-code-descriptions-2027.zip"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == entry.sha256
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
    assert {m.name for m in entry.members} <= names
    assert entry.url.startswith("https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/2027/")
    assert icd10cm.edition() == "FY2027"


def test_the_order_member_is_read_by_the_published_layout() -> None:
    rows = upstream.table("icd10cm")
    assert len(rows) > 90000
    assert rows["E119"]["LongDescription"] == "Type 2 diabetes mellitus without complications"
    assert rows["E119"]["Order"].isdigit() and len(rows["E119"]["Order"]) == 5
    assert rows["E119"]["ShortDescription"] and len(rows["E119"]["ShortDescription"]) <= 60
    assert icd10cm.is_valid_code("E11.9") and not icd10cm.is_valid_code("E11")  # E11 is a header
    assert rows["E11"]["LongDescription"] == "Type 2 diabetes mellitus"
    assert not icd10cm.is_valid_code("ZZZ.9")


def test_the_registry_holds_codes_and_japanese_wording_only() -> None:
    """icd-10-cm.yaml has no English text at all: every name is read from the CDC file."""
    for code, entry in _registry().items():
        assert set(entry) <= {"en", "ja"}, f"ICD-10-CM {code}: unexpected fields {sorted(entry)}"


def test_every_registered_code_is_in_the_cdc_file_and_its_name_is_the_long_description() -> None:
    registry = _registry()
    rows = upstream.table("icd10cm")
    missing = sorted(code for code in registry if _cdc(code) not in rows)
    assert not missing, f"codes of icd-10-cm.yaml that the CDC file does not list: {missing}"
    system = code_system("icd-10-cm")
    assert system is not None
    for code in registry:
        assert system.display(code, "en") == rows[_cdc(code)]["LongDescription"], code


def test_only_the_registered_rows_are_held_in_memory() -> None:
    upstream.clear_cache()
    loader._load_system.cache_clear()
    try:
        code_system("icd-10-cm")
        held = [v for k, v in upstream._tables.items() if k[0] == "icd10cm"]
        assert len(held) == 1 and len(held[0]) <= len(_registry())
        loader._load_system.cache_clear()
        code_system("icd-10-cm")
        assert upstream.parse_count("icd10cm") == 1, "the file is parsed once per process"
    finally:
        upstream.clear_cache()
        loader._load_system.cache_clear()


def test_no_cdc_name_is_written_in_a_clinosim_registry() -> None:
    """No registry file of clinosim/codes/data (other than the WHO ICD-10 list, a different owner's text) carries a
    value equal to a long or short ICD-10-CM description of CDC's."""
    rows = upstream.table("icd10cm")
    names = {
        r[c].strip().lower()
        for r in rows.values()
        for c in ("LongDescription", "ShortDescription")
        if len(r[c]) >= _MIN_LENGTH
    }
    found: list[str] = []
    for path in sorted(_DATA.glob("*.yaml")):
        if path.name == "icd-10.yaml":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for match in re.finditer(r"\"([^\"]+)\"|'([^']+)'|:\s*(.+?)\s*$", line):
                value = next(g for g in match.groups() if g is not None).strip().rstrip(",").strip("\"'").lower()
                if value in names:
                    found.append(f"{path.name}:{number}: {value}")
    assert not found, (
        "a CDC ICD-10-CM text is written in a clinosim registry (read it from the file instead):\n"
        + "\n".join(found[:20])
    )


def _strings(node: object, path: str = ""):
    """Every string value of a parsed YAML document, with its path."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{path}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _strings(value, f"{path}[{index}]")


def test_no_cdc_name_is_written_in_a_disease_or_mapping_file() -> None:
    """The disease files, the other module reference data and the locale diagnosis maps carry codes, not CDC names.

    A disease file once wrote the CDC long description beside a code (``icd_codes.variants[].name`` and the third
    element of a ``diagnosis_progression`` row); neither was read, so both were dropped. The scan parses each file
    and compares only its string values with the set of CDC names, so it takes a few seconds.
    """
    rows = upstream.table("icd10cm")
    names = {
        r[c].strip().lower()
        for r in rows.values()
        for c in ("LongDescription", "ShortDescription")
        if len(r[c]) >= _MIN_LENGTH
    }
    paths = sorted((_CLINOSIM / "modules").glob("*/reference_data/*.yaml")) + sorted(
        (_CLINOSIM / "locale").glob("*/code_mapping_*.yaml")
    )
    assert len(paths) > 40, "the disease reference data was not found"
    found = [
        f"{path.relative_to(_CLINOSIM)}{where}: {value}"
        for path in paths
        for where, value in _strings(load_data_yaml(path))
        if value.strip().lower() in names
    ]
    assert not found, "a CDC ICD-10-CM text is written in a clinosim file (read it from the file):\n" + "\n".join(
        found[:20]
    )


@pytest.mark.parametrize(
    ("internal", "us"),
    [
        ("F00", "F03.90"),
        ("J46", "J45.902"),
        ("K35.9", "K35.80"),
        ("S06.50", "S06.5X0A"),
        ("S06.51", "S06.5X1A"),
        ("S06.52", "S06.5X2A"),
        ("S67.8", "S67.40XA"),
    ],
)
def test_a_code_the_fy2027_file_lacks_is_mapped_for_the_us_and_left_alone_for_jp(internal: str, us: str) -> None:
    """Issue #4959: the disease files keep the WHO code; the US output takes the FY2027 code, JP keeps the WHO code."""
    from clinosim.locale.loader import map_diagnosis_code

    assert map_diagnosis_code(internal, "US") == us
    assert icd10cm.published_code(us) in upstream.table("icd10cm")
    assert icd10cm.is_valid_code(us)
    assert not map_diagnosis_code(internal, "JP").startswith(("J45.9", "S06.5X", "S67.4", "K35.80", "F03"))


def test_the_only_cdc_icd10cm_file_is_the_unmodified_download() -> None:
    listed = {f.file for f in sources.source("icd10cm").upstream_files}
    found = {p.name for p in (_CLINOSIM / "codes" / "upstream").iterdir() if p.name.lower().startswith("icd10cm")}
    assert found == listed
    tracked = subprocess.run(
        ["git", "-C", str(_ROOT), "ls-files", "clinosim/codes/authoritative"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert not [f for f in tracked if "icd10cm" in f.lower() and "readme" not in f.lower()], (
        "no clinosim-written extract of the CDC file may stand beside it"
    )


# ------------------------------------------------------------------ the fixed-width format


def test_fixed_width_cuts_by_position_and_strips_the_padding() -> None:
    fields = [
        sources.FixedField(name="Code", start=1, end=4),
        sources.FixedField(name="Flag", start=6, end=6),
        sources.FixedField(name="Text", start=8),
    ]
    lines = ["AB   1 first text   \r\n", "CDEF 0 second\r\n", "\r\n", "     \r\n"]
    rows = upstream._read_fixed(lines, fields, "Code", None, "test")
    assert rows == {
        "AB": {"Code": "AB", "Flag": "1", "Text": "first text"},
        "CDEF": {"Code": "CDEF", "Flag": "0", "Text": "second"},
    }
    assert list(upstream._read_fixed(lines, fields, "Code", frozenset({"CDEF"}), "test")) == ["CDEF"]


@pytest.mark.parametrize(
    "member",
    [
        {"name": "m", "format": "fixed-width", "key": "Code"},  # no fields
        {"name": "m", "format": "fixed-width", "key": "Nope", "fields": [{"name": "Code", "start": 1}]},
        {"name": "m", "format": "fixed-width", "fields": [{"name": "Code", "start": 1}]},  # no key
        {"name": "m", "format": "fixed-width", "key": "Code", "fields": [{"name": "Code", "start": 5, "end": 2}]},
        {"name": "m", "format": "tsv", "key": "Code", "fields": [{"name": "Code", "start": 1}]},  # fields on a tsv
    ],
)
def test_the_manifest_rejects_a_malformed_fixed_width_member(member: dict) -> None:
    with pytest.raises(ValueError):
        UpstreamMember(**member)
