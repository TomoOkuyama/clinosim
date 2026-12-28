"""The vaccine history of a patient is drawn once, however many records the patient has (Issue #5276)."""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.modules.immunization.engine import _clinic_days
from clinosim.modules.immunization.enricher import enrich_immunizations
from clinosim.types.encounter import ImmunizationRecord
from tests.unit.modules.immunization.test_companion_vaccination_encounter import _mk_record, _StubConfig, _StubCtx

pytestmark = pytest.mark.unit


def test_each_record_gets_its_own_copy_of_one_history(monkeypatch: pytest.MonkeyPatch) -> None:
    drawn: list[str] = []

    def draw(_country: str, patient: object, *_a: object, **_k: object) -> list[ImmunizationRecord]:
        drawn.append(patient.patient_id)  # type: ignore[attr-defined]
        return [ImmunizationRecord(vaccine_cvx="140", occurrence_date=date(2020, 10, 5))]

    monkeypatch.setattr("clinosim.modules.immunization.enricher.generate_immunizations_for_country", draw)
    monkeypatch.setattr("clinosim.modules.immunization.enricher.load_schedule", lambda country: {})
    ctx = _StubCtx()
    ctx.config = _StubConfig(country="US", time_range=("2025-09-08", "2026-09-07"))
    ctx.records = [_mk_record("pt-x", []), _mk_record("pt-x", []), _mk_record("pt-y", [])]
    enrich_immunizations(ctx)

    assert drawn == ["pt-x", "pt-y"]
    first, second, _ = (record.immunizations for record in ctx.records)
    assert first == second != []
    assert first[0] is not second[0]


def test_the_clinic_days_of_a_month_leave_out_the_closed_days() -> None:
    days = _clinic_days(date(2024, 1, 1), date(2024, 1, 10), "JP")
    # 1-3 January (New Year), Sunday the 7th and the holiday on the 8th.
    assert [d.day for d in days] == [4, 5, 6, 9, 10]
