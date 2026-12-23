"""JP-marketed drugs carry their YJ codes (Issue #3013).

Each code is a row of the MHLW drug-price list (薬価基準収載品目リスト) that clinosim
bundles unmodified (Issue #4928).
"""

from __future__ import annotations

import pytest

from clinosim.codes.drugs import drug_display, jp_drug_code
from clinosim.modules.output.fhir_r4.medications.medications import _resolve_medication_concept

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("drug", "route", "yj"),
    [
        ("midazolam", "IV", "1124401A1052"),  # midazolam injection 10 mg
        ("norepinephrine", "IV", "2451401A1018"),  # noradrenaline injection (統一名収載)
        ("sodium_polystyrene_sulfonate", "PO", "2190009A1048"),  # sodium polystyrene sulfonate powder
        ("lidocaine", "infiltration", "1214400A7055"),  # lidocaine injection 1 %
        ("tetanus_toxoid", "IM", "6322400X2013"),  # adsorbed tetanus toxoid (統一名収載)
        ("butylscopolamine", "IV", "1242401A1315"),  # butylscopolamine injection 20 mg
        ("diphenhydramine", "IV", "4411400A1033"),  # diphenhydramine injection 10 mg
        ("mannitol", "IV", "2190400A5010"),  # D-mannitol injection (統一名収載)
    ],
)
def test_a_jp_marketed_drug_has_its_yj_code(drug: str, route: str, yj: str) -> None:
    assert jp_drug_code(drug, route) == yj


def test_jp_midazolam_injection_is_coded_on_a_medication_request() -> None:
    concept, _ = _resolve_medication_concept("Midazolam 2mg", order_code="", country="JP", route="IV")
    assert concept["coding"][0]["code"] == "1124401A1052"


def test_norepinephrine_has_its_japanese_generic_name() -> None:
    assert drug_display("norepinephrine", "ja") == "ノルアドレナリン"


@pytest.mark.parametrize("drug", ["ferrous_fumarate", "calcium_carbonate_vitamin_d"])
def test_a_drug_with_no_jp_product_has_no_yj_code(drug: str) -> None:
    assert jp_drug_code(drug, "PO") is None
