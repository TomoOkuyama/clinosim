"""US hypertension with chronic kidney disease is emitted as hypertensive CKD (Issue #5089)."""

from __future__ import annotations

import pytest

from clinosim.locale.loader import map_diagnosis_code


@pytest.mark.parametrize(
    ("chronic", "expected"),
    [
        (["I10", "N18"], "I12.9"),
        (["I10", "N18", "Z99.2"], "I12.0"),
        (["I10", "N18.6"], "I12.0"),
        (["I10", "N18", "I50"], "I13.0"),
        (["I10", "N18", "I50", "Z99.2"], "I13.2"),
        (["I10", "I50"], "I11.0"),
        (["I10", "E11.9"], "I10"),
        (["I10"], "I10"),
    ],
)
def test_us_i10_with_ckd_is_hypertensive_ckd(chronic: list[str], expected: str) -> None:
    """I10 is I12.9 / I12.0 / I13.0 / I13.2 by kidney stage and heart failure; alone it stays I10."""
    assert map_diagnosis_code("I10", "US", chronic_codes=chronic) == expected


def test_ckd_code_itself_is_unchanged() -> None:
    """The kidney code stays beside the combination code."""
    assert map_diagnosis_code("N18", "US", chronic_codes=["I10", "N18"]) == "N18.9"


def test_jp_and_no_context_unchanged() -> None:
    """JP has no combination rule; a caller with no problem list maps the code alone."""
    assert map_diagnosis_code("I10", "JP", chronic_codes=["I10", "N18"]) == "I10"
    assert map_diagnosis_code("I10", "US") == "I10"


def test_us_problem_list_condition_carries_i12_9_and_n18_9() -> None:
    """The FHIR problem list of a US patient with I10 and N18 holds I12.9 and N18.9, no I10 (Issue #5089)."""
    from clinosim.modules.output.fhir_r4.conditions.conditions import _build_conditions

    record = {
        "patient": {
            "sex": "M",
            "chronic_conditions": [
                {"code": "I10", "onset_date": "2011-01-01"},
                {"code": "N18", "onset_date": "2015-01-01"},
            ],
        },
        "encounters": [],
    }
    codes = [c["code"]["coding"][0]["code"] for c in _build_conditions(record, "P1", "US")]
    assert "I12.9" in codes and "N18.9" in codes and "I10" not in codes


def test_discharge_summary_style_coded_list_uses_the_combination_5104() -> None:
    """A coded diagnosis list given the patient's problem list names I11.0 / I12.9, not I10 (Issue #5104)."""
    from clinosim.modules.document.narrative.renderers._shared_helpers import diagnosis_coded

    assert diagnosis_coded("I10", "US", "en", "M", ["I10", "I50"])[0] == "I11.0"
    assert diagnosis_coded("I10", "US", "en", "M", ["I10", "N18", "I50"])[0] == "I13.0"
    assert diagnosis_coded("I10", "US", "en", "M")[0] == "I10"
    assert diagnosis_coded("I10", "JP", "ja", "M", ["I10", "I50"])[0] == "I10"
