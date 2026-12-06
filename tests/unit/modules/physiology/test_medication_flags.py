"""Unit tests for `medication_flags_from_context` — Phase 2b on_warfarin
detection (chronic + in-hospital warfarin from the day after its order day,
its effect rising over the 4-day onset, Issue #4274). DOAC is intentionally
NOT detected (INR is not clinically monitored for DOAC).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

import pytest

from clinosim.modules.physiology.engine import medication_flags_from_context
from clinosim.types.patient import HomeMedication


def _hm(*names: str) -> list[HomeMedication]:
    """Build a `list[HomeMedication]` fixture from bare drug names (#452 PR 3)."""
    return [HomeMedication(drug_name=n) for n in names]


@dataclass
class _StubPatient:
    """Minimal stand-in for PatientProfile.current_medications consumers."""

    current_medications: list[HomeMedication] = field(default_factory=list)


@dataclass
class _StubOrder:
    """Minimal stand-in for Order (medication-type) consumers."""

    display_name: str = ""
    ordered_datetime: datetime | None = None


@pytest.mark.unit
def test_chronic_warfarin_en_detected():
    p = _StubPatient(current_medications=_hm("Warfarin 3mg"))
    assert medication_flags_from_context(p)["on_warfarin"] is True


@pytest.mark.unit
def test_chronic_warfarin_jp_detected():
    p = _StubPatient(current_medications=_hm("ワルファリン3mg"))
    assert medication_flags_from_context(p)["on_warfarin"] is True


@pytest.mark.unit
def test_chronic_coumadin_detected_case_insensitive():
    p = _StubPatient(current_medications=_hm("COUMADIN 5mg PO daily"))
    assert medication_flags_from_context(p)["on_warfarin"] is True


@pytest.mark.unit
def test_chronic_apixaban_not_warfarin():
    p = _StubPatient(current_medications=_hm("Apixaban 5mg"))
    assert medication_flags_from_context(p)["on_warfarin"] is False


@pytest.mark.unit
def test_chronic_rivaroxaban_not_warfarin():
    p = _StubPatient(current_medications=_hm("Rivaroxaban 20mg", "リバーロキサバン15mg"))
    assert medication_flags_from_context(p)["on_warfarin"] is False


@pytest.mark.unit
def test_no_meds_returns_false():
    p = _StubPatient(current_medications=[])
    assert medication_flags_from_context(p)["on_warfarin"] is False


@pytest.mark.unit
def test_none_patient_returns_false():
    assert medication_flags_from_context(None)["on_warfarin"] is False


@pytest.mark.unit
def test_in_hospital_warfarin_rises_over_its_onset():
    p = _StubPatient(current_medications=[])
    admission = date(2026, 6, 1)
    # Warfarin ordered on day 0 (admission): no effect on the order day, then
    # rising by a quarter a day (Issue #4274: onset 4 days, FDA label 12.2).
    orders = [_StubOrder(display_name="Warfarin 3mg", ordered_datetime=datetime(2026, 6, 1, 10, 0))]
    flags = medication_flags_from_context(p, medication_orders=orders, admission_date=admission, current_day=0)
    assert flags["on_warfarin"] is False
    flags = medication_flags_from_context(p, medication_orders=orders, admission_date=admission, current_day=2)
    assert flags["on_warfarin"] is True
    assert flags["warfarin_effect"] == pytest.approx(0.5)


@pytest.mark.unit
def test_in_hospital_warfarin_day_3_active():
    p = _StubPatient(current_medications=[])
    admission = date(2026, 6, 1)
    orders = [_StubOrder(display_name="Warfarin 3mg", ordered_datetime=datetime(2026, 6, 1, 10, 0))]
    flags = medication_flags_from_context(p, medication_orders=orders, admission_date=admission, current_day=3)
    assert flags["on_warfarin"] is True


@pytest.mark.unit
def test_in_hospital_apixaban_never_triggers():
    p = _StubPatient(current_medications=[])
    admission = date(2026, 6, 1)
    orders = [_StubOrder(display_name="Apixaban 5mg", ordered_datetime=datetime(2026, 6, 1, 10, 0))]
    flags = medication_flags_from_context(p, medication_orders=orders, admission_date=admission, current_day=7)
    assert flags["on_warfarin"] is False


@pytest.mark.unit
def test_in_hospital_warfarin_ordered_day_5_counts_from_its_order_day():
    """warfarin ordered late (day 5): none on day 5, a quarter of the effect on day 6 (Issue #4274)."""
    p = _StubPatient(current_medications=[])
    admission = date(2026, 6, 1)
    orders = [_StubOrder(display_name="Warfarin 3mg", ordered_datetime=datetime(2026, 6, 6, 10, 0))]
    flags = medication_flags_from_context(p, medication_orders=orders, admission_date=admission, current_day=5)
    assert flags["on_warfarin"] is False
    flags = medication_flags_from_context(p, medication_orders=orders, admission_date=admission, current_day=6)
    assert flags["on_warfarin"] is True
    assert flags["warfarin_effect"] == pytest.approx(0.25)


@pytest.mark.unit
def test_chronic_overrides_in_hospital_gate():
    """Chronic warfarin is True even at current_day=1 (gate only applies to in-hospital path)."""
    p = _StubPatient(current_medications=_hm("Warfarin 3mg"))
    admission = date(2026, 6, 1)
    flags = medication_flags_from_context(p, medication_orders=[], admission_date=admission, current_day=1)
    assert flags["on_warfarin"] is True
