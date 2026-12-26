"""Every anesthesia type a disease file allows is one the surgery simulation generates."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest
from pydantic import ValidationError

from clinosim.locale.loaders.narrative import load_narrative_labels
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.protocol_blocks import ProcedureOverride
from clinosim.modules.procedure.engine import simulate_surgery

pytestmark = pytest.mark.unit

_SURGICAL = {
    "acute_appendicitis": {"general"},
    "acute_cholecystitis": {"general"},
    "crush_injury_hand": {"general"},
    "elective_knee_arthroplasty": {"spinal", "general"},
    "fall_from_height": {"general"},
    "hip_fracture": {"spinal", "general"},
    "industrial_burn_severe": {"general"},
    "subdural_hematoma": {"general"},
    "traffic_accident_severe": {"general"},
    "wrist_fracture_surgical": {"regional", "general"},
}


@pytest.mark.parametrize("disease", sorted(_SURGICAL))
def test_the_generated_types_are_the_allowed_ones(disease: str) -> None:
    protocol = load_disease_protocol(disease)
    patient = SimpleNamespace(age=60, chronic_conditions=[], patient_id="p1")
    rng = np.random.default_rng(0)
    generated = {
        simulate_surgery(patient, disease, "e1", datetime(2025, 4, 1, 9), protocol, rng, "US")[0].anesthesia_type
        for _ in range(200)
    }
    assert generated == _SURGICAL[disease]
    for value in generated:
        assert value in load_narrative_labels()["op_anesthesia_type"]
        assert value in load_narrative_labels()["pn_analgesia_type"]


@pytest.mark.parametrize(
    "block",
    [
        {"anesthesia": "epidural"},
        {"anesthesia": "regional (brachial plexus block) or general"},
        {"anesthesia": "general", "regional_anesthesia_probability": 0.3},
    ],
)
def test_a_block_the_simulation_cannot_follow_fails_at_load(block: dict) -> None:
    with pytest.raises(ValidationError):
        ProcedureOverride.model_validate(block)
