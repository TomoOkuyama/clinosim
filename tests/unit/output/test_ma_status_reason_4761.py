"""Issue #4761: a held or refused MedicationAdministration states why the dose was not given."""

from __future__ import annotations

import pytest

from clinosim.locale.loader import load_medication_hold_reasons
from clinosim.modules.output.fhir_r4.medications.medications import _build_medication_admin

pytestmark = pytest.mark.unit

_NPO = "Nil by mouth: on mechanical ventilation (oral dose held)"
_MAR = {
    "drug_name": "Lidocaine",
    "dose": "2 mL",
    "route": "SC",
    "order_id": "ORD-1",
    "status": "held",
    "hold_reason": _NPO,
    "scheduled_datetime": "2026-03-01T09:00:00",
}


def _ma(country: str, **over: object) -> dict:
    return _build_medication_admin({**_MAR, **over}, "P1", 0, country, encounter_id="ENC1")


@pytest.mark.parametrize("country", ["US", "JP"])
def test_held_dose_states_its_reason_in_the_cohort_language(country: str) -> None:
    res = _ma(country)
    assert res["status"] == "on-hold"
    table = load_medication_hold_reasons()[_NPO]
    assert res["statusReason"] == [{"text": table["ja" if country == "JP" else "en"]}]


def test_held_dose_without_table_text_keeps_the_measured_value_and_never_a_slug() -> None:
    assert _ma("US", hold_reason="K 6.1 mmol/L")["statusReason"] == [{"text": "K 6.1 mmol/L"}]
    # Japanese output words the measured value (Issue #4765).
    assert _ma("JP", hold_reason="K 6.1 mmol/L")["statusReason"] == [
        {"text": "血清カリウム値による投与見合わせ (直近 K 6.1 mmol/L)"}
    ]


def test_a_reason_with_english_text_only_falls_back_to_english(monkeypatch: pytest.MonkeyPatch) -> None:
    from clinosim.locale.loaders import medical_display

    monkeypatch.setattr(medical_display, "load_medication_hold_reasons", lambda: {"x": {"en": "english only"}})
    assert _ma("JP", hold_reason="x")["statusReason"] == [{"text": "english only"}]


def test_held_dose_without_a_recorded_reason_has_no_status_reason() -> None:
    assert "statusReason" not in _ma("US", hold_reason=None)


@pytest.mark.parametrize(("country", "text"), [("US", "Patient refused the dose"), ("JP", "患者が投与を拒否")])
def test_refused_dose_states_the_refusal(country: str, text: str) -> None:
    res = _ma(country, status="refused", hold_reason=None)
    assert res["status"] == "not-done"
    assert res["statusReason"] == [{"text": text}]


def test_given_dose_has_no_status_reason() -> None:
    res = _ma("JP", status="given", hold_reason=None, actual_datetime="2026-03-01T09:05:00")
    assert res["status"] == "completed"
    assert "statusReason" not in res
