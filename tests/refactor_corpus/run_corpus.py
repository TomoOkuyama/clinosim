"""Forced-scenario corpus and cohort runner for refactoring proofs (Issue #3976).

Used by ``scripts/refactor-diff.sh``; runnable by hand. Every command runs
the clinosim found on ``PYTHONPATH`` (the script points it at one detached
worktree per commit) and writes the fired counters of what it ran
(``clinosim.fired_counters``) to a JSON sidecar outside the output tree.

  python tests/refactor_corpus/run_corpus.py corpus --country US --out DIR --counters FILE
      Generate every scenario of ``scenarios/`` (CIF, template
      narratives, FHIR R4), one output directory per scenario.

      A ``stay_followup`` scenario follows one forced stay through its
      write-back to the person and the outpatient visits after it.

  python tests/refactor_corpus/run_corpus.py cohort --counters FILE -- <clinosim simulate args>
      Run ``clinosim simulate`` in this process and write its counters.

  python tests/refactor_corpus/run_corpus.py check FILE [FILE ...]
      Fail unless every path a scenario expects fired at least once in it.
      A path listed under ``expect.xfail`` (``{path: '#issue'}``) is a known
      defect: printed as KNOWN DEFECT, not a failure while it stays silent,
      and a failure once it fires (remove the mark with the fix).

  python tests/refactor_corpus/run_corpus.py report BASE_COUNTERS HEAD_COUNTERS
      Print the fired counters of both commits side by side.

  python tests/refactor_corpus/run_corpus.py compare BASE_DIR HEAD_DIR
      List every file that differs between two output trees (exit 1 if any),
      ignoring logs, generator metadata and the wall-clock keys of the
      metadata files.

The scenario files (``scenarios/<NNN>_<id>.yaml``, one scenario each) are
read from this directory, so the script can run the same corpus definition
against two commits.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml

_HERE = Path(__file__).resolve().parent
SCENARIOS_DIR = _HERE / "scenarios"
DEFAULTS_FILE = "_defaults.yaml"
SEED = 42

_COMMON_KEYS = {"id", "kind", "countries", "expect"}
# The keys each kind of scenario accepts (the kind defaults to "forced").
SCENARIO_KEYS: dict[str, set[str]] = {
    "forced": _COMMON_KEYS
    | {
        "disease",
        "severity",
        "archetype",
        "patient",
        "count",
        "force_complications",
        "force_hai_event",
        "force_death_day",
        "force_alive_through_day",
        "snapshot_date",
    },
    "delivery": _COMMON_KEYS | {"count", "mother_age", "delivered_at", "snapshot_date"},
    "pregnancy_outcome": _COMMON_KEYS | {"count", "mother_ages", "years"},
    "lipid_followup": _COMMON_KEYS
    | {"chronic_conditions", "statin", "statin_dose", "age", "panel_ldl", "visits", "profiles"},
    "ed_visit": _COMMON_KEYS | {"condition", "count", "patient", "visit_time"},
    "unknown_condition": _COMMON_KEYS | {"pattern", "count", "patient", "admitted", "snapshot_date"},
    "stay_followup": _COMMON_KEYS
    | {
        "disease",
        "severity",
        "archetype",
        "patient",
        "followup_condition",
        "post_discharge_days",
        "followup_every_days",
        "until",
        "force_complications",
    },
}
DEFAULT_KEYS = {"countries"}
_FILE_NAME = re.compile(r"^(?P<order>\d+)_(?P<id>[A-Za-z0-9_]+)\.yaml$")


def _read_mapping(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: must be one mapping, not {type(data).__name__}")
    return data


def load_scenarios(directory: Path = SCENARIOS_DIR) -> list[dict[str, Any]]:
    """The scenarios of ``scenarios/<NNN>_<id>.yaml``, one per file, in file-name order.

    ``_defaults.yaml`` holds the keys every scenario inherits. Fails, naming the
    file, on a name that is not ``<NNN>_<id>.yaml`` or whose id is not the
    scenario's, a key the scenario's kind does not know, or a file that is not
    a mapping; fails naming both files when two define one id.
    """
    defaults_path = directory / DEFAULTS_FILE
    defaults = _read_mapping(defaults_path) if defaults_path.exists() else {}
    if unknown := set(defaults) - DEFAULT_KEYS:
        raise ValueError(f"{DEFAULTS_FILE}: unknown key(s) {sorted(unknown)}; allowed {sorted(DEFAULT_KEYS)}")
    scenarios: list[dict[str, Any]] = []
    defined_in: dict[str, str] = {}
    for path in sorted(p for p in directory.glob("*.yaml") if p.name != DEFAULTS_FILE):
        match = _FILE_NAME.match(path.name)
        if match is None:
            raise ValueError(f"{path.name}: the file name must be <NNN>_<scenario id>.yaml")
        scenario = {**defaults, **_read_mapping(path)}
        if scenario.get("id") != match["id"]:
            raise ValueError(f"{path.name}: the scenario id {scenario.get('id')!r} must be {match['id']!r}")
        kind = scenario.get("kind", "forced")
        if kind not in SCENARIO_KEYS:
            raise ValueError(f"{path.name}: unknown kind {kind!r}")
        if unknown := set(scenario) - SCENARIO_KEYS[kind]:
            raise ValueError(f"{path.name}: unknown key(s) {sorted(unknown)} for a {kind} scenario")
        if scenario["id"] in defined_in:
            raise ValueError(
                f"scenario id {scenario['id']!r} is defined in {defined_in[scenario['id']]} and {path.name}"
            )
        defined_in[scenario["id"]] = path.name
        expected = {p for country in ("US", "JP") for p in expected_paths(scenario, country)}
        for counter, issue in known_defects(scenario).items():
            if counter not in expected:
                raise ValueError(f"{path.name}: xfail {counter!r} is not an expected path of the scenario")
            if not re.fullmatch(r"#\d+", str(issue)):
                raise ValueError(f"{path.name}: xfail {counter!r} needs an issue reference like '#1234', not {issue!r}")
        scenarios.append(scenario)
    if not scenarios:
        raise ValueError(f"no scenario file in {directory}")
    return scenarios


def scenario_countries(scenario: dict[str, Any]) -> list[str]:
    return list(scenario.get("countries") or ["US", "JP"])


def expected_paths(scenario: dict[str, Any], country: str) -> list[str]:
    """The fired-counter paths the scenario must fire in ``country``."""
    expect = scenario.get("expect") or {}
    return [*(expect.get("all") or []), *(expect.get(country) or [])]


def known_defects(scenario: dict[str, Any]) -> dict[str, str]:
    """The expected paths known not to fire because of an open bug: ``{path: issue reference}``.

    ``expect.xfail`` maps a path that is also listed under ``all`` or a country to the issue
    that tracks why it does not fire. ``check`` reports such a path as KNOWN instead of failing
    on it, and fails when it fires (the mark is stale: remove it with the fix).
    """
    return dict((scenario.get("expect") or {}).get("xfail") or {})


def _counters() -> Any:
    """``clinosim.fired_counters`` of the commit under test, or None when it has none."""
    try:
        from clinosim import fired_counters
    except ImportError:
        return None
    return fired_counters


def _snapshot() -> dict[str, int] | None:
    counters = _counters()
    return None if counters is None else counters.snapshot()


def _reset() -> None:
    counters = _counters()
    if counters is not None:
        counters.reset()


def _write_outputs(dataset: Any, out: Path, country: str) -> None:
    """CIF, the template narrative pass and FHIR R4, as ``clinosim simulate`` writes them."""
    from clinosim.modules.document.narrative.passes import TemplateNarrativePass
    from clinosim.modules.output.adapter import OutputContext, get_adapter
    from clinosim.modules.output.cif_writer import write_cif

    cif_dir = out / "cif"
    write_cif(dataset, str(cif_dir))
    TemplateNarrativePass(cif_dir=str(cif_dir), version_id="template", country=country, rng_seed=SEED).run()
    (cif_dir / "narratives").mkdir(parents=True, exist_ok=True)
    (cif_dir / "narratives" / "current_version.txt").write_text("template", encoding="utf-8")
    adapter = get_adapter("fhir-r4")
    adapter.convert(str(cif_dir), str(out / adapter.subdir), OutputContext(country=country))


def _forced_dataset(scenario: dict[str, Any], country: str) -> Any:
    from clinosim.simulator.engine import run_forced
    from clinosim.types.config import ForcedScenario, SimulatorConfig

    if scenario.get("force_complications") and "force_complications" not in ForcedScenario.model_fields:
        raise SystemExit(
            "this commit has no ForcedScenario.force_complications: it predates the refactoring corpus (Issue #3976)"
        )
    # Issue #4591: the stay knobs are passed only when a scenario sets them, so a scenario without them
    # runs on a commit that predates the fields.
    stay_knobs = {k: scenario[k] for k in ("force_death_day", "force_alive_through_day") if k in scenario}
    if stay_knobs.keys() - ForcedScenario.model_fields.keys():
        raise SystemExit(f"this commit has no ForcedScenario.{sorted(stay_knobs)}: it predates Issue #4591")
    forced = ForcedScenario(
        disease_id=scenario["disease"],
        count=int(scenario.get("count", 1)),
        severity=scenario.get("severity"),
        archetype=scenario.get("archetype"),
        patient_overrides=dict(scenario.get("patient") or {}),
        force_hai_event=scenario.get("force_hai_event"),
        force_complications=list(scenario.get("force_complications") or []),
        **stay_knobs,
    )
    return run_forced(
        forced, SimulatorConfig(random_seed=SEED, country=country, snapshot_date=scenario.get("snapshot_date"))
    )


def _view_at_snapshot(records: list[Any], snapshot_date: str | None) -> None:
    """Show the simulated stays as at ``snapshot_date`` (the output view of ``finish_run``); no snapshot: whole."""
    from clinosim.simulator.encounter_setup import snapshot_end_of_day
    from clinosim.simulator.snapshot_view import view_records_at

    cutoff = snapshot_end_of_day(snapshot_date)
    if cutoff is not None:
        view_records_at(records, cutoff)


def _unknown_condition_dataset(scenario: dict[str, Any], country: str) -> Any:
    """Admissions of an unknown condition (``condition_type: unknown``, symptom pattern ``pattern``) of ``count``
    patients on the day ``admitted``, simulated by the unknown-condition simulator with the post-encounter
    enrichers and, when the scenario names one, a snapshot."""
    from datetime import date

    from clinosim import __version__, determinism
    from clinosim.locale.loader import load_demographics
    from clinosim.modules.healthcare_system.loader import load_healthcare_config
    from clinosim.modules.patient.activator import activate_patient
    from clinosim.modules.population.engine import PersonRecord
    from clinosim.modules.staff.engine import generate_roster
    from clinosim.simulator.enrichers import register_builtin_enrichers
    from clinosim.simulator.unknown_condition import _simulate_unknown_condition
    from clinosim.types.config import SimulatorConfig
    from clinosim.types.output import CIFDataset, CIFMetadata, distinct_patient_count
    from clinosim.types.population import LifeEvent

    register_builtin_enrichers()
    config = SimulatorConfig(random_seed=SEED, country=country, snapshot_date=scenario.get("snapshot_date"))
    rng = determinism.default_rng(SEED)
    roster = generate_roster(config.hospital_scale, country, rng)
    healthcare = load_healthcare_config(country)
    demo = load_demographics(country)
    admitted = date.fromisoformat(str(scenario["admitted"]))
    overrides = dict(scenario.get("patient") or {})
    age = int(overrides.get("age", 55))
    sex = str(overrides.get("sex", "M"))
    records = []
    for i in range(int(scenario.get("count", 1))):
        person = PersonRecord(
            person_id=f"CORPUS-UNK-{i + 1:04d}",
            household_id=f"HH-CORPUS-UNK-{i + 1:04d}",
            age=age,
            sex=sex,
            date_of_birth=date(admitted.year - age, 1, 1),
        )
        patient = activate_patient(person, rng, demo, master_seed=SEED)
        event = LifeEvent(
            person_id=patient.patient_id,
            event_type="unknown_condition",
            event_date=admitted,
            condition_type="unknown",
            disease_id=f"unknown_{scenario['pattern']}",
            requires_hospital=True,
        )
        record = _simulate_unknown_condition(patient, event, rng, healthcare, roster, config=config)
        assert record is not None
        records.append(record)
    _view_at_snapshot(records, config.snapshot_date)
    metadata = CIFMetadata(
        clinosim_version=__version__,
        random_seed=SEED,
        country=country,
        hospital_scale=config.hospital_scale,
        snapshot_date=config.snapshot_date,
        total_patients=distinct_patient_count(records),
        total_records=len(records),
        llm_mode="none",
    )
    return CIFDataset(metadata=metadata, patients=records, hospital_roster=list(roster.members), hospital_config={})


def _delivery_dataset(scenario: dict[str, Any], country: str) -> Any:
    """Delivery admissions (mother + newborn) of ``count`` mothers. The mode
    (vaginal / cesarean) is the per-mother draw of the delivery simulator,
    keyed by the mother's id, so a fixed id list gives a fixed mix."""
    from datetime import date

    from clinosim import __version__, determinism
    from clinosim.countries import lang_for
    from clinosim.locale.i18n import t
    from clinosim.locale.loader import load_demographics
    from clinosim.modules.patient.activator import activate_patient
    from clinosim.modules.population.engine import PersonRecord
    from clinosim.modules.staff.engine import generate_roster
    from clinosim.simulator.perinatal import simulate_delivery_encounter
    from clinosim.types.config import SimulatorConfig
    from clinosim.types.output import CIFDataset, CIFMetadata, distinct_patient_count

    config = SimulatorConfig(random_seed=SEED, country=country, snapshot_date=scenario.get("snapshot_date"))
    rng = determinism.default_rng(SEED)
    roster = generate_roster(config.hospital_scale, country, rng)
    demo = load_demographics(country)
    delivered_at = datetime.fromisoformat(str(scenario.get("delivered_at", "2025-09-15T10:00:00")))
    age = int(scenario.get("mother_age", 31))
    records = []
    for i in range(int(scenario.get("count", 1))):
        person = PersonRecord(
            person_id=f"CORPUS-DELIVERY-{i + 1:04d}",
            household_id=f"HH-CORPUS-DELIVERY-{i + 1:04d}",
            age=age,
            sex="F",
            date_of_birth=date(delivered_at.year - age, 1, 1),
            family_name=t("module_text.test_family", lang_for(country)),
            given_name=t("module_text.test_given", lang_for(country), n=i + 1),
            chronic_conditions=[],
        )
        mother = activate_patient(person, rng, demo, master_seed=SEED)
        records.extend(simulate_delivery_encounter(mother, delivered_at, roster, rng, country, config=config))
    _view_at_snapshot(records, config.snapshot_date)
    metadata = CIFMetadata(
        clinosim_version=__version__,
        random_seed=SEED,
        country=country,
        hospital_scale=config.hospital_scale,
        total_patients=distinct_patient_count(records),
        total_records=len(records),
        llm_mode="none",
    )
    return CIFDataset(metadata=metadata, patients=records, hospital_roster=list(roster.members), hospital_config={})


