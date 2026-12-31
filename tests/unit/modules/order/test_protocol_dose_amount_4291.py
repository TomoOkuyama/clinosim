"""A protocol dose written in milliequivalents is an order dose, and no
administration records the drug name as its dose (Issue #4291).

The diabetic ketoacidosis potassium chloride was written as a concentration in
the IV fluids ("20-40 mEq/L in IV fluids") and the dose parser read no amount
in "mEq", so its order had no dose and every administration fell back to the
drug name; the FHIR export filled the catalog infusion rate the CIF lacked.
"""

from __future__ import annotations

import ast
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.order.engine import enrich_medication_order, parse_dose_string, protocol_medication_orders
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.order.placed_order_mar import administrations_for
from clinosim.types.encounter import Order, OrderStatus, OrderType

pytestmark = pytest.mark.unit

_DISEASES = Path(__file__).resolve().parents[4] / "clinosim" / "modules" / "disease" / "reference_data"
# A dose text that states an amount or a rate: a number and a unit.
_STATES_AMOUNT = re.compile(r"\d+(?:\.\d+)?\s*(?:mg|g|mcg|ug|mL|L|IU|U|units?|mEq)\b", re.IGNORECASE)
_COUNTRIES = {"japan": "JP", "us": "US"}


def _protocol_entries() -> list[tuple[str, str, str, dict]]:
    """Every drug entry of every disease protocol, except ``discharge_oral``
    (the discharge prescription resolves its own dose: ``home_dose`` /
    ``start_dose``)."""
    out = []
    for path in sorted(_DISEASES.glob("*.yaml")):
        drugs = load_disease_protocol(path.stem).drugs or {}
        for block, by_country in drugs.items():
            if block == "discharge_oral" or not isinstance(by_country, dict):
                continue
            for country_key, entries in by_country.items():
                if country_key not in _COUNTRIES:
                    continue
                for entry in [entries] if isinstance(entries, dict) else entries or []:
                    if isinstance(entry, dict) and (entry.get("drug_id") or entry.get("drug_name")):
                        out.append((path.stem, block, country_key, entry))
    return out


def _orders(entry: dict, country_key: str) -> list[Order]:
    orders = protocol_medication_orders(
        entry,
        order_id="ORD-4291",
        encounter_id="ENC-4291",
        patient_id="POP-4291",
        country=_COUNTRIES[country_key],
        ordered_datetime=datetime(2025, 7, 1, 10, 0),
        ordered_by="DR-1",
    )
    return [enrich_medication_order(o) for o in orders]


@pytest.mark.parametrize(
    ("text", "quantity", "unit"),
    [
        ("5 mEq/h IV continuous infusion", 5.0, "mEq/h"),
        ("10mEq/h", 10.0, "mEq/h"),
        ("100 mEq IV", 100.0, "mEq"),
        ("50 mEq IV", 50.0, "mEq"),
    ],
)
def test_a_milliequivalent_dose_is_parsed(text: str, quantity: float, unit: str) -> None:
    parsed = parse_dose_string(text)
    assert (parsed.get("dose_quantity"), parsed.get("dose_unit")) == (quantity, unit)


def test_a_per_litre_concentration_is_not_a_dose() -> None:
    # "20 mEq/L" is the strength of the fluid, not an amount given.
    assert parse_dose_string("20 mEq/L in IV fluids").get("dose_quantity") is None


def test_every_protocol_dose_that_states_an_amount_gives_an_order_dose() -> None:
    missing = [
        (disease, block, country_key, entry.get("dose"), o.order_id)
        for disease, block, country_key, entry in _protocol_entries()
        if _STATES_AMOUNT.search(str(entry.get("dose") or ""))
        for o in _orders(entry, country_key)
        if o.dose_quantity is None or not o.dose_unit
    ]
    assert missing == []


@pytest.mark.parametrize(("country_key", "rate"), [("japan", 4.0), ("us", 5.0)])
def test_ketoacidosis_potassium_is_an_infusion_rate(country_key: str, rate: float) -> None:
    # US: ADA 20 mmol/L at 250 mL/h, within the label's 10 mEq/hour and 200 mEq
    # a day; JP: within the insert's 20 mEq/hr and 100 mEq a day.
    drugs = load_disease_protocol("diabetic_ketoacidosis").drugs
    (entry,) = [e for e in drugs["first_line"][country_key] if e.get("drug_id") == "potassium_chloride"]
    (order,) = _orders(entry, country_key)
    assert (order.dose_quantity, order.dose_unit, order.frequency) == (rate, "mEq/h", "continuous")


