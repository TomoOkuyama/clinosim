"""Issue #5259: a child is not discharged on a fluoroquinolone, and the replacement is dosed by weight."""

from __future__ import annotations

from clinosim.modules.order.pediatric_dose import (
    is_withheld_from_child,
    pediatric_dose_text,
    substitute_for_child,
)


def test_a_fluoroquinolone_is_withheld_from_a_child_and_kept_for_an_adult() -> None:
    assert is_withheld_from_child("levofloxacin", 72) is True
    assert is_withheld_from_child("moxifloxacin", 215) is True
    assert is_withheld_from_child("levofloxacin", 216) is False
    assert is_withheld_from_child("amoxicillin_clavulanate", 72) is False


def test_the_replacement_of_a_fluoroquinolone_has_a_pediatric_dose() -> None:
    replacement = substitute_for_child("levofloxacin")
    assert replacement is not None
    assert replacement.drug_id == "amoxicillin_clavulanate"
    # 13 mg/kg of a 20.2 kg six-year-old, the patient of the issue: 260/37mg (rounded, Issue #5344), not 875/125mg.
    dosed = pediatric_dose_text(replacement.drug_id, replacement.dose, 72, 20.2, "US")
    assert dosed.startswith("260/37mg")


def test_the_antiinfectives_added_by_5259_redose_a_child() -> None:
    assert pediatric_dose_text("micafungin", "100mg IV daily", 72, 20.2, "US").startswith("40mg")
    assert pediatric_dose_text("cephalexin", "500mg PO QID", 72, 20.2, "US").startswith("250mg")
    assert pediatric_dose_text("amoxicillin", "500mg PO TID", 72, 20.2, "US").startswith("260mg")
    # Below the age the label establishes, cephalexin is re-dosed by nothing: it is withheld
    # from an ED order (pediatric_order_name) and its adult strength never reaches a child.
    assert pediatric_dose_text("peramivir", "300mg IV once", 72, 20.2, "JP").startswith("200mg")
