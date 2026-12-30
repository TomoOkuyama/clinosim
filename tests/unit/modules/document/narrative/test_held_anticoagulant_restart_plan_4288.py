"""The Plan of the visit that restarts a held home anticoagulant states the
restart (Issue #4288).

The hold ends on the visit day (``hold_end_date``, outcome ``resumed``) and the
visit's prescription carries the drug, which the patient did not take at the
start of the visit: the Plan says it was held and is resumed on today's
prescription, also after the window in which an earlier encounter's safety
hold is recalled. A later visit no longer mentions the hold.
"""

from __future__ import annotations

from datetime import date

import pytest

from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import build_outpatient_plan
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _ctx as _visit_ctx
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _med

pytestmark = pytest.mark.unit

VISIT_DAY = date(2026, 3, 2)  # the visit date of ``_visit_ctx``


def _plan(lang: str, hold_end_date: date | None, *, prescribed: bool) -> str:
    country = "JP" if lang == "ja" else "US"
    home = [_med("Atorvastatin", "40mg")]
    rx = [*home, _med("Apixaban", "5mg")] if prescribed else list(home)
    ctx = _visit_ctx(country, [{"code": "I48.91"}], meds=home, home=home, rx=rx)
    ctx.patient["held_medications"] = [
        {
            "medication": {"drug_name": "Apixaban", "dose": "5mg", "route": "PO", "frequency": "bid"},
            "hold_date": "2025-08-08",
            "admission_date": "2025-08-04",
            "encounter_id": "E1",
            "reason": "hemorrhagic_stroke",
            "hold_end_date": hold_end_date.isoformat() if hold_end_date else None,
            "outcome": "resumed" if hold_end_date else "",
        }
    ]
    ctx.prior_safety_holds = [
        {
            "drug": "Apixaban",
            "drug_ja": "",
            "reason": "hemorrhagic stroke discharge protocol",
            "reason_ja": "脳出血の退院時プロトコル",
            "hold_date": "2025-08-08",
            "admission_date": "2025-08-04",
            "discharged_on": "2025-08-08",
        }
    ]
    return build_outpatient_plan(TemplateNarrativeGenerator(), ctx)[0]


def test_the_restart_visit_states_the_resumption() -> None:
    plan = _plan("en", VISIT_DAY, prescribed=True)
    assert "Apixaban: held during the admission 2025-08-04 to 2025-08-08" in plan
    assert "resumed on today's prescription" in plan
    assert "hold continued today" not in plan


def test_ja_restart_visit_states_the_resumption() -> None:
    plan = _plan("ja", VISIT_DAY, prescribed=True)
    assert "2025-08-04〜2025-08-08 の入院中に保留" in plan and "本日の処方で再開" in plan


def test_a_visit_after_the_restart_no_longer_mentions_the_hold() -> None:
    assert "Apixaban: held" not in _plan("en", date(2026, 1, 5), prescribed=True)
