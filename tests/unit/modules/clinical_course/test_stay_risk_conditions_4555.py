"""Complication risk factors the stay's own record decides, and the marginal-preserving rescaling (#4555)."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.complication_risk_conditions import CONTEXT_CONDITIONS, ComplicationContext
from clinosim.modules.clinical_course.engine import (
    RISK_FACTOR_PREDICATES,
    _evaluate_risk_condition,
    evaluate_complications,
)
from clinosim.modules.clinical_course.stay_risk_conditions import (
    STAY_LAB,
    STAY_MEDICATION,
    expected_risk_multiplier,
    load_stay_risk_factors,
    stay_lab_comparison,
)
from clinosim.modules.disease.reference_ids import disease_yaml_path, known_disease_ids
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

T0 = datetime(2025, 1, 1, 8)


def _res(lab: str, value: float, hours: int, flag: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(lab_name=lab, value=value, result_datetime=T0 + timedelta(hours=hours), flag=flag)


def _ev(cond: str, ctx: ComplicationContext | None) -> bool:
    return _evaluate_risk_condition(cond, PhysiologicalState(), PatientProfile(), 3, "moderate", ctx)


def test_every_name_is_registered_as_its_kind_and_not_planned() -> None:
    rf = load_stay_risk_factors()
    for name in rf.labs:
        assert RISK_FACTOR_PREDICATES.resolve(name).kind == STAY_LAB, name
    for name in rf.medications:
        assert RISK_FACTOR_PREDICATES.resolve(name).kind == STAY_MEDICATION, name
    assert not (set(rf.labs) | set(rf.medications)) & CONTEXT_CONDITIONS


def test_lab_reading_latest_first_and_missing() -> None:
    ctx = ComplicationContext(lab_results=[_res("BUN", 90, 0), _res("BUN", 40, 24)])
    assert not _ev("bun > 80", ctx)  # latest result 40
    assert _ev("bun > 80", ComplicationContext(lab_results=[_res("BUN", 40, 0), _res("BUN", 90, 24)]))
    bili = ComplicationContext(lab_results=[_res("T_Bil", 2.0, 24), _res("T_Bil", 0.8, 48)])
    assert _ev("elevated_bilirubin_at_admission", bili) and not _ev("elevated_bilirubin", bili)
    later = ComplicationContext(lab_results=[_res("T_Bil", 0.8, 0), _res("T_Bil", 2.0, 24)])
    assert not _ev("elevated_bilirubin_at_admission", later) and _ev("elevated_bilirubin", later)
    assert not _ev("bun > 80", ComplicationContext())  # never resulted: not recorded
    assert not _ev("bun > 80", None)


def test_lab_limits_and_two_sided_condition() -> None:
    assert _ev("bun > 80", ComplicationContext(lab_results=[_res("BUN", 81, 0)]))
    assert not _ev("bun > 80", ComplicationContext(lab_results=[_res("BUN", 80, 0)]))
    assert _ev("potassium_derangement", ComplicationContext(lab_results=[_res("K", 6.2, 0)]))
    assert _ev("potassium_derangement", ComplicationContext(lab_results=[_res("K", 2.9, 0)]))
    assert not _ev("potassium_derangement", ComplicationContext(lab_results=[_res("K", 4.5, 0)]))
    assert _ev("hypercapnia", ComplicationContext(lab_results=[_res("pCO2", 46, 0)]))
    assert _ev("inr > 2.5", ComplicationContext(lab_results=[_res("PT_INR", 2.6, 0)]))
    assert not _ev("inr > 2.5", ComplicationContext(lab_results=[_res("PT_INR", 2.4, 0)]))


def test_a_hemolyzed_specimen_is_not_read() -> None:
    ctx = ComplicationContext(lab_results=[_res("K", 4.5, 0), _res("K", 8.5, 24, flag="H*")])
    assert not _ev("potassium_derangement", ctx)


def test_medication_conditions() -> None:
    dapt = {"ASPIRIN", "TICAGRELOR"}
    assert not _ev("triple_therapy", ComplicationContext(medications=dapt, home_medications=set()))
    assert _ev("triple_therapy", ComplicationContext(medications=dapt, home_medications={"APIXABAN"}))
    assert not _ev(
        "triple_therapy", ComplicationContext(medications=dapt | {"HEPARIN"})
    )  # a parenteral anticoagulant is not oral
    assert _ev("concurrent_antiplatelet", ComplicationContext(medications={"ASPIRIN"}, home_medications={"APIXABAN"}))
    assert not _ev("concurrent_antiplatelet", ComplicationContext(medications={"ASPIRIN"}))
    assert _ev("no_ppi", ComplicationContext(medications={"ASPIRIN"}))
    assert not _ev("no_ppi", ComplicationContext(medications={"ASPIRIN"}, home_medications={"PANTOPRAZOLE"}))
    assert _ev("thrombolysis_given", ComplicationContext(medications={"ALTEPLASE"}))
    assert not _ev("thrombolysis_given", ComplicationContext(medications={"HEPARIN"}))
    assert _ev("concurrent_beta_blocker_and_ccb", ComplicationContext(home_medications={"METOPROLOL", "DILTIAZEM"}))
    assert not _ev("no_ppi", None)


def _probability(comp: dict, ctx: ComplicationContext, expected: dict[str, float] | None) -> float:
    """The draw probability of ``comp``, found by bisection on a uniform draw (the draw fires when u < p)."""

    class Rng:
        def __init__(self, u: float) -> None:
            self.u = u

        def random(self) -> float:
            return self.u

    def fires(u: float) -> bool:
        out = evaluate_complications(
            3, PhysiologicalState(), PatientProfile(), [comp], set(), Rng(u), context=ctx, expected_multiplier=expected
        )
        return bool(out)

    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fires(mid) else (lo, mid)
    return lo


def test_rescaling_keeps_the_cohort_rate_and_raises_the_stay_with_the_factor() -> None:
    comp = {
        "name": "x",
        "onset_day_range": [0, 9],
        "probability_per_day": 0.02,
        "risk_factors": [{"condition": "no_ppi", "multiplier": 3.0}],
    }
    with_factor, without = ComplicationContext(), ComplicationContext(home_medications={"PANTOPRAZOLE"})
    share = 0.25  # share of the cohort without a PPI
    expected = {"x": 1 + share * (3.0 - 1)}
    p_with = _probability(comp, with_factor, expected)
    p_without = _probability(comp, without, expected)
    assert p_with == pytest.approx(0.02 * 3.0 / 1.5, abs=1e-9)
    assert p_without == pytest.approx(0.02 / 1.5, abs=1e-9)
    assert p_with / p_without == pytest.approx(3.0)
    assert share * p_with + (1 - share) * p_without == pytest.approx(0.02, abs=1e-9)
    assert _probability(comp, with_factor, None) == pytest.approx(0.06, abs=1e-9)  # no table: authored multiplier only
    # a complication without a stay-decided factor (a forced one carries none) is not rescaled
    forced = {**comp, "probability_per_day": 1.0, "risk_factors": []}
    assert _probability(forced, with_factor, expected) == pytest.approx(1.0, abs=1e-9)


def test_expectation_table_names_only_known_complications_with_stay_names() -> None:
    from clinosim.modules.clinical_course.stay_risk_conditions import _load_expectation

    rf = load_stay_risk_factors()
    names = set(rf.labs) | set(rf.medications)
    for disease, table in _load_expectation().expected_multiplier.items():
        assert disease in known_disease_ids()
        comps = {c["name"]: c for c in (load_data_yaml(disease_yaml_path(disease)).get("complications") or [])}
        for comp, factor in table.items():
            conditions = [rf["condition"] for rf in comps[comp]["risk_factors"]]
            assert factor >= 1.0 and any(c in names or stay_lab_comparison(c) is not None for c in conditions), (
                disease,
                comp,
            )
    assert expected_risk_multiplier("no_such_disease") == {}
