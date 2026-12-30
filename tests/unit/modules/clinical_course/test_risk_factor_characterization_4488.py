"""Characterization of the complication risk-factor vocabulary (Issue #4488).

Every risk-factor name of the shipped disease YAMLs, every name of the
vocabulary tables and a few malformed strings are evaluated on a fixed grid of
states, patients, stay days, severities and stay contexts. The stored
signature (how many grid points are True and a digest of the whole result
string) was recorded with the resolution chain that preceded the predicate
registry; the registry must reproduce it name by name, and must report the same
names as supported.

Regenerate (only when a change of a name's meaning is intended and reviewed)::

    PYTHONPATH=. python -m tests.unit.modules.clinical_course.test_risk_factor_characterization_4488 --write
"""

from __future__ import annotations

import hashlib
import itertools
import json
import sys
from pathlib import Path
from typing import Any

import pytest

import clinosim
from clinosim.codes.valuesets import concept_group
from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course import complication_risk_conditions as vocab
from clinosim.modules.clinical_course.complication_risk_conditions import ComplicationContext
from clinosim.modules.clinical_course.engine import (
    RISK_FACTOR_PREDICATES,
    _evaluate_risk_condition,
    is_supported_risk_condition,
)
from clinosim.modules.disease.severity import EVALUABLE_CONDITIONS
from clinosim.modules.physiology.engine import canonical_state_vars
from clinosim.types.clinical import PhysiologicalState
from clinosim.types.patient import ChronicCondition, PatientPhysiologicalProfile, PatientProfile

pytestmark = pytest.mark.unit

SIGNATURES = Path(__file__).with_name("risk_factor_characterization_4488.json")
_DISEASE_YAMLS = Path(clinosim.__file__).parent / "modules" / "disease" / "reference_data"

# Strings outside the shipped vocabulary that exercise the edges of the chain.
_EDGE_STRINGS = (
    "",
    "not_a_condition",
    "age_over_x",
    "age_under_",
    "age >= 70",
    "age < 18",
    "immobility_days > 3",
    "immobility_days >= 3",
    "immobility_days>5",
    "inflammation_level > 0.5",
    "inflammation_level == 0.5",
    "Inflammation_level > 0.5",
    "  renal_function<0.5 ",
    "unknown_var > 0.1",
    "delirium_susceptibility > 0.5",
    "dvt_susceptibility >= 0.3",
    "volume_status <= -0.3",
)


def yaml_risk_factor_names() -> set[str]:
    """Every ``complications[].risk_factors[].condition`` of the shipped disease YAMLs."""
    names: set[str] = set()
    for path in sorted(_DISEASE_YAMLS.glob("*.yaml")):
        for comp in (load_data_yaml(path) or {}).get("complications") or []:
            for rf in comp.get("risk_factors") or []:
                names.add(str(rf.get("condition", "")))
    return names


def characterized_names() -> list[str]:
    tables = (
        set(vocab.STATE_ALIASES)
        | set(vocab.SEVERITY_ALIASES)
        | set(vocab.CONTEXT_RESOLVED)
        | set(vocab.CONTEXT_CONDITIONS)
        | set(vocab.PATIENT_CONDITIONS)
        | set(EVALUABLE_CONDITIONS)
        | {"severity_severe", "female", "immobility", "malnutrition", "malnutrition"}
    )
    return sorted(yaml_risk_factor_names() | tables | set(_EDGE_STRINGS))


def _states() -> list[PhysiologicalState]:
    states = [PhysiologicalState()]
    for value in (-0.6, -0.1, 0.2, 0.4, 0.7, 0.95):
        state = PhysiologicalState()
        for var in sorted(canonical_state_vars()):
            if hasattr(state, var):
                setattr(state, var, value)
        states.append(state)
    return states


def _patients() -> list[PatientProfile]:
    groups = sorted(vocab.PATIENT_CONDITIONS)
    every = [ChronicCondition(code=concept_group(g).members[0]) for g in groups]
    half = every[::2]
    rich = PatientProfile(age=85, sex="F", bmi=33.0, chronic_conditions=every)
    rich.smoking_status = "current"
    rich.physiological_profile = PatientPhysiologicalProfile(delirium_susceptibility=0.8, dvt_susceptibility=0.8)
    child = PatientProfile(age=4, sex="M", bmi=16.0)
    child.physiological_profile = PatientPhysiologicalProfile(delirium_susceptibility=0.05, dvt_susceptibility=0.05)
    thin = PatientProfile(age=70, sex="M", bmi=17.0, chronic_conditions=half)
    thin.smoking_status = "former"
    adult = PatientProfile(age=30, sex="F", bmi=25.0, chronic_conditions=every[1::2])
    no_profile = PatientProfile(age=66, sex="F", bmi=31.0, chronic_conditions=every[:3])
    no_profile.physiological_profile = None  # type: ignore[assignment]
    return [PatientProfile(), rich, child, thin, adult, no_profile]


