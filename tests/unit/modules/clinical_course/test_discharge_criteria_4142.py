"""The inpatient discharge criteria are a list of named criteria (Issue #4142).

``clinical_course.discharge_criteria.DISCHARGE_CRITERIA`` lists the reasons that block an early
release or keep a patient at the length-of-stay ceiling; each function lives in its owner module
(critical care, observation, renal) and reads only the values the day loop passes in
``DischargeInputs``. These tests pin each criterion against today's rule; the whole decision is
pinned by ``tests/unit/simulator/test_discharge_decision_characterization.py``.
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import clinosim
from clinosim.modules.clinical_course.discharge_criteria import DISCHARGE_CRITERIA, DischargeInputs
from clinosim.modules.critical_care.discharge_holds import is_on_ventilator_or_niv
from clinosim.modules.critical_care.oxygen_course import OxygenCourse
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.observation.ventricular_rate import VentricularRateCourse, is_ventricular_rate_uncontrolled
from clinosim.modules.renal.aki_response import AkiCourse, aki_course, load_aki_response_rules
from clinosim.types.encounter import OrderResult, VitalSignRecord

pytestmark = pytest.mark.unit

_T0 = datetime(2026, 3, 1, 8, 0)
TARGET_LOS = 6
MAX_LOS = 8
WEANING_EXTENSION = 7


def _inputs(**changes: object) -> DischargeInputs:
    base = DischargeInputs(
        target_los=TARGET_LOS,
        max_los=MAX_LOS,
        ventilated=False,
        on_vasoactive_support=False,
        vasoactive_max_extension_days=WEANING_EXTENSION,
        ventricular_rate_uncontrolled=False,
        findings_unresolved=False,
        aki=AkiCourse(),
        vitals=(),
        lab_results=(),
        dialysis_recent=False,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def _criterion(name: str):  # type: ignore[no-untyped-def]
    (criterion,) = (c for c in DISCHARGE_CRITERIA if c.name == name)
    return criterion


def test_the_list_names_the_four_held_counters_with_the_findings_cap_last() -> None:
    # The names are the suffixes of the discharge.held.* counters of the day loop. The findings
    # criterion reads its cap through discharge_extension_days, which counts a fired counter, so it
    # is listed last: the loop stops at the first criterion that keeps the patient.
    assert [c.name for c in DISCHARGE_CRITERIA] == [
        "ventilation",
        "vasoactive_support",
        "ventricular_rate",
        "findings_unresolved",
    ]


@pytest.mark.parametrize(
    ("name", "flag"),
    [
        ("ventilation", "ventilated"),
        ("vasoactive_support", "on_vasoactive_support"),
        ("ventricular_rate", "ventricular_rate_uncontrolled"),
        ("findings_unresolved", "findings_unresolved"),
    ],
)
def test_each_criterion_blocks_release_exactly_while_its_reason_holds(name: str, flag: str) -> None:
    criterion = _criterion(name)
    assert criterion.blocks_release(_inputs(**{flag: True}))
    assert not criterion.blocks_release(_inputs(**{flag: False}))
    for other in DISCHARGE_CRITERIA:
        if other.name != name:
            assert not other.blocks_release(_inputs(**{flag: True})), (name, other.name)


def test_ventilation_keeps_at_the_ceiling_without_a_bound() -> None:
    keeps = _criterion("ventilation").keeps_at_ceiling
    for ceiling in (TARGET_LOS, MAX_LOS, MAX_LOS + 100):
        assert keeps(_inputs(ventilated=True), ceiling)
        assert keeps(_inputs(ventilated=True, max_los=None), ceiling)
        assert not keeps(_inputs(ventilated=False), ceiling)


def test_vasoactive_support_keeps_up_to_max_los_plus_the_weaning_extension() -> None:
    keeps = _criterion("vasoactive_support").keeps_at_ceiling
    on = _inputs(on_vasoactive_support=True)
    assert keeps(on, MAX_LOS + WEANING_EXTENSION - 1)
    assert not keeps(on, MAX_LOS + WEANING_EXTENSION)
    assert not keeps(_inputs(on_vasoactive_support=True, max_los=None), TARGET_LOS)
    assert not keeps(_inputs(on_vasoactive_support=False), TARGET_LOS)


def test_an_uncontrolled_rate_keeps_up_to_max_los() -> None:
    keeps = _criterion("ventricular_rate").keeps_at_ceiling
    fast = _inputs(ventricular_rate_uncontrolled=True)
    assert keeps(fast, MAX_LOS - 1)
    assert not keeps(fast, MAX_LOS)
    assert not keeps(_inputs(ventricular_rate_uncontrolled=True, max_los=None), TARGET_LOS)
    assert not keeps(_inputs(ventricular_rate_uncontrolled=False), TARGET_LOS)


def _temp(hours: float, celsius: float) -> VitalSignRecord:
    return VitalSignRecord(recorded_datetime=_T0 + timedelta(hours=hours), temperature_celsius=celsius)


def test_unresolved_findings_keep_up_to_the_fever_or_the_kidney_cap() -> None:
    rules = load_aki_response_rules()
    keeps = _criterion("findings_unresolved").keeps_at_ceiling
    febrile = _inputs(findings_unresolved=True, vitals=(_temp(0, 39.5),))
    assert keeps(febrile, TARGET_LOS + rules.fever_max_extension_days - 1)
    assert not keeps(febrile, TARGET_LOS + rules.fever_max_extension_days)
    lab = rules.creatinine_lab
    worsening = aki_course(
        [OrderResult(_T0 + timedelta(days=d), lab_name=lab, value=v) for d, v in ((0, 0.8), (1, 1.5), (2, 2.0))]
    )
    assert worsening.is_worsening
    kidney = _inputs(findings_unresolved=True, aki=worsening, vitals=(_temp(0, 36.8),))
    assert keeps(kidney, TARGET_LOS + rules.max_extension_days - 1)
    assert not keeps(kidney, TARGET_LOS + rules.max_extension_days)
    dialysis = _inputs(findings_unresolved=True, dialysis_recent=True)
    assert keeps(dialysis, TARGET_LOS + rules.max_extension_days - 1)
    assert not keeps(dialysis, TARGET_LOS + rules.max_extension_days)
    assert not keeps(_inputs(findings_unresolved=False, dialysis_recent=True), TARGET_LOS)


def test_ventilator_or_niv_is_read_from_the_oxygen_course() -> None:
    day_start = _T0 + timedelta(days=2)
    assert not is_on_ventilator_or_niv(OxygenCourse(), day_start)
    assert is_on_ventilator_or_niv(OxygenCourse(ventilation_start=_T0), day_start)
    assert is_on_ventilator_or_niv(OxygenCourse(niv_start=_T0, niv_end=day_start + timedelta(hours=1)), day_start)
    assert not is_on_ventilator_or_niv(OxygenCourse(niv_start=_T0, niv_end=day_start), day_start)
    assert not is_on_ventilator_or_niv(OxygenCourse(ventilation_start=_T0, ventilation_end=day_start), day_start)


def test_the_rate_is_uncontrolled_at_or_above_the_discharge_rate() -> None:
    spec = load_disease_protocol("atrial_fibrillation_rvr").ventricular_rate
    assert spec is not None
    limit = spec.discharge_below_bpm
    end_of_day = _T0 + timedelta(days=1)
    assert is_ventricular_rate_uncontrolled(spec, VentricularRateCourse(limit, limit, None, 1.0), end_of_day)
    assert not is_ventricular_rate_uncontrolled(
        spec, VentricularRateCourse(limit - 1, limit - 1, None, 1.0), end_of_day
    )
    assert not is_ventricular_rate_uncontrolled(spec, None, end_of_day)
    assert not is_ventricular_rate_uncontrolled(None, VentricularRateCourse(limit, limit, None, 1.0), end_of_day)


_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent
_PROBE = """
import sys

sys.path.insert(0, {root!r})

from clinosim.modules.clinical_course import discharge_criteria

assert discharge_criteria.DISCHARGE_CRITERIA
leaked = sorted(m for m in sys.modules if m == "clinosim.simulator" or m.startswith("clinosim.simulator."))
assert not leaked, leaked
"""


def test_the_criteria_import_without_the_simulator() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE.format(root=str(_REPO_ROOT))],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
