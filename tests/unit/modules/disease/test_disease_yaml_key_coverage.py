"""FP-YAML-KEY-COVERAGE — Consumer-Site Coverage Test for disease YAML nested keys.

Session 40 pattern (mirrors ``test_diagnosis_code_coverage.py``,
``test_completeness_invariants.py``, and ``test_initial_state_impact_validation.py``):
a lightweight consumer-derived invariant test that catches YAML author typos
(silent-drop C1 class) at nested-container keys — WITHOUT the structural cost
of sub-model definitions.

Since Issues #4491 and #4494 the nested keys of ``order_protocols``,
``diagnostic``, ``likelihood_ratios``, ``expected_lab_distributions`` and
``outcome_benchmarks`` are checked at load by the models of
``clinosim/modules/disease/protocol_blocks.py``; this test keeps the allowlists
of the complication entries and of the encounter YAMLs.

The Pydantic ``extra="forbid"`` gate on ``DiseaseProtocol`` (FP-YAML-3, session 38)
only protects the top-level key set. Nested containers (`order_protocols`,
`complications[].state_impact`, `diagnostic`, etc.) are typed as
``dict[str, Any]`` so a typo'd key inside them silently drops the author's
intent — the same class of bug as session 40's ``anion_gap_status`` /
``consciousness`` / ``neurological_status`` deltas.

Rather than mass sub-model refactoring (which fights against author velocity
and adds ripple through simulator code), this test defines the *canonical
key allowlist* per nested container and walks every disease YAML. Additions
land in the allowlist first — the diff on the allowlist is intentional and
review-visible, matching the ``test_diagnosis_code_coverage.py`` model.

The initial survey (session 40) discovered **2 real silent-drop offenders in
urinary_tract_infection.yaml**: ``diagnostic.presenting_symptoms`` (8 authored
symptoms, top-level ``presenting_symptoms`` is what the type declares) and
``diagnostic.initial_differentials`` (5 entries, zero-consumer field).
"""

from __future__ import annotations

import glob
import os
from pathlib import Path

import pytest

from clinosim.datafiles import load_data_yaml

pytestmark = pytest.mark.unit


ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
DISEASE_YAMLS = sorted(glob.glob(os.path.join(ROOT, "clinosim/modules/disease/reference_data/*.yaml")))


# --- Canonical nested-key allowlists -----------------------------------------
#
# Add a key here BEFORE (or with) its use in a disease YAML. The allowlist
# diff surfaces the intent in code review just as the codes/data/*.yaml diff
# does for new diagnosis codes. A key present in a YAML but absent here is a
# silent-drop risk — either wire the consumer or delete the authored entry.

# Issues #4491 and #4494: the nested keys of ``order_protocols``,
# ``diagnostic``, ``likelihood_ratios``, ``expected_lab_distributions`` and the
# identity blocks are checked at load by the models of
# ``disease/protocol_blocks.py`` (a misspelled key fails naming the file and
# the key path), which replaced their allowlists here.

COMPLICATION_ENTRY_KEYS = frozenset(
    {
        "name",
        "description",
        "state_impact",
        "actions",
        "probability_per_day",
        "onset_day_range",
        "risk_factors",
        # Effect held while its driver lasts, and the labs ordered meanwhile (Issue #3827)
        "sustained_state",
        "monitoring_labs",
        # Cascade / parent-triggered complications
        "parent_complication",
        "probability_given_parent",
    }
)


def _yaml(path: str) -> dict:
    return load_data_yaml(Path(path)) or {}


def _report(offenders: list[tuple[str, str, set[str]]]) -> str:
    return "\n".join(f"  {os.path.basename(path)} :: {loc} :: {sorted(keys)}" for path, loc, keys in offenders)


class TestComplicationEntryKeyCoverage:
    def test_complication_entry_keys_allowlisted(self) -> None:
        offenders = []
        for path in DISEASE_YAMLS:
            for i, c in enumerate(_yaml(path).get("complications") or []):
                if not isinstance(c, dict):
                    continue
                unknown = set(c.keys()) - COMPLICATION_ENTRY_KEYS
                if unknown:
                    name = c.get("name") or f"[{i}]"
                    offenders.append((path, f"complications[{name!r}]", unknown))
        assert not offenders, _report(offenders)


ENCOUNTER_YAMLS = sorted(glob.glob(os.path.join(ROOT, "clinosim/modules/encounter/reference_data/*.yaml")))


