"""Issue #4106: every CIF medication administration is a MedicationAdministration.

The administration builder dropped, at export, an administration whose drug
text and clock hour repeated an earlier one of the patient (Issue #1187). Two
real administrations of two orders were then lost: the heparin bolus and the
start of the heparin infusion written with it ("bolus, then infusion", Issue
#3865), given minutes apart in the same hour. The CIF is the record: a dose
that should not exist is not written to it (the first-dose window of the MAR,
``tests/unit/simulator/test_first_dose_window_next_day_4106.py``), and every
administration it holds is exported, keyed by its order and scheduled time (Issue #4390).
"""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.lib.ids import (
    medication_administration_occurrences,
    medication_administration_structural_key,
)
from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_medication_admins
from tests.unit.output.test_every_order_own_request_4070 import ENC, _ctx, _mar, _order

pytestmark = pytest.mark.unit

_KEY_SYSTEM_SUFFIX = "medication-administration-key"


def _exported_keys(resources: list[dict]) -> set[str]:
    return {
        i["value"]
        for r in resources
        for i in r.get("identifier", [])
        if str(i.get("system", "")).endswith(_KEY_SYSTEM_SUFFIX)
    }


def _cif_keys(mars: list[dict]) -> set[str]:
    ranks = medication_administration_occurrences(mars)
    return {
        medication_administration_structural_key(m, ENC, i, occurrence=ranks[i])
        for i, m in enumerate(mars)
        if (m.get("drug_name") or "").strip()
    }


def test_a_bolus_and_its_infusion_in_one_hour_are_both_exported() -> None:
    bolus = {**_order("ORD-ADM-M03", "2024-06-15T11:29:00", "2024-06-15T12:10:00", drug="Heparin"), "route": "IV"}
    infusion = {
        **_order("ORD-ADM-M03-INFUSION", "2024-06-15T11:29:00", "2024-06-17T13:00:00", drug="Heparin"),
        "route": "IV",
        "frequency": "CONTINUOUS",
    }
    mars = [
        _mar("ORD-ADM-M03", "2024-06-15T12:10:00", drug="Heparin"),
        _mar("ORD-ADM-M03-INFUSION", "2024-06-15T12:06:58", drug="Heparin"),
    ]
    out = _bb_medication_admins(_ctx([bolus, infusion], mars))
    assert len(out) == 2
    assert _exported_keys(out) == _cif_keys(mars)


def test_every_cif_administration_of_a_record_is_exported() -> None:
    orders = [_order(f"ORD-{i}", "2024-06-16T07:00:00", "2024-06-18T09:00:00", drug=d) for i, d in enumerate("ABA")]
    mars = [
        _mar("ORD-0", "2024-06-16T08:00:00", drug="A"),
        _mar("ORD-1", "2024-06-16T08:05:00", drug="B"),
        _mar("ORD-2", "2024-06-16T08:20:00", drug="A"),
        _mar("ORD-0", "2024-06-16T08:40:00", drug="A"),
        _mar("ORD-0", "2024-06-17T08:00:00", drug="A"),
    ]
    out = _bb_medication_admins(_ctx(orders, mars))
    assert _exported_keys(out) == _cif_keys(mars)
    assert len(out) == len(mars)
