"""Issue #4019: the antibiotics the hospital-acquired-infection path orders
(empirical and narrowed regimens of the antibiotic enricher) are dosed for the
Cockcroft-Gault creatinine clearance by the same renal dose rule as the protocol
antibiotics (``clinosim.modules.renal.renal_antibiotic_dose.apply_renal_dose``),
and their administrations follow the adjusted regimen."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.antibiotic import ANTIBIOTIC_LOINC_LOOKUP
from clinosim.modules.antibiotic._narrow_dose_defaults import load_narrow_dose_table, narrow_regimen
from clinosim.modules.antibiotic.engine import load_hai_empirical
from clinosim.modules.antibiotic.enricher import enrich_antibiotic
from clinosim.modules.order.engine import enrich_medication_order, protocol_medication_orders
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, _load_rules
from clinosim.types.encounter import Encounter, Order, OrderResult
from clinosim.types.hai import HAIEvent
from clinosim.types.microbiology import MicrobiologyResult, SusceptibilityResult
from clinosim.types.output import CIFPatientRecord
from clinosim.types.staff import StaffRoster
from tests.unit.modules.renal.test_renal_antibiotic_dose_3638 import place_and_chart

pytestmark = pytest.mark.unit

_ADM = datetime(2026, 3, 28, 15, 0)
_ONSET = "2026-03-31"
_REPORTED = datetime(2026, 4, 2, 10, 0)
_DISCHARGE = datetime(2026, 4, 25, 11, 0)
_AGE, _WEIGHT = 70, 70.0

_DOB = _ADM.date().replace(year=2026 - _AGE)
_PSEUDOMONAS = "52499004"
_S_AUREUS = "3092008"


@pytest.fixture(autouse=True)
def _charted_weight(monkeypatch: pytest.MonkeyPatch) -> None:
    """The weight charted on the encounter is the test patient's weight."""
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: _WEIGHT,
    )


def _creatinine_for(crcl: float) -> float:
    """The serum creatinine (mg/dL) that gives ``crcl`` mL/min for a man of
    ``_AGE`` years and ``_WEIGHT`` kg."""
    return (140 - _AGE) * _WEIGHT / (72 * crcl)


def _creatinine(crcl: float) -> OrderResult:
    return OrderResult(
        result_datetime=_ADM + timedelta(minutes=30),
        performed_by="T",
        lab_name="Creatinine",
        value=_creatinine_for(crcl),
        unit="mg/dL",
        flag="",
    )


def _culture(organism: str, susceptible: str, resistant: tuple[str, ...]) -> MicrobiologyResult:
    sus = [SusceptibilityResult(antibiotic_loinc=ANTIBIOTIC_LOINC_LOOKUP[d], interpretation="R") for d in resistant]
    sus.append(SusceptibilityResult(antibiotic_loinc=ANTIBIOTIC_LOINC_LOOKUP[susceptible], interpretation="S"))
    return MicrobiologyResult(
        encounter_id="E1",
        specimen="blood",
        collected_datetime=datetime(2026, 3, 31, 9, 0),
        reported_datetime=_REPORTED,
        growth=True,
        organism_snomed=organism,
        susceptibilities=sus,
        hai_event_id="h1",
    )


# The HAI culture that makes the antibiotic enricher narrow to each drug (the
# narrow ladder of clabsi), or None for a drug of the empirical regimen.
_NARROWED_TO = {
    "meropenem": (_PSEUDOMONAS, ("cefepime", "piperacillin_tazobactam", "ciprofloxacin")),
    "cefepime": (_PSEUDOMONAS, ()),
    "ciprofloxacin": (_PSEUDOMONAS, ("cefepime", "piperacillin_tazobactam")),
    "cefazolin": (_S_AUREUS, ()),
    "vancomycin": None,
    "piperacillin_tazobactam": None,
}


def _hai_orders(patient_factory, drug: str, crcl: float, country: str) -> tuple[Order, list]:
    """Run the antibiotic enricher on a clabsi stay whose culture narrows to
    ``drug``; return the HAI order of ``drug`` and its administrations."""
    micro = []
    if _NARROWED_TO[drug] is not None:
        organism, resistant = _NARROWED_TO[drug]
        micro = [_culture(organism, drug, resistant)]
    rec = CIFPatientRecord(
        patient=patient_factory(patient_id="P1", age=_AGE, sex="M", date_of_birth=_DOB),
        encounters=[Encounter(encounter_id="E1", admission_datetime=_ADM, discharge_datetime=_DISCHARGE, ward_id="W1")],
        lab_results=[_creatinine(crcl)],
        microbiology=micro,
        extensions={
            "hai": [
                HAIEvent(
                    hai_id="h1",
                    encounter_id="E1",
                    hai_type="clabsi",
                    source_device_id="d1",
                    icd10_code="",
                    snomed_code="",
                    onset_date=_ONSET,
                    organism_snomed=micro[0].organism_snomed if micro else "",
                    culture_specimen_id="",
                )
            ]
        },
    )
    cfg = SimpleNamespace(country=country, snapshot_date=None, time_range=("2026-01-01", "2026-12-31"))
    enrich_antibiotic(SimpleNamespace(config=cfg, master_seed=42, records=[rec], roster=StaffRoster()))
    (order,) = [o for o in rec.orders if o.display_name.lower().startswith(drug[:5]) and o.status.value != "stopped"]
    mars = sorted(
        (m for m in rec.medication_administrations if m.order_id == order.order_id), key=lambda m: m.scheduled_datetime
    )
    return order, mars


