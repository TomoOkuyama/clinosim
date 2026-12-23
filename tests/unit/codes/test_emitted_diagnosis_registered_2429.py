"""Diagnosis codes the generator emits are registered with displays (Issue #2429)."""

from __future__ import annotations

from pathlib import Path

import pytest

import clinosim
from clinosim.codes.icd10 import icd10_display
from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit

_LOCALE = Path(clinosim.__file__).parent / "locale"


def _leaves(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [leaf for v in value.values() for leaf in _leaves(v)]
    return []


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_mapping_target_is_registered(country: str) -> None:
    mapping = load_data_yaml(_LOCALE / country.lower() / "code_mapping_diagnosis.yaml")
    targets = {t for v in mapping.values() for t in ([v] if isinstance(v, str) else _leaves(v))}
    missing = sorted(t for t in targets if not icd10_display(t, country, "en"))
    assert not missing, missing


def test_single_gene_disease_codes_are_registered() -> None:
    data = load_data_yaml(_LOCALE / "shared" / "single_gene_diseases.yaml")
    codes = list(data["single_gene_diseases"])
    assert "D55.0" in codes
    for country in ("US", "JP"):
        assert not [c for c in codes if not icd10_display(c, country, "en")], country


@pytest.mark.needs_fetched("icd10-mhlw-ja")
def test_g6pd_and_metabolic_syndrome_displays() -> None:
    from tests.owner_names import mhlw_name

    assert icd10_display("D55.0", "JP", "ja") == mhlw_name("D55.0")
    assert icd10_display("E88.810", "US", "en") == "Metabolic syndrome"
    assert icd10_display("E88.8", "JP", "ja") == mhlw_name("E88.8")
