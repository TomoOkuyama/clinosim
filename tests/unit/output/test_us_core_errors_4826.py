"""Issue #4826: US Core 9.0.0 validator errors in PractitionerRole, Organization,
blood-group Observations, the imaging ServiceRequest category and code displays."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from clinosim.codes import display as registry_display
from clinosim.modules.output.fhir_r4.demographics.patient import _build_coverage_resources
from clinosim.modules.output.fhir_r4.demographics.practitioner import _build_practitioner, _build_practitioner_role
from clinosim.modules.output.fhir_r4.labs.blood_type import _bb_blood_type
from clinosim.modules.staff.engine import generate_roster

pytestmark = pytest.mark.unit

_CONFIG = Path(__file__).resolve().parents[3] / "clinosim" / "config"


def _roster(country: str) -> dict[str, dict]:
    cfg = yaml.safe_load((_CONFIG / "hospital_small.yaml").read_text(encoding="utf-8"))
    roster = generate_roster("small", country, np.random.default_rng(1), cfg)
    return {m.staff_id: dataclasses.asdict(m) for m in roster.members}


@pytest.mark.parametrize("country", ["US", "JP"])
def test_practitioner_role_carries_the_staff_work_contact_pd_1(country: str) -> None:
    """pd-1: a PractitionerRole has contact information or an endpoint."""
    roster = _roster(country)
    for staff_id in roster:
        role = _build_practitioner_role(staff_id, roster, country)
        assert role is not None
        assert role["telecom"], staff_id
        # The same work contact as the Practitioner it describes.
        assert role["telecom"] == _build_practitioner(staff_id, roster, country)["telecom"]


def test_payer_organization_is_active() -> None:
    from tests.unit.output.test_fhir_coverage import _PATIENT_JP

    orgs = [r for r in _build_coverage_resources(_PATIENT_JP, "JP") if r["resourceType"] == "Organization"]
    assert orgs and all(o["active"] is True for o in orgs)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_blood_group_from_history_keeps_the_laboratory_category(country: str) -> None:
    ctx = SimpleNamespace(
        record={"orders": [], "encounters": []},
        patient_data={"blood_type": "A", "rh_factor": "+"},
        patient_id="P1",
        country=country,
        primary_enc_id="ENC-1",
    )
    out = _bb_blood_type(ctx)
    assert len(out) == 2
    for o in out:
        [cat] = o["category"]
        assert [(c["system"], c["code"]) for c in cat["coding"]] == [
            ("http://terminology.hl7.org/CodeSystem/observation-category", "laboratory")
        ]
        # Not a result of a stay: no order and no lab-result profile claim.
        assert "basedOn" not in o and "meta" not in o


@pytest.mark.needs_snomed
def test_imaging_category_display_is_the_current_snomed_designation() -> None:
    """The validator flags the retired synonym 'Imaging procedure' for 363679005."""
    assert registry_display("snomed-ct", "363679005", "en") == "Imaging"


def test_cvx_17_display_is_the_cdc_short_description() -> None:
    assert registry_display("cvx", "17", "en") == "Hib, unspecified formulation"