def _pregnancy_outcome_file(scenario: dict[str, Any], out: Path) -> None:
    """The pregnancy outcome of ``count`` mothers at each age of ``mother_ages``, for each of
    ``years``, written as one JSON file (the decision has no CIF of its own: the file is what
    the comparison reads). The function lives in the population module on a commit that
    owns it (Issue #4005) and in the simulator's perinatal module on an older one."""
    try:
        from clinosim.modules.population._pregnancy import resolve_pregnancy_outcome
    except ImportError:
        from clinosim.simulator.perinatal import resolve_pregnancy_outcome  # type: ignore[attr-defined,no-redef]

    rows = []
    for year in scenario["years"]:
        for age in scenario["mother_ages"]:
            for i in range(int(scenario["count"])):
                mother_id = f"CORPUS-PREGNANCY-{year}-{age}-{i + 1:04d}"
                if "mother_id" in inspect.signature(resolve_pregnancy_outcome).parameters:
                    outcome, discharge_dx = resolve_pregnancy_outcome(mother_id, age, year)
                else:  # a commit whose outcome draws from the caller's generator
                    outcome, discharge_dx = resolve_pregnancy_outcome(age, np.random.default_rng(len(rows)))
                rows.append({"mother_id": mother_id, "age": age, "year": year, "outcome": outcome, "dx": discharge_dx})
    out.mkdir(parents=True, exist_ok=True)
    (out / "outcomes.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


def _lipid_followup_dataset(scenario: dict[str, Any], country: str) -> Any:
    """Chronic follow-up visits of a patient with dyslipidemia on a statin.

    The visits are quarterly renewal visits; after each one the LDL the panel
    recorded is replaced by ``panel_ldl`` (the visits' own LDL falls with the
    statin, so a forced value keeps the step-up and add-on thresholds met), so
    the statin is stepped up to its maximum and the add-on follows. A later
    year's profiles are then activated for the same person until one takes the
    statin, which carries the titrated dose and the add-on into them. The
    ledger and the profile are the simulator's own; nothing here names the
    module that holds the rules."""
    from datetime import date

    from clinosim import __version__, determinism
    from clinosim.codes.drugs import drug_ref
    from clinosim.locale.loader import load_chronic_followup, load_demographics
    from clinosim.modules.population.engine import PersonRecord
    from clinosim.modules.staff.engine import generate_roster
    from clinosim.simulator._setup import _activate_cached_person
    from clinosim.simulator.enrichers import register_builtin_enrichers
    from clinosim.simulator.outpatient import _simulate_outpatient_visit
    from clinosim.types.config import SimulatorConfig
    from clinosim.types.output import CIFDataset, CIFMetadata, distinct_patient_count
    from clinosim.types.patient import ChronicCondition, HomeMedication, PatientProfile

    register_builtin_enrichers()  # the visit runs the POST_ENCOUNTER stage (the note stubs)
    config = SimulatorConfig(random_seed=SEED, country=country)
    rng = determinism.default_rng(SEED)
    roster = generate_roster(config.hospital_scale, country, rng)
    demo = load_demographics(country)
    followup = load_chronic_followup()
    codes = list(scenario.get("chronic_conditions") or ["E78"])
    age = int(scenario.get("age", 63))
    statin_name, statin_dose = scenario.get("statin", "Atorvastatin"), scenario.get("statin_dose", "10mg")
    records = []
    patient = PatientProfile(patient_id="CORPUS-LIPID-0001", age=age, sex="M")
    patient.chronic_conditions = [ChronicCondition(code=c, system="icd-10-cm") for c in codes]
    patient.current_medications = [
        HomeMedication(drug_name="Amlodipine", dose="5mg", route="PO", frequency="daily"),
        HomeMedication(drug_name=statin_name, dose=statin_dose, route="PO", frequency="daily"),
    ]
    for when in scenario["visits"]:
        records.append(
            _simulate_outpatient_visit(
                patient,
                "chronic_followup",
                datetime.fromisoformat(str(when)),
                roster,
                rng,
                chronic_code="E78",
                followup_spec=followup["E78"],
                country=country,
                config=config,
            )
        )
        patient.visit_ledger.lipid_panel_ldl = float(scenario["panel_ldl"])
    # The next year's profile of the same person: the clinic's changes are carried into it.
    person = PersonRecord(
        person_id="CORPUS-LIPID-0001",
        household_id="HH-CORPUS-LIPID-0001",
        age=age,
        sex="M",
        date_of_birth=date(2026 - age, 1, 1),
        family_name="Corpus",
        given_name="Lipid",
        chronic_conditions=codes,
    )
    person.visit_ledger = patient.visit_ledger
    takes_statin = False
    for i in range(int(scenario.get("profiles", 40))):
        person.person_id = f"CORPUS-LIPID-{i + 2:04d}"
        profile = _activate_cached_person(person, as_of_year=2027, patient_cache={}, master_seed=SEED, demo=demo)
        if any(drug_ref(m.drug_name) == drug_ref(statin_name) for m in profile.current_medications):
            takes_statin = True
            break
    assert takes_statin, "no activated profile takes the statin"
    metadata = CIFMetadata(
        clinosim_version=__version__,
        random_seed=SEED,
        country=country,
        hospital_scale=config.hospital_scale,
        total_patients=distinct_patient_count(records),
        total_records=len(records),
        llm_mode="none",
    )
    return CIFDataset(metadata=metadata, patients=records, hospital_roster=list(roster.members), hospital_config={})


def _ed_visit_dataset(scenario: dict[str, Any], country: str) -> Any:
    """ED-only visits (an encounter condition, not an admission) of ``count``
    patients: the visit is simulated by the ED simulator with the encounter
    protocol of ``condition``, with the post-encounter enrichers."""
    from datetime import date

    from clinosim import __version__, determinism
    from clinosim.locale.loader import load_demographics
    from clinosim.modules.encounter.protocol import load_encounter_condition
    from clinosim.modules.patient.activator import activate_patient
    from clinosim.modules.population.engine import PersonRecord
    from clinosim.modules.staff.engine import generate_roster
    from clinosim.simulator.emergency import _simulate_ed_visit
    from clinosim.simulator.enrichers import register_builtin_enrichers
    from clinosim.types.config import SimulatorConfig
    from clinosim.types.output import CIFDataset, CIFMetadata, distinct_patient_count

    register_builtin_enrichers()
    config = SimulatorConfig(random_seed=SEED, country=country)
    rng = determinism.default_rng(SEED)
    roster = generate_roster(config.hospital_scale, country, rng)
    demo = load_demographics(country)
    protocol = load_encounter_condition(scenario["condition"])
    visit_time = datetime.fromisoformat(str(scenario.get("visit_time", "2025-09-15T14:00:00")))
    overrides = dict(scenario.get("patient") or {})
    age = int(overrides.get("age", 45))
    sex = str(overrides.get("sex", "M"))
    records = []
    for i in range(int(scenario.get("count", 1))):
        person = PersonRecord(
            person_id=f"CORPUS-ED-{i + 1:04d}",
            household_id=f"HH-CORPUS-ED-{i + 1:04d}",
            age=age,
            sex=sex,
            date_of_birth=date(visit_time.year - age, 1, 1),
        )
        patient = activate_patient(person, rng, demo, master_seed=SEED)
        records.append(_simulate_ed_visit(patient, protocol, visit_time, roster, rng, country=country, config=config))
    metadata = CIFMetadata(
        clinosim_version=__version__,
        random_seed=SEED,
        country=country,
        hospital_scale=config.hospital_scale,
        total_patients=distinct_patient_count(records),
        total_records=len(records),
        llm_mode="none",
    )
    return CIFDataset(metadata=metadata, patients=records, hospital_roster=list(roster.members), hospital_config={})


def _stay_followup_dataset(scenario: dict[str, Any], country: str) -> Any:
    """One forced stay followed through what the forward loop does after it.

    The steps are the simulator's own, in the forward loop's order: the
    person's profile from the patient cache, the inpatient stay, the write-back
    of the stay to the person (``_deactivate_to_layer1``: current medications,
    held home medications), the post-discharge visit ``post_discharge_days``
    after the discharge, then a chronic follow-up visit of
    ``followup_condition`` every ``followup_every_days`` days up to ``until``.
    Every visit takes its profile from the same cache keyed by the visit's
    year, so a later year's profile is activated from the person the write-back
    changed. ``force_complications`` (optional) makes each named complication of
    the stay fire on its day, as in a forced scenario (Issue #4337). Nothing here
    names the module that holds a rule."""
    from datetime import date, timedelta

    from clinosim import __version__, determinism
    from clinosim.countries import lang_for
    from clinosim.locale.i18n import t
    from clinosim.locale.loader import load_chronic_followup, load_demographics
    from clinosim.modules.disease.protocol import load_disease_protocol
    from clinosim.modules.healthcare_system.loader import load_healthcare_config
    from clinosim.modules.population.engine import PersonRecord
    from clinosim.modules.staff.engine import generate_roster
    from clinosim.simulator._forced_scenario_thresholds import (
        FORCED_SCENARIO_EVENT_DATE,
        FORCED_SCENARIO_SEVERITY_FRACTIONS,
    )
    from clinosim.simulator._setup import _activate_cached_person
    from clinosim.simulator.enrichers import register_builtin_enrichers
    from clinosim.simulator.helpers import _deactivate_to_layer1
    from clinosim.simulator.inpatient import _simulate_patient
    from clinosim.simulator.outpatient import _simulate_outpatient_visit
    from clinosim.types.config import SimulatorConfig
    from clinosim.types.output import CIFDataset, CIFMetadata, distinct_patient_count
    from clinosim.types.population import LifeEvent

    register_builtin_enrichers()
    config = SimulatorConfig(random_seed=SEED, country=country)
    rng = determinism.default_rng(SEED)
    roster = generate_roster(config.hospital_scale, country, rng)
    demo = load_demographics(country)
    healthcare = load_healthcare_config(country)
    followup_data = load_chronic_followup()
    disease_id = scenario["disease"]
    overrides = dict(scenario.get("patient") or {})
    age, sex = int(overrides.get("age", 70)), str(overrides.get("sex", "M"))
    person = PersonRecord(
        person_id="CORPUS-STAY-0001",
        household_id="HH-CORPUS-STAY-0001",
        age=age,
        sex=sex,
        date_of_birth=date(FORCED_SCENARIO_EVENT_DATE.year - age, 1, 1),
        family_name=t("module_text.test_family", lang_for(country)),
        given_name=t("module_text.test_given", lang_for(country), n=1),
        chronic_conditions=list(overrides.get("chronic_conditions", [])),
    )
    cache: dict[Any, Any] = {}
    profile = _activate_cached_person(
        person, as_of_year=FORCED_SCENARIO_EVENT_DATE.year, patient_cache=cache, master_seed=SEED, demo=demo
    )
    event = LifeEvent(
        person_id=profile.patient_id,
        event_type="forced",
        event_date=FORCED_SCENARIO_EVENT_DATE,
        severity=FORCED_SCENARIO_SEVERITY_FRACTIONS[scenario.get("severity", "moderate")],
        disease_id=disease_id,
        requires_hospital=True,
        condition_type="known_disease",
    )
    protocol = load_disease_protocol(disease_id)
    if scenario.get("force_complications"):
        from clinosim.simulator.forced_complications import forced_complication_protocol
        from clinosim.types.config import ForcedComplication

        forced = [ForcedComplication.model_validate(f) for f in scenario["force_complications"]]
        protocol = forced_complication_protocol(protocol, forced)
    stay = _simulate_patient(
        profile,
        event,
        disease_id,
        protocol,
        healthcare,
        roster,
        config,
        rng,
        forced_severity=scenario.get("severity"),
        forced_archetype=scenario.get("archetype"),
    )
    records = [stay]
    _deactivate_to_layer1(person, stay, disease_id, patient_cache=cache)
    discharge = stay.encounters[0].discharge_datetime
    assert discharge is not None, "the forced stay has no discharge"

    def visit(visit_type: str, when: datetime, **kwargs: Any) -> None:
        # The patient of the visit's year, from the cache the write-back synced.
        patient = _activate_cached_person(
            person, as_of_year=when.year, patient_cache=cache, master_seed=SEED, demo=demo
        )
        visit_rng = determinism.default_rng(SEED + len(records))
        records.append(
            _simulate_outpatient_visit(
                patient, visit_type, when, roster, visit_rng, country=country, config=config, **kwargs
            )
        )

    first = discharge + timedelta(days=int(scenario.get("post_discharge_days", 14)))
    visit(
        "post_discharge",
        first,
        followup_spec=dict(followup_data.get("_post_discharge", {})),
        post_discharge_disease=disease_id,
    )
    code = scenario["followup_condition"]
    every = timedelta(days=int(scenario["followup_every_days"]))
    until = datetime.fromisoformat(str(scenario["until"]))
    when = first + every
    while when <= until:
        visit("chronic_followup", when, chronic_code=code, followup_spec=followup_data[code])
        when += every
    metadata = CIFMetadata(
        clinosim_version=__version__,
        random_seed=SEED,
        country=country,
        hospital_scale=config.hospital_scale,
        total_patients=distinct_patient_count(records),
        total_records=len(records),
        llm_mode="none",
    )
    return CIFDataset(metadata=metadata, patients=records, hospital_roster=list(roster.members), hospital_config={})


def run_corpus(
    country: str, out: Path, scenarios: list[dict[str, Any]], decision_log_on: bool = False
) -> dict[str, Any]:
    """Generate every scenario of ``country``; returns the counters per scenario.

    ``decision_log_on`` writes the per-patient decision log of each scenario to ``<out>/<id>/decisions.log``
    (Issue #4594); ``compare`` ignores ``*.log`` files, so a run with it on is compared with one with it off."""
    per_scenario: dict[str, dict[str, int] | None] = {}
    for scenario in scenarios:
        if country not in scenario_countries(scenario):
            continue
        name = scenario["id"]
        print(f"[corpus {country}] {name}", flush=True)
        _reset()
        if decision_log_on:
            from clinosim import decision_log  # a base without it cannot run with the flag, and needs no flag

            (out / name).mkdir(parents=True, exist_ok=True)
            decision_log.configure(out / name / "decisions.log")
        kind = scenario.get("kind", "forced")
        if kind == "pregnancy_outcome":
            _pregnancy_outcome_file(scenario, out / name)
            per_scenario[name] = _snapshot()
            continue
        if kind == "delivery":
            dataset = _delivery_dataset(scenario, country)
        elif kind == "ed_visit":
            dataset = _ed_visit_dataset(scenario, country)
        elif kind == "unknown_condition":
            dataset = _unknown_condition_dataset(scenario, country)
        elif kind == "lipid_followup":
            dataset = _lipid_followup_dataset(scenario, country)
        elif kind == "stay_followup":
            dataset = _stay_followup_dataset(scenario, country)
        else:
            dataset = _forced_dataset(scenario, country)

        _write_outputs(dataset, out / name, country)
        # After the outputs: the narrative and FHIR passes count the paths they run too.
        per_scenario[name] = _snapshot()
    if decision_log_on:
        from clinosim import decision_log

        decision_log.configure(None)
    return {"country": country, "scenarios": per_scenario, "total": _sum(per_scenario.values())}


def _sum(parts: Any) -> dict[str, int] | None:
    total: dict[str, int] = {}
    seen = False
    for part in parts:
        if part is None:
            continue
        seen = True
        for path, n in part.items():
            total[path] = total.get(path, 0) + n
    return dict(sorted(total.items())) if seen else None


def run_cohort(argv: list[str]) -> dict[str, Any]:
    """``clinosim simulate <argv>`` in this process; returns its counters."""
    from clinosim.simulator import cli

    saved = sys.argv
    sys.argv = ["clinosim", "simulate", *argv]
    try:
        cli.main()
    finally:
        sys.argv = saved
    return {"argv": argv, "total": _snapshot()}


#: Files that hold only run metadata (git commit, wall clock) or logs; never compared.
EXCLUDED_NAMES = frozenset({"_generator_metadata.json", "simulator.log"})
#: Wall-clock keys of the metadata files that are compared otherwise (determinism spec §5):
#: the CIF ``metadata.json``, the narrative version ``manifest.json`` and the Bulk Data ``manifest.json``.
WALL_CLOCK_KEYS = frozenset({"generation_datetime", "generated_at", "transactionTime"})


def _digest(path: Path) -> str:
    """sha256 of a file; a top-level wall-clock key of a metadata JSON is blanked first."""
    data = path.read_bytes()
    if path.name in ("metadata.json", "manifest.json"):
        try:
            doc = json.loads(data)
        except ValueError:
            doc = None
        if isinstance(doc, dict) and WALL_CLOCK_KEYS & doc.keys():
            data = json.dumps({k: v for k, v in doc.items() if k not in WALL_CLOCK_KEYS}, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def compare(a: Path, b: Path) -> list[str]:
    """Every file that differs between two output trees, or exists in one only."""

    def files(root: Path) -> dict[str, Path]:
        return {
            str(p.relative_to(root)): p
            for p in root.rglob("*")
            if p.is_file() and p.name not in EXCLUDED_NAMES and not p.name.endswith(".log")
        }

    fa, fb = files(a), files(b)
    lines = [f"only in base: {rel}" for rel in sorted(fa.keys() - fb.keys())]
    lines += [f"only in head: {rel}" for rel in sorted(fb.keys() - fa.keys())]
    lines += [f"differs: {rel}" for rel in sorted(fa.keys() & fb.keys()) if _digest(fa[rel]) != _digest(fb[rel])]
    return lines


def classify(files: list[Path], scenarios: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """``(failures, known)`` as ``country/scenario: path`` lines.

    A failure is an expected path that did not fire, or a path marked ``xfail`` that fired (a
    stale mark). ``known`` are the ``xfail`` paths that did not fire, with their issue.
    """
    by_id = {s["id"]: s for s in scenarios}
    failures: list[str] = []
    known: list[str] = []
    for file in files:
        data = json.loads(file.read_text(encoding="utf-8"))
        country = data["country"]
        for name, fired in (data.get("scenarios") or {}).items():
            xfail = known_defects(by_id[name])
            for path in expected_paths(by_id[name], country):
                did_fire = fired is not None and fired.get(path, 0) >= 1
                line = f"{country}/{name}: {path}"
                if path in xfail:
                    if did_fire:
                        failures.append(f"{line} fired although marked xfail {xfail[path]}: remove the mark")
                    else:
                        known.append(f"{line} ({xfail[path]})")
                elif not did_fire:
                    failures.append(line)
    return failures, known


def check(files: list[Path], scenarios: list[dict[str, Any]]) -> list[str]:
    """The expected paths that did not fire (and the stale ``xfail`` marks), as ``country/scenario: path`` lines."""
    return classify(files, scenarios)[0]


#: The sidecars ``scripts/refactor-diff.sh`` writes per commit, in report column order.
REPORT_RUNS = ("corpus_US", "corpus_JP", "cohort_US", "cohort_JP")
#: Counters of every declared complication action (``count_each`` in the daily loop);
#: summarised in one line of the report instead of one row each.
_ACTION_PREFIX = "complication.action."


def _totals(directory: Path) -> dict[str, dict[str, int] | None]:
    """The ``total`` counters of each run in ``directory`` (None: the commit has no counters)."""
    totals: dict[str, dict[str, int] | None] = {}
    for run in REPORT_RUNS:
        file = directory / f"{run}.json"
        totals[run] = json.loads(file.read_text(encoding="utf-8")).get("total") if file.is_file() else None
    return totals


def report(base_dir: Path, head_dir: Path) -> list[str]:
    """A table of the fired counters of both commits, one row per path.

    A cell is the head count, or ``base->head`` when the counts differ; ``-``
    stands for a commit without counters. Different counts with identical
    output are not a failure, but a moved path should show the same count.
    """
    base, head = _totals(base_dir), _totals(head_dir)
    paths = sorted({p for side in (base, head) for counts in side.values() if counts for p in counts})

    def cell(run: str, path: str) -> str:
        b, h = base[run], head[run]
        hv = "-" if h is None else str(h.get(path, 0))
        bv = "-" if b is None else str(b.get(path, 0))
        return hv if bv == hv else f"{bv}->{hv}"

    width = max([len(p) for p in paths if not p.startswith(_ACTION_PREFIX)] + [4])
    lines = [f"{'path':<{width}}  " + "  ".join(f"{r:>12}" for r in REPORT_RUNS)]
    for path in paths:
        if not path.startswith(_ACTION_PREFIX):
            lines.append(f"{path:<{width}}  " + "  ".join(f"{cell(r, path):>12}" for r in REPORT_RUNS))
    actions = [p for p in paths if p.startswith(_ACTION_PREFIX)]
    changed = [p for p in actions if any("->" in cell(r, p) for r in REPORT_RUNS)]
    lines.append(f"{len(actions)} declared complication action kinds counted ({_ACTION_PREFIX}*)")
    lines += [f"{p:<{width}}  " + "  ".join(f"{cell(r, p):>12}" for r in REPORT_RUNS) for p in changed]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_corpus = sub.add_parser("corpus")
    p_corpus.add_argument("--country", required=True, choices=["US", "JP"])
    p_corpus.add_argument("--out", required=True, type=Path)
    p_corpus.add_argument("--counters", required=True, type=Path)
    p_corpus.add_argument("--only", nargs="*", default=None, help="scenario ids to run (default: all)")
    p_corpus.add_argument("--decision-log", action="store_true", help="also write each scenario's decisions.log")
    p_cohort = sub.add_parser("cohort")
    p_cohort.add_argument("--counters", required=True, type=Path)
    p_cohort.add_argument("simulate_args", nargs=argparse.REMAINDER)
    p_check = sub.add_parser("check")
    p_check.add_argument("files", nargs="+", type=Path)
    p_compare = sub.add_parser("compare")
    p_compare.add_argument("base", type=Path)
    p_compare.add_argument("head", type=Path)
    p_report = sub.add_parser("report")
    p_report.add_argument("base", type=Path, help="directory of the base commit's counter sidecars")
    p_report.add_argument("head", type=Path, help="directory of the head commit's counter sidecars")
    args = parser.parse_args(argv)

    if args.command == "report":
        print("\n".join(report(args.base, args.head)))
        return 0
    if args.command == "compare":
        differences = compare(args.base, args.head)
        for line in differences:
            print(line)
        return 1 if differences else 0
    scenarios = load_scenarios()
    if args.command == "corpus":
        chosen = [s for s in scenarios if args.only is None or s["id"] in args.only]
        result = run_corpus(args.country, args.out, chosen, args.decision_log)
    elif args.command == "cohort":
        rest = [a for a in args.simulate_args if a != "--"]
        result = run_cohort(rest)
    else:
        missing, known = classify(args.files, scenarios)
        for line in known:
            print(f"KNOWN DEFECT  {line}")
        for line in missing:
            print(f"NOT FIRED  {line}")
        return 1 if missing else 0
    args.counters.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
