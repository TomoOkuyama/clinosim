"""Issue #4567: a home drug the admission orders also give, by another route, is held.

A sepsis stay continued the home acetaminophen 500 mg PO TID beside the
protocol's acetaminophen 1000 mg IV q6h PRN, so two orders of one drug ran at
once (the record invariant ``medication.ingredient_running_twice``). The
reconciliation of home and admission orders (Issue #4041) compared drugs within
one route class only. An admission order of the same drug (the drug identity
``codes.drugs.same_drug``, the catalog ``drug_id`` the invariant compares) in
another route class now replaces the home order: the home order is not placed,
the hold is logged with its reason (``medication_hold_reasons.yaml``, a change
rather than a stop, so no stop marker), and the admission order states the
home medication it replaces. The admission order itself is unchanged.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import clinosim
from clinosim.codes.drugs import drug_key
from clinosim.datafiles import load_data_yaml
from clinosim.locale.loader import hold_reason_change, hold_reason_display
from clinosim.modules.order.engine import place_admission_orders
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.simulator.medication_pipeline import (
    HOME_DUPLICATE_HOLD_REASON,
    _generate_home_medication_orders,
    reconcile_home_and_admission_orders,
)
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 3, 28, 15, 0)
_SEPSIS = Path(clinosim.__file__).parent / "modules/disease/reference_data/sepsis.yaml"


def _sepsis_admission(patient, country: str) -> tuple[list[Order], list[Order]]:
    """The sepsis admission orders and the home orders of ``patient``, as the admission places them."""
    admission = place_admission_orders(
        load_data_yaml(_SEPSIS), patient.patient_id, "E1", ADMIT, country, np.random.default_rng(0)
    )
    home, _ = _generate_home_medication_orders(
        patient,
        "E1",
        ADMIT,
        "PR-1",
        np.random.default_rng(0),
        disease_id="sepsis",
        country_key=country,
    )
    return admission, home


def _acetaminophen(orders: list[Order]) -> list[Order]:
    return [o for o in orders if o.drug_id == "acetaminophen" and not is_stop_marker(o)]


@pytest.mark.parametrize("country", ["us", "jp"])
def test_the_home_acetaminophen_is_held_beside_the_sepsis_iv_acetaminophen(patient_factory, country: str) -> None:
    patient = patient_factory(current_meds=["Acetaminophen 500mg", "Amlodipine 5mg"], chronic_icds=["I10"])
    admission, home = _sepsis_admission(patient, country)
    (iv,) = _acetaminophen(admission)
    assert (iv.route.upper(), iv.dose_quantity) == ("IV", 1000.0)
    (home_apap,) = _acetaminophen(home)
    assert home_apap.route.upper() != "IV"
    iv_before = (iv.order_id, iv.display_name, iv.route, iv.frequency, iv.dose_quantity, iv.ordered_datetime)

    kept = reconcile_home_and_admission_orders(
        [*admission, *home], {o.order_id for o in home}, country, patient=patient, admission_datetime=ADMIT
    )

    # One acetaminophen order runs: the protocol's, unchanged.
    assert _acetaminophen(kept) == [iv]
    assert (iv.order_id, iv.display_name, iv.route, iv.frequency, iv.dose_quantity, iv.ordered_datetime) == iv_before
    # The other home medication is still continued; no stop marker ends the drug.
    assert [drug_key(o.display_name) for o in kept if o.order_id.startswith("ORD-E1-HM-")] == ["amlodipine"]
    assert not any(is_stop_marker(o) for o in kept)
    # The hold of the home order is recorded with its reason.
    (hold,) = [e for e in patient.safety_skip_log if e.event_type == "hold"]
    assert drug_key(hold.candidate_drug) == "acetaminophen"
    assert (hold.encounter_id, hold.context_hint) == ("E1", HOME_DUPLICATE_HOLD_REASON)
    assert hold.timestamp == ADMIT.isoformat()


def test_the_admission_order_states_the_home_order_it_replaces() -> None:
    iv = Order(
        order_id="ORD-E1-ADM-S02",
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name="antipyretic: Acetaminophen 1000mg IV q6h PRN temp >= 38.5",
        ordered_datetime=ADMIT,
        status=OrderStatus.PLACED,
        route="IV",
        frequency="Q6H PRN",
    )
    home = Order(
        order_id="ORD-E1-HM-00",
        encounter_id="E1",
        order_type=OrderType.MEDICATION,
        display_name="Acetaminophen",
        ordered_datetime=ADMIT + timedelta(minutes=60),
        status=OrderStatus.PLACED,
        route="PO",
        frequency="TID",
        dose_quantity=500.0,
        dose_unit="mg",
    )
    patient = SimpleNamespace(patient_id="P1", safety_skip_log=[])
    assert reconcile_home_and_admission_orders(
        [iv, home], {home.order_id}, "JP", patient=patient, admission_datetime=ADMIT
    ) == [iv]
    assert [n["text"] for n in iv.notes] == ["持参薬のアセトアミノフェン 500mg から本オーダーに切り替え"]
    (hold,) = patient.safety_skip_log
    assert hold.candidate_drug_ja == "アセトアミノフェン"


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_hold_reason_reads_as_a_replacement_in_both_languages(lang: str) -> None:
    # A change, not a stop: no stop marker, and the narrative words it as a change.
    assert hold_reason_change(HOME_DUPLICATE_HOLD_REASON, lang)
    assert hold_reason_change(HOME_DUPLICATE_HOLD_REASON, lang, reason_text=True)
    display = hold_reason_display(HOME_DUPLICATE_HOLD_REASON, lang)
    assert display and display != HOME_DUPLICATE_HOLD_REASON


def test_home_order_kept_beside_a_same_route_order_is_still_held_for_an_other_route_order() -> None:
    """The home PO drug covers the protocol's as-needed PO order, yet the protocol also gives it IV: one
    order of the drug runs, the IV one (Issue #5062: a cohort record had both running)."""

    def order(oid: str, route: str, frequency: str, minutes: int = 0) -> Order:
        return Order(
            order_id=oid,
            encounter_id="E1",
            order_type=OrderType.MEDICATION,
            display_name="Acetaminophen",
            drug_id="acetaminophen",
            ordered_datetime=ADMIT + timedelta(minutes=minutes),
            status=OrderStatus.PLACED,
            route=route,
            frequency=frequency,
            dose_quantity=500.0,
            dose_unit="mg",
        )

    iv, po_prn, home = order("ADM-1", "IV", "Q6H PRN"), order("ADM-2", "PO", "Q6H PRN"), order("HM-1", "PO", "TID", 60)
    patient = SimpleNamespace(patient_id="P1", safety_skip_log=[])
    kept = reconcile_home_and_admission_orders(
        [iv, po_prn, home], {home.order_id}, "JP", patient=patient, admission_datetime=ADMIT
    )
    assert kept == [iv]
