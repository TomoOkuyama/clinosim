"""A new disease or complication cannot silently miss its per-disease content (Issue #4599).

Per-disease content lives in many YAML tables keyed by disease id, and per-complication
content in tables keyed by complication token. A disease that is missing from a table
gets the generic behavior of its module, which is sometimes right (a disease with no
pertinent negatives) and sometimes a silent quality gap (a Japanese note with a generic
discharge instruction). This gate makes the omission a decision:

- ``_DISEASE_TABLES`` and ``_COMPLICATION_TABLES`` declare every table, as ``required``
  or ``optional`` (an optional table says why);
- a required table must have an entry for every disease (complication) id, except the ids
  of its allow-list, each with a reason that is read in review;
- an allow-list entry that is no longer a gap (the entry was added, or the id no longer
  exists) fails as stale, so the list stays the list of what is still missing;
- a table keyed by disease ids that is not declared here fails
  (``test_every_per_disease_table_is_declared``), so a new table is classified too.

Two ways out of a failure: add the entry to the table, or add the id to the allow-list of
that table below with the reason. The allow-lists are part of this file on purpose; the
recipe for a disease links here (``docs/recipes/disease.md``).
"""

# ruff: noqa: E501  (the reasons of the allow-lists are sentences)

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

from clinosim.datafiles import load_data_yaml
from clinosim.modules.clinical_course.complication_dx import (
    complication_diagnosis_codes,
    non_diagnosis_tokens,
    pending_tokens,
)
from clinosim.modules.clinical_course.delirium import delirium_token_code
from clinosim.modules.disease import known_disease_ids

_ROOT = Path(__file__).resolve().parents[4]
_DISEASE_DIR = _ROOT / "clinosim" / "modules" / "disease" / "reference_data"
_THIS_FILE = "tests/unit/modules/disease/test_disease_entry_completeness.py"
# A mapping with at least this many disease ids as keys is a per-disease table.
_DISCOVERY_THRESHOLD = 8


@functools.cache
def _load(rel: str) -> Any:
    return load_data_yaml(_ROOT / rel)


def _at(rel: str, *path: str) -> dict[str, Any]:
    node: Any = _load(rel)
    for key in path:
        node = node[key]
    assert isinstance(node, dict), f"{rel}: {'/'.join(path) or '<root>'} is not a mapping"
    return node


def _mapping_keys(rel: str, *path: str) -> Callable[[], set[str]]:
    return lambda: set(_at(rel, *path))


def _rule_diseases(rel: str, section: str) -> Callable[[], set[str]]:
    """The disease ids named by the ``diseases`` of every rule of a list section."""

    def keys() -> set[str]:
        found: set[str] = set()
        for rule in _load(rel)[section]:
            found |= set(rule["diseases"])
        return found

    return keys


@dataclass(frozen=True)
class Table:
    """One table keyed by a disease id or a complication token."""

    name: str
    file: str
    path: str  # human-readable key path, for the failure message
    keys: Callable[[], set[str]]
    required: bool
    # id -> reason it intentionally has no entry (required tables only).
    allowed: dict[str, str] = field(default_factory=dict)
    # why a table is optional (optional tables only).
    why_optional: str = ""
    # (file, key path) as found by the discovery test, when the table is a mapping of ids.
    discovered_as: tuple[str, tuple[str, ...]] | None = None


# ---------------------------------------------------------------------------------------
# The four diseases that are the whole omission of five tables.
# ---------------------------------------------------------------------------------------
_PSYCH_ELECTIVE = ("alcohol_withdrawal", "depression_inpatient", "elective_knee_arthroplasty", "psychosis_inpatient")


def _four(why: dict[str, str]) -> dict[str, str]:
    assert set(why) == set(_PSYCH_ELECTIVE)
    return dict(why)


