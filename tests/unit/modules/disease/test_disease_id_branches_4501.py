"""The remaining disease-id branches of core code became data (Issue #4501).

Each test compares the data-driven code with the branch it replaced, written
here as it was (the old literals), on fixed inputs: the hip-fracture operation
(including the random draws it takes), the stroke sequela codes of the
population's aging, the withdrawal line of the progress note and the acute-MI
reading of a cardiac report.
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.locale.i18n import t
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative._progress_symptoms import load_progress_symptom_rules
from clinosim.modules.document.narrative.renderers._composers import _progress_symptom_phrases
from clinosim.modules.imaging import cardiac_report
from clinosim.modules.population.aging import _stroke_sequela_promotion
from clinosim.modules.procedure.engine import procedure_alternative
from clinosim.types.encounter import VitalSignRecord

pytestmark = pytest.mark.unit


def _old_hip_fracture_operation(rng: np.random.Generator) -> tuple[str, str, list[str]]:
    """The ``disease_id == "hip_fracture"`` branch of ``simulate_surgery`` before Issue #4501."""
    if rng.random() < 0.55:
        implant = "compression hip screw" if rng.random() < 0.5 else "intramedullary nail"
        return "ORIF", "ORIF_femur", [implant]
    return "hemiarthroplasty", "hemiarthroplasty_hip", ["bipolar femoral prosthesis"]


def test_the_hip_fracture_operation_and_its_draws_are_unchanged() -> None:
    alternatives = load_disease_protocol("hip_fracture").procedure["alternatives"]
    seen = set()
    for seed in range(300):
        old_rng, new_rng = np.random.default_rng(seed), np.random.default_rng(seed)
        old = _old_hip_fracture_operation(old_rng)
        assert procedure_alternative(alternatives, new_rng) == old, seed
        # Same number of draws: the streams are at the same point afterwards.
        assert new_rng.bit_generator.state == old_rng.bit_generator.state, seed
        seen.add((old[0], old[2][0]))
    assert seen == {
        ("ORIF", "compression hip screw"),
        ("ORIF", "intramedullary nail"),
        ("hemiarthroplasty", "bipolar femoral prosthesis"),
    }


def _old_sequela(history: list[str], chronic: list[str]) -> list[str]:
    """``_stroke_sequela_promotion`` before Issue #4501."""
    chronic = list(chronic)
    if "I69.3" not in chronic and "cerebral_infarction" in history:
        chronic.append("I69.3")
    if "I69.1" not in chronic and "hemorrhagic_stroke" in history:
        chronic.append("I69.1")
    return chronic


@pytest.mark.parametrize(
    ("history", "chronic"),
    [
        ([], ["I10"]),
        (["cerebral_infarction"], ["I10"]),
        (["hemorrhagic_stroke"], []),
        (["hemorrhagic_stroke", "cerebral_infarction"], ["E11"]),
        (["cerebral_infarction", "hemorrhagic_stroke", "sepsis"], []),
        (["hemorrhagic_stroke"], ["I69.1"]),
        (["cerebral_infarction", "hemorrhagic_stroke"], ["I69.3"]),
        (["acute_mi", "chest_pain", ""], ["I25"]),
    ],
)
def test_the_stroke_sequela_codes_and_their_order_are_unchanged(history: list[str], chronic: list[str]) -> None:
    person = SimpleNamespace(
        hospitalization_history=[SimpleNamespace(disease_id=d) for d in history], chronic_conditions=list(chronic)
    )
    _stroke_sequela_promotion(person, 2025, np.random.default_rng(0), "US")  # type: ignore[arg-type]
    assert person.chronic_conditions == _old_sequela(history, chronic)


def test_the_withdrawal_line_keeps_its_disease_and_cut_off() -> None:
    withdrawal = load_progress_symptom_rules().withdrawal
    assert withdrawal.diseases == ["alcohol_withdrawal"]
    assert withdrawal.heart_rate_above_bpm == 100


def _old_withdrawal_keys(disease_id: str, hr: float, prev_hr: float) -> list[str]:
    """The ``disease_id == "alcohol_withdrawal"`` line of ``_progress_symptom_phrases`` before Issue #4501."""
    if disease_id != "alcohol_withdrawal":
        return []
    if hr > 100:
        return ["progress.withdrawal_active"]
    if prev_hr > 100:
        return ["progress.withdrawal_settling"]
    return []


@pytest.mark.parametrize("disease_id", ["alcohol_withdrawal", "sepsis"])
@pytest.mark.parametrize(("hr", "prev_hr"), [(112, 90), (101, 101), (100, 120), (92, 110), (100, 100), (80, 90)])
@pytest.mark.parametrize("lang", ["en", "ja"])
def test_the_withdrawal_line_is_unchanged(disease_id: str, hr: int, prev_hr: int, lang: str) -> None:
    ctx = SimpleNamespace(disease_protocol=SimpleNamespace(disease_id=disease_id), encounter=None)

    def reading(rate: int) -> VitalSignRecord:
        return VitalSignRecord(recorded_datetime=datetime(2025, 1, 2, 8), heart_rate=rate)

    phrases = _progress_symptom_phrases(ctx, [reading(hr)], [reading(prev_hr)], lang, "", None)  # type: ignore[arg-type]
    assert phrases == [t(k, lang, hr=hr) for k in _old_withdrawal_keys(disease_id, hr, prev_hr)]


def _diagnosed(disease_id: str, code: str) -> SimpleNamespace:
    return SimpleNamespace(
        extensions={"_disease_id": disease_id},
        clinical_diagnosis=SimpleNamespace(admission_diagnosis_code=code, discharge_diagnosis_code=code),
    )


@pytest.mark.parametrize(
    ("disease_id", "code", "acute_mi"),
    [
        ("acute_mi", "I21.0", True),
        ("acute_mi", "I20.0", True),  # the disease, whatever the code (as before)
        ("heart_failure_exacerbation", "I21.4", True),  # an I21 stay code, whatever the disease
        ("heart_failure_exacerbation", "I50.9", False),
        ("atrial_fibrillation_rvr", "I48.9", False),
        ("", "", False),
    ],
)
def test_the_acute_mi_reading_is_unchanged(disease_id: str, code: str, acute_mi: bool) -> None:
    assert cardiac_report._is_acute_mi(_diagnosed(disease_id, code)) is acute_mi


def test_the_acute_mi_diseases_are_data() -> None:
    assert cardiac_report._load_config().acute_mi_diseases == ["acute_mi"]
