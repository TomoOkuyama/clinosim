"""Issue #5083: a drug the patient's pregnancy rules out is not ordered.

An NSAID from 20 weeks of pregnancy (FDA drug safety communication, 15 October
2020), an ACE inhibitor / ARB and warfarin at any week are dropped on every
order path (ED treatment and take-home, inpatient orders, discharge, renewal);
the pain-relief substitute is acetaminophen. A patient who is not pregnant, not
yet at the week, or after delivery keeps the drug.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import numpy as np
import pytest
import yaml

from clinosim.codes.hl7_encounter import DischargeDisposition
from clinosim.modules import drug_safety
from clinosim.modules.encounter.protocol import load_encounter_condition
from clinosim.simulator.emergency import _ed_discharge_prescription
from clinosim.simulator.medication_pipeline import apply_drug_safety_gate_to_orders
from clinosim.types.encounter import Encounter, EncounterType, Order, OrderStatus, OrderType
from clinosim.types.patient import HomeMedication, PatientProfile, TemporalStatePeriod

pytestmark = pytest.mark.unit

_LMP = date(2025, 3, 1)
_AT_TERM = datetime(2025, 3, 1) + timedelta(weeks=40, days=2)
_WEEK_10 = datetime(2025, 3, 1) + timedelta(weeks=10)


@pytest.fixture
def make_patient(patient_factory):
    """A 27-year-old woman, pregnant from ``_LMP`` unless ``pregnant`` is False."""

    def build(pregnant: bool = True, delivered_on: date | None = None) -> PatientProfile:
        return _pregnancy(patient_factory(patient_id="PT-1", age=27, sex="F"), pregnant, delivered_on)

    return build


def _pregnancy(p: PatientProfile, pregnant: bool, delivered_on: date | None) -> PatientProfile:
    if pregnant:
        p.state_periods = [
            TemporalStatePeriod(
                state_type="pregnancy",
                start_date=_LMP,
                end_date=delivered_on,
                metadata={"lmp": _LMP, "edd": _LMP + timedelta(days=280)},
            )
        ]
    return p


def test_gestational_weeks_counts_from_the_last_menstrual_period(make_patient) -> None:
    p = make_patient()
    assert drug_safety.gestational_weeks(p.state_periods, _AT_TERM) == 40
    assert drug_safety.gestational_weeks(p.state_periods, datetime(2025, 2, 1)) is None
    assert drug_safety.gestational_weeks(make_patient(False).state_periods, _AT_TERM) is None
    over = make_patient(delivered_on=date(2025, 12, 1))
    assert drug_safety.gestational_weeks(over.state_periods, datetime(2025, 12, 2)) is None


@pytest.mark.parametrize(
    "drug", ["Ibuprofen 400mg", "Naproxen", "Diclofenac", "Ketorolac 30mg", "Celecoxib", "Loxoprofen"]
)
def test_nsaids_are_ruled_out_from_week_20(drug: str) -> None:
    assert drug_safety.check_candidate_against_pregnancy(drug, 20)
    assert drug_safety.check_candidate_against_pregnancy(drug, 40)
    assert not drug_safety.check_candidate_against_pregnancy(drug, 19)
    assert not drug_safety.check_candidate_against_pregnancy(drug, None)


def test_low_dose_antiplatelet_aspirin_and_acetaminophen_are_not_ruled_out() -> None:
    assert not drug_safety.check_candidate_against_pregnancy("Aspirin 81mg", 35)
    assert not drug_safety.check_candidate_against_pregnancy("Acetaminophen 500mg", 35)


@pytest.mark.parametrize("drug", ["Lisinopril", "Losartan", "Enalapril", "Candesartan", "Warfarin"])
def test_raas_blockers_and_warfarin_are_ruled_out_at_every_week(drug: str) -> None:
    assert drug_safety.check_candidate_against_pregnancy(drug, 0)
    assert drug_safety.check_candidate_against_pregnancy(drug, 12)


def _take_home(patient: PatientProfile, seed: int = 0) -> list[str]:
    enc = Encounter(encounter_id="ENC-1", patient_id=patient.patient_id)
    enc.encounter_type = EncounterType.EMERGENCY
    enc.admission_datetime = _AT_TERM
    enc.discharge_datetime = _AT_TERM + timedelta(hours=3)
    enc.discharge_disposition = DischargeDisposition.HOME
    rx = _ed_discharge_prescription(
        load_encounter_condition("ankle_sprain"),
        patient,
        enc,
        ["S93.409A"],
        "US",
        "ankle_sprain",
        np.random.default_rng(seed),
    )
    return [str(i["drug_name"]) for i in (rx.items if rx else [])]


def test_pregnant_ankle_sprain_visit_has_no_take_home_nsaid_and_gets_acetaminophen(make_patient) -> None:
    patient = make_patient()
    for seed in range(30):
        items = _take_home(patient, seed)
        assert "Ibuprofen" not in items, seed
    assert any("Acetaminophen" in _take_home(patient, s) for s in range(30))
    entries = [e for e in patient.safety_skip_log if e.verdict.rule_id == "pregnancy-nsaid-20-weeks"]
    assert entries and all(e.substituted_with == "Acetaminophen" for e in entries)


def test_non_pregnant_patient_keeps_the_take_home_ibuprofen(make_patient) -> None:
    assert any("Ibuprofen" in _take_home(make_patient(False), s) for s in range(30))
    assert any("Ibuprofen" in _take_home(make_patient(delivered_on=date(2025, 12, 1)), s) for s in range(30))


def _order(i: int, drug: str, when: datetime) -> Order:
    return Order(
        order_id=f"ORD-{i}",
        encounter_id="ENC-1",
        patient_id="PT-1",
        order_type=OrderType.MEDICATION,
        order_code="",
        display_name=drug,
        urgency="routine",
        clinical_intent="test",
        ordered_datetime=when,
        ordered_by="DR-1",
        status=OrderStatus.PLACED,
    )


def _gate(patient: PatientProfile, when: datetime, *drugs: str) -> list[str]:
    out = apply_drug_safety_gate_to_orders(
        [_order(i, d, when) for i, d in enumerate(drugs)],
        patient=patient,
        encounter_id="ENC-1",
        ordered_datetime=when,
        country="US",
    )
    return [str(o.display_name) for o in out]


def test_inpatient_gate_swaps_the_nsaid_for_acetaminophen_only_while_pregnant_at_term(make_patient) -> None:
    assert _gate(make_patient(), _AT_TERM, "Ibuprofen 400mg") == ["Acetaminophen"]
    assert _gate(make_patient(), _WEEK_10, "Ibuprofen 400mg") == ["Ibuprofen 400mg"]
    assert _gate(make_patient(False), _AT_TERM, "Ibuprofen 400mg") == ["Ibuprofen 400mg"]


def test_home_medication_continuation_is_gated_by_the_pregnancy(make_patient) -> None:
    p = make_patient()
    p.current_medications = [HomeMedication(drug_name="Lisinopril", drug_name_ja="", dose="10mg", frequency="daily")]
    assert _gate(p, _WEEK_10, "Lisinopril") == []
    q = make_patient(False)
    q.current_medications = list(p.current_medications)
    assert _gate(q, _WEEK_10, "Lisinopril") == ["Lisinopril"]


def test_no_protocol_entry_of_a_ruled_out_class_is_marked_pregnancy_safe() -> None:
    from pathlib import Path

    import clinosim.modules.disease as disease_pkg

    rules = drug_safety.engine._load_pregnancy_rules()  # noqa: SLF001
    root = Path(disease_pkg.__file__).parent / "reference_data"

    def blocked(name: str) -> bool:
        cl = set(drug_safety.resolve_classes(name))
        return any(set(r["drug_classes"]) & cl and not cl & set(r.get("exclude_classes") or ()) for r in rules)

    def walk(node: object, where: str) -> list[str]:
        bad: list[str] = []
        if isinstance(node, dict):
            name = node.get("drug_id") or node.get("drug_name")
            if isinstance(name, str) and blocked(name) and node.get("pregnancy_safe") is not False:
                bad.append(f"{where}: {name}")
            for k, v in node.items():
                bad += walk(v, f"{where}/{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                bad += walk(v, f"{where}[{i}]")
        return bad

    offenders = [b for f in sorted(root.glob("*.yaml")) for b in walk(yaml.safe_load(f.read_text()), f.name)]
    assert not offenders, offenders
