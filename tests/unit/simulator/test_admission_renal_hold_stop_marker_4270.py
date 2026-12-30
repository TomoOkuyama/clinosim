"""Issue #4270: a renal admission hold of a home medication is a typed stop
event, as a disease-protocol admission hold is.

``_generate_home_medication_orders`` withholds a home drug at admission for
the kidneys in two places besides the protocol's ``medication_holds``: the
renal drug list (``drug_safety.renal_list_hold``: an NSAID, metformin,
alendronate) and the oral renal band of the drug's label
(``renal_antibiotic_dosing.yaml`` ``oral_bands``: the Japanese warfarin,
apixaban and edoxaban withholds below 15 mL/min). Both logged the hold but
wrote no stop marker, so the in-effect medication list kept a withheld home
warfarin at full effect for the whole stay (a therapeutic INR for weeks with
no dose). Each now writes the drug's stop marker at the admission time
(reason ``admission_hold``, no order stopped), and warfarin's washout applies
from the admission day, as for a protocol hold.
"""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules.observation.engine import (
    load_medication_effect_washout_days,
    medication_effect_share,
    medications_being_given,
    medications_in_effect,
)
from clinosim.modules.order.stop_marker import (
    STOP_REASON_ADMISSION_HOLD,
    is_complication_hold,
    is_stop_marker,
    is_stop_order_id,
    stopped_drug,
)
from clinosim.modules.physiology.engine import medication_flags_from_context
from clinosim.simulator.medication_pipeline import _generate_home_medication_orders
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMIT = datetime(2026, 6, 18, 9, 0)
# A man aged 60 charted at 70 kg: Cockcroft-Gault clearance 77.8 / creatinine.
_AGE, _KG = 60, 70.0


@pytest.fixture
def home_cr(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """The charted weight (fixed) and the usual creatinine the admission order reads."""
    values = {"cr": 1.0}
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg", lambda *args, **kwargs: _KG
    )
    monkeypatch.setattr("clinosim.modules.physiology.engine.baseline_creatinine", lambda patient: values["cr"])
    return values


def _patient_on_home_drugs(patient_factory, *meds: HomeMedication, icds: tuple[str, ...] = ("N18.4", "I48")):
    p = patient_factory(age=_AGE, sex="M", date_of_birth=date(ADMIT.year - _AGE, 1, 1), chronic_icds=list(icds))
    p.current_medications = list(meds)
    return p


def _orders(patient, country_key: str):
    orders, _ = _generate_home_medication_orders(
        patient,
        "ENC-1",
        ADMIT,
        "PR-1",
        np.random.default_rng(0),
        disease_id="bacterial_pneumonia",
        country_key=country_key,
    )
    return orders


WARFARIN = HomeMedication(drug_name="Warfarin", dose="3mg", route="PO", frequency="daily")
APIXABAN = HomeMedication(drug_name="Apixaban", dose="5mg", route="PO", frequency="bid")
AMLODIPINE = HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily")
LOXOPROFEN = HomeMedication(drug_name="Loxoprofen", dose="60mg", route="PO", frequency="tid")


def _assert_admission_hold_marker(marker, drug: str, patient) -> None:
    assert drug_key(stopped_drug(marker)) == drug
    assert (marker.stop_reason, marker.stops_order_id) == (STOP_REASON_ADMISSION_HOLD, "")
    assert marker.ordered_datetime == ADMIT
    assert is_stop_order_id(marker) and "-STOP-D0-" in marker.order_id
    assert not is_complication_hold(marker)
    assert marker.patient_id == patient.patient_id


