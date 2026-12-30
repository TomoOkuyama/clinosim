"""A planned discharge drug withheld for renal function is a documented decision (Issue #4266).

The discharge step doses each item of a drug with an oral discharge band for
the creatinine clearance and leaves off a drug the label contraindicates or does
not recommend at that clearance (Issue #4176: edoxaban below 15 mL/min). A
discharge hold is otherwise logged only for a drug the patient took (Issue
#2992), so an atrial fibrillation patient who had only heparin in hospital left
without the planned edoxaban and without a word on it. The renal withhold is
now logged whether or not the drug was started, under its own rule
(``DISCHARGE_RENAL_WITHHOLD_RULE``), and the discharge summary's hospital course
states it with the reason and what the follow-up decides, in both languages.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.locale.i18n import t
from clinosim.modules._shared import DISCHARGE_RENAL_WITHHOLD_RULE
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative import _hospital_course as hc
from clinosim.modules.document.narrative._safety_skips import progress_note_safety_skips
from clinosim.modules.document.narrative.context import _build_safety_skips
from clinosim.modules.document.narrative.renderers.section_builders.discharge_summary import compose_hospital_course
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.discharge_rx import _log_discharge_hold, build_discharge_rx
from clinosim.types.encounter import OrderResult
from tests.unit.modules.document.narrative.test_hospital_course_3246 import _ctx

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 9, 13, 0)


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """70 kg charted on the encounter: no edoxaban weight reduction."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: 70.0,
    )


def _results(final_creatinine: float) -> list[OrderResult]:
    return [
        OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")
        for at, value in ((ADMISSION + timedelta(hours=1), 0.9), (DISCHARGE - timedelta(days=1), final_creatinine))
    ]


def _discharge(patient, final_creatinine: float, ordered: tuple[str, ...]):
    # An 80-year-old man of 70 kg with a final creatinine of 5.0 mg/dL:
    # (140 - 80) x 70 / (72 x 5.0) = 11.7 mL/min, below the 15 of the label.
    return build_discharge_rx(
        patient,
        "atrial_fibrillation_rvr",
        load_disease_protocol("atrial_fibrillation_rvr"),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        encounter_id="ENC-1",
        country_key="japan",
        discharge_datetime=DISCHARGE,
        ordered_drugs=ordered,
        renal=RenalDoseContext(_results(final_creatinine), "japan"),
    )


def _edoxaban_holds(patient) -> list:
    return [e for e in patient.safety_skip_log if e.event_type == "hold" and drug_key(e.candidate_drug) == "edoxaban"]


def test_a_planned_edoxaban_never_started_is_logged_when_withheld(patient_factory) -> None:
    patient = patient_factory(age=80, sex="M")
    fired_counters.reset()
    rx = _discharge(patient, 5.0, ordered=("Heparin",))
    assert fired_counters.snapshot().get("renal.discharge_dose.withheld_not_taken") == 1
    fired_counters.reset()
    assert not any(drug_key(it["drug_name"]) == "edoxaban" for it in rx.items)
    holds = _edoxaban_holds(patient)
    assert len(holds) == 1, "the withhold of a drug never started is logged"
    hold = holds[0]
    assert hold.verdict.rule_id == DISCHARGE_RENAL_WITHHOLD_RULE
    assert hold.active_conflict == t("order_intent.renal_contraindicated_crcl", "en", crcl="12")
    assert hold.active_conflict_ja == t("order_intent.renal_contraindicated_crcl", "ja", crcl="12")
    assert hold.candidate_drug_ja == "エドキサバン"
    assert (hold.encounter_id, hold.timestamp) == ("ENC-1", DISCHARGE.isoformat())


def test_a_taken_drug_withheld_is_logged_under_the_same_rule(patient_factory) -> None:
    patient = patient_factory(age=80, sex="M")
    fired_counters.reset()
    _discharge(patient, 5.0, ordered=("Edoxaban 60mg PO daily",))
    assert "renal.discharge_dose.withheld_not_taken" not in fired_counters.snapshot()
    fired_counters.reset()
    assert [h.verdict.rule_id for h in _edoxaban_holds(patient)] == [DISCHARGE_RENAL_WITHHOLD_RULE]


