"""The documents state the fate of a home medication a disease protocol holds
at discharge (Issue #4243).

The discharge instructions name the held home medications and say that the
restart is decided at the follow-up visit; the hospital course of the
discharge summary lists them as held, not as stopped; an outpatient visit
states that the hold continues for as long as the patient's record holds the
drug, also after the window in which an earlier encounter's safety hold is
recalled.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from clinosim.locale.i18n import t
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative import _hospital_course as hc
from clinosim.modules.document.narrative.renderers._resolvers import resolve_discharge_instructions
from clinosim.modules.document.narrative.renderers.section_builders.outpatient_soap import build_outpatient_plan
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from clinosim.types.patient import HeldMedication, HomeMedication
from tests.unit.modules.document.narrative.test_hospital_course_3246 import _ctx
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _ctx as _visit_ctx
from tests.unit.modules.document.narrative.test_outpatient_soap_results_3231 import _med

pytestmark = pytest.mark.unit

_JA = re.compile(r"[぀-ヿ一-鿿]")
APIXABAN = HomeMedication(drug_name="Apixaban", dose="5mg", route="PO", frequency="bid")
STATIN = HomeMedication(drug_name="Atorvastatin", dose="40mg", route="PO", frequency="daily")
STATIN_RX = {"drug_name": "Atorvastatin", "dose": "40mg", "route": "PO", "frequency": "daily", "duration_days": 28}
APIXABAN_RX = {"drug_name": "Apixaban", "dose": "5mg", "route": "PO", "frequency": "bid", "duration_days": 28}


def _discharge(lang: str, disease_id: str = "hemorrhagic_stroke", rx: list[dict] | None = None):
    return _ctx(
        lang,
        disease_protocol=load_disease_protocol(disease_id),
        home_medications_at_admission=[APIXABAN, STATIN],
        discharge_medications=[STATIN_RX] if rx is None else rx,
        disposition="home",
    )


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_instructions_name_the_held_home_medication_and_the_follow_up_decision(lang: str) -> None:
    entry = resolve_discharge_instructions(_discharge(lang))["held_home_medications"]
    assert "Apixaban" in entry["en"] and "follow-up visit" in entry["en"] and "{" not in entry["en"]
    assert "アピキサバン" in entry["ja"] and "外来" in entry["ja"] and "{" not in entry["ja"]
    assert not _JA.search(entry["en"])
    assert "Atorvastatin" not in entry["en"]


def test_no_held_instruction_when_the_drug_is_prescribed_or_the_protocol_holds_nothing() -> None:
    assert "held_home_medications" not in resolve_discharge_instructions(_discharge("en", rx=[STATIN_RX, APIXABAN_RX]))
    assert "held_home_medications" not in resolve_discharge_instructions(_discharge("en", "bacterial_pneumonia"))


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_hospital_course_lists_the_held_drug_as_held_not_stopped(lang: str) -> None:
    sentence, _ = hc.medication_changes_sentence(_discharge(lang))
    name = "Apixaban" if lang == "en" else "アピキサバン"
    held = t("hospital_course.med_held", lang, list=name)
    assert held in sentence
    stopped = t("hospital_course.med_stopped", lang, list="")
    assert stopped.strip() not in sentence


def _visit(lang: str, held: list[HeldMedication], prior_hold: bool = True) -> str:
    country = "JP" if lang == "ja" else "US"
    home = [_med("Atorvastatin", "40mg")]
    ctx = _visit_ctx(country, [{"code": "I48.91"}], meds=home, home=home, rx=list(home))
    ctx.patient["held_medications"] = [
        {
            **vars(h),
            "medication": vars(h.medication),
            "hold_date": h.hold_date.isoformat(),
            "hold_end_date": h.hold_end_date.isoformat() if h.hold_end_date else None,
        }
        for h in held
    ]
    if prior_hold:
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


def _held(hold_end_date: date | None = None) -> HeldMedication:
    return HeldMedication(
        medication=APIXABAN,
        hold_date=date(2025, 8, 8),
        encounter_id="E1",
        reason="hemorrhagic_stroke",
        hold_end_date=hold_end_date,
    )


def test_visit_after_the_recall_window_states_the_open_hold() -> None:
    # The visit (2026-03-02) is more than 90 days after the hold (2025-08-08).
    plan = _visit("en", [_held()])
    assert "Apixaban: held during the admission 2025-08-04 to 2025-08-08" in plan
    assert "hold continued today" in plan


def test_ja_visit_after_the_recall_window_states_the_open_hold() -> None:
    plan = _visit("ja", [_held()])
    assert "2025-08-04〜2025-08-08 の入院中に保留" in plan and "本日も保留を継続" in plan


def test_a_hold_that_ended_or_no_record_keeps_the_recall_window() -> None:
    assert "Apixaban" not in _visit("en", [_held(hold_end_date=date(2026, 1, 1))])
    assert "Apixaban" not in _visit("en", [])