@pytest.mark.parametrize("home_med", [WARFARIN, APIXABAN])
def test_an_oral_band_withhold_writes_the_admission_stop_marker(patient_factory, home_cr, home_med) -> None:
    """JP warfarin and apixaban are withheld below 15 mL/min (creatinine 6.0: 13 mL/min)."""
    home_cr["cr"] = 6.0
    patient = _patient_on_home_drugs(patient_factory, home_med, AMLODIPINE)
    orders = _orders(patient, "jp")
    drug = drug_key(home_med.drug_name)
    assert [drug_key(o.display_name) for o in orders if not is_stop_marker(o)] == ["amlodipine"]
    (marker,) = [o for o in orders if is_stop_marker(o)]
    _assert_admission_hold_marker(marker, drug, patient)
    # The hold is still logged for the narrative.
    assert [drug_key(e.candidate_drug) for e in patient.safety_skip_log if e.event_type == "hold"] == [drug]


def test_a_renal_list_hold_writes_the_admission_stop_marker(patient_factory, home_cr) -> None:
    """An NSAID in severe renal impairment (the JP insert names no clearance;
    Issue #4548: 13 mL/min of the usual creatinine 6.0, not the CKD code)."""
    home_cr["cr"] = 6.0
    patient = _patient_on_home_drugs(patient_factory, LOXOPROFEN, AMLODIPINE, icds=("N18.3",))
    orders = _orders(patient, "jp")
    assert [drug_key(o.display_name) for o in orders if not is_stop_marker(o)] == ["amlodipine"]
    (marker,) = [o for o in orders if is_stop_marker(o)]
    _assert_admission_hold_marker(marker, "loxoprofen", patient)


def test_two_renal_holds_get_two_markers_with_distinct_ids(patient_factory, home_cr) -> None:
    home_cr["cr"] = 6.0
    patient = _patient_on_home_drugs(patient_factory, WARFARIN, LOXOPROFEN)
    markers = [o for o in _orders(patient, "jp") if is_stop_marker(o)]
    assert sorted(drug_key(stopped_drug(m)) for m in markers) == ["loxoprofen", "warfarin"]
    assert len({m.order_id for m in markers}) == 2


def test_a_home_drug_the_band_keeps_gets_no_marker(patient_factory, home_cr) -> None:
    """Creatinine 2.0 (39 mL/min): the JP warfarin is ordered at the home dose."""
    home_cr["cr"] = 2.0
    orders = _orders(_patient_on_home_drugs(patient_factory, WARFARIN), "jp")
    assert not any(is_stop_marker(o) for o in orders)
    assert [drug_key(o.display_name) for o in orders] == ["warfarin"]


def test_the_renal_withheld_warfarin_fades_over_its_washout(patient_factory, home_cr) -> None:
    """The withheld warfarin is at full effect on the admission day and falls
    linearly to none at the end of its washout, judged against the general
    range from the day after (the rule of a protocol admission hold)."""
    home_cr["cr"] = 6.0
    patient = _patient_on_home_drugs(patient_factory, WARFARIN, AMLODIPINE)
    orders = _orders(patient, "jp")
    washout = load_medication_effect_washout_days()["warfarin"]
    home = patient.current_medications

    shares = [medication_effect_share("warfarin", home, orders, ADMIT.date(), day) for day in range(washout + 2)]
    assert shares == pytest.approx([1.0 - min(day, washout) / washout for day in range(washout + 2)])

    def in_effect(day: int) -> list[str]:
        return [
            drug_key(str(getattr(m, "drug_name", m))) for m in medications_in_effect(home, orders, ADMIT.date(), day)
        ]

    assert "warfarin" in in_effect(washout - 1)
    assert in_effect(washout) == ["amlodipine"]
    assert "warfarin" not in [
        drug_key(str(getattr(m, "drug_name", m)))
        for m in medications_being_given(medications_in_effect(home, orders, ADMIT.date(), 1))
    ]

    # The physiology reads the same share for the PT-INR.
    flags = medication_flags_from_context(patient, orders, ADMIT.date(), 2)
    assert flags["on_warfarin"] is True
    assert flags["warfarin_effect"] == pytest.approx(1.0 - 2 / washout)
    assert medication_flags_from_context(patient, orders, ADMIT.date(), washout)["warfarin_effect"] == 0.0
