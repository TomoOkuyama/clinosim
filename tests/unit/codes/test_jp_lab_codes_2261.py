"""Issue #2261: JP lab CodeSystems are registered and JLAC10 resolves through
one accessor."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from clinosim.codes import get_system_uri, jlac10_display, jp_clins_lab_system, system_key_for_uri
from clinosim.locale.loader import lab_code, load_code_mapping, load_lab_display
from clinosim.modules.output.fhir_r4.labs import coding_package
from clinosim.modules.output.fhir_r4.labs.coding_strategy import _KNOWN_UNCODED_ANALYTES, uncoded_analyte_display

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3] / "clinosim"
_KINDS = (
    "corelabo_jlac10",
    "corelabo_jlac11",
    "infectionlabo_jlac10",
    "infectionlabo_jlac11",
    "uncoded",
    "localcode",
    "jlac10_17digits",
    "specimen_material",
)


@pytest.mark.parametrize("kind", _KINDS)
def test_every_jp_lab_system_is_registered(kind: str) -> None:
    uri = jp_clins_lab_system(kind)
    assert system_key_for_uri(uri), uri


def test_coding_package_reads_the_registry() -> None:
    defined = coding_package.jp_clins_defined_system_uris()
    assert defined == {jp_clins_lab_system(k) for k in _KINDS if k != "specimen_material"}


@pytest.mark.needs_fetched("jpfhir-terminology")
def test_every_mapped_jp_lab_resolves_and_its_jlac10_display_comes_from_the_package() -> None:
    """The analyte names are read from the JLAC10 CodeSystems of the fetched package (issue 4927); an analyte the
    package does not list has no display, and the emitters name the test by the laboratory name instead."""
    shown = 0
    for lab_name, code in load_code_mapping("lab", "JP").items():
        assert lab_code(lab_name, "JP") == ("jlac10", code)
        text = jlac10_display(code, "ja")
        assert text is None or text.strip(), (lab_name, code)
        shown += text is not None
    assert shown >= 20, "the package lists far more of the mapped analytes than this"


def test_uncoded_analyte_displays_come_from_data() -> None:
    assert uncoded_analyte_display("pH", "ja") == "動脈血pH"
    table = load_lab_display()
    for analyte in _KNOWN_UNCODED_ANALYTES:
        assert analyte.lower() in table, analyte


def test_no_jp_lab_uri_or_oid_literal_outside_codes() -> None:
    literals = {jp_clins_lab_system(k) for k in _KINDS} | {get_system_uri("jlac10")}
    offenders = []
    for path in sorted(_ROOT.rglob("*.py")):
        rel = path.relative_to(_ROOT).as_posix()
        if rel.startswith("codes/") or rel == "audit/axes/jp_language.py":  # prefix list of URI families
            continue
        text = path.read_text(encoding="utf-8")
        offenders += [f"{rel}: {u}" for u in literals if re.search(rf'"{re.escape(u)}"', text)]
    assert not offenders, offenders
