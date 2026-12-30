"""Issue #4252: quinidine in the edoxaban interaction dose reduction.

The PMDA package insert of edoxaban (Lixiana tablets, revised November 2025,
8th ed.), section 7.2, names four P-glycoprotein inhibitors with which the
dose is 30 mg once daily: "キニジン硫酸塩水和物、ベラパミル塩酸塩、エリスロマイシン、
シクロスポリン" -> "併用する場合には、本剤30mgを1日1回経口投与すること。" Quinidine
was missing from the drug catalog and from the rule. No protocol prescribes
quinidine, so like the other drugs named only by a rule it is catalogued with
names and classes and no authority code.
"""

from __future__ import annotations

import pytest

from tests.unit.simulator.test_complication_regimens_3896 import _dvt_japan, _edoxaban_orders
from tests.unit.simulator.test_inpatient_edoxaban_reductions_4252 import _discharge_edoxaban, _inpatient_edoxaban

pytestmark = pytest.mark.unit

# The insert's 7.2 first group, in the insert's order.
_INSERT_7_2 = ("quinidine", "verapamil", "erythromycin", "ciclosporin")


def test_the_interaction_list_is_the_insert_first_group() -> None:
    from clinosim.modules.clinical_course.complication_actions import load_complication_action_rules

    assert load_complication_action_rules().dose_reductions["edoxaban"].interacting_drugs == _INSERT_7_2


def test_quinidine_is_a_catalog_drug_named_by_a_rule_without_a_code() -> None:
    from clinosim.codes.drugs import drug_key, get_drug

    drug = get_drug("quinidine")
    assert drug is not None
    assert (drug.names["en"], drug.names["ja"]) == ("Quinidine", "キニジン")
    assert (drug.codes, drug.yj_by_route) == ({}, {})  # not prescribed: uncoded by design
    # The insert's ingredient name and the salt forms resolve to the drug.
    for name in ("Quinidine", "キニジン硫酸塩水和物", "Quinidine sulfate", "Quinidine gluconate"):
        assert drug_key(name) == "quinidine", name


@pytest.mark.parametrize("name", ["Quinidine", "キニジン硫酸塩水和物"])
def test_edoxaban_is_30_mg_with_quinidine_in_hospital_and_at_discharge(name) -> None:
    stay, order = _inpatient_edoxaban(80.0, home=(name,))
    assert (order.dose_quantity, order.dose_unit) == (30.0, "mg")
    assert _discharge_edoxaban(stay)["dose"] == "30mg PO daily"


def test_the_complication_treatment_gives_30_mg_of_edoxaban_with_quinidine(monkeypatch) -> None:
    _, run = _dvt_japan(monkeypatch, home=["Quinidine"])
    assert [o.dose_quantity for o in _edoxaban_orders(run)] == [30.0]
