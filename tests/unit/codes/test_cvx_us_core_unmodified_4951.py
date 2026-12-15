"""Issue #4951: the CDC CVX file and the US Core package are bundled as their owners published them, and clinosim
writes no copy of their content.

CVX: the English name of a code is the Short Description of ``clinosim/codes/upstream/cvx.txt``; ``cvx.yaml`` holds the
codes clinosim uses and its own Japanese wording only. US Core: ``fhir-profiles-us-core.yaml`` names a profile by its id
and the address is the package's; the category CodeSystems list codes and no text. The guards keep the owners' text out
of clinosim's own files (the way ``test_snomed_not_bundled_4926.py`` does for SNOMED CT).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from clinosim.codes import cvx, loader, sources, upstream, us_core_package
from clinosim.codes.loader import code_system, data_table
from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CLINOSIM = _ROOT / "clinosim"
_DATA = _CLINOSIM / "codes" / "data"
_MIN_LENGTH = 40  # a CDC name this long is not ordinary vocabulary, so finding it in a clinosim file is a copy


def _tracked(suffixes: tuple[str, ...]) -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(_ROOT), "ls-files", "clinosim"], capture_output=True, text=True, check=True
    ).stdout.split()
    return [_ROOT / f for f in out if f.endswith(suffixes) and not f.startswith("clinosim/codes/upstream/")]


# ------------------------------------------------------------------ CVX


def test_the_cdc_file_is_read_as_published() -> None:
    """The file keeps its byte order mark and CRLF line ends (the hash pins it), and the padded codes are keys."""
    path = upstream.file_path("cvx")
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    rows = upstream.table("cvx")
    assert len(rows) > 250 and "150" in rows and "08" in rows
    assert rows["150"]["Short Description"] == "Influenza, split virus, quadrivalent, PF"
    assert cvx.edition() == max(r["Last Updated"] for r in rows.values()).replace("/", "-")


def test_the_registry_holds_codes_and_japanese_wording_only() -> None:
    """cvx.yaml has no ``en`` text: the English name comes from the CDC file."""
    codes = load_data_yaml(_DATA / "cvx.yaml")["codes"]
    assert codes
    for code, entry in codes.items():
        assert set(entry) == {"ja"}, f"CVX {code}: the registry holds only the Japanese wording, found {sorted(entry)}"


def test_every_registered_code_is_in_the_cdc_file_and_its_name_is_the_short_description() -> None:
    codes = load_data_yaml(_DATA / "cvx.yaml")["codes"]
    rows = upstream.table("cvx")
    missing = sorted(str(c) for c in codes if str(c) not in rows)
    assert not missing, f"codes of cvx.yaml that the CDC file does not list: {missing}"
    system = code_system("cvx")
    assert system is not None
    for code in codes:
        assert system.display(str(code), "en") == rows[str(code)]["Short Description"], code


def test_the_file_is_parsed_once_per_process() -> None:
    upstream.clear_cache()
    loader._load_system.cache_clear()
    try:
        code_system("cvx")
        loader._load_system.cache_clear()
        code_system("cvx")
        assert upstream.parse_count("cvx") == 1
    finally:
        upstream.clear_cache()
        loader._load_system.cache_clear()


def test_no_cdc_name_is_written_in_a_clinosim_file() -> None:
    """No file of clinosim/ (outside the bundled upstream directory) carries a long CVX name or description."""
    rows = upstream.table("cvx")
    names = {
        r[column].strip().lower()
        for r in rows.values()
        for column in ("Short Description", "Full Vaccine Name")
        if len(r[column].strip()) >= _MIN_LENGTH
    }
    found: list[str] = []
    for path in _tracked((".py", ".yaml", ".json", ".md")):
        text = path.read_text(encoding="utf-8").lower()
        found += [f"{path.relative_to(_ROOT)}: {n}" for n in sorted(names) if n in text]
    assert not found, "a CDC CVX text is written in a clinosim file (read it from cvx.txt instead):\n" + "\n".join(
        found[:20]
    )


def test_the_only_cdc_cvx_file_is_the_unmodified_download() -> None:
    allowed = {f.file for f in sources.source("cvx").upstream_files}
    found = {p.name for p in _tracked(("",)) if p.name.lower().startswith("cvx")} | {
        p.name for p in (_CLINOSIM / "codes" / "upstream").iterdir() if p.name.lower().startswith("cvx")
    }
    assert found == allowed | {"cvx.py", "cvx.yaml"}, sorted(found)


# ------------------------------------------------------------------ US Core


def test_the_package_is_bundled_as_published() -> None:
    entry = sources.source("us-core").upstream_files[0]
    assert entry.file == "hl7.fhir.us.core-9.0.0.tgz" and entry.format == "fhir-package"
    pinned = sources.source("us-core").packages[0]
    assert entry.sha256 == pinned.sha256, "the bundled file and the validator's package are the same bytes"
    assert (
        us_core_package.profile_url("us-core-patient")
        == "http://hl7.org/fhir/us/core/StructureDefinition/us-core-patient"
    )
    with pytest.raises(KeyError):
        us_core_package.profile_url("us-core-no-such-profile")


def test_the_profile_table_names_ids_and_holds_no_address() -> None:
    raw = load_data_yaml(_DATA / "fhir-profiles-us-core.yaml")
    assert (
        "http://"
        not in (_DATA / "fhir-profiles-us-core.yaml")
        .read_text(encoding="utf-8")
        .replace("# ", "#")
        .split("metadata:", 1)[1]
    ), "the table holds profile ids; the address is read from the package"
    ids = set(us_core_package.profile_ids())
    named: list[str] = []
    for block in ("profiles", "variants"):
        for urls in raw[block].values():
            named += [str(i) for i in urls]
    named += [str(i) for i in raw["condition_category_profiles"].values()]
    named += [str(rule["profile"]) for rules in raw["dispatch"].values() for rule in rules]
    assert named and set(named) <= ids, sorted(set(named) - ids)
    resolved = data_table("fhir-profiles-us-core")
    assert all(
        u.startswith("http://hl7.org/fhir/us/core/StructureDefinition/") for u in resolved["profiles"]["Patient"]
    )


@pytest.mark.parametrize("name", ["us-core-category", "us-core-documentreference-category"])
def test_the_category_registries_hold_codes_only_and_show_the_package_display(name: str) -> None:
    codes = load_data_yaml(_DATA / f"{name}.yaml")["codes"]
    assert codes and all(not entry for entry in codes.values()), f"{name}.yaml carries text"
    package = us_core_package.codesystem_displays(name)
    system = code_system(name)
    assert system is not None
    for code in codes:
        assert code in package, f"{name}: {code} is not a code of the package CodeSystem"
        assert system.display(str(code), "en") == package[str(code)]["en"]


def test_every_us_core_address_in_clinosim_exists_in_the_package() -> None:
    """A US Core StructureDefinition or CodeSystem address written anywhere in clinosim/ is one the package defines."""
    urls = {u for u in (us_core_package.profile_url(i) for i in us_core_package.profile_ids())}
    pattern = re.compile(r"http://hl7\.org/fhir/us/core/(StructureDefinition|CodeSystem)/([A-Za-z0-9.\-]+)")
    codesystems = {"us-core-category", "us-core-documentreference-category", "careplan-category", "condition-category"}
    wrong: list[str] = []
    for path in _tracked((".py", ".yaml")):
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            kind, ident = match.groups()
            full = match.group(0)
            if kind == "StructureDefinition" and full not in urls:
                wrong.append(f"{path.relative_to(_ROOT)}: {full}")
            if kind == "CodeSystem" and ident not in codesystems:
                wrong.append(f"{path.relative_to(_ROOT)}: {full}")
    assert not wrong, "addresses the US Core package does not define:\n" + "\n".join(sorted(set(wrong))[:20])


def test_no_us_core_category_display_is_written_next_to_a_code() -> None:
    """The displays of the two category CodeSystems are read from the package, never written as ``display: <text>``."""
    texts = {
        d["en"]
        for name in ("us-core-category", "us-core-documentreference-category")
        for d in us_core_package.codesystem_displays(name).values()
    }
    patterns = [re.compile(rf"display[\"']?\s*[:=]\s*[\"']?{re.escape(t)}[\"']?\s*[,}}\n]") for t in sorted(texts)]
    found: list[str] = []
    for path in _tracked((".py", ".yaml")):
        text = path.read_text(encoding="utf-8")
        found += [f"{path.relative_to(_ROOT)}: {p.pattern}" for p in patterns if p.search(text)]
    assert not found, "a US Core category display is written in a clinosim file:\n" + "\n".join(found)
