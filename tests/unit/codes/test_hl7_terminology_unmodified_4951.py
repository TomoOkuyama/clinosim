"""Issue #4951: HL7 Terminology (THO) CodeSystems are bundled as HL7 published them, and clinosim writes no copy of
their display text.

Each CodeSystem clinosim uses is one JSON file from the THO website (``clinosim/codes/upstream/CodeSystem-<id>.json``,
source ``hl7-terminology``). The package ``hl7.terminology.r4`` is not bundled because it also holds resources of
other owners. The registries (``codes/data/hl7-*.yaml``) list the codes clinosim uses and its Japanese wording only,
and the emitters read the English display through :mod:`clinosim.codes.tho`. These tests keep that so.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from clinosim.codes import loader, sources, tho, upstream
from clinosim.codes.loader import code_system
from clinosim.datafiles import data_metadata, load_data_yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CLINOSIM = _ROOT / "clinosim"
_DATA = _CLINOSIM / "codes" / "data"
_UPSTREAM = _CLINOSIM / "codes" / "upstream"
_REGISTRIES = sorted(_DATA.glob("hl7-*.yaml"))


def _tracked(suffixes: tuple[str, ...]) -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(_ROOT), "ls-files", "clinosim"], capture_output=True, text=True, check=True
    ).stdout.split()
    return [_ROOT / f for f in out if f.endswith(suffixes) and not f.startswith("clinosim/codes/upstream/")]


def test_the_manifest_lists_each_bundled_file_with_its_address_and_hash() -> None:
    entries = sources.source("hl7-terminology").upstream_files
    assert len(entries) >= 40
    for entry in entries:
        assert entry.format == "json" and entry.file.startswith("CodeSystem-")
        assert entry.url == f"https://terminology.hl7.org/{tho.edition()}/{entry.file}"
        upstream.table("hl7-terminology", file=entry.file)  # raises on a hash mismatch


def test_only_hl7_owned_codesystems_are_bundled() -> None:
    """Every bundled file's own copyright element names HL7 and THO under CC0; none is a third party's resource."""
    for entry in sources.source("hl7-terminology").upstream_files:
        resource = upstream.table("hl7-terminology", file=entry.file)
        copyright_text = resource.get("copyright", "")
        assert resource["resourceType"] == "CodeSystem"
        assert "HL7 Terminology" in copyright_text and "Health Level Seven International" in copyright_text, entry.file
        assert "CC0" in copyright_text, entry.file
        assert resource["url"].startswith("http://terminology.hl7.org/CodeSystem/"), entry.file
        assert resource.get("content") == "complete", entry.file


def test_the_package_is_not_bundled_and_no_unlisted_hl7_file_is_in_the_upstream_directory() -> None:
    listed = {f.file for s in sources.load_sources().sources for f in s.upstream_files}
    stray = sorted(p.name for p in _UPSTREAM.iterdir() if p.name not in listed)
    assert not stray, f"files of clinosim/codes/upstream/ that no manifest entry lists: {stray}"
    assert not list(_UPSTREAM.glob("hl7.terminology*"))


@pytest.mark.parametrize("path", _REGISTRIES, ids=lambda p: p.name)
def test_a_registry_holds_codes_and_japanese_wording_only(path: Path) -> None:
    codes = load_data_yaml(path)["codes"]
    assert codes
    for code, entry in codes.items():
        assert set(entry or {}) <= {"ja"}, f"{path.name} {code}: only the Japanese wording belongs in the registry"


@pytest.mark.parametrize("path", _REGISTRIES, ids=lambda p: p.name)
def test_every_registered_code_is_in_hl7s_file_and_shows_its_display(path: Path) -> None:
    meta_uri = data_metadata(path)["uri"]
    ident = meta_uri.rsplit("/", 1)[1]
    assert tho.has(ident), f"{path.name}: {ident} is not bundled"
    published = tho.displays(ident)
    system = code_system(path.stem)
    assert system is not None
    for code in load_data_yaml(path)["codes"]:
        assert str(code) in published, f"{path.name}: {code} is not a code of HL7's {ident}"
        assert system.codes[str(code)]["en"] == published[str(code)]["en"]


def test_upstream_text_wins_over_the_old_copies() -> None:
    """The displays that differed from clinosim's earlier copies are HL7's (lower case as HL7 writes them)."""
    assert tho.display("v3-ActReason", "PATOBJ") == "patient objection"
    assert tho.display("v3-ActReason", "OSTOCK") == "product out of stock"
    assert tho.display("v3-MaritalStatus", "U") == "unmarried"
    assert tho.display("v3-Confidentiality", "N") == "normal"
    assert tho.display("coverage-copay-type", "copaypct") == "Copay Percentage"


def test_an_unknown_code_or_codesystem_raises() -> None:
    with pytest.raises(KeyError):
        tho.display("v3-ActCode", "NO-SUCH-CODE")
    with pytest.raises(KeyError):
        tho.display("no-such-codesystem", "x")


def test_each_file_is_parsed_once_per_process() -> None:
    upstream.clear_cache()
    tho._displays.cache_clear()
    loader._load_system.cache_clear()
    try:
        code_system("hl7-v3-actcode")
        loader._load_system.cache_clear()
        code_system("hl7-v3-actcode")
        assert upstream.parse_count("hl7-terminology") == 1
    finally:
        upstream.clear_cache()
        tho._displays.cache_clear()
        loader._load_system.cache_clear()


_DISPLAY = re.compile(r"""["']display["']\s*[:=]\s*["']([^"'\n]+)["']""")
_THO_CONTEXT = re.compile(r"hl7-[a-z0-9-]+|terminology\.hl7\.org|V2_0074_SYSTEM|V2_0203_SYSTEM")


def test_no_hl7_display_is_written_next_to_an_hl7_code() -> None:
    """A ``"display": "<text>"`` literal that equals a display of a bundled CodeSystem, within six lines after a
    mention of an HL7 system, is a copy of HL7's text: read it with ``tho.display`` instead."""
    texts = {d["en"] for ident in tho.codesystem_ids() for d in tho.displays(ident).values()}
    found: list[str] = []
    for path in _tracked((".py", ".yaml")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines):
            match = _DISPLAY.search(line)
            if not match or match.group(1) not in texts:
                continue
            if any(_THO_CONTEXT.search(prior) for prior in lines[max(0, number - 6) : number]):
                found.append(f"{path.relative_to(_ROOT)}:{number + 1}: {match.group(1)}")
    message = "HL7 display texts written in clinosim files (use clinosim.codes.tho.display):\n"
    assert not found, message + "\n".join(found)


def test_no_registry_or_script_keeps_an_en_text_for_a_bundled_hl7_codesystem() -> None:
    """No clinosim registry (a file of ``codes/data``) other than the HL7 ones names a THO CodeSystem address."""
    found = []
    for path in sorted(_DATA.glob("*.yaml")):
        if path.name.startswith("hl7-"):
            continue
        uri = (data_metadata(path) or {}).get("uri", "")
        if uri.startswith("http://terminology.hl7.org/CodeSystem/") and tho.has(uri.rsplit("/", 1)[1]):
            found.append(path.name)
    assert not found, f"a registry of a THO CodeSystem outside the hl7-*.yaml files: {found}"


def test_every_code_clinosim_writes_under_a_bundled_hl7_system_is_in_hl7s_file() -> None:
    """Issue #4957: the codes the emitters hold in Python (ward Location.type under v3-RoleCode, Practitioner
    qualification under v2-0360) and the codes of every ``hl7-*.yaml`` registry are concepts of the bundled file."""
    from clinosim.modules.output.fhir_r4.demographics.practitioner import _V2_0360_QUALIFICATION_CODES
    from clinosim.modules.output.fhir_r4.encounters.facility import _LOCATION_TYPE_CODES

    assert set(_LOCATION_TYPE_CODES) <= set(tho.displays("v3-RoleCode"))
    assert set(_V2_0360_QUALIFICATION_CODES) <= set(tho.displays("v2-0360"))
    for path in _REGISTRIES:
        ident = data_metadata(path)["uri"].rsplit("/", 1)[1]
        assert set(map(str, load_data_yaml(path)["codes"])) <= set(tho.displays(ident)), path.name


def test_no_absent_hl7_code_is_named_in_the_emitters() -> None:
    """HUACC (v3-RoleCode) and LPN (v2-0360) are not concepts of HL7's files and are not written anywhere."""
    assert "HUACC" not in tho.displays("v3-RoleCode") and "LPN" not in tho.displays("v2-0360")
    for path in _tracked((".py", ".yaml")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        assert '"HUACC"' not in text and '"LPN"' not in text, path.name


@pytest.mark.parametrize("country", ["US", "JP"])
def test_a_rehabilitation_ward_is_typed_rhu_with_hl7s_display(country: str) -> None:
    """Issue #4957: a rehabilitation ward's Location.type is RHU as HL7 publishes it (it was a code HL7 lacks)."""
    from clinosim.modules.output.fhir_r4.encounters.facility import _build_facility_bundle

    config = {
        "available_departments": ["rehabilitation"],
        "wards": {"rehabilitation": ["REHAB-1"]},
        "ward_capacity": {"REHAB-1": 1},
        "resource_capacity": {"inpatient_beds": 5, "operating_rooms": 1},
    }
    ward = next(
        e["resource"]
        for e in _build_facility_bundle(config, country)["entry"]
        if e["resource"]["id"] == "loc-ward-REHAB-1"
    )
    coding = ward["type"][0]["coding"][0]
    assert coding["system"] == "http://terminology.hl7.org/CodeSystem/v3-RoleCode"
    assert (coding["code"], coding["display"]) == ("RHU", tho.display("v3-RoleCode", "RHU"))
