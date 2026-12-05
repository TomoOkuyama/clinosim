"""Oxygen target and day-0 labs as disease traits (Issue #4500).

The COPD SpO2 target and the DKA admission labs were branches on one disease id
(``critical_care/oxygen_therapy.py`` three times, ``simulator/daily_loop.py``
once). The oxygen target is the trait ``oxygen_target: hypercapnic_risk``, set
by ``copd_exacerbation.yaml`` only. The DKA admission-lab trait was removed by
Issue #4546: every lab reads the state at its own draw time.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from clinosim.modules.critical_care import oxygen_therapy
from clinosim.modules.critical_care._oxygen_therapy_thresholds import (
    O2_COPD_SPO2_CAP,
    O2_SPO2_CAP,
    SPO2_TARGET_COPD,
)
from clinosim.modules.disease import known_disease_ids
from clinosim.modules.disease.traits import DiseaseTraits, traits_of
from clinosim.modules.observation.oxygenation import SPO2_HYPOXEMIA_TRIGGER, SPO2_SEVERE_HYPOXEMIA

pytestmark = pytest.mark.unit

_STATE = SimpleNamespace(oxygenation_impairment=0.0)


def test_only_copd_has_the_hypercapnic_oxygen_target() -> None:
    hypercapnic = {d for d in known_disease_ids() if traits_of(d).oxygen_target == "hypercapnic_risk"}
    assert hypercapnic == {"copd_exacerbation"}


def test_the_day0_lab_trait_is_gone() -> None:
    """Issue #4546: every lab reads the state at its draw time, so the DKA-only
    ``admission_labs_from_pre_update_state`` trait is no longer a trait."""
    assert "admission_labs_from_pre_update_state" not in DiseaseTraits.model_fields
    with pytest.raises(ValueError):
        DiseaseTraits(admission_labs_from_pre_update_state=True)  # type: ignore[call-arg]


def test_a_hypercapnic_protocol_gets_the_88_target_and_the_94_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    hypercapnic = DiseaseTraits(oxygen_target="hypercapnic_risk")
    monkeypatch.setattr(oxygen_therapy, "traits_of", lambda d: hypercapnic if d == "new_disease" else DiseaseTraits())
    assert oxygen_therapy.o2_target("new_disease") == SPO2_TARGET_COPD == 88.0
    assert oxygen_therapy.o2_target("influenza") == SPO2_HYPOXEMIA_TRIGGER
    assert oxygen_therapy.spo2_on_oxygen(90.0, 10.0, _STATE, "new_disease") == O2_COPD_SPO2_CAP == 94.0
    assert oxygen_therapy.spo2_on_oxygen(90.0, 10.0, _STATE, "influenza") == O2_SPO2_CAP
    # Severe hypoxemia: no high-flow mask for hypercapnic risk.
    _on, _flow, device = oxygen_therapy.o2_for(SPO2_SEVERE_HYPOXEMIA - 5, "new_disease", np.random.default_rng(1))
    assert device in ("nasal_cannula", "simple_mask")
    _on, flow, _device = oxygen_therapy.o2_for(SPO2_SEVERE_HYPOXEMIA - 5, "influenza", np.random.default_rng(1))
    assert flow is not None and flow > 5


def test_copd_keeps_its_oxygen_rules() -> None:
    assert oxygen_therapy.o2_target("copd_exacerbation") == SPO2_TARGET_COPD
    assert oxygen_therapy.spo2_on_oxygen(90.0, 10.0, _STATE, "copd_exacerbation") == O2_COPD_SPO2_CAP
    draws = [oxygen_therapy.o2_for(70.0, "copd_exacerbation", np.random.default_rng(s)) for s in range(20)]
    assert {d for _, _, d in draws} <= {"nasal_cannula", "simple_mask"}


def test_an_unknown_oxygen_target_fails() -> None:
    with pytest.raises(ValueError, match="oxygen_target"):
        DiseaseTraits(oxygen_target="copd")  # type: ignore[arg-type]