def test_no_withhold_no_log(patient_factory) -> None:
    patient = patient_factory(age=80, sex="M")
    rx = _discharge(patient, 1.3, ordered=("Heparin",))
    assert any(drug_key(it["drug_name"]) == "edoxaban" for it in rx.items)
    assert not _edoxaban_holds(patient)


def test_other_discharge_holds_still_name_only_a_drug_taken(patient_factory) -> None:
    """Issue #2992 stays for every other discharge hold: with ``taken``, a drug
    outside it is not logged."""
    patient = patient_factory()
    _log_discharge_hold(patient, "ENC-1", "Metformin", "メトホルミン", "r", "r", DISCHARGE, taken=frozenset())
    assert not patient.safety_skip_log


def _skips(patient) -> list[dict]:
    return _build_safety_skips(patient, SimpleNamespace(encounter_id="ENC-1"))


@pytest.mark.parametrize(
    ("lang", "drug", "reason", "follow_up"),
    [
        ("en", "Edoxaban", "CrCl 12 mL/min", "follow-up"),
        ("ja", "エドキサバン", "CCr 12 mL/分", "外来"),
    ],
)
def test_the_discharge_summary_states_the_withhold(patient_factory, lang, drug, reason, follow_up) -> None:
    patient = patient_factory(age=80, sex="M")
    _discharge(patient, 5.0, ordered=("Heparin",))
    ctx = _ctx(lang, safety_skips=_skips(patient))
    sentence, fact = hc.renal_withheld_sentence(ctx)
    assert fact == "ctx.safety_skips"
    assert drug in sentence and reason in sentence and follow_up in sentence
    assert sentence.count(drug) == 1
    assert not sentence.startswith(("・", "-"))
    if lang == "ja":
        assert "Edoxaban" not in sentence and "follow" not in sentence
    else:
        assert not any("぀" <= ch <= "ヿ" for ch in sentence)
    course, facts = compose_hospital_course(ctx)
    assert sentence in course and "ctx.safety_skips" in facts


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_an_anticoagulant_withhold_names_the_anticoagulation_decision(patient_factory, lang) -> None:
    patient = patient_factory(age=80, sex="M")
    _discharge(patient, 5.0, ordered=("Heparin",))
    sentence, _ = hc.renal_withheld_sentence(_ctx(lang, safety_skips=_skips(patient)))
    assert t("hospital_course.renal_withheld_anticoagulant_follow_up", lang) in sentence


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_without_a_renal_withhold_no_sentence(lang) -> None:
    assert hc.renal_withheld_sentence(_ctx(lang)) == ("", "")
    other = {"considered": "Edoxaban", "event_type": "hold", "rule_id": "discharge-medication-hold"}
    assert hc.renal_withheld_sentence(_ctx(lang, safety_skips=[other])) == ("", "")


def test_the_progress_notes_leave_the_discharge_withhold_to_the_discharge_documents(patient_factory) -> None:
    patient = patient_factory(age=80, sex="M")
    _discharge(patient, 5.0, ordered=("Heparin",))
    assert progress_note_safety_skips(_skips(patient)) == []


@pytest.mark.parametrize(("lang", "other"), [("en", "Apixaban"), ("ja", "アピキサバン")])
def test_an_anticoagulant_still_on_the_prescription_is_named_instead(patient_factory, lang, other) -> None:
    """A stay that leaves on another anticoagulant (a home apixaban) does not
    leave the anticoagulation decision to the follow-up: the sentence names the
    anticoagulant that continues."""
    patient = patient_factory(age=80, sex="M")
    _discharge(patient, 5.0, ordered=("Heparin",))
    ctx = _ctx(lang, safety_skips=_skips(patient), discharge_medications=[{"drug_name": "Apixaban", "dose": "5mg"}])
    sentence, _ = hc.renal_withheld_sentence(ctx)
    assert other in sentence
    assert t("hospital_course.renal_withheld_anticoagulant_follow_up", lang) not in sentence