def _protocol_order(patient_factory, drug: str, dose: str, crcl: float, country: str) -> Order:
    """The same regimen ordered by a disease protocol, its renal dose decided
    at placement (``order.renal_placement``, Issue #4179) and charted."""
    (order,) = protocol_medication_orders(
        {"drug_id": drug, "dose": dose},
        order_id="ORD-E1-ADM-M01",
        encounter_id="E1",
        patient_id="P1",
        country=country,
        ordered_datetime=_ADM + timedelta(hours=1),
        ordered_by="DR",
    )
    order.display_name = f"{order.display_name} {dose}"
    enrich_medication_order(order)
    patient = patient_factory(patient_id="P1", age=_AGE, sex="M", date_of_birth=_DOB)
    place_and_chart(
        patient,
        [order],
        0,
        _ADM,
        roster=StaffRoster(),
        rng=np.random.default_rng(0),
        renal=RenalDoseContext([_creatinine(crcl)], country),
    )
    return order


def _regimen(order: Order) -> tuple:
    return (order.dose_quantity, order.dose_unit, (order.frequency or "").upper(), order.frequency_per_day)


def test_forced_hai_stay_with_low_clearance_gets_the_banded_meropenem_regimen(patient_factory) -> None:
    # US meropenem label, 10-25 mL/min: one-half the recommended dose every 12 hours.
    order, mars = _hai_orders(patient_factory, "meropenem", 20, "US")
    assert order.renal_crcl_ml_per_minute == pytest.approx(20, abs=0.1)
    assert _regimen(order) == (500.0, "mg", "Q12H", 2)
    assert order.renal_dose_adjusted
    assert {m.dose for m in mars} == {"500mg"}
    gaps = {b.scheduled_datetime - a.scheduled_datetime for a, b in zip(mars, mars[1:])}
    assert gaps == {timedelta(hours=12)}


@pytest.mark.parametrize(
    ("country", "crcl", "regimen", "doses"),
    [
        # US label Table 2, the 1 g column: 30-60 1 g every 24 h; 11-29 500 mg
        # every 24 h; < 11 250 mg every 24 h; the initial dose is the usual dose.
        ("US", 45, (1.0, "g", "DAILY", 1), ["1g", "1g", "1g"]),
        ("US", 20, (500.0, "mg", "DAILY", 1), ["1g", "500mg", "500mg"]),
        ("US", 8, (250.0, "mg", "DAILY", 1), ["1g", "250mg", "250mg"]),
        # JP package insert 7.1, 一般感染症: 30-50 and 10-30 0.5 g every 12 h, < 10 0.5 g every 24 h.
        ("JP", 45, (500.0, "mg", "Q12H", 2), ["500mg", "500mg", "500mg"]),
        ("JP", 8, (500.0, "mg", "DAILY", 1), ["500mg", "500mg", "500mg"]),
    ],
)
def test_hai_cefepime_follows_the_label_bands(patient_factory, country, crcl, regimen, doses) -> None:
    order, mars = _hai_orders(patient_factory, "cefepime", crcl, country)
    assert _regimen(order) == regimen
    assert [m.dose for m in mars[:3]] == doses


def test_hai_cefepime_above_the_bands_is_unchanged(patient_factory) -> None:
    order, mars = _hai_orders(patient_factory, "cefepime", 80, "US")
    assert order.renal_crcl_ml_per_minute == pytest.approx(80, abs=0.1)
    assert not order.renal_dose_adjusted
    assert _regimen(order) == (1.0, "g", "Q8H", 3)
    assert {m.dose for m in mars} == {"1g"}


def test_hai_empirical_vancomycin_keeps_the_first_dose_then_the_table_dose(patient_factory) -> None:
    # US vancomycin table, 50 mL/min: 770 mg per 24 h; the first dose is the written dose.
    order, mars = _hai_orders(patient_factory, "vancomycin", 50, "US")
    assert _regimen(order) == (770.0, "mg", "DAILY", 1)
    assert [m.dose for m in mars[:3]] == ["1g", "770mg", "770mg"]
    assert mars[1].scheduled_datetime - mars[0].scheduled_datetime == timedelta(hours=24)


