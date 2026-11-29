"""Issue #4139: the imaging LOINC index of ``body_sites.yaml`` is owned by
``imaging``.

``clinosim.modules.imaging.display.imaging_exam_display`` builds the index from
``load_body_sites`` and falls back to the imaging-exam table of ``locale``
(``imaging_exam_table_display``); ``locale`` builds no path into a module's
``reference_data``. ``order_test_display`` stays in ``locale`` and reads the
imaging-exam table only, which names the same test as the index-aware display
for every test name the generator can order (no YAML string is an imaging
LOINC long name or code).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import yaml

from clinosim.codes import display
from clinosim.locale.loader import imaging_exam_table_display, lab_display, load_narrative_imaging, order_test_display
from clinosim.modules.imaging.display import imaging_exam_display, imaging_loinc_by_english_name
from clinosim.modules.imaging.engine import load_body_sites

pytestmark = pytest.mark.unit

_CLINOSIM = Path(__file__).resolve().parents[4] / "clinosim"
# Display tables whose keys are exam names, not test names an order carries:
# the code registries, the imaging body-site table the index is built from and
# the imaging-exam table itself.
_DISPLAY_TABLES = (
    _CLINOSIM / "codes",
    _CLINOSIM / "modules" / "imaging" / "reference_data" / "body_sites.yaml",
    _CLINOSIM / "locale" / "shared" / "narrative_imaging.yaml",
)


def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def test_index_is_every_body_site_procedure_loinc_by_english_name() -> None:
    codes = {
        str(proc["loinc"])
        for site in load_body_sites().values()
        for proc in ((site or {}).get("procedure_codes") or {}).values()
    }
    index = imaging_loinc_by_english_name()
    assert set(index.values()) == codes
    assert all(name == _norm(display("loinc", code, "en")) for name, code in index.items())


def test_loinc_name_resolves_before_the_table() -> None:
    # "ct head wo contrast" is also a key of narrative_imaging.yaml; the
    # registry display wins when it is a real translation (Issue #3399).
    code = imaging_loinc_by_english_name()["ct head wo contrast"]
    assert imaging_exam_display("CT Head WO contrast", "ja") == display("loinc", code, "ja")
    assert imaging_exam_table_display("CT Head WO contrast", "ja") != display("loinc", code, "ja")


def test_a_table_key_outside_the_index_reads_the_table() -> None:
    index = imaging_loinc_by_english_name()
    keys = [k for k in load_narrative_imaging() if _norm(k) not in index]
    assert keys
    for key in keys:
        for lang in ("en", "ja"):
            assert imaging_exam_display(key, lang) == imaging_exam_table_display(key, lang)
    assert imaging_exam_display("", "ja") == imaging_exam_table_display("", "ja") == ""


def test_locale_builds_no_path_into_reference_data() -> None:
    hits = []
    for path in sorted((_CLINOSIM / "locale").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value == "reference_data":
                hits.append(f"{path.relative_to(_CLINOSIM)}:{node.lineno}")
    assert not hits, hits


def _yaml_strings() -> set[str]:
    strings: set[str] = set()

    def walk(o: object) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                walk(k)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str):
            strings.add(o)

    for path in _CLINOSIM.rglob("*.yaml"):
        if any(path == t or t in path.parents for t in _DISPLAY_TABLES):
            continue
        walk(yaml.safe_load(path.read_text(encoding="utf-8")))
    return strings


def test_no_order_test_name_is_an_imaging_loinc_name_or_code() -> None:
    """Every test an order names comes from YAML, so no YAML string being an
    imaging LOINC long name or code means ``order_test_display`` (table only)
    equals ``lab_display`` else the index-aware ``imaging_exam_display``."""
    index = imaging_loinc_by_english_name()
    codes = set(index.values())
    strings = _yaml_strings()
    assert len(strings) > 1000
    hits = sorted(s for s in strings if _norm(s) in index or s.strip() in codes)
    assert not hits, hits


@pytest.mark.parametrize("test", ["Chest_Xray", "CT_Head", "Creatinine", "Blood culture", "US_Abdomen"])
def test_order_test_display_is_lab_else_the_imaging_exam_display(test: str) -> None:
    expected = lab_display(test, "ja", fallback="") or imaging_exam_display(test, "ja")
    assert order_test_display(test, "ja") == expected
