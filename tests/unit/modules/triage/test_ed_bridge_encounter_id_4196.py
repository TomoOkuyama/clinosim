"""The id of the synthesized ED encounter of a via-ED admission is built in one place (Issue #4196).

``ed_bridge_encounter_id(inpatient_encounter_id)`` returns ``{id}-ED``; no other
file under ``clinosim/`` spells the ``-ED`` suffix of that id.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from clinosim.modules.triage.engine import ed_bridge_encounter_id

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[4]
_OWNER = "clinosim/modules/triage/engine.py"
# A ``-ED`` string literal ending an f-string / string: the bridge-id suffix.
_LITERAL = re.compile(r"""-ED["']""")
# Other ids that legitimately end in ``-ED`` (not the bridge encounter id).
_ALLOWED_LINES = {
    "clinosim/simulator/emergency.py": ('condition_id=f"COND-{patient.patient_id}-ED"',),
    # Switched to the helper by Issue #4202 (serial file); named exception until then.
    "clinosim/simulator/inpatient.py": ('admit_source_encounter_id = f"{encounter.encounter_id}-ED"',),
}


def test_helper_appends_suffix() -> None:
    assert ed_bridge_encounter_id("IMP-0001") == "IMP-0001-ED"


def test_no_other_bridge_id_literal() -> None:
    offenders = []
    for path in sorted((_ROOT / "clinosim").rglob("*.py")):
        rel = path.relative_to(_ROOT).as_posix()
        if rel == _OWNER:
            continue
        allowed = _ALLOWED_LINES.get(rel, ())
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _LITERAL.search(line) and not any(a in line for a in allowed):
                offenders.append(f"{rel}:{n}: {line.strip()}")
    assert not offenders, "build the bridge id with triage.ed_bridge_encounter_id:\n" + "\n".join(offenders)
