"""Guard: the vital-sign finding cut-offs live only in
``observation/reference_data/clinical_findings.yaml`` (Issue #4502).

The readers name a finding and get its threshold through
``observation.findings``; none of them compares a vital with a number of its
own, and the progress-note YAMLs name findings instead of repeating values.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import yaml

from clinosim.modules.observation.findings import clinical_finding

pytestmark = pytest.mark.unit

_PKG = Path(__file__).resolve().parents[5] / "clinosim"
_NARRATIVE = _PKG / "modules" / "document" / "narrative"
_DATA = _PKG / "modules" / "document" / "reference_data"

# file -> functions that read a finding threshold
_READERS = {
    _NARRATIVE / "_progress_exam.py": ["_limit", "_is_abnormal", "is_in_exit_band", "_low_marks", "period_states"],
    _NARRATIVE / "_progress_state.py": ["finding_states"],
    _NARRATIVE / "renderers" / "_composers.py": ["compose_progress_subjective_from_state", "compose_today_vitals_line"],
    _NARRATIVE / "_nursing_shift_items.py": ["_item_fever", "_item_desaturation"],
    _NARRATIVE / "_ros_contradictions.py": ["is_fever_present"],
    _NARRATIVE / "_visit_reason.py": ["vital_findings"],
    _NARRATIVE / "renderers" / "section_builders" / "outpatient_soap.py": ["_is_tachycardic"],
}

# The cut-offs the readers used to write themselves.
_CUT_OFFS = {35.0, 37.5, 37.7, 38.0, 12, 20, 60, 90, 92, 94, 95, 100}

_REMOVED_NAMES = (
    "NARRATIVE_ADULT_TACHYCARDIA_HR",
    "is_tachycardic_hr",
    "NARRATIVE_FEVER_C",
    "NARRATIVE_HYPOXEMIA_SPO2",
    "NARRATIVE_SEVERE_HYPOXEMIA_SPO2",
    "FEVER_THRESHOLD_C",
    "fever_resolved_below_c",
    "hypothermia_below_c",
    "spo2_desaturation_below",
    "spo2_recovered_at_least",
    "ProgressVitalExtreme",
)


def _functions(path: Path, names: list[str]) -> dict[str, ast.FunctionDef]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names}
    assert set(found) == set(names), f"{path.name}: missing {sorted(set(names) - set(found))}"
    return found


@pytest.mark.parametrize("path", sorted(_READERS), ids=lambda p: p.name)
def test_readers_compare_with_no_cut_off_of_their_own(path: Path) -> None:
    offenders = []
    for name, fn in _functions(path, _READERS[path]).items():
        for node in ast.walk(fn):
            if not isinstance(node, ast.Compare):
                continue
            for operand in [node.left, *node.comparators]:
                if (
                    isinstance(operand, ast.Constant)
                    and isinstance(operand.value, (int, float))
                    and not isinstance(operand.value, bool)
                    and operand.value in _CUT_OFFS
                ):
                    offenders.append(f"{name}:{node.lineno} {ast.unparse(node)}")
    assert not offenders, offenders


def test_retired_threshold_names_are_gone() -> None:
    pattern = re.compile(r"\b(" + "|".join(_REMOVED_NAMES) + r")\b")
    hits = [
        f"{p.relative_to(_PKG)}:{i}"
        for p in sorted(_PKG.rglob("*.py"))
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert not hits, hits


def test_progress_yamls_name_findings_instead_of_values() -> None:
    exam = yaml.safe_load((_DATA / "progress_exam.yaml").read_text(encoding="utf-8"))
    for vital, sides in exam["limits"].items():
        for side, name in sides.items():
            assert isinstance(name, str), (vital, side, name)
            assert clinical_finding(name).vital == vital
    vitals = yaml.safe_load((_DATA / "progress_vitals.yaml").read_text(encoding="utf-8"))
    assert all(isinstance(name, str) for name in vitals["extremes"])
    assert set(vitals["trend"]) == {"fever_rise_c", "spo2_drop"}