_NO_PERTINENT_NEGATIVES = _four(
    {
        "alcohol_withdrawal": "a substance-use admission with no presenting-symptom set to rule out; the HPI writes no pertinent-negatives line",
        "depression_inpatient": "a psychiatric admission: the note has no organ-symptom negatives to state; the HPI writes no pertinent-negatives line",
        "elective_knee_arthroplasty": "a scheduled admission: there is no presenting complaint to bracket with negatives",
        "psychosis_inpatient": "a psychiatric admission: the note has no organ-symptom negatives to state; the HPI writes no pertinent-negatives line",
    }
)
_NO_DISCHARGE_INSTRUCTION = _four(
    {
        "alcohol_withdrawal": "no disease-specific instruction written; the baseline discharge instruction applies",
        "depression_inpatient": "no disease-specific instruction written; the baseline discharge instruction applies",
        "elective_knee_arthroplasty": "no disease-specific instruction written; the baseline discharge instruction applies",
        "psychosis_inpatient": "no disease-specific instruction written; the baseline discharge instruction applies",
    }
)
_NO_SEASONALITY = _four(
    {
        "alcohol_withdrawal": "no seasonal pattern sourced; the incidence is not modulated by month (generic multiplier 1.0)",
        "depression_inpatient": "no seasonal pattern sourced; the incidence is not modulated by month (generic multiplier 1.0)",
        "elective_knee_arthroplasty": "a scheduled admission: the incidence follows the operating schedule, not the season",
        "psychosis_inpatient": "no seasonal pattern sourced; the incidence is not modulated by month (generic multiplier 1.0)",
    }
)
_NO_RISK_MULTIPLIERS = _four(
    {
        "alcohol_withdrawal": "incidence is already conditional on its prerequisite condition (F10.20); no further chronic-condition multiplier sourced",
        "depression_inpatient": "incidence is already conditional on its prerequisite condition (F32 / F33); no further chronic-condition multiplier sourced",
        "elective_knee_arthroplasty": "incidence is already conditional on its prerequisite condition (M17); no further chronic-condition multiplier sourced",
        "psychosis_inpatient": "incidence is already conditional on its prerequisite condition (F20 / F31); no further chronic-condition multiplier sourced",
    }
)
_NO_IMAGING = _four(
    {
        "alcohol_withdrawal": "no imaging orders in its protocol; not in SUPPORTED_IMAGING_DISEASES (clinosim/modules/imaging/engine.py), which must equal this table",
        "depression_inpatient": "no imaging orders in its protocol; not in SUPPORTED_IMAGING_DISEASES (clinosim/modules/imaging/engine.py), which must equal this table",
        "elective_knee_arthroplasty": "no imaging orders in its protocol; not in SUPPORTED_IMAGING_DISEASES (clinosim/modules/imaging/engine.py), which must equal this table",
        "psychosis_inpatient": "no imaging orders in its protocol; not in SUPPORTED_IMAGING_DISEASES (clinosim/modules/imaging/engine.py), which must equal this table",
    }
)
_NO_JP_INCIDENCE = {
    "alcohol_withdrawal": "the US entry is sourced from HCUP; no Japanese incidence source has been added, so the disease is not generated under JP (a data decision, not a verified clinical one)",
    "elective_knee_arthroplasty": "the US entry is sourced from HCUP (US operating volume); no Japanese incidence source has been added, so the disease is not generated under JP (a data decision, not a verified clinical one)",
}

_US_DEMO = "clinosim/locale/us/demographics.yaml"
_JP_DEMO = "clinosim/locale/jp/demographics.yaml"
_DOC_REF = "clinosim/modules/document/reference_data"