ENCOUNTER_TOP_KEYS = frozenset(
    {
        # Core (every encounter YAML)
        "age_distribution",
        "chief_complaint",
        "condition_id",
        "department",
        "disposition",
        "disposition_by_severity",  # Issue #2124 (simulator/emergency.py ed_disposition)
        "encounter_type",
        "icd10_code",
        "by_chronic_prefix",  # Issue #2124/#2290 (simulator/emergency.py ed_diagnosis_code)
        "diagnosis_variants",  # Issue #3279 (simulator/emergency.py ed_diagnosis_code)
        "external_cause",  # Issue #5086 (simulator/emergency.py: the secondary external-cause code of an injury visit)
        "triage_level_max",  # Issue #2124 (triage/engine.py condition_triage_bounds)
        "triage_level_min",  # Issue #2124 (triage/engine.py condition_triage_bounds)
        "admitted_with_inpatient_unit",  # Issue #2132 (phases/_ed_slot.py ed_severity_restriction)
        "incidence_per_1000_births",  # Issue #3063 (phases/_ed_slot.py neonatal_ed_onsets)
        "min_age_days",  # Issue #3063 (phases/_ed_slot.py neonatal_ed_onsets)
        "max_age_days",  # Issue #3063 (phases/_ed_slot.py neonatal_ed_onsets / neonate_excluded)
        "procedures_by_age_days",  # Issue #3063 (simulator/emergency.py age_gated_procedures)
        "triage_temperature_c",  # Issue #3063 (simulator/emergency.py presenting_temperature)
        "narrative",
        "seasonal",
        "treatment",
        "workup",
        "planned",  # Issue #4482/#4487: authored, not yet modelled (configuration spec §2)
        # Common but optional
        "discharge_instructions",  # Issue #2871 (document ed_note.build_ed_disposition)
        "follow_up",  # Issue #2871 (document ed_note.build_ed_disposition)
        "follow_up_by_closure",  # Issue #3681 (document ed_note._visit_follow_up)
        "discharge_prescriptions",
        "ed_stay_hours",
        "severity_distribution",
        "probability",
        "initial_state_impact",
        "acid_base_type",
        # Consumer-wired special cases
        "prescriptions_renewed",  # consumed by outpatient.py:212
        "requires_chronic_prefix",  # consumed by simulator/phases/_ed_slot.py
        # Age gates — consumed by simulator/engine.py ED visit sampler
        # (Issue #1760 Cluster D). min_age / max_age filter the condition
        # from the per-person probability pool when the person's age is
        # outside the band. RNG-neutral: zero-weight preserves the
        # length-N `slot_rng.choice` draw.
        "min_age",
        "max_age",
        # Healthcare-calendar screening visits (Issue #2870): the schedule is
        # read by population/engine.py, the screening labs and procedures by
        # simulator/screening_visit.py.
        "screening_schedule",
        "screening_labs",
        "procedures",
        # Issue #4645: the weekly visit pattern of a recurring outpatient
        # protocol (dialysis_session), read by
        # modules/encounter/protocol.py::recurring_schedule.
        "recurring_schedule",
        # Issue #4679: the yearly visit of a current smoker / a person with
        # knee OA, read by modules/population/_condition_visits.py.
        "condition_schedule",
        # Issue #4681: the visit before an elective admission, read by
        # simulator/phases/_preoperative.py.
        "preadmission_schedule",
        # Issue #4682: the return an emergency visit schedules (wound_care_followup),
        # read by modules/encounter/protocol.py::scheduled_after.
        "scheduled_after",
        # Issue #4697: the advised return of follow_up in days (minor_burn), read by
        # simulator/phases/_wound_followup.py.
        "follow_up_return_days",
    }
)

ENCOUNTER_WORKUP_KEYS = frozenset({"labs", "vitals", "imaging"})


class TestEncounterYamlKeyCoverage:
    def test_top_level_keys_allowlisted(self) -> None:
        offenders = []
        for path in ENCOUNTER_YAMLS:
            unknown = set(_yaml(path).keys()) - ENCOUNTER_TOP_KEYS
            if unknown:
                offenders.append((path, "encounter-top-level", unknown))
        assert not offenders, (
            "Unknown top-level keys in encounter YAML (session 40 finding: "
            "rib_fracture.admission_criteria + wrist_fracture.surgical_referral "
            "= unwired 'intent' — silent-drop of admission/referral logic):\n" + _report(offenders)
        )

    def test_workup_keys_allowlisted(self) -> None:
        offenders = []
        for path in ENCOUNTER_YAMLS:
            wk = _yaml(path).get("workup") or {}
            if not isinstance(wk, dict):
                continue
            unknown = set(wk.keys()) - ENCOUNTER_WORKUP_KEYS
            if unknown:
                offenders.append((path, "workup", unknown))
        assert not offenders, (
            "Unknown workup keys (session 40: dialysis_session.workup.vitals_pre_and_post "
            "was a nested-structure typo/unwired intent):\n" + _report(offenders)
        )


class TestAllowlistsAreNonEmpty:
    """Guard against a typo in the allowlists themselves accidentally silencing
    every test into a trivial pass (e.g. renaming ORDER_PROTOCOLS_KEYS)."""

    def test_all_allowlists_have_entries(self) -> None:
        assert len(COMPLICATION_ENTRY_KEYS) >= 8
        assert len(ENCOUNTER_TOP_KEYS) >= 15
        assert len(ENCOUNTER_WORKUP_KEYS) == 3
