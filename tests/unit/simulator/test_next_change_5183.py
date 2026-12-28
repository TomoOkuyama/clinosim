"""Each place that hides or changes something because of the end date reports when it next changes (Issue #5183).

The oracle (``tests/integration/simulator/test_next_change_oracle.py``) proves no date is missing; these cases name
the ones a small cohort may not hold.
"""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from clinosim.modules.immunization.enricher import _report_next_dose
from clinosim.modules.order.prescription_supersede import _close_by_supply
from clinosim.modules.output.fhir_r4.demographics.patient import _coverage_status
from clinosim.modules.output.fhir_r4.medications.dispense import _plan_fills
from clinosim.modules.population.vital_status import sync_profile_death_dates
from clinosim.next_change import collecting, report, report_next_birthday
from clinosim.simulator.snapshot_view import view_records_at
from tests.factories.views import delivery_records, inpatient_record

pytestmark = pytest.mark.unit

END = date(2025, 6, 17)
CUTOFF = datetime(2025, 6, 17, 23, 59, 59)


def test_the_earliest_later_date_wins_and_a_past_one_means_the_next_end_date() -> None:
    with collecting(END) as changes:
        report("a", date(2025, 7, 1))
        report("a", "2025-06-20T10:00:00")
        report("b", datetime(2025, 6, 1, 8))
        report("", date(2025, 7, 1))
        report("c", None)
    assert changes.next_change_date("a") == date(2025, 6, 20)
    assert changes.next_change_date("b") == date(2025, 6, 18)
    assert changes.dates.keys() == {"a", "b"}
    report("a", date(2025, 6, 19))  # outside a collection: nothing to do
    assert changes.next_change_date("a") == date(2025, 6, 20)


def test_a_stay_open_at_the_end_date_changes_the_next_day() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-20T11:00")
    with collecting(END) as changes:
        view_records_at([rec], CUTOFF)
    assert changes.next_change_date(rec.patient.patient_id) == date(2025, 6, 18)


def test_a_result_reported_after_the_end_date() -> None:
    rec = inpatient_record(admit="2025-06-15T09:00", discharge="2025-06-17T10:00", lab_reported="2025-06-21T08:00")
    with collecting(END) as changes:
        view_records_at([rec], CUTOFF)
    assert changes.next_change_date(rec.patient.patient_id) == date(2025, 6, 21)


def test_a_newborn_is_named_the_day_after_the_naming_window() -> None:
    _, baby = delivery_records(delivered="2025-06-10T03:00", discharge="2025-06-13T10:00")
    with collecting(END) as changes:
        view_records_at([baby], CUTOFF)
    assert changes.next_change_date(baby.patient.patient_id) == date(2025, 6, 25)


@pytest.mark.parametrize(
    ("born", "expected"),
    [
        (date(2025, 6, 10), date(2026, 6, 10)),
        (date(2020, 8, 1), date(2025, 8, 1)),
        (date(2024, 2, 29), date(2026, 2, 28)),
    ],
)
def test_the_next_birthday(born: date, expected: date) -> None:
    with collecting(END) as changes:
        report_next_birthday("p", born, END)
    assert changes.next_change_date("p") == expected


def test_a_community_death_drawn_after_the_end_date() -> None:
    rec = inpatient_record(admit="2025-06-10T09:00", discharge="2025-06-12T11:00")
    pid = rec.patient.patient_id
    person = SimpleNamespace(date_of_death=date(2025, 11, 3), death_place="community", death_datetime=None)
    with collecting(END) as changes:
        sync_profile_death_dates([rec], SimpleNamespace(persons={pid: person}), as_of=END)
    assert changes.next_change_date(pid) == date(2025, 11, 3)


def test_the_next_refill_of_a_renewed_prescription() -> None:
    request = {
        "dispenseRequest": {"validityPeriod": {"end": "2025-12-01"}, "expectedSupplyDuration": {"value": 30}},
        "courseOfTherapyType": {"coding": [{"code": "continuous"}]},
    }
    authored = datetime.fromisoformat("2025-06-10T10:00:00")
    with collecting(END) as changes:
        for n in range(20):  # some requests are never collected, and get no refill
            _plan_fills(request, f"rx-{n}", authored, age=60, snapshot_end=CUTOFF, death=None, patient_key=f"p{n}")
    assert date(2025, 7, 10) in changes.dates.values()


def test_a_supply_that_ends_after_the_end_date() -> None:
    with collecting(END) as changes:
        closure = _close_by_supply({"duration_days": 30}, date(2025, 6, 10), {"patient_id": "p"}, END, 0)
    assert closure == {} and changes.next_change_date("p") == date(2025, 7, 10)


def test_the_refills_a_course_authorises_carry_the_supply_past_the_end_date() -> None:
    # The prescription covers the first supply and its refills, so it is open well past one supply (Issue #5288).
    with collecting(END) as changes:
        closure = _close_by_supply({"duration_days": 30}, date(2025, 1, 10), {"patient_id": "p"}, END, 5)
    assert closure == {} and changes.next_change_date("p") == date(2025, 7, 9)


def test_a_japanese_coverage_is_cancelled_on_the_first_of_april() -> None:
    with collecting(date(2026, 3, 30)) as changes:
        assert _coverage_status("p", "cov-1", "2026-03-31", "2026-03-30") == "active"
    assert changes.next_change_date("p") == date(2026, 4, 1)


def test_the_next_vaccine_dose_and_none_after_a_death() -> None:
    history = [{"occurrence_date": date(2025, 1, 1)}, {"occurrence_date": date(2025, 10, 1)}]
    with collecting(END) as changes:
        _report_next_dose({}, "p", history, END)
        _report_next_dose({"date_of_death": date(2025, 5, 1)}, "dead", history, END)
    assert changes.dates == {"p": date(2025, 10, 1)}
