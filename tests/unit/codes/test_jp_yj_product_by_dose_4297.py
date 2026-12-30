"""Issue #4297: the JP YJ product code of a medication names a product the dose can be given as.

A YJ code names one product, which fixes its strength. The catalog holds one product per
drug and route class (chosen for the usual dose); ``yj_strengths.yaml`` lists the other
strengths, and ``jp_product_for_dose`` picks the product the dose is a whole number of
(the fit rule of the RxNorm SCD selection). When no listed product fits, the request is
emitted without a product code (the eCS ``nocoded`` slice), never with another strength.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.codes import lookup
from clinosim.codes.drugs import (
    _load_yj_strength_table,
    jp_drug_code,
    jp_product_for_dose,
    resolve_drug,
)
from clinosim.codes.yj import is_verified_yj
from clinosim.modules.output.fhir_r4.medications.medications import (
    _JP_MEDICATION_CODE_NOCODED_CS,
    _build_discharge_medication_request,
    _build_medication_admin,
    _build_medication_request,
)

pytestmark = pytest.mark.unit

_EDOXABAN_15, _EDOXABAN_30, _EDOXABAN_60 = "3339002F1020", "3339002F2026", "3339002F3022"
_YJ_URI = "http://capstandard.jp/iyaku.info/CodeSystem/YJ-code"
_REGISTRY = Path(__file__).resolve().parents[3] / "clinosim" / "codes" / "data" / "yj.yaml"


def test_the_catalog_product_of_edoxaban_is_the_60_mg_tablet() -> None:
    assert jp_drug_code("edoxaban", "PO") == _EDOXABAN_60


@pytest.mark.parametrize(
    ("dose", "unit", "expected"),
    [
        (15, "mg", _EDOXABAN_15),
        (30, "mg", _EDOXABAN_30),
        (60, "mg", _EDOXABAN_60),
        (0.03, "g", _EDOXABAN_30),
        (120, "mg", _EDOXABAN_60),  # two 60 mg tablets, the fewest units
        (7.5, "mg", None),  # no listed strength divides it
        (500, "mg", None),
    ],
)
def test_the_dose_selects_the_strength(dose: float, unit: str, expected: str | None) -> None:
    assert jp_product_for_dose(_EDOXABAN_60, dose, unit) == expected


def test_a_dose_no_listed_strength_divides_has_no_product() -> None:
    # aripiprazole: 1 / 3 / 6 / 12 / 24 mg tablets; 7.5 mg is a whole number of none of them.
    assert jp_product_for_dose("1179045F3026", 7.5, "mg") is None
    # ciprofloxacin: 100 / 200 mg tablets.
    assert jp_product_for_dose("6241008F2020", 150, "mg") is None


def test_a_dose_is_given_as_the_product_it_is_a_whole_number_of() -> None:
    assert jp_product_for_dose("1179045F3026", 12, "mg") == "1179045F3026"
    assert jp_product_for_dose("1179045F3026", 15, "mg") == "1179045F1023"  # 5 x 3 mg
    assert jp_product_for_dose("6241008F2020", 500, "mg") == "6241008F1023"  # 5 x 100 mg
    assert jp_product_for_dose("2456001F1345", 30, "mg") == "2456001F1345"  # prednisolone: 6 x 5 mg

    # no unit limit beyond the modelling choice (yj_strength_selection.max_units): see the test below


@pytest.mark.parametrize(
    ("code", "dose", "unit"),
    [
        ("1119400A1031", 30, "mg"),  # not in the strength table
        (_EDOXABAN_60, 30, "mL"),  # not an amount of mass
        (_EDOXABAN_60, 0.5, "mg/kg"),
        (_EDOXABAN_60, None, "mg"),
        (_EDOXABAN_60, 0, "mg"),
    ],
)
def test_a_code_or_dose_that_cannot_be_compared_is_left_as_it_is(code: str, dose: Any, unit: str) -> None:
    assert jp_product_for_dose(code, dose, unit) == code


def _order(drug: str, qty: float, unit: str = "mg") -> dict[str, Any]:
    return {
        "order_id": "ord-1",
        "order_type": "medication",
        "display_name": drug,
        "dose_quantity": qty,
        "dose_unit": unit,
        "route": "PO",
        "frequency": "DAILY",
        "clinical_intent": "home medication (continue)",
        "ordered_datetime": "2026-01-15T10:00:00",
    }


def _mr(order: dict[str, Any]) -> dict[str, Any]:
    return _build_medication_request(
        order,
        patient_id="pt-x",
        country="JP",
        encounter_id="enc-1",
        primary_dx_code="I63",
        encounter_type="outpatient",
        rp_number="1",
        order_in_rp="1",
    )


def _coding(resource: dict[str, Any]) -> dict[str, Any]:
    codings = resource["medicationCodeableConcept"]["coding"]
    assert len(codings) == 1
    return codings[0]


def test_a_30_mg_edoxaban_request_carries_the_30_mg_tablet() -> None:
    resource = _mr(_order("Edoxaban", 30))
    dose = resource["dosageInstruction"][0]["doseAndRate"][0]["doseQuantity"]
    assert dose["value"] == 30
    assert _coding(resource) == {"system": _YJ_URI, "code": _EDOXABAN_30, "display": "リクシアナ錠３０ｍｇ"}


def test_a_60_mg_edoxaban_request_keeps_the_catalog_product() -> None:
    assert _coding(_mr(_order("Edoxaban", 60)))["code"] == _EDOXABAN_60


def test_a_dose_no_product_fits_is_emitted_in_the_nocoded_slice() -> None:
    resource = _mr(_order("Aripiprazole", 7.5))
    assert _coding(resource)["system"] == _JP_MEDICATION_CODE_NOCODED_CS
    assert resource["medicationCodeableConcept"]["text"] == "アリピプラゾール"


def test_a_discharge_prescription_is_coded_by_its_dose() -> None:
    resource = _build_discharge_medication_request(
        {"drug_name": "Edoxaban", "dose": "30 mg", "route": "PO", "duration_days": 14},
        patient_id="P1",
        country="JP",
        encounter_id="ENC1",
        encounter_type="inpatient",
        seq=1,
        authored_on="2026-08-01T09:00:00+09:00",
    )
    assert _coding(resource)["code"] == _EDOXABAN_30


def test_an_administration_is_coded_as_its_request() -> None:
    admin = _build_medication_admin(
        {
            "drug_name": "Edoxaban",
            "scheduled_datetime": "2026-03-12T08:00:00",
            "actual_datetime": "2026-03-12T08:01:00",
            "status": "given",
            "dose": "30.0mg DAILY",
            "route": "PO",
        },
        patient_id="P1",
        index=1,
        country="JP",
        encounter_id="ENC1",
    )
    assert _coding(admin)["code"] == _EDOXABAN_30


def test_us_medications_are_not_touched() -> None:
    resource = _build_medication_request(
        _order("Edoxaban", 30),
        patient_id="pt-x",
        country="US",
        encounter_id="enc-1",
        primary_dx_code="I63",
        encounter_type="outpatient",
        rp_number="1",
        order_in_rp="1",
    )
    assert all(c["system"] != _YJ_URI for c in resource["medicationCodeableConcept"]["coding"])


# --- guards on the strength table ---------------------------------------------


def _products() -> list[tuple[str, str, str, float]]:
    return [
        (drug_id, rc, p.yj, p.strength)
        for drug_id, routes in _load_yj_strength_table().items()
        for rc, products in routes.items()
        for p in products
    ]


def test_every_product_of_the_table_is_a_verified_yj_code_of_the_registry() -> None:
    registry = yaml.safe_load(_REGISTRY.read_text(encoding="utf-8"))["codes"]
    for drug_id, _rc, code, _strength in _products():
        assert code in registry, f"{drug_id}: {code} is not in yj.yaml"
        assert is_verified_yj(code), f"{drug_id}: {code} is not in the MEDIS master subset"


def test_the_catalog_product_of_every_listed_drug_is_in_its_list() -> None:
    for drug_id, routes in _load_yj_strength_table().items():
        for rc, products in routes.items():
            assert resolve_drug(drug_id).yj_by_route[rc] in {p.yj for p in products}


def test_a_strength_agrees_with_the_strength_in_the_product_name() -> None:
    """The name of a product states its strength (``リクシアナ錠３０ｍｇ``): the table's must be that."""
    checked = 0
    for drug_id, _rc, code, strength in _products():
        name = unicodedata.normalize("NFKC", lookup("yj", code, "ja")).replace("µ", "μ")
        m = re.search(r"(\d+(?:\.\d+)?)(mg|μg|g)(?![/a-zA-Z])", name)
        if not m:
            continue
        stated = float(m.group(1)) * {"mg": 1.0, "μg": 0.001, "g": 1000.0}[m.group(2)]
        assert stated == pytest.approx(strength), f"{drug_id} {code} {name}: table says {strength} mg"
        checked += 1
    assert checked > 100


