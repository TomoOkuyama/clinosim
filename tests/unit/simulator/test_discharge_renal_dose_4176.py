"""Discharge prescription items dosed for the creatinine clearance (Issue #4176).

``build_discharge_rx`` receives the stay's results (``renal``, a
``RenalDoseContext``) and doses each item of a drug with an oral discharge band
(``renal_antibiotic_dosing.yaml`` ``oral_bands``) for the Cockcroft-Gault
clearance at discharge, computed by the same function as the inpatient
antibiotic dose (``creatinine_clearance``: the latest creatinine resulted by
then, the age at admission, the weight charted on the encounter). An item of a
drug the label contraindicates or does not recommend at that clearance is left
off and logged as a discharge hold.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.codes.drugs import drug_key
from clinosim.locale.i18n import t
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, creatinine_clearance
from clinosim.simulator import inpatient
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.encounter import OrderResult
from clinosim.types.patient import HomeMedication

pytestmark = pytest.mark.unit

ADMISSION = datetime(2026, 1, 1, 10, 30)
DISCHARGE = datetime(2026, 1, 9, 13, 0)


@pytest.fixture
def weight(monkeypatch: pytest.MonkeyPatch) -> dict[str, float]:
    """The weight charted on the encounter (``kg``), read by the clearance and
    the edoxaban weight reduction alike."""
    charted = {"kg": 70.0}
    monkeypatch.setattr(
        "clinosim.modules.population.encounter_anthropometry.encounter_weight_kg",
        lambda *args, **kwargs: charted["kg"],
    )
    return charted


def _creatinine(value: float, at: datetime) -> OrderResult:
    return OrderResult(result_datetime=at, performed_by="T", lab_name="Creatinine", value=value, unit="mg/dL", flag="")


def _results(final_creatinine: float) -> list[OrderResult]:
    # A normal admission creatinine, the final one the day before discharge
    # and one after discharge (not read).
    return [
        _creatinine(0.9, ADMISSION + timedelta(hours=1)),
        _creatinine(final_creatinine, DISCHARGE - timedelta(days=1)),
        _creatinine(0.5, DISCHARGE + timedelta(days=1)),
    ]


def _rx(patient, disease_id: str, country_key: str, results, *, ordered=(), renal=True):
    fired_counters.reset()
    rx = build_discharge_rx(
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
        renal=RenalDoseContext(results, country_key) if renal else None,
    )
    fired = fired_counters.snapshot()
    fired_counters.reset()
    return rx, fired


def _item(rx, drug: str) -> dict | None:
    return next((it for it in rx.items if drug_key(it["drug_name"]) == drug), None)


def _crcl(patient, results) -> float:
    crcl = creatinine_clearance(patient, "ENC-1", ADMISSION, DISCHARGE, RenalDoseContext(results, "japan"))
    assert crcl is not None
    return crcl


def test_jp_edoxaban_reduced_for_a_clearance_of_15_to_50(patient_factory, weight) -> None:
    # 80-year-old man, 70 kg (no weight reduction), creatinine 1.3:
    # (140 - 80) x 70 / (72 x 1.3) = 44.9 mL/min.
    patient = patient_factory(age=80, sex="M")
    results = _results(1.3)
    rx, fired = _rx(patient, "atrial_fibrillation_rvr", "japan", results)
    item = _item(rx, "edoxaban")
    assert item is not None
    assert item["dose"] == "30mg PO daily"
    assert not item.get("dose_ja") and not item.get("dose_en"), "the structured dose states the new dose"
    assert item["renal_crcl_ml_per_minute"] == round(_crcl(patient, results), 1)
    assert item["renal_dose_adjusted"] is True
    assert fired.get("renal.discharge_dose.adjusted") == 1


def test_jp_edoxaban_kept_above_50(patient_factory, weight) -> None:
    patient = patient_factory(age=60, sex="M")
    rx, fired = _rx(patient, "atrial_fibrillation_rvr", "japan", _results(0.9))
    item = _item(rx, "edoxaban")
    assert item is not None and item["dose"] == "60mg PO daily"
    assert "renal_dose_adjusted" not in item
    assert item["renal_crcl_ml_per_minute"] > 50
    assert not fired.get("renal.discharge_dose.adjusted")


def test_weight_and_renal_reduction_state_one_dose(patient_factory, weight) -> None:
    # 55 kg: the weight reduction of dose_reductions already gives 30 mg; the
    # renal band (CrCl 15-50) gives 30 mg too. The lowest applicable dose wins
    # and the item states it once.
    weight["kg"] = 55.0
    patient = patient_factory(age=80, sex="M")
    rx, fired = _rx(patient, "atrial_fibrillation_rvr", "japan", _results(1.1))
    items = [it for it in rx.items if drug_key(it["drug_name"]) == "edoxaban"]
    assert len(items) == 1
    assert items[0]["dose"] == "30mg PO daily"
    assert items[0]["renal_crcl_ml_per_minute"] <= 50
    assert not fired.get("renal.discharge_dose.adjusted"), "already at the band dose"


def test_jp_edoxaban_withheld_below_15(patient_factory, weight) -> None:
    # Creatinine 4.0: (140 - 80) x 70 / (72 x 4.0) = 14.6 -> rounds to 15 (kept
    # at 30 mg); creatinine 5.0 gives 11.7 (contraindicated, 2.4 / 9.2.2).
    patient = patient_factory(age=80, sex="M")
    rx, _ = _rx(patient, "atrial_fibrillation_rvr", "japan", _results(4.0))
    assert _item(rx, "edoxaban")["dose"] == "30mg PO daily"  # type: ignore[index]

    patient = patient_factory(age=80, sex="M")
    rx, fired = _rx(patient, "atrial_fibrillation_rvr", "japan", _results(5.0), ordered=["Edoxaban"])
    assert _item(rx, "edoxaban") is None
    assert fired.get("renal.discharge_dose.withheld") == 1
    holds = [e for e in patient.safety_skip_log if e.event_type == "hold" and drug_key(e.candidate_drug) == "edoxaban"]
    assert len(holds) == 1
    assert holds[0].active_conflict == t("order_intent.renal_contraindicated_crcl", "en", crcl="12")
    assert holds[0].active_conflict_ja == t("order_intent.renal_contraindicated_crcl", "ja", crcl="12")
    assert holds[0].timestamp == DISCHARGE.isoformat()


def _acamprosate_patient(patient_factory):
    """A home acamprosate 666 mg three times daily (the usual dose, two 333 mg
    tablets), on the baseline and the current list as the activator records it."""
    home = HomeMedication(drug_name="Acamprosate", route="PO", dose="666mg", frequency="tid")
    patient = patient_factory(age=60, sex="M", baseline_chronic_medications=[home])
    patient.current_medications = [home]
    return patient


def test_us_acamprosate_333mg_for_30_to_50(patient_factory, weight) -> None:
    # (140 - 60) x 70 / (72 x 1.8) = 43.2 mL/min.
    rx, fired = _rx(_acamprosate_patient(patient_factory), "bacterial_pneumonia", "us", _results(1.8))
    item = _item(rx, "acamprosate")
    assert item is not None
    assert (item["dose"], item["frequency"]) == ("333mg", "tid")
    assert fired.get("renal.discharge_dose.adjusted") == 1


def test_us_acamprosate_withheld_at_30_or_below(patient_factory, weight) -> None:
    # (140 - 60) x 70 / (72 x 2.8) = 27.8 mL/min.
    patient = _acamprosate_patient(patient_factory)
    rx, fired = _rx(patient, "bacterial_pneumonia", "us", _results(2.8))
    assert _item(rx, "acamprosate") is None
    assert fired.get("renal.discharge_dose.withheld") == 1
    assert [drug_key(e.candidate_drug) for e in patient.safety_skip_log if e.event_type == "hold"] == ["acamprosate"]


def test_without_the_stays_results_nothing_changes(patient_factory, weight) -> None:
    patient = patient_factory(age=80, sex="M")
    rx, fired = _rx(patient, "atrial_fibrillation_rvr", "japan", _results(1.3), renal=False)
    item = _item(rx, "edoxaban")
    assert item is not None and item["dose"] == "60mg PO daily"
    assert "renal_crcl_ml_per_minute" not in item
    assert not any(k.startswith("renal.discharge_dose") for k in fired)


def test_a_child_has_no_clearance(patient_factory, weight) -> None:
    patient = patient_factory(age=12, sex="M")
    rx, _ = _rx(patient, "atrial_fibrillation_rvr", "japan", _results(1.3))
    item = _item(rx, "edoxaban")
    assert item is None or "renal_crcl_ml_per_minute" not in item


def test_the_inpatient_stay_hands_its_results_to_the_discharge(monkeypatch: pytest.MonkeyPatch) -> None:
    """``_record_discharge`` passes the stay's results (the daily loop's) and
    the country to the discharge builder as one ``RenalDoseContext``."""
    from clinosim import determinism
    from tests.unit.simulator.test_inpatient_record_phase_4205 import simulate

    real_loop = inpatient._run_daily_loop
    seen: dict = {}

    def recording_loop(*args: object, **kwargs: object) -> object:
        result = real_loop(*args, **kwargs)
        seen["lab_results"] = result.lab_results
        return result

    def stub_build(*args: object, **kwargs: object) -> None:
        seen["renal"] = kwargs.get("renal")
        seen["country_key"] = kwargs.get("country_key")
        raise _BuiltError

    monkeypatch.setattr(inpatient, "_run_daily_loop", recording_loop)
    monkeypatch.setattr(inpatient, "build_discharge_rx", stub_build)
    with pytest.raises(_BuiltError):
        simulate(determinism.default_rng(11))
    renal = seen["renal"]
    assert isinstance(renal, RenalDoseContext)
    assert renal.results is seen["lab_results"]
    assert renal.country == seen["country_key"]


class _BuiltError(Exception):
    """Raised by the stubbed discharge builder."""
