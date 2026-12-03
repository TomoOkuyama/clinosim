"""The disease protocols carry no unread top-level block (Issue #4483).

Design section 6.4 of the modular-structure plan: an authored key that no code
reads is deleted when it duplicates other data, or moved under ``planned:``
when it states intended but unmodelled behavior. For the top-level blocks of
the disease YAMLs:

- ``incidence`` is deleted: the population module reads the incidence, the
  seasonal curve and the risk multipliers of a disease from
  ``locale/<cc>/demographics.yaml`` only. Its non-empty ``vaccine_protection``,
  ``time_of_day_pattern`` and ``prerequisite`` entries, which have no locale
  counterpart, are under ``planned.incidence``.
- ``presenting_symptoms``, ``drug_interactions`` and
  ``expected_vital_distributions`` are under ``planned:``.
- ``expected_lab_distributions`` keeps only the admission lab names that code
  reads; the distributions are under ``planned:``.
- ``outcome_benchmarks`` keeps only the two keys code reads; the other
  benchmark targets are under ``planned:``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease import disease_yaml_path, known_disease_ids
from clinosim.modules.disease.protocol import DiseaseProtocol

pytestmark = pytest.mark.unit

_REMOVED_FIELDS = ("incidence", "presenting_symptoms", "drug_interactions", "expected_vital_distributions")
# The readers: simulator/daily_loop.py (in-hospital mortality) and
# simulator/discharge_gate.py (30-day readmission).
_READ_BENCHMARKS = frozenset({"in_hospital_mortality", "thirty_day_readmission"})
_PLANNED_INCIDENCE = frozenset({"vaccine_protection", "time_of_day_pattern", "prerequisite"})


def _data(disease_id: str) -> dict[str, Any]:
    return load_data_yaml(Path(disease_yaml_path(disease_id)))


_IDS = known_disease_ids()


@pytest.mark.parametrize("field", _REMOVED_FIELDS)
def test_the_model_has_no_unread_block(field: str) -> None:
    assert field not in DiseaseProtocol.model_fields
    with pytest.raises(ValidationError, match=field):
        DiseaseProtocol(disease_id="x", icd_codes={}, severity={}, **{field: {}})


def test_a_protocol_needs_no_incidence() -> None:
    assert DiseaseProtocol(disease_id="x", icd_codes={}, severity={}).disease_id == "x"


@pytest.mark.parametrize("disease_id", _IDS)
def test_no_unread_top_level_block(disease_id: str) -> None:
    data = _data(disease_id)
    assert not [key for key in _REMOVED_FIELDS if key in data]


@pytest.mark.parametrize("disease_id", _IDS)
def test_outcome_benchmarks_hold_the_read_keys_only(disease_id: str) -> None:
    for country, block in _data(disease_id)["outcome_benchmarks"].items():
        assert set(block) <= _READ_BENCHMARKS, (country, sorted(set(block) - _READ_BENCHMARKS))


@pytest.mark.parametrize("disease_id", _IDS)
def test_expected_lab_distributions_name_the_admission_labs(disease_id: str) -> None:
    data = _data(disease_id)
    live = data.get("expected_lab_distributions")
    if live is None:
        return
    assert set(live) == {"admission"}
    names = live["admission"]
    assert isinstance(names, list) and names and all(isinstance(n, str) for n in names)
    # The planned distributions are keyed by the same names, in the same order.
    planned = data["planned"]["expected_lab_distributions"]["admission"]
    assert list(planned) == names


@pytest.mark.parametrize("disease_id", _IDS)
def test_planned_incidence_holds_unmodelled_entries_only(disease_id: str) -> None:
    planned = _data(disease_id).get("planned", {}).get("incidence", {})
    assert set(planned) <= _PLANNED_INCIDENCE
    assert all(value not in ({}, None) for value in planned.values())


def test_the_moved_data_is_kept_under_planned() -> None:
    planned = _data("bacterial_pneumonia")["planned"]
    assert planned["incidence"]["vaccine_protection"]["pneumococcal"]["effectiveness"] == 0.45
    assert planned["drug_interactions"][0]["drug_b"] == "Warfarin"
    assert planned["expected_vital_distributions"]["admission"]["temperature"]["mean"] == 38.5
    assert planned["expected_lab_distributions"]["discharge"]["CRP"]["median"] == 8
    assert planned["outcome_benchmarks"]["japan"]["median_los"] == 14
    assert "in_hospital_mortality" not in planned["outcome_benchmarks"]["japan"]
    hip = _data("hip_fracture")["planned"]["incidence"]
    assert hip == {"time_of_day_pattern": "bimodal"}


@pytest.mark.parametrize("admission", [["CRP", "WBC"], {"CRP": {}, "WBC": {}}])
def test_the_admission_lab_fallback_reads_the_names(admission: list[str] | dict[str, Any]) -> None:
    """A protocol without admission lab orders orders its admission lab names
    (a list since Issue #4483; a mapping's keys are its names)."""
    from datetime import datetime

    import numpy as np

    from clinosim.modules.order.engine import place_admission_orders

    orders = place_admission_orders(
        {"order_protocols": {"admission_orders": {"labs": []}}, "expected_lab_distributions": {"admission": admission}},
        "pt-test",
        "enc-test",
        datetime(2026, 5, 1, 9, 0, 0),
        country="US",
        rng=np.random.default_rng(42),
    )
    names = [o.display_name for o in orders]
    assert names[:2] == ["CRP", "WBC"], names