class _StubRoster:
    members: list = []

    def get_by_role(self, role: str, department: str | None = None) -> list:
        return []


def _dose_less_order(**kw) -> Order:
    return Order(
        order_id="ORD-4291-TOPICAL",
        encounter_id="ENC-4291",
        patient_id="POP-4291",
        order_type=OrderType.MEDICATION,
        order_code="",
        display_name="Silver sulfadiazine",
        urgency="routine",
        clinical_intent="",
        ordered_datetime=datetime(2025, 7, 1, 6, 0),
        ordered_by="DR-1",
        status=OrderStatus.PLACED,
        route="topical",
        frequency="bid",
        **kw,
    )


@pytest.mark.parametrize("single_dose", [False, True])
def test_the_mar_never_records_the_drug_name_as_the_dose(patient_factory, single_dose: bool) -> None:
    order = _dose_less_order(single_dose=single_dose)
    mars = generate_mar(
        patient_factory(patient_id="POP-4291"),
        [order],
        day=0,
        admission_datetime=datetime(2025, 7, 1, 5, 0),
        roster=_StubRoster(),  # type: ignore[arg-type]
        rng=np.random.default_rng(42),
    )
    assert mars
    assert {m.dose for m in mars} == {""}


def test_the_mar_records_the_authored_dose_instruction(patient_factory) -> None:
    order = _dose_less_order(dose_text_en="Apply a thin layer")
    mars = generate_mar(
        patient_factory(patient_id="POP-4291"),
        [order],
        day=0,
        admission_datetime=datetime(2025, 7, 1, 5, 0),
        roster=_StubRoster(),  # type: ignore[arg-type]
        rng=np.random.default_rng(42),
    )
    assert {m.dose for m in mars} == {"Apply a thin layer"}


def test_placed_order_administrations_never_record_the_drug_name_as_the_dose() -> None:
    (mar,) = administrations_for(_dose_less_order(), [datetime(2025, 7, 1, 9, 0)], "RN-1")
    assert mar.dose == ""


@pytest.mark.parametrize("dose_text", ["", "Give 1 tablet"])
def test_a_missed_single_dose_never_records_the_drug_name_as_the_dose(patient_factory, dose_text: str) -> None:
    # The one-time order is dated after the last stay day, so the daily MAR never
    # reaches it and ``missed_single_doses`` builds its administration (Issue #4334).
    from clinosim.simulator.medication_pipeline import missed_single_doses

    order = _dose_less_order(single_dose=True, dose_text_en=dose_text)
    order.frequency = "once"
    (caught,) = missed_single_doses(
        patient_factory(patient_id="POP-4291"),
        [order],
        [],
        datetime(2025, 7, 1, 5, 0),
        datetime(2025, 7, 3, 5, 0),
        roster=None,
    )
    assert caught.dose == dose_text


_SRC_ROOT = Path(__file__).resolve().parents[4] / "clinosim"
_NAME_ATTRS = {"display_name", "drug_name"}


def _drug_name_dose_writers() -> list[str]:
    """Every ``MedicationAdministration(... dose=<expr>)`` whose expression reads a
    drug name attribute (``display_name`` / ``drug_name``)."""
    bad = []
    for path in sorted(_SRC_ROOT.rglob("*.py")):
        if "types" in path.relative_to(_SRC_ROOT).parts[:1]:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "MedicationAdministration"):
                continue
            for kw in node.keywords:
                if kw.arg != "dose":
                    continue
                names = {n.attr for n in ast.walk(kw.value) if isinstance(n, ast.Attribute)}
                names |= {n.id for n in ast.walk(kw.value) if isinstance(n, ast.Name)}
                if names & _NAME_ATTRS:
                    bad.append(f"{path.relative_to(_SRC_ROOT)}:{node.lineno}")
    return bad


def test_no_writer_of_an_administration_uses_the_drug_name_as_the_dose() -> None:
    assert _drug_name_dose_writers() == []
