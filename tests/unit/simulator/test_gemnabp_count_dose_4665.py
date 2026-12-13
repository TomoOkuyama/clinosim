"""Issue #4665: the dose of a GemNabP visit follows the blood count of the day. ABRAXANE label
(openFDA set id 24d10449-2936-4cd3-b7db-a7683db721e4) 2.6, Table 3 (dose levels 125/1000, 100/800,
75/600 mg/m2) and Table 4 (Day 1 delay, Day 8 and Day 15 dose by the neutrophil and platelet counts);
the アブラキサン insert (PMDA 400107_4240409D1023_1_17) 7.1 C法 table of 第8及び15日目; the
gemcitabine insert's 8.2.1 (delay when the white-cell count is below 2000/uL or platelets below 70,000/uL)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from clinosim import determinism
from clinosim.locale.loader import load_chemo_regimens
from clinosim.modules.order.chemo_count_dose import WITHHOLD, decide_count_dose, rulesets_for, visit_counts
from clinosim.modules.staff.engine import StaffRoster
from clinosim.simulator import outpatient
from clinosim.simulator.outpatient import _simulate_outpatient_visit
from clinosim.simulator.phases._healthcare_calendar import chemo_visit_spec
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _antineoplastic(records):
    """The administrations of the antineoplastic drugs: not the antiemetic premedication (Issue #4878)."""
    return [m for m in records if "-CHEMO-A" not in m.order_id]


_RULE = load_chemo_regimens()["regimens"]["GemNabP"]["count_dose_rule"]


def _ruleset(country: str, name: str) -> dict:
    return next(r for r in rulesets_for(_RULE, country) if r["name"] == name)


def _level(country: str, name: str, day: int, anc: float, plt: float, day8: str | None = None):
    d = decide_count_dose(_ruleset(country, name), day, {"ANC": anc, "Plt": plt}, day8)
    return WITHHOLD if d.level is None else d.level


# (ANC, Plt) of the three bands of Table 4 / the C法 table.
_OK, _MID, _LOW = (2000, 200000), (800, 60000), (300, 40000)


@pytest.mark.parametrize("country,name", [("US", "abraxane_gemcitabine"), ("JP", "abraxane_c")])
def test_day_1_delays_below_1500_or_100000(country: str, name: str) -> None:
    assert decide_count_dose(_ruleset(country, name), 1, {"ANC": 1400, "Plt": 300000}).reason == "delay"
    assert decide_count_dose(_ruleset(country, name), 1, {"ANC": 3000, "Plt": 99000}).reason == "delay"
    assert decide_count_dose(_ruleset(country, name), 1, {"ANC": 1500, "Plt": 100000}).level == 0


@pytest.mark.parametrize("country,name", [("US", "abraxane_gemcitabine"), ("JP", "abraxane_c")])
def test_day_8_rows(country: str, name: str) -> None:
    assert _level(country, name, 8, *_OK) == 0
    assert _level(country, name, 8, *_MID) == 1
    assert _level(country, name, 8, 800, 300000) == 1  # either count in the band
    assert _level(country, name, 8, 3000, 60000) == 1
    assert _level(country, name, 8, *_LOW) == WITHHOLD
    assert _level(country, name, 8, 3000, 40000) == WITHHOLD
    assert _level(country, name, 8, 300, 300000) == WITHHOLD


def test_us_day_15_rows() -> None:
    n = "abraxane_gemcitabine"
    # Day 8 given without modification or reduced
    assert [_level("US", n, 15, *c, "ok") for c in (_OK, _MID, _LOW)] == [0, 1, WITHHOLD]
    assert [_level("US", n, 15, *c, "reduce") for c in (_OK, _MID, _LOW)] == [1, 2, WITHHOLD]
    # Day 8 withheld: 1 level from Day 1, 2 levels from Day 1, withhold
    assert [_level("US", n, 15, *c, "withhold") for c in (_OK, _MID, _LOW)] == [1, 2, WITHHOLD]


def test_jp_day_15_rows() -> None:
    n = "abraxane_c"
    assert [_level("JP", n, 15, *c, "ok") for c in (_OK, _MID, _LOW)] == [0, 0, WITHHOLD]
    assert [_level("JP", n, 15, *c, "reduce") for c in (_OK, _MID, _LOW)] == [0, 1, WITHHOLD]
    assert [_level("JP", n, 15, *c, "withhold") for c in (_OK, _MID, _LOW)] == [1, 1, WITHHOLD]


def test_jp_gemcitabine_follows_its_own_insert_not_the_abraxane_table() -> None:
    gem = _ruleset("JP", "gemcitabine")
    held = decide_count_dose(gem, 8, {"WBC": 1900, "Plt": 200000})
    assert held.level is None and held.reason == "withhold"
    assert decide_count_dose(gem, 8, {"WBC": 4000, "Plt": 69000}).level is None
    # a Plt of 60,000 reduces nab-paclitaxel one level, and holds gemcitabine (below 70,000)
    assert decide_count_dose(gem, 8, {"WBC": 4000, "Plt": 72000}).level == 0
    assert decide_count_dose(_ruleset("JP", "abraxane_c"), 8, {"ANC": 3000, "Plt": 72000}).level == 1
    assert decide_count_dose(gem, 1, {"WBC": 1900, "Plt": 200000}).reason == "delay"


def test_a_count_not_resulted_is_not_judged() -> None:
    # Only the platelets are resulted: only they are judged.
    rs = _ruleset("US", "abraxane_gemcitabine")
    assert decide_count_dose(rs, 8, {"Plt": 200000}).level == 0
    assert decide_count_dose(rs, 8, {"Plt": 60000}).level == 1
    assert decide_count_dose(rs, 8, {}).level == 0
    results = [SimpleNamespace(lab_name="Plt", value=60.0), SimpleNamespace(lab_name="WBC", value=5000.0)]
    assert visit_counts(_RULE, results) == {"Plt": 60000.0, "WBC": 5000.0}


def _visit(monkeypatch: pytest.MonkeyPatch, country: str, cycle: int, day: int, plt: float, wbc: float, prof):
    orig = outpatient._visit_true_labs
    monkeypatch.setattr(
        outpatient, "_visit_true_labs", lambda *a, **k: {**orig(*a, **k), "Plt": plt, "WBC": wbc, "ANC": 3000.0}
    )
    return _simulate_outpatient_visit(
        patient=prof,
        visit_type="chemo_visit",
        visit_date=datetime(2024, 3, 4 + (day - 1), 10),
        roster=StaffRoster(),
        rng=determinism.default_rng(1),
        chronic_code="C25",
        followup_spec=chemo_visit_spec("chemo_regimens:GemNabP", cycle, day),
        country=country,
    )


def _prof(pid: str) -> PatientProfile:
    return PatientProfile(patient_id=pid, sex="M", age=66, height_cm=170.0, weight_kg=70.0)


def test_visit_gives_the_label_dose_level_and_charts_a_withheld_day_as_held(monkeypatch) -> None:
    prof = _prof("POP-F-4665")
    d1 = _visit(monkeypatch, "US", 1, 1, 250, 6000, prof)
    assert [m.status for m in _antineoplastic(d1.medication_administrations)] == ["given", "given"] and d1.procedures
    # Day 8 platelets 60,000: one dose level lower (100 / 800 mg/m2)
    d8 = _visit(monkeypatch, "US", 1, 8, 60, 6000, prof)
    assert [
        o.dose_text_en for o in d8.orders if o.order_type.value == "medication" and "-CHEMO-A" not in o.order_id
    ] == ["100mg/m2", "800mg/m2"]
    assert [m.status for m in _antineoplastic(d8.medication_administrations)] == ["given", "given"]
    # Day 15 platelets 60,000 again after a reduced Day 8: two levels (75 / 600)
    d15 = _visit(monkeypatch, "US", 1, 15, 60, 6000, prof)
    assert [
        o.dose_text_en for o in d15.orders if o.order_type.value == "medication" and "-CHEMO-A" not in o.order_id
    ] == ["75mg/m2", "600mg/m2"]


def test_a_withheld_day_has_orders_held_administrations_and_no_procedure(monkeypatch) -> None:
    prof = _prof("POP-F-4665b")
    rec = _visit(monkeypatch, "US", 1, 8, 40, 6000, prof)
    meds = [o for o in rec.orders if o.order_type.value == "medication" and "-CHEMO-A" not in o.order_id]
    assert [o.dose_text_en for o in meds] == ["125mg/m2", "1000mg/m2"]
    assert [m.status for m in _antineoplastic(rec.medication_administrations)] == ["held", "held"]
    assert all(m.actual_datetime is None and m.hold_reason for m in _antineoplastic(rec.medication_administrations))
    assert not rec.procedures
    # Day 15 after a withheld Day 8: platelets back above 75,000 gives one level lower
    d15 = _visit(monkeypatch, "US", 1, 15, 250, 6000, prof)
    assert [
        o.dose_text_en for o in d15.orders if o.order_type.value == "medication" and "-CHEMO-A" not in o.order_id
    ] == ["100mg/m2", "800mg/m2"]


def test_a_day_1_count_below_the_threshold_delays_both_doses(monkeypatch) -> None:
    rec = _visit(monkeypatch, "US", 1, 1, 70, 6000, _prof("POP-F-4665d"))
    assert [m.status for m in _antineoplastic(rec.medication_administrations)] == ["held", "held"]
    assert (
        all("delayed" in m.hold_reason for m in _antineoplastic(rec.medication_administrations)) and not rec.procedures
    )


def test_jp_withholds_gemcitabine_alone_on_a_white_cell_count_below_2000(monkeypatch) -> None:
    rec = _visit(monkeypatch, "JP", 1, 8, 250, 1500, _prof("POP-F-4665c"))
    by_drug = {m.drug_name: m.status for m in _antineoplastic(rec.medication_administrations)}
    assert list(by_drug.values()) == ["given", "held"] and "Nab-paclitaxel" in by_drug
    assert rec.procedures  # the nab-paclitaxel infusion is given


def test_other_regimens_have_no_count_rule() -> None:
    regs = load_chemo_regimens()["regimens"]
    assert [k for k, v in regs.items() if "count_dose_rule" in v] == ["GemNabP"]
