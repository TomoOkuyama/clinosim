"""A home medication dropped for renal function has a logged hold (Issue #4241).

The discharge prescription leaves a home medication off when the patient's
value at discharge (eGFR or clearance of the latest creatinine, Issue #4548) is
at or below the drug's label limit. Like every other reason an
item is left off, the drop is logged as a hold with its reason, so the
safety-skip log, the discharge documents and the prescription agree.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.locale.i18n import t
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 12, 13, 30)


def _build(patient, disease_id: str, country_key: str, creatinine: float) -> tuple[set[str], int]:
    result = OrderResult(result_datetime=DISCHARGE, lab_name="Creatinine", value=creatinine)
    fired_counters.reset()
    try:
        rx = build_discharge_rx(
            patient,
            disease_id,
            load_disease_protocol(disease_id),
            "PR-1",
            ADMISSION,
            np.random.default_rng(0),
            country_key=country_key,
            renal=RenalDoseContext([result], country_key),
            aki_active=False,
            discharge_datetime=DISCHARGE,
        )
        fired = fired_counters.snapshot().get("discharge.hold.renal", 0)
    finally:
        fired_counters.reset()
    return {drug_key(it["drug_name"]) for it in rx.items}, fired


def _holds(patient) -> dict[str, tuple[str, str, str]]:
    return {
        drug_key(e.candidate_drug): (e.active_conflict, e.active_conflict_ja, e.timestamp)
        for e in patient.safety_skip_log
        if e.event_type == "hold"
    }


@pytest.mark.parametrize("country", ["us", "jp"])
def test_home_medication_dropped_for_renal_function_is_logged(patient_factory, country) -> None:
    patient = patient_factory(current_meds=["Candesartan", "Metformin", "Amlodipine"], chronic_icds=["I10", "E11.9"])
    prescribed, fired = _build(patient, "bacterial_pneumonia", country, creatinine=6.0)
    dropped = {"metformin"}
    assert not dropped & prescribed, "the renal threshold drops the drug from the prescription"
    assert "amlodipine" in prescribed, "a drug the renal rule does not name is continued"
    # Issue #4394: no candesartan label withholds it for renal function.
    assert "candesartan" in prescribed
    reason = (t("order_intent.renal_impairment", "en"), t("order_intent.renal_impairment", "ja"), DISCHARGE.isoformat())
    logged = _holds(patient)
    assert {k: logged.get(k) for k in dropped} == {k: reason for k in dropped}
    assert "amlodipine" not in logged
    assert fired == len(dropped)


@pytest.mark.parametrize("country", ["us", "jp"])
def test_preserved_renal_function_logs_no_renal_hold(patient_factory, country) -> None:
    patient = patient_factory(current_meds=["Candesartan", "Metformin"], chronic_icds=["I10", "E11.9"])
    prescribed, fired = _build(patient, "bacterial_pneumonia", country, creatinine=0.8)
    assert {"candesartan", "metformin"} <= prescribed
    assert not _holds(patient)
    assert fired == 0
