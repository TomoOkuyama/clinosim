"""Issue #4316: a renal dose change of a running antibiotic (a stop marker with
the reason ``renal_dose_change`` and the replacement order) is a change of
regimen, not a stop: the progress note of the period in which it was placed
keeps the drug under "Continue", states the new regimen with the clearance it
was decided for, and never lists the drug as stopped."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.modules.document.narrative._medication_plan import drug_stop_status, renal_dose_changes_in_period
from clinosim.modules.document.narrative.renderers._composers import compose_progress_plan_from_state

pytestmark = pytest.mark.unit

ADMITTED = datetime(2026, 4, 2, 14, 0)
CHANGE = datetime(2026, 4, 4, 8, 30)
NAMES = {"en": "Piperacillin/Tazobactam", "ja": "ピペラシリン/タゾバクタム"}


def _dose(order_id: str, when: datetime, dose: str) -> dict:
    return {
        "drug_name": f"Piperacillin/Tazobactam {dose.split()[0]} IV q6h",
        "drug_id": "piperacillin_tazobactam",
        "scheduled_datetime": when.isoformat(),
        "actual_datetime": when.isoformat(),
        "status": "given",
        "order_id": order_id,
        "dose": dose,
        "route": "IV",
    }


def _ctx(lang: str, authored: datetime) -> SimpleNamespace:
    meds = []
    when = datetime(2026, 4, 2, 18, 0)
    while when < CHANGE:
        meds.append(_dose("O-OLD", when, "3.375g Q6H"))
        when += timedelta(hours=6)
    when = datetime(2026, 4, 4, 12, 0)
    while when < datetime(2026, 4, 8):
        meds.append(_dose("O-NEW", when, "2.25g Q6H"))
        when += timedelta(hours=6)
    orders = [
        {"order_id": "O-OLD", "order_type": "medication", "frequency": "Q6H", "single_dose": False},
        {
            "order_id": "ORD-E-STOP-D2-RENAL0-piperaci",
            "order_type": "medication",
            "display_name": "DISCONTINUE: Piperacillin/Tazobactam",
            "ordered_datetime": CHANGE.isoformat(),
            "stops_order_id": "O-OLD",
            "stop_reason": "renal_dose_change",
        },
        {
            "order_id": "O-NEW",
            "order_type": "medication",
            "display_name": "Piperacillin/Tazobactam 2.25g IV q6h",
            "drug_id": "piperacillin_tazobactam",
            "ordered_datetime": CHANGE.isoformat(),
            "prior_order_id": "O-OLD",
            "dose_quantity": 2.25,
            "dose_unit": "g",
            "frequency": "Q6H",
            "single_dose": False,
            "renal_crcl_ml_per_minute": 14.6,
        },
    ]
    return SimpleNamespace(
        target_lang=lang,
        day_index=(authored.date() - ADMITTED.date()).days,
        medications=meds,
        procedures=[],
        orders=orders,
        encounter=SimpleNamespace(admission_datetime=ADMITTED.isoformat()),
        authored_datetime=authored,
    )


def _line(plan: str, marker: str) -> str:
    """The text of the plan sentence that starts with ``marker`` (to its "." or "。")."""
    return re.split(r"\.(?:\s|$)|。", plan.split(marker, 1)[1], maxsplit=1)[0] if marker in plan else ""


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_note_of_the_change_states_the_new_regimen_and_continues_the_drug(lang: str) -> None:
    """Authored at 10:00, before the first dose of the new regimen (12:00):
    the marker is not a stop, and the drug is continued at its new dose."""
    ctx = _ctx(lang, datetime(2026, 4, 4, 10, 0))
    assert drug_stop_status(ctx) == {}
    plan = compose_progress_plan_from_state(ctx)
    continued = _line(plan, "Continue current medications:" if lang == "en" else "薬物療法継続:")
    changed = _line(plan, "Dose changed for renal function:" if lang == "en" else "腎機能に応じた用量変更:")
    assert NAMES[lang] in continued
    # Issue #4341: the continued drug is named by the regimen in force (the
    # replacement), not by the period's first dose of the stopped order.
    regimen = {"en": "Piperacillin/Tazobactam 2.25g IV q6h", "ja": "ピペラシリン/タゾバクタム 2.25g 静注 6時間毎"}
    assert regimen[lang] in continued and "3.375g" not in continued
    expected = {
        "en": "Piperacillin/Tazobactam 2.25g q6h (CrCl 15 mL/min)",
        "ja": "ピペラシリン/タゾバクタム 2.25g 6時間毎 (CCr 15 mL/分)",
    }
    assert expected[lang] in changed
    assert ("Stopped:" if lang == "en" else "中止:") not in plan


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_a_later_note_does_not_repeat_the_change(lang: str) -> None:
    ctx = _ctx(lang, datetime(2026, 4, 5, 10, 0))
    assert renal_dose_changes_in_period(ctx) == []
    assert NAMES[lang] in compose_progress_plan_from_state(ctx)


def test_en_text_has_no_japanese() -> None:
    plan = compose_progress_plan_from_state(_ctx("en", datetime(2026, 4, 4, 10, 0)))
    assert not any("぀" <= ch <= "鿿" for ch in plan)
