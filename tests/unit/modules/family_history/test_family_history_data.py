"""Tests the family-history record construction and the shape of the reference and prevalence data."""

from pathlib import Path

import pytest
import yaml

from clinosim.types.family_history import FamilyMemberHistoryRecord

pytestmark = pytest.mark.unit
_ROOT = Path(__file__).resolve().parents[4] / "clinosim"


def test_record_construction():
    r = FamilyMemberHistoryRecord(relationship="MTH", sex="F", deceased=False, condition_codes=["E11"])
    assert r.relationship == "MTH" and r.condition_codes == ["E11"]


def test_reference_data_shape():
    d = yaml.safe_load(open(_ROOT / "modules/family_history/reference_data/family_history.yaml"))
    assert set(d["conditions"]) == {"E11", "I10", "I25", "I63", "I64", "E78", "C50", "C18", "C34", "C61"}
    # Issue #369 revised (v23 regression fix): v3-RoleCode canonical ja
    # displays are per-code, NOT a uniform pattern:
    #   MTH  = "mother"   (lowercase)
    #   FTH  = "father"   (lowercase)
    #   NSIB = "natural sibling"  (this ONE has the "natural" qualifier)
    # PR #372 speculatively applied NSIB's "natural" prefix
    # to MTH/FTH → 1,164 strict-validator errors → reverted here.
    # Issue #2764: the displays live in the v3-RoleCode registry.
    from clinosim.codes import display

    assert "relationships" not in d
    assert display("hl7-v3-rolecode", "MTH", "en") == "mother"
    assert display("hl7-v3-rolecode", "FTH", "en") == "father"
    assert display("hl7-v3-rolecode", "NSIB", "en") == "natural sibling"
    assert d["conditions"]["C61"]["sex"] == "M"  # prostate
    assert d["conditions"]["C50"]["sex"] == "F"  # breast


@pytest.mark.parametrize("country", ["us", "jp"])
def test_prevalence_data_shape(country):
    d = yaml.safe_load(open(_ROOT / f"locale/{country}/family_history_prevalence.yaml"))
    for code in ["E11", "I10", "C50"]:
        bands = d["prevalence"][code]
        assert "40-59" in bands and "F" in bands["40-59"]


def test_prevalence_keyed_by_the_word_is_rejected(monkeypatch):
    """A ``male`` / ``female`` key would be read as absent, so every relative would be unaffected."""
    import pytest

    from clinosim.modules.family_history import engine

    monkeypatch.setattr(
        engine, "load_optional_country_yaml", lambda *_: {"prevalence": {"E11": {"40-59": {"male": 0.1, "F": 0.1}}}}
    )
    engine.load_prevalence.cache_clear()
    try:
        with pytest.raises(ValueError, match="a table by sex is keyed M / F"):
            engine.load_prevalence("US")
    finally:
        engine.load_prevalence.cache_clear()


def test_condition_sex_is_the_code():
    import pytest
    from pydantic import ValidationError

    from clinosim.modules.family_history.engine import _Heritable

    assert _Heritable(heritability=2.0, sex="F").sex == "F"
    with pytest.raises(ValidationError):
        _Heritable(heritability=2.0, sex="female")
