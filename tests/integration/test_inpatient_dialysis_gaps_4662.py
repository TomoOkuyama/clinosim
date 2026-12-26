"""Issues #4662 and #4663, end to end: forced stays of a patient on maintenance dialysis (the marker
forced on, stays discharged on every weekday) hold exactly one session on every schedule day of their
span, the admission and discharge days included, unless the outpatient session of that day is not
replaced by the stay (the visit is then held outside it); each session leaves a dialysis clearance
that lowers the next day's labs."""

from __future__ import annotations

from datetime import timedelta

import pytest

from clinosim.simulator.dialysis_visits import outpatient_session_start, session_days
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

pytestmark = pytest.mark.integration

_SEED = 42
# whether a stay ends on a schedule day after the session time depends on the drawn course, so the stays of
# further seeds are added until the case is reached; every stay of every seed is checked
_SEEDS = (42, 2, 1, 3)
_LONGEST = timedelta(minutes=300)


def _stays(monkeypatch: pytest.MonkeyPatch, country: str = "US", seed: int = _SEED):
    def _mark(person, conditions, country_code):
        person.maintenance_dialysis = True
        return True

    monkeypatch.setattr("clinosim.modules.patient.dialysis_marker.mark_maintenance_dialysis", _mark)
    for alive in range(12, 19):  # discharged on every weekday
        scenario = ForcedScenario(
            disease_id="bacterial_pneumonia",
            severity="severe",
            patient_overrides={"age": 70, "chronic_conditions": ["N18.5"]},
            force_alive_through_day=alive,
            count=3,
        )
        yield from run_forced(scenario, SimulatorConfig(country=country, random_seed=seed)).patients


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_schedule_day_of_the_span_has_exactly_one_session(monkeypatch, country) -> None:
    discharge_day_sessions = 0
    for seed in _SEEDS:
        for record in _stays(monkeypatch, country, seed):
            enc = record.encounters[0]
            adm, dc = enc.admission_datetime, enc.discharge_datetime
            pid = record.patient.patient_id
            schedule = set(session_days(pid, adm.year)) | set(session_days(pid, dc.year))
            sessions = [p for p in record.procedures if p.procedure_type == "dialysis_acute"]
            by_day: dict = {}
            for p in sessions:
                by_day.setdefault(p.start_datetime.date(), []).append(p)
                assert adm <= p.start_datetime < p.end_datetime <= dc
            assert all(len(v) == 1 for k, v in by_day.items() if k in schedule)
            day = adm.date()
            while day <= dc.date():
                if day in schedule:
                    start = outpatient_session_start(seed, pid, day)
                    if day == adm.date():
                        replaced = adm <= start + _LONGEST
                    elif day == dc.date():
                        replaced = dc > start
                    else:
                        replaced = True
                    assert len(by_day.get(day, [])) == (1 if replaced else 0), (pid, day, adm, dc)
                    if day == dc.date() and replaced:
                        discharge_day_sessions += 1
                        assert by_day[day][0].end_datetime < dc
                day += timedelta(days=1)
        if discharge_day_sessions >= 3:
            break
    assert discharge_day_sessions >= 3  # the stays do end on schedule days


def test_a_session_leaves_a_dialysis_clearance_for_the_next_day(monkeypatch) -> None:
    checked = 0
    for record in _stays(monkeypatch):
        enc = record.encounters[0]
        # [the admission state, then the state at the start of each loop day]
        states = record.physiological_states
        for p in record.procedures:
            if p.procedure_type != "dialysis_acute" or p.start_datetime.date() == enc.discharge_datetime.date():
                continue
            day = (p.start_datetime.date() - enc.admission_datetime.date()).days
            if day + 2 < len(states):
                assert states[day + 2].dialysis_clearance > 0.0, (record.patient.patient_id, day)
                checked += 1
    assert checked >= 20