def test_a_dose_of_dozens_of_tablets_has_no_product() -> None:
    """The unit limit is a modelling choice (``yj_strength_selection.max_units``)."""
    from clinosim.codes.drugs import load_drug_catalog

    limit = load_drug_catalog()["yj_strength_selection"]["max_units"]
    assert limit == 10
    prednisolone_5 = "2456001F1345"  # プレドニゾロン錠５ｍｇ（旭化成）; the table also lists the 1 mg tablet
    assert jp_product_for_dose(prednisolone_5, 30, "mg") == prednisolone_5  # six 5 mg tablets
    assert jp_product_for_dose(prednisolone_5, 50, "mg") == prednisolone_5  # ten 5 mg tablets, the limit
    assert jp_product_for_dose(prednisolone_5, 23, "mg") is None  # twenty-three 1 mg tablets
    assert jp_product_for_dose(prednisolone_5, 16, "mg") is None
    assert jp_product_for_dose("3339002F3022", 500, "mg") is None  # not a whole number of any edoxaban tablet


def test_the_adult_strengths_of_lamotrigine_are_listed_with_the_pediatric_ones() -> None:
    from clinosim.codes.drugs import jp_drug_code

    assert jp_drug_code("lamotrigine", "PO") == "1139009F1021"  # the catalog's pediatric 2 mg chewable tablet
    assert jp_product_for_dose("1139009F1021", 200, "mg") == "1139009F4020"  # ラミクタール錠１００ｍｇ x 2
    assert jp_product_for_dose("1139009F1021", 25, "mg") == "1139009F3024"  # ラミクタール錠２５ｍｇ
    assert jp_product_for_dose("1139009F1021", 5, "mg") == "1139009F2028"  # ラミクタール錠小児用５ｍｇ
    assert jp_product_for_dose("1139009F1021", 2, "mg") == "1139009F1021"


def test_a_selection_does_not_reparse_the_drug_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    """``raw_drug_catalog`` parses drugs.yaml on every call and the selection runs for every
    JP medication: it must read its settings once (the cohort slowed down when it did not)."""
    import clinosim.codes.drugs as drugs

    jp_product_for_dose(_EDOXABAN_60, 60, "mg")  # warm every cache
    calls: list[int] = []
    real = drugs.load_drug_catalog
    monkeypatch.setattr(drugs, "load_drug_catalog", lambda: calls.append(1) or real())
    for _ in range(50):
        jp_product_for_dose(_EDOXABAN_60, 30, "mg")
        jp_product_for_dose("3339002F1020", 60, "mg")
    assert calls == []
