"""Every drug of the renal drug list has a limit in at least one table of
``renal_medication_rules.yaml`` (Issue #4623: the list carries no category, a
listed drug is one a label rule holds)."""

from __future__ import annotations

import pytest

from clinosim.codes.drugs import drug_key
from clinosim.modules.drug_safety import admission_holds
from clinosim.modules.drug_safety.admission_holds import RenalMedicationRules, load_renal_medication_rules

pytestmark = pytest.mark.unit


def test_renal_drugs_is_a_list_of_drugs_not_a_category_map() -> None:
    assert RenalMedicationRules.model_fields["renal_drugs"].annotation == list[str]
    assert isinstance(load_renal_medication_rules(), frozenset)


def test_every_listed_drug_has_a_limit_or_a_band() -> None:
    from clinosim.datafiles import load_validated_yaml

    data = RenalMedicationRules.model_validate(
        load_validated_yaml(admission_holds._REF_DIR / "renal_medication_rules.yaml", RenalMedicationRules)
    )
    severe = data.severe_renal_impairment
    limited = {drug_key(d) for d in data.withhold_max_egfr} | {drug_key(d) for d in data.withhold_max_crcl}
    limited |= {drug_key(d) for ds in severe.drugs.values() for d in ds}
    assert load_renal_medication_rules() <= limited, sorted(load_renal_medication_rules() - limited)
