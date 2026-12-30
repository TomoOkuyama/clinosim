"""Issue #5262: a discharge prescription (and an outpatient renewal) leaves co-trimoxazole
off while the last potassium is at or above the ``potassium_raising_hold`` level of
``hyperkalemia_response.yaml`` — trimethoprim blocks the epithelial sodium channel and
raises potassium. The level is below the treatment threshold, so a potassium of 5.9
(the case of the issue) holds co-trimoxazole but not an ACE inhibitor or ARB."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_classes, drug_key
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.drug_safety.hyperkalemia import (
    holds_outpatient_renewal,
    holds_potassium_raising,
    load_hyperkalemia_rules,
)
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 12, 13, 30)
TMP_SMX = "trimethoprim_sulfamethoxazole"


def _k(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, lab_name="K", value=value, unit="mmol/L", flag="")


def _prescribed(patient, potassium: float | None) -> set[str]:
    results = [] if potassium is None else [_k(potassium, DISCHARGE - timedelta(hours=3))]
    rx = build_discharge_rx(
        patient,
        "cellulitis",
        load_disease_protocol("cellulitis"),
        "PR-1",
        ADMISSION,
        np.random.default_rng(0),
        country_key="us",
        renal=RenalDoseContext(results, "us"),
        discharge_datetime=DISCHARGE,
    )
    return {drug_key(it["drug_name"]) for it in rx.items}


def test_the_rule_reads_the_yaml_level_and_classes() -> None:
    level = load_hyperkalemia_rules().potassium_raising_hold.hold_at_or_above_mmol_l
    assert level < load_hyperkalemia_rules().treat_threshold_mmol_l
    assert "trimethoprim" in drug_classes("Sulfamethoxazole / Trimethoprim")
    assert holds_potassium_raising("Sulfamethoxazole / Trimethoprim DS BID")
    assert not holds_potassium_raising("Cephalexin")
    assert holds_outpatient_renewal("Sulfamethoxazole / Trimethoprim", level)
    assert not holds_outpatient_renewal("Sulfamethoxazole / Trimethoprim", level - 0.1)
    assert not holds_outpatient_renewal("Sulfamethoxazole / Trimethoprim", None)
    assert not holds_outpatient_renewal("Cephalexin", level + 2)


def test_the_lower_level_does_not_hold_the_treatment_threshold_classes() -> None:
    level = load_hyperkalemia_rules().potassium_raising_hold.hold_at_or_above_mmol_l
    assert not holds_outpatient_renewal("Candesartan", level)
    assert holds_outpatient_renewal("Candesartan", load_hyperkalemia_rules().treat_threshold_mmol_l)


def test_a_high_last_potassium_leaves_co_trimoxazole_off_the_discharge_prescription(patient_factory) -> None:
    assert TMP_SMX in _prescribed(patient_factory(age=83, chronic_icds=["N18.3"]), 4.8)
    fired_counters.reset()
    patient = patient_factory(age=83, chronic_icds=["N18.3"])
    prescribed = _prescribed(patient, 5.9)
    assert TMP_SMX not in prescribed
    assert "cephalexin" in prescribed
    # The drug was never taken, so there is no held home medication to chart; the hold is counted.
    assert fired_counters.snapshot().get("discharge.hold.potassium") == 1
    assert patient.visit_ledger.last_potassium is not None


def test_no_potassium_changes_nothing(patient_factory) -> None:
    assert TMP_SMX in _prescribed(patient_factory(age=83, chronic_icds=["N18.3"]), None)
