"""The checks behind `clinosim check-attributes`: every declared person attribute is read where its
declaration says, and the numbers that show its effect in a generated cohort.

An attribute that is drawn and exported but read by no decision changes nothing a patient experiences.
:func:`check_person_attributes` compares each `acts_on` line of a declaration
(`clinical_course/reference_data/person_attributes/<id>.yaml`) with the files the decision point reads,
and :func:`cohort_indicators` counts the declared indicators per level in a cohort directory. Nothing here
draws a random number or changes a record. See `docs/design-guides/person-attributes-spec.md` (Issue #5362).
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import clinosim
from clinosim.codes.valuesets import has_condition, patient_condition_names
from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.decision_points import DECISION_POINTS
from clinosim.modules.clinical_course.person_attributes import (
    BY,
    CATEGORY,
    CONDITION,
    OWN_TABLE,
    PersonAttribute,
    load_person_attributes,
)
from clinosim.modules.clinical_course.risk_factors import country_multipliers
from clinosim.simulator.helpers import load_all_disease_protocols

__all__ = ["check_person_attributes", "cohort_indicators", "condition_names_of", "written_names"]

_PKG = Path(clinosim.__file__).parent
_ROOT = _PKG.parent

_DISEASE_LISTS = {"modifiers": "severity", "archetype_modifiers": "course_archetype", "risk_factors": "complication"}
"""The list keys of a disease protocol that hold condition names, with the decision point that reads each."""

_HOME_DISPOSITIONS = frozenset({"home"})
_INPATIENT = "inpatient"


def _entries(node: Any) -> Iterator[Mapping[str, Any]]:
    """Every mapping under `node` that names a `condition` or a `by` attribute."""
    if isinstance(node, Mapping):
        if isinstance(node.get("condition"), str) or isinstance(node.get("by"), str):
            yield node
        for value in node.values():
            yield from _entries(value)
    elif isinstance(node, list):
        for value in node:
            yield from _entries(value)


def _lists(node: Any, keys: Mapping[str, str]) -> Iterator[tuple[str, Any]]:
    """(decision point, content) of every value under `node` whose key is one of `keys`."""
    if isinstance(node, Mapping):
        for key, value in node.items():
            if key in keys:
                yield keys[key], value
            else:
                yield from _lists(value, keys)
    elif isinstance(node, list):
        for value in node:
            yield from _lists(value, keys)


def written_names() -> dict[str, dict[str, set[str]]]:
    """What the shipped YAML names at each decision point: `{decision point: {"condition": names, "by":
    attribute ids}}`, read from the disease protocols, the incidence tables of every country and the
    yearly-onset files."""
    found: dict[str, dict[str, set[str]]] = {p.name: {CONDITION: set(), BY: set()} for p in DECISION_POINTS}

    def add(point: str, content: Any) -> None:
        for entry in _entries(content):
            if isinstance(entry.get("condition"), str):
                found[point][CONDITION].add(entry["condition"])
            if isinstance(entry.get("by"), str):
                found[point][BY].add(entry["by"])

    for protocol in load_all_disease_protocols().values():
        for point, content in _lists(protocol.model_dump(), _DISEASE_LISTS):
            add(point, content)
    for path in sorted((_PKG / "locale").glob("*/demographics.yaml")):
        for disease in (load_data_yaml(path).get("disease_incidence") or {}).values():
            if isinstance(disease, Mapping):
                add("acute_incidence", disease.get("risk_factors"))
    for path in sorted((_PKG / "locale" / "shared" / "longitudinal").glob("*/*.yaml")):
        add("chronic_onset", load_data_yaml(path).get("risk_factors"))
    return found


def condition_names_of(attribute: PersonAttribute) -> set[str]:
    """The condition names that hold because of `attribute`: the ones it declares, and the code groups of
    `codes/data/valuesets.yaml` that contain a chronic code one of its levels brings."""
    names = {condition.name for condition in attribute.conditions}
    for derived in attribute.derived_conditions:
        person = SimpleNamespace(chronic_conditions=[derived.icd_code])
        names |= {name for name in patient_condition_names() if has_condition(person, name)}
    return names


def _function_exists(reference: str) -> bool:
    module_name, _, function = reference.partition(":")
    try:
        return callable(getattr(importlib.import_module(module_name), function, None))
    except ImportError:
        return False


def _load_locale_table(path: Path, key: str) -> Any:
    node: Any = load_data_yaml(path)
    for part in key.split("."):
        node = node.get(part) if isinstance(node, Mapping) else None
    return node


def _attribute_faults(attribute: PersonAttribute, written: Mapping[str, Mapping[str, set[str]]]) -> list[str]:
    where = f"{attribute.id}.yaml"
    faults: list[str] = []
    names = condition_names_of(attribute)
    for entry in attribute.acts_on:
        at = written[entry.decision_point]
        if entry.through == CONDITION and not names & at[CONDITION]:
            faults.append(
                f"{where}: acts_on: no file of {entry.decision_point} names a condition of this attribute "
                f"({', '.join(sorted(names)) or 'it declares none'})"
            )
        if entry.through == BY and attribute.id not in at[BY]:
            faults.append(f"{where}: acts_on: no risk_factors list of {entry.decision_point} has 'by: {attribute.id}'")
        if entry.through == OWN_TABLE:
            source = _ROOT / entry.read_in
            if not source.is_file():
                faults.append(f"{where}: acts_on: {entry.read_in} does not exist")
            elif attribute.field not in source.read_text(encoding="utf-8"):
                faults.append(f"{where}: acts_on: {entry.read_in} does not read '{attribute.field}'")
    for exported in attribute.exported_as:
        source = _ROOT / exported.split(": ")[0]
        if not source.is_file():
            faults.append(f"{where}: exported_as: {exported.split(': ')[0]} does not exist")
        elif attribute.field not in source.read_text(encoding="utf-8"):
            faults.append(f"{where}: exported_as: {exported.split(': ')[0]} does not write '{attribute.field}'")
    distribution = attribute.distribution
    if distribution.sampled_by and not _function_exists(distribution.sampled_by):
        faults.append(f"{where}: distribution.sampled_by: {distribution.sampled_by} does not exist")
    for path in sorted((_PKG / "locale").glob(f"[!_]*/{distribution.file}")):
        table = _load_locale_table(path, distribution.key)
        country = path.parent.name
        if table is None:
            if distribution.form == "by_sex" and not distribution.fallback:
                faults.append(f"{where}: distribution.key: {country}/{distribution.file} has no {distribution.key}")
            continue
        if distribution.form == "by_sex" and attribute.value_type == CATEGORY:
            drawn = {str(level) for by_sex in table.values() for level in (by_sex or {})}
            if drawn - set(attribute.levels):
                faults.append(
                    f"{where}: levels: {country}/{distribution.file} draws {sorted(drawn - set(attribute.levels))}, "
                    "which the declaration does not list"
                )
    return faults


def _country_table_faults() -> list[str]:
    """A fault per line of a yearly-onset file that takes its multipliers from a country table
    (`multipliers_from`) no country lists a number in for the code of the event: the line would do nothing."""
    countries = [load_data_yaml(path) for path in sorted((_PKG / "locale").glob("[!_]*/demographics.yaml"))]
    faults: list[str] = []
    for path in sorted((_PKG / "locale" / "shared" / "longitudinal").glob("*/*.yaml")):
        event = load_data_yaml(path)
        for entry in _entries(event.get("risk_factors")):
            key = entry.get("multipliers_from")
            code = str(event.get("emits_icd") or "")
            if isinstance(key, str) and not any(country_multipliers(demo, key, code) for demo in countries):
                faults.append(f"{path.name}: risk_factors: no country lists a multiplier of {code} under {key}")
    return faults


def check_person_attributes(attributes: Mapping[str, PersonAttribute] | None = None) -> list[str]:
    """Every fault of the declarations as `<file>: <key>: <what is wrong>`; empty when all hold.

    For each `acts_on` line: a condition of the attribute is written in a list of that decision point, or
    a `by` table names the attribute, or the code file of an own table reads the field. The export files
    write the field, the drawing function exists, and a country's table draws only declared levels. A
    yearly-onset line that reads a country table finds a number for its code in at least one country.
    """
    declared = load_person_attributes() if attributes is None else attributes
    written = written_names()
    faults = [fault for attribute in declared.values() for fault in _attribute_faults(attribute, written)]
    return faults + _country_table_faults()


def _records(cohort: Path) -> Iterator[dict[str, Any]]:
    patients = cohort / "cif" / "structural" / "patients"
    if not patients.is_dir():
        raise FileNotFoundError(f"{cohort}: no cif/structural/patients directory (generate with --format cif)")
    for path in sorted(patients.glob("*.json")):
        with open(path, encoding="utf-8") as handle:
            yield json.load(handle)


def _diagnosis(record: Mapping[str, Any]) -> str:
    diagnosis = record.get("clinical_diagnosis") or {}
    return str(diagnosis.get("discharge_diagnosis_code") or diagnosis.get("admission_diagnosis_code") or "")


def cohort_indicators(
    cohort: Path, attribute: PersonAttribute, min_age: int | None = None, max_age: int | None = None
) -> list[dict[str, Any]]:
    """The declared indicators of `attribute` per level in the cohort at `cohort`, one row per level.

    A row is `{"level", "patients", "<measure>[<icd_code>]": value or None}`. The patients of a cohort are
    the people who came to the hospital in the period, so a share is among them and not among residents.
    A number attribute is grouped by its conditions (`obesity` / `not obesity`). `min_age` / `max_age`
    keep the patients of that age, to compare levels that differ in age (retired, widowed).
    """
    conditions = [c for c in attribute.conditions if c.threshold]

    def level_of(patient: Mapping[str, Any]) -> str:
        value = patient.get(attribute.field)
        if attribute.value_type == CATEGORY:
            return str(value or "")
        from clinosim.modules.clinical_course.modifier_conditions import evaluate_person_condition

        person = SimpleNamespace(**{attribute.field: value, "chronic_conditions": [], "age": patient.get("age", 0)})
        held = [c.name for c in conditions if evaluate_person_condition(c.name, person)]
        return held[0] if held else "none of " + " / ".join(c.name for c in conditions)

    people: dict[str, tuple[str, list[str]]] = {}
    stays: dict[str, list[dict[str, Any]]] = {}
    for record in _records(cohort):
        patient = record.get("patient") or {}
        age = int(patient.get("age") or 0)
        if (min_age is not None and age < min_age) or (max_age is not None and age > max_age):
            continue
        level = level_of(patient)
        codes = [str(c.get("code") or "") for c in patient.get("chronic_conditions") or []]
        people.setdefault(str(patient.get("patient_id")), (level, codes))
        for encounter in record.get("encounters") or []:
            stays.setdefault(level, []).append(
                {
                    "code": _diagnosis(record),
                    "type": str(encounter.get("encounter_type") or ""),
                    "severity": str(encounter.get("severity") or ""),
                    "disposition": str(encounter.get("discharge_disposition") or ""),
                    "died": bool(record.get("deceased")),
                }
            )

    def share(part: int, whole: int) -> float | None:
        return round(part / whole, 4) if whole else None

    order = list(attribute.levels) if attribute.value_type == CATEGORY else []
    levels = order + sorted({level for level, _ in people.values()} - set(order))
    rows: list[dict[str, Any]] = []
    for level in levels:
        of_level = [codes for person_level, codes in people.values() if person_level == level]
        encounters = stays.get(level, [])
        row: dict[str, Any] = {"level": level, "patients": len(of_level)}
        for indicator in attribute.effect_indicators:
            code = indicator.icd_code
            label = f"{indicator.measure}[{code}]" if code else indicator.measure
            scoped = [e for e in encounters if not code or e["code"].startswith(code)]
            if indicator.measure == "chronic_condition_share":
                with_code = sum(1 for codes in of_level if any(c.startswith(code) for c in codes))
                row[label] = share(with_code, len(of_level))
            elif indicator.measure == "encounters_per_1000_patients":
                row[label] = round(1000 * len(scoped) / len(of_level), 1) if of_level else None
            elif indicator.measure == "severe_share":
                graded = [e for e in scoped if e["severity"]]
                row[label] = share(sum(1 for e in graded if e["severity"] == "severe"), len(graded))
            else:
                alive = [e for e in scoped if e["type"] == _INPATIENT and e["disposition"] and not e["died"]]
                row[label] = share(sum(1 for e in alive if e["disposition"] not in _HOME_DISPOSITIONS), len(alive))
        rows.append(row)
    return rows
