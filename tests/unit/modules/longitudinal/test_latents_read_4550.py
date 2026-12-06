"""Encounters read the BMI, SBP and LDL latents of their year, and HbA1c
responds to a diabetes treatment escalation (Issue #4550)."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
import pytest

from clinosim.locale.loader import load_demographics
from clinosim.modules.longitudinal.engine import _apply_pattern, latent_at
from clinosim.modules.longitudinal.loader import load_attribute_specs
from clinosim.modules.longitudinal.snapshot import YearSnapshot
from clinosim.modules.patient.activator import activate_patient
from clinosim.modules.physiology.engine import lipid_panel, patient_lipid_panel
from clinosim.types.population import PersonRecord

pytestmark = pytest.mark.unit

_DEMO = load_demographics("US")


def _person(chronic, history):
    return PersonRecord(
        person_id="P1",
        household_id="H1",
        age=60,
        sex="M",
        date_of_birth=date(1964, 1, 1),
        chronic_conditions=list(chronic),
        bmi=27.0,
        longitudinal_history=history,
    )


def test_latent_at_reads_the_year_and_the_first_snapshot_before_it():
    person = _person([], [YearSnapshot(year=2024, continuous={"bmi": 27.0}), YearSnapshot(2025, {"bmi": 29.0})])
    assert latent_at(person, 2025, "bmi") == 29.0
    assert latent_at(person, datetime(2024, 6, 1), "bmi") == 27.0
    assert latent_at(person, 2023, "bmi") == 27.0  # before the base year: the first snapshot
    assert latent_at(person, 2026, "bmi") is None
    assert latent_at(person, 2025, "sbp") is None


def test_encounter_bmi_and_weight_follow_the_bmi_latent_of_the_year():
    history = [YearSnapshot(year=2024, continuous={"bmi": 27.0}), YearSnapshot(year=2025, continuous={"bmi": 30.0})]
    y1 = activate_patient(_person([], history), np.random.default_rng(3), _DEMO, as_of_year=2024)
    y2 = activate_patient(_person([], history), np.random.default_rng(3), _DEMO, as_of_year=2025)
    assert (y1.bmi, y2.bmi) == (27.0, 30.0)
    assert y2.weight_kg > y1.weight_kg


def test_bmi_chain_not_seeded_from_layer1_is_not_read():
    # A person who came of age mid-simulation: the first snapshot has no BMI.
    history = [YearSnapshot(year=2024), YearSnapshot(year=2025, continuous={"bmi": 35.0})]
    p = activate_patient(_person([], history), np.random.default_rng(3), _DEMO, as_of_year=2025)
    assert p.bmi == 27.0


def test_baseline_sbp_centres_on_the_sbp_latent_without_the_hypertension_lift():
    def sbp(latent):
        history = [YearSnapshot(year=2024, continuous={"bmi": 27.0, "sbp": latent})]
        p = activate_patient(_person(["I10"], history), np.random.default_rng(5), _DEMO, as_of_year=2024)
        return p.baseline_vitals.systolic_bp

    low, high = sbp(120.0), sbp(170.0)
    assert abs((high - low) - 50) <= 1  # same draw, centre moved by the latent
    assert abs(sbp(150.0) - 150) <= 40  # no stage lift added on top (draw SD 10)


def test_ldl_lab_reads_the_untreated_ldl_latent_before_the_statin():
    untreated = lipid_panel("M", False, True, 0.0, 200.0)
    assert untreated["LDL"] == pytest.approx(200.0)
    assert untreated["TC"] == pytest.approx(200.0 + untreated["HDL"] + untreated["TG"] / 5)
    treated = lipid_panel("M", False, True, 0.4, 200.0)
    assert treated["LDL"] == pytest.approx(120.0)
    # A patient without dyslipidemia keeps the formula's lipid state.
    assert lipid_panel("M", False, False, 0.0, 200.0) == lipid_panel("M", False, False, 0.0)


def test_health_checkup_panel_reads_the_ldl_latent_of_its_year(patient_factory):
    patient = patient_factory(chronic_icds=["E78.5"])
    patient.longitudinal_history = [YearSnapshot(2024, {"ldl": 150.0}), YearSnapshot(2025, {"ldl": 190.0})]
    assert patient_lipid_panel(patient, date(2025, 3, 1))["LDL"] > patient_lipid_panel(patient, date(2024, 3, 1))["LDL"]


@pytest.mark.parametrize(("marker", "delta"), [("dm_escalate_sglt2i_e11", -0.6), ("dm_escalate_insulin_e11", -0.5)])
def test_escalated_diabetic_hba1c_falls_by_the_label_effect_the_next_year(marker, delta):
    spec = load_attribute_specs()["hba1c"]

    def next_year(prev_additions, earlier=()):
        history = [*earlier, YearSnapshot(year=2024, continuous={"hba1c": 9.5}, med_additions=list(prev_additions))]
        person = _person(["E11.9"], history)
        snap = YearSnapshot(year=2025)
        _apply_pattern(spec, snap, np.random.default_rng(11), prev_snapshot=history[-1], person=person, country="US")
        return snap.continuous["hba1c"]

    assert next_year([marker]) - next_year([]) == pytest.approx(delta)
    # Fired the year before: the target stays shifted, the step is not repeated.
    earlier = [YearSnapshot(year=2023, continuous={"hba1c": 9.8}, med_additions=[marker])]
    phi = spec.body.phi
    assert next_year([], earlier) - next_year([]) == pytest.approx((1 - phi) * delta)
