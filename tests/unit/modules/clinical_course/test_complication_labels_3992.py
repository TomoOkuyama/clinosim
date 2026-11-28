"""The label of a complication token is owned by ``clinical_course`` (Issue #3992).

The simulator writes order text with the label, so the lookup must import
without the simulator or the document package, and the narrative package no
longer defines or re-exports it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import clinosim

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_PROBE = """
import sys

sys.path.insert(0, {root!r})

from clinosim.modules.clinical_course.complication_labels import complication_label

assert complication_label("thrombus_extension", "ja") == "血栓進展"
assert complication_label("thrombus_extension", "fr") == "thrombus extension"
assert complication_label("urinary tract infection", "en") == complication_label("urinary_tract_infection", "en")
assert complication_label("", "en") == ""
leaked = sorted(
    m
    for m in sys.modules
    if m == "clinosim.simulator"
    or m.startswith("clinosim.simulator.")
    or m == "clinosim.modules.document"
    or m.startswith("clinosim.modules.document.")
)
assert not leaked, leaked
"""


def test_label_imports_from_clinical_course_without_simulator_or_document() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_the_narrative_package_no_longer_defines_or_reexports_the_label() -> None:
    from clinosim.modules.document.narrative import _localization, template_generator

    assert not hasattr(_localization, "_localize_complication")
    assert not hasattr(template_generator, "_localize_complication")
