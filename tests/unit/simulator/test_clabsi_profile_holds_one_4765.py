"""The canonical CLABSI profile records a CLABSI from the HAI module (Issue #4765)."""

from __future__ import annotations

import pytest

from clinosim.simulator.engine import run_forced
from clinosim.types.config import SimulatorConfig, load_patient_profile

pytestmark = pytest.mark.unit


def test_the_clabsi_profile_records_a_clabsi_and_its_culture() -> None:
    profile = load_patient_profile("jp_icu_sepsis_hai_clabsi")
    config = SimulatorConfig(
        country=profile.country, random_seed=profile.random_seed, hospital_scale=profile.hospital_scale
    )
    record = run_forced(profile.to_forced_scenario(), config).patients[0]
    events = (record.extensions or {}).get("hai") or []
    assert [event.hai_type for event in events] == ["clabsi"]
    organism = profile.force_hai_event["organism_snomed"]
    assert organism in {result.organism_snomed for result in record.microbiology}