_DISEASE_TABLES: tuple[Table, ...] = (
    # -- required, complete today (no allow-list) ------------------------------------
    Table(
        "US disease incidence",
        _US_DEMO,
        "disease_incidence",
        _mapping_keys(_US_DEMO, "disease_incidence"),
        True,
        discovered_as=(_US_DEMO, ("disease_incidence",)),
    ),
    Table(
        "narrative complication names (disease id as a merged-stay key)",
        "clinosim/locale/shared/narrative_complications.yaml",
        "complications",
        _mapping_keys("clinosim/locale/shared/narrative_complications.yaml", "complications"),
        True,
        discovered_as=("clinosim/locale/shared/narrative_complications.yaml", ("complications",)),
    ),
    Table(
        "chief-complaint variants",
        "clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml",
        "variants",
        _mapping_keys("clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml", "variants"),
        True,
        discovered_as=(
            "clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml",
            ("variants",),
        ),
    ),
    Table(
        "physical-examination findings",
        f"{_DOC_REF}/disease_exam.yaml",
        "diseases",
        _mapping_keys(f"{_DOC_REF}/disease_exam.yaml", "diseases"),
        True,
        discovered_as=(f"{_DOC_REF}/disease_exam.yaml", ("diseases",)),
    ),
    Table(
        "nursing content of an acute disease",
        f"{_DOC_REF}/clinosim-nursing-content.yaml",
        "acute_disease",
        _mapping_keys(f"{_DOC_REF}/clinosim-nursing-content.yaml", "acute_disease"),
        True,
        discovered_as=(f"{_DOC_REF}/clinosim-nursing-content.yaml", ("acute_disease",)),
    ),
    Table(
        "length-of-stay scale Japan / US",
        "clinosim/modules/clinical_course/reference_data/course_time_scale.yaml",
        "scales",
        _mapping_keys("clinosim/modules/clinical_course/reference_data/course_time_scale.yaml", "scales"),
        True,
        discovered_as=("clinosim/modules/clinical_course/reference_data/course_time_scale.yaml", ("scales",)),
    ),
    # -- required, with the allow-list of intentional omissions ----------------------
    Table(
        "JP disease incidence",
        _JP_DEMO,
        "disease_incidence",
        _mapping_keys(_JP_DEMO, "disease_incidence"),
        True,
        allowed=_NO_JP_INCIDENCE,
        discovered_as=(_JP_DEMO, ("disease_incidence",)),
    ),
    Table(
        "HPI pertinent negatives",
        f"{_DOC_REF}/hpi_pertinent_negatives.yaml",
        "<top level>",
        lambda: set(_load(f"{_DOC_REF}/hpi_pertinent_negatives.yaml")),
        True,
        allowed=_NO_PERTINENT_NEGATIVES,
        discovered_as=(f"{_DOC_REF}/hpi_pertinent_negatives.yaml", ()),
    ),
    Table(
        "discharge instruction, disease specific",
        f"{_DOC_REF}/clinosim-discharge-instruction.yaml",
        "disease_specific",
        _mapping_keys(f"{_DOC_REF}/clinosim-discharge-instruction.yaml", "disease_specific"),
        True,
        allowed=_NO_DISCHARGE_INSTRUCTION,
        discovered_as=(f"{_DOC_REF}/clinosim-discharge-instruction.yaml", ("disease_specific",)),
    ),
    Table(
        "US seasonal modifiers",
        _US_DEMO,
        "seasonal_modifiers",
        _mapping_keys(_US_DEMO, "seasonal_modifiers"),
        True,
        allowed=_NO_SEASONALITY,
        discovered_as=(_US_DEMO, ("seasonal_modifiers",)),
    ),
    Table(
        "JP seasonal modifiers",
        _JP_DEMO,
        "seasonal_modifiers",
        _mapping_keys(_JP_DEMO, "seasonal_modifiers"),
        True,
        allowed=_NO_SEASONALITY,
        discovered_as=(_JP_DEMO, ("seasonal_modifiers",)),
    ),
    Table(
        "US disease risk multipliers",
        _US_DEMO,
        "disease_risk_multipliers",
        _mapping_keys(_US_DEMO, "disease_risk_multipliers"),
        True,
        allowed=_NO_RISK_MULTIPLIERS,
        discovered_as=(_US_DEMO, ("disease_risk_multipliers",)),
    ),
    Table(
        "JP disease risk multipliers",
        _JP_DEMO,
        "disease_risk_multipliers",
        _mapping_keys(_JP_DEMO, "disease_risk_multipliers"),
        True,
        allowed=_NO_RISK_MULTIPLIERS,
        discovered_as=(_JP_DEMO, ("disease_risk_multipliers",)),
    ),
    Table(
        "imaging impression templates",
        "clinosim/modules/imaging/reference_data/impression_templates.yaml",
        "templates",
        _mapping_keys("clinosim/modules/imaging/reference_data/impression_templates.yaml", "templates"),
        True,
        allowed=_NO_IMAGING,
        discovered_as=("clinosim/modules/imaging/reference_data/impression_templates.yaml", ("templates",)),
    ),
    # -- optional by nature: content that only some diseases have ---------------------
    Table(
        "built-in differential diagnoses",
        "clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml",
        "differentials",
        _mapping_keys("clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml", "differentials"),
        False,
        why_optional="only a disease with a differential list that is more than its own principal diagnosis has one; the injury diseases have no differential",
        discovered_as=("clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml", ("differentials",)),
    ),
    Table(
        "built-in diagnosis progression",
        "clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml",
        "diagnosis_progression",
        _mapping_keys("clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml", "diagnosis_progression"),
        False,
        why_optional="only a disease whose working diagnosis is refined during the stay has a progression",
        discovered_as=(
            "clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml",
            ("diagnosis_progression",),
        ),
    ),
    Table(
        "progress-note pain sites",
        f"{_DOC_REF}/progress_vitals.yaml",
        "pain_sites",
        _mapping_keys(f"{_DOC_REF}/progress_vitals.yaml", "pain_sites"),
        False,
        why_optional="only a disease whose pain has a characteristic site names one; without it the note states no site",
        discovered_as=(f"{_DOC_REF}/progress_vitals.yaml", ("pain_sites",)),
    ),
    Table(
        "expected multiplier of the stay-evaluated risk factors",
        "clinosim/modules/clinical_course/reference_data/risk_factor_expectation.yaml",
        "expected_multiplier",
        _mapping_keys(
            "clinosim/modules/clinical_course/reference_data/risk_factor_expectation.yaml", "expected_multiplier"
        ),
        False,
        why_optional="only a disease with a complication whose risk factor the stay's labs or medications decide has an entry",
        discovered_as=(
            "clinosim/modules/clinical_course/reference_data/risk_factor_expectation.yaml",
            ("expected_multiplier",),
        ),
    ),
    Table(
        "post-discharge follow-up by disease",
        "clinosim/locale/shared/chronic_followup.yaml",
        "_post_discharge_by_disease",
        _mapping_keys("clinosim/locale/shared/chronic_followup.yaml", "_post_discharge_by_disease"),
        False,
        why_optional="a disease without an entry gets the generic follow-up plan of its module",
        discovered_as=("clinosim/locale/shared/chronic_followup.yaml", ("_post_discharge_by_disease",)),
    ),
    Table(
        "disease-specific nursing focus",
        "clinosim/modules/nursing/reference_data/nursing_assessment.yaml",
        "disease_specific_nursing_focus",
        _mapping_keys(
            "clinosim/modules/nursing/reference_data/nursing_assessment.yaml", "disease_specific_nursing_focus"
        ),
        False,
        why_optional="a nursing focus for a few diseases whose assessment differs; the others use the general assessment",
        discovered_as=(
            "clinosim/modules/nursing/reference_data/nursing_assessment.yaml",
            ("disease_specific_nursing_focus",),
        ),
    ),
    Table(
        "microbiology (culture and organism)",
        "clinosim/modules/observation/reference_data/microbiology.yaml",
        "diseases",
        _mapping_keys("clinosim/modules/observation/reference_data/microbiology.yaml", "diseases"),
        False,
        why_optional="infection diseases only, by nature; a disease with no culture has no entry",
    ),
    Table(
        "bedside procedure rules",
        "clinosim/modules/procedure/reference_data/procedure_rules.yaml",
        "bedside_rules[*].diseases",
        _rule_diseases("clinosim/modules/procedure/reference_data/procedure_rules.yaml", "bedside_rules"),
        False,
        why_optional="a rule names the diseases that get a bedside procedure; a disease with none has no rule",
    ),
    Table(
        "isolated procedure rules",
        "clinosim/modules/procedure/reference_data/procedure_rules.yaml",
        "isolated_rules[*].diseases",
        _rule_diseases("clinosim/modules/procedure/reference_data/procedure_rules.yaml", "isolated_rules"),
        False,
        why_optional="a rule names the diseases that get an isolated procedure; a disease with none has no rule",
    ),
)

