"""A discharge prescription carries one oral anticoagulant (Issue #4284).

A Japanese atrial fibrillation patient who takes apixaban at home left hospital
with apixaban and the protocol's edoxaban: the discharge reconciliation knew no
rule for two DOACs (``doac-plus-vka`` only), so two agents of the class both
passed. The drug-safety rule ``doac-plus-doac`` now pairs two DOACs, the
discharge prescription reconciles it, and the rule is one whose reconciliation
keeps the agent the patient takes (``discharge_reconciliation_keeps_taken``):
the home DOAC continues, the protocol's DOAC is not prescribed, and the decision
is logged whether or not the protocol's drug was given
(``DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE``) and stated by the discharge
summary's hospital course.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.codes.drugs import drug_classes, drug_key
from clinosim.modules import drug_safety
from clinosim.modules._shared import DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative import _hospital_course as hc
from clinosim.modules.document.narrative._safety_skips import progress_note_safety_skips
from clinosim.modules.document.narrative.context import _build_safety_skips
from clinosim.modules.document.narrative.renderers.section_builders.discharge_summary import compose_hospital_course
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.complication_discharge import ComplicationDischargeEffects
from tests.unit.modules.document.narrative.test_hospital_course_3246 import _ctx

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 9, 13, 0)
_ORAL = {"anticoagulant.doac", "anticoagulant.vka"}


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: 70.0,
    )


def _oral_anticoagulants(items: list[dict]) -> list[str]:
    return [it["drug_name"] for it in items if _ORAL & set(drug_classes(str(it["drug_name"])))]


def _discharge(patient, country_key: str, disease_id: str = "atrial_fibrillation_rvr", ordered=()):
    return build_discharge_rx(
        patient,
        disease_id,
        load_disease_protocol(disease_id),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        encounter_id="ENC-1",
        country_key=country_key,
        discharge_datetime=DISCHARGE,
        ordered_drugs=ordered,
    )


def _kept_holds(patient) -> list:
    return [e for e in patient.safety_skip_log if e.verdict.rule_id == DISCHARGE_HOME_ANTICOAGULANT_KEPT_RULE]


def test_two_doacs_are_a_reconciled_pair() -> None:
    verdicts = drug_safety.check_candidate_against_active("Edoxaban", ["Apixaban"])
    assert "doac-plus-doac" in {v.rule_id for v in verdicts}
    assert "doac-plus-doac" in drug_safety.discharge_reconciliation_rules()
    assert "doac-plus-doac" in drug_safety.discharge_reconciliation_keeps_taken()
    [verdict] = [v for v in verdicts if v.rule_id == "doac-plus-doac"]
    assert drug_safety.reconciliation_keeps_taken(verdict)
    assert not drug_safety.reconciliation_keeps_taken(
        drug_safety.check_candidate_against_active("Candesartan", ["Lisinopril"])[0]
    )


def test_the_home_doac_stays_and_the_protocol_doac_is_not_prescribed(patient_factory) -> None:
    """The issue's case: home apixaban, the Japanese protocol's edoxaban."""
    patient = patient_factory(age=88, sex="M", current_meds=["Apixaban"], chronic_icds=["I48.91"])
    rx = _discharge(patient, "japan", ordered=("Apixaban",))
    assert _oral_anticoagulants(rx.items) == ["Apixaban"]
    [hold] = _kept_holds(patient)
    assert drug_key(hold.candidate_drug) == "edoxaban", "logged although edoxaban was never given"
    assert hold.candidate_drug_ja == "エドキサバン"
    assert hold.event_type == "hold"
    assert (hold.encounter_id, hold.timestamp) == ("ENC-1", DISCHARGE.isoformat())
    assert hold.verdict.rationale_en and hold.verdict.rationale_ja


def test_a_us_home_doac_other_than_the_protocols_stays(patient_factory) -> None:
    patient = patient_factory(age=75, sex="F", current_meds=["Rivaroxaban"], chronic_icds=["I48.91"])
    rx = _discharge(patient, "us")
    assert _oral_anticoagulants(rx.items) == ["Rivaroxaban"]
    assert [drug_key(h.candidate_drug) for h in _kept_holds(patient)] == ["apixaban"]


def test_a_later_doac_is_dropped_beside_the_home_one(patient_factory) -> None:
    """A DOAC added after the home medications (here a complication's
    anticoagulant) yields to the home DOAC too, and the decision is logged."""
    patient = patient_factory(age=75, sex="F", current_meds=["Apixaban"], chronic_icds=["I48.91"])
    rx = build_discharge_rx(
        patient,
        "atrial_fibrillation_rvr",
        load_disease_protocol("atrial_fibrillation_rvr"),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        encounter_id="ENC-1",
        country_key="us",
        discharge_datetime=DISCHARGE,
        complication_effects=ComplicationDischargeEffects(
            extra_specs=({"drug_id": "rivaroxaban", "dose": "20mg PO daily", "route": "PO"},)
        ),
    )
    assert _oral_anticoagulants(rx.items) == ["Apixaban"]
    assert [drug_key(h.candidate_drug) for h in _kept_holds(patient)] == ["rivaroxaban"]


def test_without_a_home_anticoagulant_the_protocol_doac_is_prescribed(patient_factory) -> None:
    patient = patient_factory(age=75, sex="F")
    rx = _discharge(patient, "japan")
    assert _oral_anticoagulants(rx.items) == ["Edoxaban"]
    assert not _kept_holds(patient)


def test_the_same_doac_at_home_and_in_the_protocol_is_one_item(patient_factory) -> None:
    patient = patient_factory(age=75, sex="F", current_meds=["Apixaban"], chronic_icds=["I48.91"])
    rx = _discharge(patient, "us")
    assert _oral_anticoagulants(rx.items) == ["Apixaban"]
    assert not _kept_holds(patient)


def test_a_home_warfarin_keeps_the_doac_vka_switch(patient_factory) -> None:
    """``doac-plus-vka`` is not a keeps-taken rule: the protocol's DOAC replaces
    the home warfarin as before (the switch its rationale states, Issue #2713)."""
    patient = patient_factory(age=75, sex="F", current_meds=["Warfarin"], chronic_icds=["I48.91"])
    rx = _discharge(patient, "japan", ordered=("Warfarin",))
    assert _oral_anticoagulants(rx.items) == ["Edoxaban"]
    assert not _kept_holds(patient)


def _skips(patient) -> list[dict]:
    return _build_safety_skips(patient, SimpleNamespace(encounter_id="ENC-1"))


@pytest.mark.parametrize(
    ("lang", "planned", "home"),
    [("en", "Edoxaban", "Apixaban"), ("ja", "エドキサバン", "アピキサバン")],
)
def test_the_discharge_summary_states_the_decision(patient_factory, lang, planned, home) -> None:
    patient = patient_factory(age=88, sex="M", current_meds=["Apixaban"], chronic_icds=["I48.91"])
    rx = _discharge(patient, "japan", ordered=("Apixaban",))
    ctx = _ctx(lang, safety_skips=_skips(patient), discharge_medications=rx.items)
    sentence, fact = hc.home_anticoagulant_kept_sentence(ctx)
    assert fact == "ctx.safety_skips"
    assert planned in sentence and home in sentence
    assert sentence.count(planned) == 1
    if lang == "ja":
        assert not any(ch.isascii() and ch.isalpha() for ch in sentence)
    else:
        assert not any("぀" <= ch <= "ヿ" for ch in sentence)
    course, facts = compose_hospital_course(ctx)
    assert sentence in course and "ctx.safety_skips" in facts


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_without_the_decision_no_sentence(lang) -> None:
    assert hc.home_anticoagulant_kept_sentence(_ctx(lang)) == ("", "")
    other = {"considered": "Edoxaban", "event_type": "hold", "rule_id": "discharge-medication-hold"}
    assert hc.home_anticoagulant_kept_sentence(_ctx(lang, safety_skips=[other])) == ("", "")


def test_the_progress_notes_leave_the_decision_to_the_discharge_documents(patient_factory) -> None:
    patient = patient_factory(age=88, sex="M", current_meds=["Apixaban"], chronic_icds=["I48.91"])
    _discharge(patient, "japan", ordered=("Apixaban",))
    assert _kept_holds(patient)
    assert progress_note_safety_skips(_skips(patient)) == []
