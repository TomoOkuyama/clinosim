"""Release-catalog providers for the units of measure of every Quantity the export writes.

``release_catalog.py`` lists every code a version can emit; this module adds the ``unit`` lines (Issue #5136). A
``unit`` line states which UCUM code a Quantity carries at which element: the result and reference range of an
Observation, the dose, rate and amount of a medication, a length of stay, a supply duration, a goal target, a
co-payment. The units come from fixed reference data (the analyte units, the vital-sign definitions, the dose texts
of the protocols, the infusion defaults, the care goals), so they are listed, resolved through the functions the FHIR
builders use (``ucum_quantity``, ``parse_dose_string``, ``is_rate_unit``). Each provider emits a minimal resource with
a Quantity at the element the builder writes it at, so the shared ``UsedCodesCatalog`` reads it the same way as a
real resource. The result is an upper bound: a unit is listed at every element its kind of quantity can appear at.

Where a builder writes a unit as a literal (the day, minute and percent units, the screening and sleep-study units),
this module names the same constant or literal; the subset test of a generated dataset (Issue #3763) fails when a
builder starts to write a unit that is not listed here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

Emit = Callable[[dict[str, Any]], None]


def _quantity(unit: str, code: str | None = None) -> dict[str, Any]:
    from clinosim.codes.ucum import ucum_quantity

    return ucum_quantity(1, unit, code=code)


# ---- observations ---------------------------------------------------------------------------------------------


def _observation_units() -> list[tuple[str, str | None]]:
    """``(unit, UCUM code override)`` of every Observation value: the analytes, the vital signs, the body
    measurements, the intake and output volumes, the scored scales, the screening answers and the sleep study."""
    from clinosim.modules.observation.engine import LAB_UNITS
    from clinosim.modules.output.fhir_r4.labs import _reference_ranges as rr
    from clinosim.modules.output.fhir_r4.labs.anthropometrics import _UNIT_UCUM
    from clinosim.modules.output.fhir_r4.procedures.nursing import _VOLUME_PER_DAY_UCUM, _VOLUME_PER_DAY_UNIT

    units: list[tuple[str, str | None]] = [(u, None) for u in LAB_UNITS.values()]
    units += [(v.unit, None) for v in vars(rr).values() if isinstance(v, rr.VitalSignReferenceRange)]
    units += [(u, None) for u in _UNIT_UCUM.values()]
    units += [
        (_VOLUME_PER_DAY_UNIT, _VOLUME_PER_DAY_UCUM),
        # Literals of the builders: the sleep-study apnea-hypopnea index (simulator/sleep_study.py, which the output
        # package does not import), the scored scales (labs/stage_scale_observations.py, newborn/fhir_emit.py),
        # the screening answers of exercise (assessments/screening.py) and the neonatal bilirubin (mg/dL) and
        # transcutaneous percent readings (newborn/fhir_emit.py).
        ("L/min", None),  # the inhaled oxygen flow Observation (labs/observations.py)
        ("{events}/h", None),
        ("{score}", None),
        ("days per week", "d/wk"),
        ("minutes per day", "min/d"),
        ("mg/dL", None),
        ("%", None),
    ]
    return list(dict.fromkeys(units))


def _observations(emit: Emit, country: str, lang: str) -> None:
    """Observation.valueQuantity of every unit, the reference range of a vital sign and the components of the
    blood-pressure panel and the pulse-oximetry flow."""
    from clinosim.modules.output.fhir_r4.labs import _reference_ranges as rr

    for unit, code in _observation_units():
        q = _quantity(unit, code)
        emit({"resourceType": "Observation", "valueQuantity": q})
        emit({"resourceType": "Observation", "referenceRange": [{"low": q, "high": q}]})
    # A scale scored as a band (EDSS) states its value as a range of scores (labs/stage_scale_observations.py).
    from clinosim.modules.output.fhir_r4.labs.stage_scale_observations import _SCALE_SPECS, _value_element

    for spec in _SCALE_SPECS.values():
        if spec.value_key == "valueRange":
            emit({"resourceType": "Observation", "valueRange": _value_element(spec, (0, 1))})
    vital_units = {v.unit for v in vars(rr).values() if isinstance(v, rr.VitalSignReferenceRange)}
    # A component states a blood pressure (mm[Hg]) or the inhaled oxygen flow (L/min, labs/observations.py).
    for unit in (*sorted(vital_units), "mm[Hg]", "L/min"):
        q = _quantity(unit)
        emit(
            {
                "resourceType": "Observation",
                "component": [{"valueQuantity": q, "referenceRange": [{"low": q, "high": q}]}],
            }
        )


# ---- medications ----------------------------------------------------------------------------------------------


def _reference_yaml_files() -> list[Path]:
    """The reference-data YAML files that state order texts: the module tables and the locale tables."""
    import clinosim

    root = Path(clinosim.__file__).parent
    files = [*root.glob("modules/*/reference_data/*.yaml"), *root.glob("locale/**/*.yaml")]
    return sorted(files)


# The keys of the reference YAML whose text is an order's dose ("500mg PO BID") or an order's name that states one
# ("IV normal saline 1L").
_DOSE_TEXT_KEYS = frozenset({"dose", "dose_text", "dosage", "regimen", "name", "display_name"})


def _dose_texts(node: Any, key: str | None = None) -> Iterable[str]:
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _dose_texts(v, str(k))
    elif isinstance(node, list):
        for v in node:
            yield from _dose_texts(v, key)
    elif isinstance(node, str) and key in _DOSE_TEXT_KEYS:
        yield node


def _order_entry_units(node: Any) -> Iterable[str]:
    """The ``unit`` of every order entry of the reference data that states its dose as a number beside the unit
    (``{drug_name: ..., dose: 1.0, unit: g/h}``, the orders of ``locale/shared/perinatal.yaml``)."""
    if isinstance(node, dict):
        if "drug_name" in node and "dose" in node and isinstance(node.get("unit"), str):
            yield node["unit"]
        for value in node.values():
            yield from _order_entry_units(value)
    elif isinstance(node, list):
        for value in node:
            yield from _order_entry_units(value)


def _dose_and_rate_units() -> tuple[list[str], list[str]]:
    """``(dose units, rate units)`` of the orders: the unit ``parse_dose_string`` reads from every dose text of the
    reference data, the unit of every order entry that states one beside a numeric dose, the units of the RxNorm
    and YJ products, and the rate units of the infusion defaults."""
    from clinosim.codes.drugs import all_drug_ids, jp_strength_products, rxnorm_scd_products
    from clinosim.datafiles import load_data_yaml
    from clinosim.locale.loader import load_iv_infusion_defaults
    from clinosim.modules.order.engine import parse_dose_string
    from clinosim.modules.output.fhir_r4.lib.dosage import is_rate_unit

    found: dict[str, None] = {}
    for path in _reference_yaml_files():
        data = load_data_yaml(path)
        for text in _dose_texts(data):
            unit = parse_dose_string(text).get("dose_unit")
            if unit:
                found[str(unit)] = None
        for unit in _order_entry_units(data):
            found[unit] = None
    for drug_id in all_drug_ids():
        for products in rxnorm_scd_products(drug_id).values():
            for _rxcui, _strength, unit in products:
                found[str(unit)] = None
        if jp_strength_products(drug_id):
            found["mg"] = None  # a YJ product states its strength in mg (release_catalog._medications)
    infusion = load_iv_infusion_defaults() or {}
    for entry in [*(infusion.get("drugs") or {}).values(), infusion.get("default") or {}]:
        unit = (entry or {}).get("rate_unit")
        if unit:
            found[str(unit)] = None
    # A per-kg or per-m2 dose is prescribed in absolute amounts for the patient (``prescribed_absolute_dose``,
    # ``absolute_rate``): "mg/kg" as mg, "U/kg/h" as U/h.
    for unit in list(found):
        absolute = re.sub(r"/(kg|m2)\b", "", unit)
        if absolute != unit and absolute:
            found[absolute] = None
    units = list(found)
    return [u for u in units if not is_rate_unit(u)], [u for u in units if is_rate_unit(u)]


def _medications(emit: Emit, country: str, lang: str) -> None:
    """The dose, rate and dispensed amount of the orders, administrations, dispenses and statements, and the supply
    duration of an order and a dispense (a day)."""
    from clinosim.modules.output.fhir_r4.lib.sig_dose import sig_dose_codes
    from clinosim.modules.output.fhir_r4.lib.supply import load_dispensable_unit_codes

    doses, rates = _dose_and_rate_units()
    for unit in doses:
        q = _quantity(unit)
        and_rate = [{"doseQuantity": q}]
        emit({"resourceType": "MedicationRequest", "dosageInstruction": [{"doseAndRate": and_rate}]})
        emit({"resourceType": "MedicationAdministration", "dosage": {"dose": q}})
        emit({"resourceType": "MedicationDispense", "dosageInstruction": [{"doseAndRate": and_rate}], "quantity": q})
        emit({"resourceType": "MedicationStatement", "dosage": [{"doseAndRate": and_rate}]})
        if q.get("code") in load_dispensable_unit_codes():
            emit({"resourceType": "MedicationRequest", "dispenseRequest": {"quantity": q}})
    # The amounts a dose instruction states in words (drops, centimetres of ointment).
    for code in sorted(sig_dose_codes()):
        q = _quantity(code, code)
        and_rate = [{"doseQuantity": q}]
        emit({"resourceType": "MedicationRequest", "dosageInstruction": [{"doseAndRate": and_rate}]})
        emit({"resourceType": "MedicationAdministration", "dosage": {"dose": q}})
        emit({"resourceType": "MedicationDispense", "dosageInstruction": [{"doseAndRate": and_rate}]})
    for unit in rates:
        q = _quantity(unit)
        emit({"resourceType": "MedicationRequest", "dosageInstruction": [{"doseAndRate": [{"rateQuantity": q}]}]})
        emit({"resourceType": "MedicationAdministration", "dosage": {"rateQuantity": q}})
    day = _quantity("d")
    emit({"resourceType": "MedicationRequest", "dispenseRequest": {"expectedSupplyDuration": day}})
    emit({"resourceType": "MedicationDispense", "daysSupply": day})
    emit({"resourceType": "MedicationRequest", "dosageInstruction": [{"timing": {"repeat": {"boundsDuration": day}}}]})
    # A dispense repeats the instruction of its prescription, the length of a phase included (Issue #5345).
    emit({"resourceType": "MedicationDispense", "dosageInstruction": [{"timing": {"repeat": {"boundsDuration": day}}}]})


# ---- other quantities -----------------------------------------------------------------------------------------


def _other_quantities(emit: Emit, country: str, lang: str) -> None:
    """The length of an encounter (days, or minutes below a day), the dose of an immunization (mL), the goal targets
    and the co-payment percentage of a coverage."""
    from clinosim.modules.output.fhir_r4.conditions.care_goals import load_care_goals
    from clinosim.modules.output.fhir_r4.conditions.goal import _target

    emit({"resourceType": "Encounter", "length": _quantity("d")})
    emit({"resourceType": "Encounter", "length": _quantity("min")})
    emit({"resourceType": "Immunization", "doseQuantity": _quantity("mL")})
    emit({"resourceType": "Coverage", "costToBeneficiary": [{"valueQuantity": _quantity("%")}]})
    for rule in load_care_goals().rules:
        emit({"resourceType": "Goal", "target": [_target(t, lang) for t in rule.targets]})


def providers() -> tuple[Callable[[Emit, str, str], None], ...]:
    """The providers of this module, in the order the release catalog runs them."""
    return (_observations, _medications, _other_quantities)