# Tables that were examined and are not per-disease: keyed by something else, so there is
# nothing for a disease to omit.
_NOT_PER_DISEASE: dict[str, str] = {
    "clinosim/modules/procedure/reference_data/procedure_details.yaml": "keyed by procedure id (details of a procedure, not of a disease)",
    "clinosim/modules/patient/reference_data/stage_severity.yaml": "keyed by chronic-disease ICD-10 category (CKD stage, COPD severity), not by an admission disease",
    "clinosim/modules/document/reference_data/visit_reason_soap.yaml": "keyed by outpatient visit-reason condition (hip_fracture is the one outpatient follow-up of an inpatient disease)",
    "clinosim/modules/document/reference_data/progress_symptoms.yaml": "keyed by symptom group (respiratory, withdrawal), not by disease id",
}


# ---------------------------------------------------------------------------------------
# Complication tokens
# ---------------------------------------------------------------------------------------
def _norm(name: str) -> str:
    return "_".join(str(name).strip().lower().split())


@functools.cache
def _protocol_complications() -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in sorted(_DISEASE_DIR.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        entries += [e for e in data.get("complications") or [] if isinstance(e, dict)]
    return entries


def _declared_tokens() -> set[str]:
    return {_norm(e["name"]) for e in _protocol_complications() if e.get("name")}


def _label_keys() -> set[str]:
    """Every key the narrative needs a name for: tokens, parents and merged-stay disease ids
    (the universe of ``tests/unit/locale/test_complication_labels_3300.py``)."""
    keys = set(known_disease_ids()) | _declared_tokens()
    keys |= {_norm(e["parent_complication"]) for e in _protocol_complications() if e.get("parent_complication")}
    return keys


@functools.cache
def _classified_tokens() -> set[str]:
    codes = set(complication_diagnosis_codes())
    classified = codes | set(non_diagnosis_tokens()) | set(pending_tokens())
    return classified | {t for t in _declared_tokens() if delirium_token_code(t)}


def _declaring(field_name: str) -> Callable[[], set[str]]:
    return lambda: {_norm(e["name"]) for e in _protocol_complications() if e.get("name") and e.get(field_name)}


_NARRATIVE = "clinosim/locale/shared/narrative_complications.yaml"
_DX_CODES = "clinosim/modules/clinical_course/reference_data/complication_diagnosis_codes.yaml"

_COMPLICATION_TABLES: tuple[Table, ...] = (
    Table(
        "complication display name (en and ja)",
        _NARRATIVE,
        "complications",
        lambda: set(_at(_NARRATIVE, "complications")),
        True,
    ),
    Table(
        "complication diagnosis classification (coded / non-diagnosis / pending / delirium)",
        _DX_CODES,
        "codes, non_diagnosis, pending",
        _classified_tokens,
        True,
    ),
    Table(
        "complication monitoring labs",
        "clinosim/modules/disease/reference_data/<disease>.yaml",
        "complications[].monitoring_labs",
        _declaring("monitoring_labs"),
        False,
        why_optional="a complication monitored by labs says which; one with no lab follow-up declares none",
    ),
    Table(
        "complication actions",
        "clinosim/modules/disease/reference_data/<disease>.yaml",
        "complications[].actions",
        _declaring("actions"),
        False,
        why_optional="the actions a complication triggers; a complication with no action is recorded only (the kinds are checked by the entry model, test_complication_entry_model_4138.py)",
    ),
)
# The label table is keyed by tokens, parents and disease ids; the tokens it must cover are
# computed over that wider universe.
_COMPLICATION_UNIVERSE: dict[str, Callable[[], set[str]]] = {
    "complication display name (en and ja)": _label_keys,
    "complication diagnosis classification (coded / non-diagnosis / pending / delirium)": _declared_tokens,
    "complication monitoring labs": _declared_tokens,
    "complication actions": _declared_tokens,
}


# ---------------------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------------------
def gaps(universe: set[str], keys: set[str], allowed: dict[str, str]) -> tuple[list[str], list[str]]:
    """``(missing, stale)``: the ids of ``universe`` that have no entry and are not allowed,
    and the allow-list entries that are no longer gaps."""
    missing = sorted(universe - keys - set(allowed))
    stale = sorted(i for i in allowed if i not in universe or i in keys)
    return missing, stale


def _failure(table: Table, ids: list[str], kind: str) -> str:
    return (
        f"{table.name} ({table.file}: {table.path}) has no entry for {kind} {ids}. Add the entry, or add the id to "
        f"the allow-list of this table in {_THIS_FILE} with the reason it intentionally has none (the reason is "
        "read in review)."
    )


_DISEASES = set(known_disease_ids())
_REQUIRED_DISEASE = [t for t in _DISEASE_TABLES if t.required]
_REQUIRED_COMPLICATION = [t for t in _COMPLICATION_TABLES if t.required]


@pytest.mark.parametrize("table", _REQUIRED_DISEASE, ids=lambda t: f"{t.file}:{t.path}")
def test_required_disease_table_has_every_disease(table: Table) -> None:
    missing, _ = gaps(_DISEASES, table.keys(), table.allowed)
    assert not missing, _failure(table, missing, "the disease")


@pytest.mark.parametrize("table", _REQUIRED_COMPLICATION, ids=lambda t: t.name)
def test_required_complication_table_has_every_token(table: Table) -> None:
    missing, _ = gaps(_COMPLICATION_UNIVERSE[table.name](), table.keys(), table.allowed)
    assert not missing, _failure(table, missing, "the complication")


@pytest.mark.parametrize("table", _REQUIRED_DISEASE, ids=lambda t: f"{t.file}:{t.path}")
def test_disease_allow_list_is_not_stale(table: Table) -> None:
    _, stale = gaps(_DISEASES, table.keys(), table.allowed)
    assert not stale, f"stale allow-list entry in {table.name}: {stale} (the entry exists now, or the disease does not)"


@pytest.mark.parametrize("table", _REQUIRED_COMPLICATION, ids=lambda t: t.name)
def test_complication_allow_list_is_not_stale(table: Table) -> None:
    _, stale = gaps(_COMPLICATION_UNIVERSE[table.name](), table.keys(), table.allowed)
    assert not stale, f"stale allow-list entry in {table.name}: {stale}"


def test_every_allow_list_entry_has_a_reason() -> None:
    for table in (*_DISEASE_TABLES, *_COMPLICATION_TABLES):
        for key, reason in table.allowed.items():
            assert len(reason.split()) >= 5, f"{table.name}: the reason of {key!r} is not a reason: {reason!r}"
        if table.required:
            assert not table.why_optional
        else:
            assert not table.allowed, f"{table.name}: an optional table needs no allow-list"
            assert len(table.why_optional.split()) >= 5, f"{table.name}: say why the table is optional"


def test_optional_tables_still_point_at_something() -> None:
    """A declaration cannot rot: the declared table exists and has entries."""
    for table in _DISEASE_TABLES:
        found = table.keys()
        assert found, f"{table.name} ({table.file}: {table.path}) is empty or gone; remove or fix its declaration"
    for table in _COMPLICATION_TABLES:
        assert table.keys(), f"{table.name} ({table.file}: {table.path}) is empty or gone"


def test_declared_tables_cover_only_known_diseases_and_tokens() -> None:
    """Entries of a table that name no disease are not this gate's concern, but a table
    whose keys have nothing in common with the disease ids is not a per-disease table."""
    for table in _DISEASE_TABLES:
        assert table.keys() & _DISEASES, f"{table.name}: no key is a disease id"


def test_not_per_disease_files_exist() -> None:
    for rel, reason in _NOT_PER_DISEASE.items():
        assert (_ROOT / rel).is_file(), rel
        assert len(reason.split()) >= 4


# ---------------------------------------------------------------------------------------
# A table keyed by disease ids that nobody declared
# ---------------------------------------------------------------------------------------
@functools.cache
def _discover() -> set[tuple[str, tuple[str, ...]]]:
    roots = [
        *sorted((_ROOT / "clinosim" / "modules").glob("*/reference_data")),
        *sorted((_ROOT / "clinosim" / "modules").glob("*/*/reference_data")),
        _ROOT / "clinosim" / "locale",
        _ROOT / "clinosim" / "config",
    ]
    found: set[tuple[str, tuple[str, ...]]] = set()

    def walk(node: Any, path: tuple[str, ...], rel: str) -> None:
        if not isinstance(node, dict):
            return
        if len(set(node) & _DISEASES) >= _DISCOVERY_THRESHOLD:
            found.add((rel, path))
        for key, value in node.items():
            walk(value, (*path, str(key)), rel)

    seen: set[Path] = set()
    for root in roots:
        for path in sorted(root.rglob("*.yaml")):
            if path in seen or path.parent == _DISEASE_DIR:
                continue
            seen.add(path)
            walk(yaml.safe_load(path.read_text(encoding="utf-8")), (), path.relative_to(_ROOT).as_posix())
    return found


def test_every_per_disease_table_is_declared() -> None:
    declared = {t.discovered_as for t in _DISEASE_TABLES if t.discovered_as}
    undeclared = sorted(_discover() - declared)
    assert not undeclared, (
        f"a YAML mapping keyed by disease ids is not declared in _DISEASE_TABLES of {_THIS_FILE}: {undeclared}. "
        "Declare it as required (with an allow-list for the ids that intentionally have no entry) or optional "
        "(with the reason)."
    )


def test_declared_discoveries_still_exist() -> None:
    found = _discover()
    stale = sorted(t.discovered_as for t in _DISEASE_TABLES if t.discovered_as and t.discovered_as not in found)
    assert not stale, f"declared as discovered but no such mapping any more: {stale}"


# ---------------------------------------------------------------------------------------
# The gate finds what it names
# ---------------------------------------------------------------------------------------
def test_a_removed_entry_is_reported_with_the_id() -> None:
    table = _REQUIRED_DISEASE[0]
    keys = table.keys()
    victim = sorted(keys & _DISEASES)[0]
    missing, stale = gaps(_DISEASES, keys - {victim}, table.allowed)
    assert victim in missing and not stale
    assert victim in _failure(table, missing, "the disease") and table.path in _failure(table, missing, "the disease")


def test_a_new_disease_with_no_entries_fails_every_required_table() -> None:
    new = "zz_new_disease"
    for table in _REQUIRED_DISEASE:
        missing, _ = gaps(_DISEASES | {new}, table.keys(), table.allowed)
        assert new in missing, table.name


def test_a_stale_allow_list_entry_is_reported() -> None:
    table = next(t for t in _REQUIRED_DISEASE if t.allowed)
    covered = sorted(table.keys() & _DISEASES)[0]
    _, stale = gaps(_DISEASES, table.keys(), {**table.allowed, covered: "was a gap once"})
    assert covered in stale
    _, stale = gaps(_DISEASES, table.keys(), {**table.allowed, "no_such_disease": "gone"})
    assert "no_such_disease" in stale


def test_a_removed_complication_entry_is_reported() -> None:
    table = _REQUIRED_COMPLICATION[0]
    universe = _COMPLICATION_UNIVERSE[table.name]()
    keys = table.keys()
    victim = "thrombus_extension"
    assert victim in universe
    missing, _ = gaps(universe, keys - {victim}, table.allowed)
    assert victim in missing
    missing, _ = gaps(universe | {"zz_new_complication"}, keys, table.allowed)
    assert "zz_new_complication" in missing