def _stay_labs() -> list[Any]:
    """Results beyond every limit of the stay_lab names (Issue #4555): the first K is 3.2, the latest 2.8."""
    from datetime import datetime, timedelta
    from types import SimpleNamespace

    t0 = datetime(2025, 1, 1, 8)
    rows = [("K", 3.2), ("K", 2.8), ("BUN", 120.0), ("PT_INR", 3.0), ("Plt", 40.0), ("Na", 120.0), ("pH", 6.9)]
    rows += [("Mg", 1.2), ("pCO2", 60.0), ("T_Bil", 3.0)]
    return [
        SimpleNamespace(lab_name=lab, value=v, result_datetime=t0 + timedelta(hours=i), flag=None)
        for i, (lab, v) in enumerate(rows)
    ]


def _contexts() -> list[ComplicationContext | None]:
    full = ComplicationContext(
        icu_day=1,
        intubated_day=2,
        surgery_day=0,
        antibiotic_start_day=0,
        medications={
            "MORPHINE",
            "LEVOFLOXACIN",
            "IBUPROFEN",
            "HEPARIN",
            "PREDNISOLONE",
            "OMEPRAZOLE",
            "LORAZEPAM",
            "FUROSEMIDE",
            "LISINOPRIL",
            "CLINDAMYCIN",
            "APIXABAN",
            "ENOXAPARIN",
            # the medications of the stay_medication names (Issue #4555)
            "ASPIRIN",
            "TICAGRELOR",
            "ALTEPLASE",
            "METOPROLOL",
            "DILTIAZEM",
        },
        home_medications={"PREDNISOLONE", "WARFARIN"},
        procedure_types={"urinary_catheter", "central_line"},
        dvt_prophylaxis=True,
        lab_results=_stay_labs(),
    )
    sparse = ComplicationContext(icu_day=5, medications={"CEFTRIAXONE"}, dvt_prophylaxis=False)
    return [None, ComplicationContext(), full, sparse]


def grid() -> list[tuple[Any, Any, int, str, Any]]:
    return list(
        itertools.product(_states(), _patients(), (0, 2, 3, 8, 15), ("mild", "moderate", "severe"), _contexts())
    )


def signatures() -> dict[str, dict[str, Any]]:
    points = grid()
    out: dict[str, dict[str, Any]] = {}
    for name in characterized_names():
        bits = "".join(
            "1" if _evaluate_risk_condition(name, state, patient, day, severity, ctx) else "0"
            for state, patient, day, severity, ctx in points
        )
        out[name] = {
            "supported": is_supported_risk_condition(name),
            "true": bits.count("1"),
            "sha256": hashlib.sha256(bits.encode()).hexdigest()[:16],
        }
    return out


# Malformed edge strings the chain accepted by their prefix and that could only evaluate
# False; since Issue #4490 the name families match in full and the loader rejects them.
# Their evaluation is unchanged (False everywhere); only ``supported`` changed.
_REJECTED_SINCE_4490 = frozenset({"age_over_x", "age_under_", "immobility_days >= 3"})


# Names the record decides from the person's history (Issue #4676: planned when recorded); the grid
# patients have no earlier stay, so they are False on every grid point and supported since.
_HISTORY_SINCE_4676 = frozenset({"prior_icu_for_asthma"})


def test_every_name_evaluates_as_recorded_on_the_grid() -> None:
    recorded = json.loads(SIGNATURES.read_text(encoding="utf-8"))
    for name in _REJECTED_SINCE_4490:
        recorded[name] = {**recorded[name], "supported": False}
    for name in _HISTORY_SINCE_4676:
        recorded[name] = {**recorded[name], "supported": True}
    current = signatures()
    assert set(current) >= set(recorded), sorted(set(recorded) - set(current))
    changed = {name: (recorded[name], current[name]) for name in recorded if recorded[name] != current[name]}
    assert not changed, changed


def test_the_grid_exercises_every_supported_name() -> None:
    """A supported name that is False on every grid point would make the comparison vacuous. Only the names
    read from the person's earlier stays are (the grid patients have none); the malformed edge strings are
    recorded as unsupported since the signatures were recorded again for Issue #5359 (the canonical condition
    names; every renamed name reproduced its recorded signature on the grid of that time)."""
    recorded = json.loads(SIGNATURES.read_text(encoding="utf-8"))
    never_true = sorted(n for n, sig in recorded.items() if sig["supported"] and sig["true"] == 0)
    assert never_true and all(RISK_FACTOR_PREDICATES.resolve(n).kind == "history" for n in never_true), never_true
    assert all(not recorded[n]["supported"] for n in _REJECTED_SINCE_4490)
    assert all(RISK_FACTOR_PREDICATES.resolve(n) is None for n in _REJECTED_SINCE_4490)
    assert all(RISK_FACTOR_PREDICATES.resolve(n).kind == "history" for n in _HISTORY_SINCE_4676)


if __name__ == "__main__" and "--write" in sys.argv:
    SIGNATURES.write_text(json.dumps(signatures(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