@pytest.mark.parametrize(
    ("crcl", "regimen", "gap"),
    [
        # US label Table 1, All Indications (except nosocomial pneumonia): 20 to
        # 40 mL/min 2.25 g every 6 hours; less than 20 2.25 g every 8 hours.
        (30, (2.25, "g", "Q6H", 4), timedelta(hours=6)),
        (15, (2.25, "g", "Q8H", 3), timedelta(hours=8)),
    ],
)
def test_hai_piperacillin_tazobactam_3375_follows_the_label_bands_issue_4063(
    patient_factory, crcl, regimen, gap
) -> None:
    order, mars = _hai_orders(patient_factory, "piperacillin_tazobactam", crcl, "US")
    assert order.renal_dose_adjusted
    assert _regimen(order) == regimen
    assert {m.dose for m in mars} == {"2.25g"}
    assert {b.scheduled_datetime - a.scheduled_datetime for a, b in zip(mars, mars[1:])} == {gap}


def test_hai_drug_without_a_rule_is_unchanged(patient_factory) -> None:
    # JP vancomycin: no clearance table in the package insert's dosing sections.
    order, mars = _hai_orders(patient_factory, "vancomycin", 20, "JP")
    assert not order.renal_dose_adjusted
    assert _regimen(order) == (1.0, "g", "Q12H", 2)
    assert {m.dose for m in mars} == {"1g"}


# Same drug, same clearance: the protocol path and the HAI path give the same regimen.
_PAIRS = [
    ("meropenem", "US", 40),
    ("meropenem", "US", 20),
    ("meropenem", "US", 8),
    ("meropenem", "JP", 20),
    ("cefepime", "US", 45),
    ("cefepime", "US", 20),
    ("cefepime", "JP", 45),
    ("cefepime", "JP", 8),
    ("ciprofloxacin", "US", 20),
    ("ciprofloxacin", "JP", 45),
    ("cefazolin", "US", 20),
    ("vancomycin", "US", 50),
    # Issue #4063: the HAI regimen 3.375 g every 6 hours, the label's
    # "All Indications (except nosocomial pneumonia)" column.
    ("piperacillin_tazobactam", "US", 30),
    ("piperacillin_tazobactam", "US", 15),
]


@pytest.mark.parametrize(("drug", "country", "crcl"), _PAIRS)
def test_protocol_and_hai_paths_give_the_same_regimen(patient_factory, drug, country, crcl) -> None:
    hai, _ = _hai_orders(patient_factory, drug, crcl, country)
    dose, frequency = (
        narrow_regimen(drug)
        if _NARROWED_TO[drug] is not None
        else next((d["dose"], d["frequency"]) for d in load_hai_empirical()["clabsi"]["drugs"] if d["drug_key"] == drug)
    )
    protocol = _protocol_order(patient_factory, drug, f"{dose} IV {frequency}", crcl, country)
    assert protocol.renal_dose_adjusted and hai.renal_dose_adjusted
    assert _regimen(hai) == _regimen(protocol)
    assert hai.renal_crcl_ml_per_minute == protocol.renal_crcl_ml_per_minute


def test_hai_drug_bands_are_given_within_a_day() -> None:
    """The HAI administrations are spaced by a per-day count: every renal band
    of a drug the HAI path orders is given at least once a day."""
    hai_drugs = {d["drug_key"] for cfg in load_hai_empirical().values() for d in cfg["drugs"]} | set(
        load_narrow_dose_table()["narrow_dose"]
    )
    for drug in hai_drugs:
        for rule in _load_rules().drugs.get(drug, {}).values():
            bands = [*rule.bands, *(b for column in rule.columns for b in column.bands)]
            assert all(24 % band.interval_hours == 0 for band in bands), drug


def test_cefepime_bands_are_loaded_as_the_labels_state() -> None:
    def bands(country: str) -> list[tuple]:
        rule = _load_rules().drugs["cefepime"][country]
        return [(b.max_crcl, b.dose_mg, b.interval_hours) for b in rule.bands]

    # US label Table 2, the 1 g every 12 hours column; JP package insert 7.1, 一般感染症.
    assert bands("US") == [(10, 250, 24), (29, 500, 24), (60, 1000, 24)]
    assert bands("JP") == [(9, 500, 24), (50, 500, 12)]
    assert _load_rules().drugs["cefepime"]["US"].first_dose_unchanged
    assert not _load_rules().drugs["cefepime"]["JP"].first_dose_unchanged
    assert {c: r.reference_dose_mg for c, r in _load_rules().drugs["cefepime"].items()} == {"US": 1000, "JP": 1000}
