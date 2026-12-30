"""Decides what a scheduled screening visit does (which tests and which outputs), by reading the visit's encounter
protocol.

A healthcare-calendar screening (annual exam, mammogram, colonoscopy) runs
the protocol's ``workup`` (labs and imaging, each drawn with its
probability), the ``screening_labs`` recommended for the person's age, sex,
BMI and country, the ``procedures`` every visit performs and the
``treatment`` drugs given for them. The result is the follow-up spec the
outpatient visit simulator takes.

Background: see Issue #2870 for the discussion behind this module.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from clinosim.age_bands import age_band_covers
from clinosim.countries import country_slot
from clinosim.modules.encounter.protocol import load_encounter_condition
from clinosim.types.patient import PatientProfile


def _is_in_countries(countries: list[str] | None, country: str) -> bool:
    return not countries or country_slot(country) in {c.lower() for c in countries}


def screening_lab_applies(lab: dict[str, Any], patient: PatientProfile, country: str) -> bool:
    """Whether the protocol's ``screening_labs`` entry ``lab`` is recommended
    for ``patient`` in ``country`` (age band, sex, minimum BMI)."""
    if not _is_in_countries(lab.get("countries"), country):
        return False
    if not age_band_covers(lab["age"], int(patient.age)):
        return False
    sex = lab.get("sex") or "any"
    if sex != "any" and patient.sex != sex:
        return False
    min_bmi = lab.get("min_bmi")
    return min_bmi is None or float(patient.bmi) >= float(min_bmi)


def _treatment_dose_text(tx: dict[str, Any], slot: str, patient: PatientProfile) -> str:
    """The dose text of treatment entry ``tx`` for country ``slot`` (Issue
    #4655): the label dose of ``locale_dose`` (per kg of the patient's weight
    when it says so, rounded to ``round_to``), else the entry's ``dose``."""
    dose = (tx.get("locale_dose") or {}).get(slot)
    if not dose:
        return str(tx.get("dose") or "")
    amount = float(dose["amount"])
    if dose.get("per_kg"):
        step = float(dose.get("round_to") or 1.0)
        amount = max(step, round(amount * float(patient.weight_kg) / step) * step)
    return f"{amount:g} {dose['unit']}"


def screening_visit_spec(
    condition_id: str, patient: PatientProfile, country: str, rng: np.random.Generator
) -> dict[str, Any]:
    """The follow-up spec of one screening visit of protocol ``condition_id``.

    ``rng`` is the visit's own workup stream: one draw per protocol lab,
    imaging study and treatment, whatever the country filter, so the draws
    do not depend on which entries apply.
    """
    proto = load_encounter_condition(condition_id)
    workup = proto.get("workup") or {}

    labs: list[str] = []
    for item in workup.get("labs") or []:
        if rng.random() < float(item.get("probability", 1.0)) and item["test"] not in labs:
            labs.append(str(item["test"]))
    for lab in proto.get("screening_labs") or []:
        if screening_lab_applies(lab, patient, country) and lab["test"] not in labs:
            labs.append(str(lab["test"]))

    imaging: list[dict[str, Any]] = []
    for item in workup.get("imaging") or []:
        drawn = rng.random() < float(item.get("probability", 1.0))
        if drawn and _is_in_countries(item.get("countries"), country):
            imaging.append(
                {
                    "test": str(item["test"]),
                    "abnormal_rate_by_severity": dict(item.get("abnormal_rate_by_severity") or {}),
                }
            )

    sedation: list[dict[str, Any]] = []
    treatment_drugs: list[dict[str, Any]] = []
    slot = country_slot(country)
    for tx in proto.get("treatment") or []:
        drawn = rng.random() < float(tx.get("probability", 1.0))
        if not (drawn and tx.get("drug_id")):
            continue
        entry: dict[str, Any] = {
            "drug_id": str((tx.get("locale_drug_id") or {}).get(slot) or tx["drug_id"]),
            "dose": _treatment_dose_text(tx, slot, patient),
            "route": tx["route"],
        }
        if tx.get("given_as") == "treatment":
            gate = tx.get("given_when") or {}
            limit = (gate.get("below") or {}).get(slot)
            treatment_drugs.append(
                {
                    **entry,
                    "purpose": dict(tx.get("purpose") or {}),
                    "given_when": {"lab": str(gate["lab"]), "below": float(limit)} if limit is not None else None,
                }
            )
        else:
            sedation.append(entry)

    return {
        "labs": labs,
        "imaging": imaging,
        "procedures": [dict(p) for p in proto.get("procedures") or []],
        "procedural_sedation": sedation,
        "treatment_drugs": treatment_drugs,
        "vitals": bool(workup.get("vitals", True)),
        "visit_length_key": condition_id,
    }
