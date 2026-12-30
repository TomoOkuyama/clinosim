"""Issue #4569: one running order per drug during the whole encounter.

Issue #4567 removed the duplicates a continued home order and an admission order
of the same drug made at admission. The record invariant
``medication.ingredient_running_twice`` (``tests/invariants/medication.py``:
two orders of one catalog drug overlap unless the later records the earlier as
its prior order; one-time doses are not running orders) still found three other
shapes, each pinned here:

* an ED dose given once (frequency ``ONCE``) was not flagged ``single_dose``, so
  the oral and the intravenous acetaminophen given once in a JP ED visit counted
  as two running orders;
* an order superseded by a later order of its drug before any dose of it was
  given (the admission's oral pantoprazole replaced by the intravenous
  pantoprazole infusion of a gastrointestinal bleed) ended at the discharge
  instead of at the switch;
* an as-needed order of a drug a scheduled order already gives (the co-disease's
  acetaminophen PRN for fever beside the continued home acetaminophen or the
  admission's scheduled acetaminophen) was placed beside it: it is not placed,
  and the scheduled order states that it covers the as-needed use.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest

from clinosim import determinism
from clinosim.locale.loader import load_demographics
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator.emergency import _simulate_ed_visit
from clinosim.types.encounter import OrderType
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

_ED_VISIT = datetime(2026, 3, 1, 10, 0)


def _ed_patient(seed: int, country: str):
    person = PersonRecord(person_id=f"T-{seed}", household_id="H", age=45, sex="F", date_of_birth=date(1981, 1, 1))
    return activate_patient(person, determinism.default_rng(seed), load_demographics(country))


def test_an_ed_dose_given_once_is_a_single_dose() -> None:
    """JP low back pain: acetaminophen IV (the JP choice for ketorolac) and
    acetaminophen PO, each given once in the department."""
    roster = generate_roster("medium", "JP", determinism.default_rng(7))
    once = []
    for seed in range(40):
        record = _simulate_ed_visit(
            _ed_patient(seed, "JP"),
            {"name": "low_back_pain"},
            _ED_VISIT + timedelta(days=seed),
            roster,
            determinism.default_rng(1000 + seed),
            country="JP",
            force_severity="moderate",
        )
        once += [o for o in record.orders if o.order_type == OrderType.MEDICATION and o.frequency == "ONCE"]
    assert once, "no ED dose given once in 40 visits"
    assert all(o.single_dose for o in once), [o.display_name for o in once if not o.single_dose]


# --- an order superseded before its first dose ----------------------------------------

_ADMIT = datetime(2024, 1, 3, 9, 18)
_DISCHARGE = datetime(2024, 1, 10, 10, 48)


def _med(order_id: str, at: datetime, route: str, frequency: str, **kw):
    from clinosim.types.encounter import Order, OrderStatus

    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name="Pantoprazole",
        drug_id="pantoprazole",
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        route=route,
        frequency=frequency,
        **kw,
    )


def _dose(order_id: str, at: datetime):
    from types import SimpleNamespace

    return SimpleNamespace(order_id=order_id, actual_datetime=at, scheduled_datetime=at)


def test_an_order_superseded_before_its_first_dose_ends_at_the_switch() -> None:
    """US gastrointestinal bleed: the oral pantoprazole of the admission orders is
    replaced five minutes later by the intravenous infusion (which continues its
    bolus); it was never given, so it ends at the switch, not at the discharge."""
    from types import SimpleNamespace

    from clinosim.modules.order.supersede import close_orders_at_discharge, supersede_orders

    oral = _med("ADM-M02", _ADMIT + timedelta(minutes=28), "PO", "DAILY", dose_quantity=40.0, dose_unit="mg")
    switch = _ADMIT + timedelta(minutes=33)
    bolus = _med("ADM-M01", switch, "IV", "once", single_dose=True, dose_quantity=80.0, dose_unit="mg")
    infusion = _med("ADM-M01-INFUSION", switch, "IV", "CONTINUOUS", prior_order_id="ADM-M01")
    orders = [oral, bolus, infusion]
    mars = [_dose("ADM-M01", switch + timedelta(minutes=30))] + [
        _dose("ADM-M01-INFUSION", switch + timedelta(hours=h)) for h in range(1, 48, 4)
    ]
    mars = supersede_orders(orders, mars)
    stay = SimpleNamespace(
        encounter_id="E1", encounter_type="inpatient", status="completed", discharge_datetime=_DISCHARGE
    )
    close_orders_at_discharge([stay], orders, mars)

    assert (oral.status.value, oral.stop_reason) == ("stopped", "superseded")
    assert oral.end_datetime == switch
    # Issue #4614: the bolus that starts the intravenous course names the oral order it replaces.
    assert bolus.prior_order_id == "ADM-M02" and infusion.prior_order_id == "ADM-M01"
    # The orders that were given keep their own ends.
    assert bolus.end_datetime == switch + timedelta(minutes=30)
    assert infusion.end_datetime == switch + timedelta(hours=45)


def test_a_superseded_order_that_was_given_still_ends_at_its_last_dose() -> None:
    """Unchanged: a replaced order given before the switch ends at its last dose."""
    from types import SimpleNamespace

    from clinosim.modules.order.supersede import close_orders_at_discharge, supersede_orders

    first = _med("D0", _ADMIT, "PO", "DAILY", dose_quantity=40.0, dose_unit="mg")
    switch = _ADMIT + timedelta(days=2)
    second = _med("D2", switch, "IV", "DAILY", dose_quantity=40.0, dose_unit="mg")
    mars = [_dose("D0", _ADMIT + timedelta(hours=1)), _dose("D0", _ADMIT + timedelta(days=1, hours=1))]
    mars += [_dose("D2", switch + timedelta(hours=1))]
    orders = [first, second]
    mars = supersede_orders(orders, mars)
    stay = SimpleNamespace(
        encounter_id="E1", encounter_type="inpatient", status="completed", discharge_datetime=_DISCHARGE
    )
    close_orders_at_discharge([stay], orders, mars)
    assert first.end_datetime == _ADMIT + timedelta(days=1, hours=1)
    assert second.prior_order_id == "D0"


# --- an as-needed order beside a scheduled order of its drug ----------------------------

_PRN_TEXT = "antipyretic: Acetaminophen 500mg PO q6h PRN temp >= 38.5"


def _apap(order_id: str, at: datetime, frequency: str, *, route: str = "PO", name: str = "Acetaminophen"):
    from clinosim.types.encounter import Order, OrderStatus

    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=name,
        drug_id="acetaminophen",
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        route=route,
        frequency=frequency,
        dose_quantity=500.0,
        dose_unit="mg",
    )


@pytest.mark.parametrize(
    ("running_id", "frequency", "route", "country", "note"),
    [
        # The continued home acetaminophen (JP cohort, three stays).
        ("ORD-E1-HM-00", "TID", "PO", "jp", "アセトアミノフェン 500mg を定時で継続し、別の頓用指示は出さない"),
        # The admission's scheduled acetaminophen, oral or intravenous.
        (
            "ORD-E1-ADM-M01",
            "Q6H",
            "PO",
            "us",
            "Scheduled Acetaminophen 500mg continued; no separate as-needed order written",
        ),
        (
            "ORD-E1-ADM-M02",
            "Q6H",
            "IV",
            "us",
            "Scheduled Acetaminophen 500mg continued; no separate as-needed order written",
        ),
    ],
)
def test_a_late_as_needed_order_beside_a_scheduled_order_is_not_placed(
    running_id: str, frequency: str, route: str, country: str, note: str
) -> None:
    """The co-disease recognised on hospital day 2 orders acetaminophen PRN for
    fever; a scheduled acetaminophen runs: its doses already cover the fever, so
    the as-needed order is not placed and the scheduled one says so."""
    from clinosim.simulator import daily_loop as dl
    from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay

    stay = _stay(country)
    scheduled = _apap(running_id, ADMIT, frequency, route=route)
    run = _run([scheduled])
    prn = _apap("ORD-E1-ADM-CS02", ADMIT + timedelta(days=2, hours=3), "Q6H PRN", name=_PRN_TEXT)

    placed = dl._place_medication_orders(stay, run, [prn])

    assert placed == []
    assert run.orders == [scheduled]
    assert [n["text"] for n in scheduled.notes] == [note]
    assert stay.patient.safety_skip_log == []


def test_an_as_needed_order_is_placed_once_the_scheduled_order_is_stopped() -> None:
    """A stop marker of the drug before the as-needed order ends the scheduled
    course: nothing runs, so the as-needed order is placed."""
    from clinosim.modules.order.stop_marker import STOP_REASON_ARCHETYPE_SWITCH, stop_marker_order
    from clinosim.simulator import daily_loop as dl
    from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay

    stay = _stay()
    scheduled = _apap("ORD-E1-ADM-M01", ADMIT, "Q6H")
    marker = stop_marker_order(
        "Acetaminophen",
        stops_order_id=scheduled.order_id,
        stop_reason=STOP_REASON_ARCHETYPE_SWITCH,
        encounter_id="E1",
        day=1,
        label="T",
        patient_id="P1",
        ordered_datetime=ADMIT + timedelta(days=1),
        urgency="routine",
        clinical_intent="",
        clinical_intent_ja="",
    )
    run = _run([scheduled, marker])
    prn = _apap("ORD-E1-ADM-CS02", ADMIT + timedelta(days=2), "Q6H PRN", name=_PRN_TEXT)

    assert dl._place_medication_orders(stay, run, [prn]) == [prn]
    assert scheduled.notes == []


def test_an_as_needed_order_beside_an_as_needed_order_is_left_to_the_supersede_step() -> None:
    """Two as-needed orders of the drug: unchanged, the later replaces the
    earlier after the stay (``supersede_orders``)."""
    from clinosim.simulator import daily_loop as dl
    from tests.unit.simulator.test_complication_treatment_3864 import ADMIT, _run, _stay

    stay = _stay()
    earlier = _apap("ORD-E1-ADM-S01", ADMIT, "Q6H PRN", name="Acetaminophen 500mg PO q6h PRN")
    run = _run([earlier])
    prn = _apap("ORD-E1-ADM-CS02", ADMIT + timedelta(days=2), "Q6H PRN", name=_PRN_TEXT)
    assert dl._place_medication_orders(stay, run, [prn]) == [prn]


def test_a_co_disease_as_needed_order_on_the_admission_day_is_left_out() -> None:
    """A co-disease treated from the admission: its acetaminophen PRN is not
    ordered beside the primary disease's scheduled acetaminophen (JP cohort,
    one stay), and the scheduled order states it."""
    from clinosim.modules.disease.protocol import load_disease_protocol
    from clinosim.simulator.mixed_condition import CO_DISEASE_ID_INFIX, co_disease_orders

    admit = datetime(2024, 2, 8, 8, 11)
    scheduled = _apap("ORD-E1-ADM-M01", admit, "Q6H")
    kwargs = dict(
        patient_id="P1",
        encounter_id="E1",
        admission_datetime=admit,
        country_key="us",
        ordered_by="DR1",
        patient_age=60,
        patient_weight_kg=70.0,
    )
    protocol = load_disease_protocol("bacterial_pneumonia")
    alone = co_disease_orders(protocol, [], treat_day=0, imaging_seq={"I": 0}, rng=np.random.default_rng(7), **kwargs)
    assert any(o.drug_id == "acetaminophen" for o in alone)

    merged = co_disease_orders(
        protocol, [scheduled], treat_day=0, imaging_seq={"I": 0}, rng=np.random.default_rng(7), **kwargs
    )

    assert not [o for o in merged if o.drug_id == "acetaminophen"]
    assert [o.order_id for o in merged] == [o.order_id for o in alone if o.drug_id != "acetaminophen"]
    assert all(f"-ADM-{CO_DISEASE_ID_INFIX}" in o.order_id or o.imaging_modality for o in merged)
    assert [n["text"] for n in scheduled.notes] == [
        "Scheduled Acetaminophen 500mg continued; no separate as-needed order written"
    ]
