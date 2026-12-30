"""Issue #4431: an ACE inhibitor or ARB is not on the renal drug list.

The ``reduce`` entries ordered the home dose with no dose statement (Issue
#4307) and the labels read give no clearance withhold, so no list entry could
change a decision. The renal rule of the kind is the acute kidney injury hold
(``aki_response.yaml`` ``hold_classes: [acei_arb]``), which does not read the
list. Perindopril stays: its US label does not recommend it below a clearance of
30 mL/min (``withhold_max_crcl``), a rule of its own.
"""

from __future__ import annotations

import pytest

from clinosim.codes.drugs import all_drug_ids, drug_classes
from clinosim.modules.drug_safety.admission_holds import load_renal_medication_rules, renal_hold_limit
from clinosim.modules.renal.aki_response import holds_for_aki

pytestmark = pytest.mark.unit

_WITH_A_LABEL_LIMIT = {"perindopril"}


def _acei_arb() -> list[str]:
    return [d for d in all_drug_ids() if "acei_arb" in drug_classes(d)]


def test_no_acei_or_arb_without_a_label_limit_is_on_the_renal_list() -> None:
    drugs = _acei_arb()
    assert {"lisinopril", "candesartan"} <= set(drugs), "the catalog's ACE inhibitors and ARBs are found"
    listed = {d for d in drugs if d in load_renal_medication_rules()}
    assert listed <= _WITH_A_LABEL_LIMIT, listed
    for drug in _WITH_A_LABEL_LIMIT:
        assert drug in load_renal_medication_rules() and renal_hold_limit(drug, "US") is not None


def test_the_acute_kidney_injury_hold_still_holds_every_acei_and_arb() -> None:
    assert all(holds_for_aki(d) for d in _acei_arb())
