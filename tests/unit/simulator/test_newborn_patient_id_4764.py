"""Issue #4764: a child born during the run gets a patient id of the same form as everyone else's.

The id is the next free ``POP-NNNNNN`` of the population, and the link to the mother is its own field
(``PatientProfile.mother_patient_id``), not a suffix of the id.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.output.cif_writer import cif_record_dict
from clinosim.simulator.perinatal import _newborn_patient_id
from clinosim.types.output import CIFPatientRecord
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit


def _registry(*ids: str) -> SimpleNamespace:
    return SimpleNamespace(persons=dict.fromkeys(ids))


def test_next_number_after_the_population() -> None:
    assert _newborn_patient_id("POP-000002", _registry("POP-000001", "POP-000002", "POP-000003")) == "POP-000004"


def test_siblings_and_cousins_never_collide() -> None:
    registry = _registry("POP-000001", "POP-000002")
    born = []
    for mother in ("POP-000001", "POP-000001", "POP-000002"):
        born.append(_newborn_patient_id(mother, registry))
        registry.persons[born[-1]] = None
    assert born == ["POP-000003", "POP-000004", "POP-000005"]


def test_a_taken_number_is_skipped() -> None:
    assert _newborn_patient_id("POP-000001", _registry("POP-000001", "POP-000003")) == "POP-000004"


@pytest.mark.parametrize("registry", [None, _registry("POP-000009")])
def test_without_a_population_holding_the_mother(registry: SimpleNamespace | None) -> None:
    assert _newborn_patient_id("POP-000001", registry) == "POP-000001-BABY"


def test_the_mother_link_is_written_only_for_a_child_born_in_the_run() -> None:
    child = CIFPatientRecord(patient=PatientProfile(patient_id="POP-000004", mother_patient_id="POP-000001"))
    adult = CIFPatientRecord(patient=PatientProfile(patient_id="POP-000001"))
    assert cif_record_dict(child)["patient"]["mother_patient_id"] == "POP-000001"
    assert "mother_patient_id" not in cif_record_dict(adult)["patient"]
