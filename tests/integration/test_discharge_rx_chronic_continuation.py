"""Issue #417 段 1: continue_at_discharge mechanism for chronic-indicated
drug categories declared in disease YAML that are neither in the protocol
``discharge_oral`` block nor in the patient's pre-existing
``current_medications``.

Prior to this PR, ``cerebral_infarction`` (and 7 other diseases without
``discharge_oral``) silently dropped clinically necessary post-discharge
medications: secondary stroke prevention (DOAC or warfarin) + statin +
antihypertensive + antiplatelet. Those categories were declared under
``drugs.anticoagulation`` / ``drugs.antiplatelet`` / ``drugs.statin`` /
``drugs.antihypertensive`` in the disease YAML but had no reader in the
Python code — dead data (Issue #437).

This test cohort forces cerebral_infarction admissions with different
chronic-condition backgrounds:

  - **no prior chronic AC condition** — the discharge_rx must include an
    anticoagulant + statin + antihypertensive + antiplatelet (Aspirin
    always fires; Clopidogrel is Bernoulli 0.40).
  - **I48 (chronic AF) prior** — the discharge_rx must contain *exactly
    one* anticoagulant. The chronic transcription path (via
    ``patient.current_medications`` from ``chronic_medications.yaml``
    I48) already contributes one anticoagulant; the new
    ``continue_at_discharge`` loop must SKIP the anticoagulation
    category because ``anticoagulant`` is already covered by the chronic
    ICD (``covered_classes`` derivation from
    ``patient.chronic_conditions`` — see PR body for (a) vs (a')
    rationale).

Refs: #417 (段 1) / #432 (mutual exclusivity) / #437 (dead-code
activation) / #442 (drug_name string variance, out of scope) / #440
(段 2 resolved by PR #443).
"""

from __future__ import annotations

import pytest

from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

# Distinct anticoagulant tokens observable in ``drug_name``. Case-insensitive
# substring match tolerates dose-appended variants ("warfarin" vs
# "Warfarin 3mg") without collapsing genuinely different drugs. Two DISTINCT
# tokens present in one patient's discharge_rx = the clinically dangerous
# 2-agent regimen that #432 fought to prevent.
_ANTICOAG_TOKENS = ("warfarin", "apixaban", "edoxaban", "rivaroxaban")


def _drug_names_lower(record) -> list[str]:
    if not record.discharge_prescription:
        return []
    return [
        str(item.get("drug_name", "") or "").lower()
        for item in record.discharge_prescription.items
        if item.get("drug_name")
    ]


def _distinct_anticoag_tokens(names_lower: list[str]) -> int:
    """Count DISTINCT anticoagulant tokens in the discharge_rx name list.

    'warfarin' + 'warfarin 3mg' → 1 (same drug, dose-string variance).
    'warfarin' + 'apixaban'     → 2 (dangerous 2-agent regimen).
    """
    return sum(1 for token in _ANTICOAG_TOKENS if any(token in name for name in names_lower))


def _bleed_held_antithrombotic(record) -> bool:
    """Whether the record states a hold of the stay's antithrombotic for a bleed that no
    order restarted. Two readings of the stay's markers, both through the production
    predicate of a bleed hold (``complication_actions.is_hold_marker``: the typed
    complication-hold marker, Issue #4295, and the course-change marker of a stroke's
    sudden decline, ``archetype_switch`` with ``stop_action=hold_antithrombotics``,
    Issue #4429): the drug of a marker that names the order it stopped, as the discharge
    prescription reads it (``held_antithrombotics``, Issue #4294), and the drug of a
    hold decided before its first dose, whose marker names no order (the stay's bleed
    hold, which the discharge reads from the stay itself, Issue #4566). Issue #4613."""
    from clinosim.codes.drugs import drug_classes
    from clinosim.modules.clinical_course.complication_actions import held_antithrombotics, is_hold_marker
    from clinosim.modules.order.stop_marker import stopped_drug

    if held_antithrombotics(record.orders):
        return True
    return any(
        is_hold_marker(o)
        and not o.stops_order_id
        and {"anticoagulant", "antiplatelet"} & set(drug_classes(stopped_drug(o)))
        for o in record.orders
    )


# Issue #4592: the first two cases reach their path by construction (a recovering course with the default
# seed; a hemorrhagic transformation forced on day 1, the bleed branch below). Seeds 901 and 905 stay for
# the third path, which a forced stay cannot build: a sudden-deterioration stay admitted after noon (a forced
# stay is always admitted at about 00:45, ``run_forced``) whose bleed hold is decided before the plan's first
# aspirin. Issue #4613: a forced sudden-deterioration stay is pinned too (seeds 42 to 44): its course change
# stops the running aspirin with a marker the production reader reads as a bleed hold.
@pytest.mark.parametrize(
    ("seed", "archetype", "forced"),
    [
        (42, "smooth_recovery", {}),
        (42, "smooth_recovery", {"hemorrhagic_transformation": 1}),
        (42, "sudden_deterioration", {}),
        (43, "sudden_deterioration", {}),
        (44, "sudden_deterioration", {}),
        (901, None, {}),
        (905, None, {}),
    ],
)
def test_cerebral_infarction_no_prior_ac_discharge_rx_includes_chronic_continuation(seed: int, archetype, forced):
    """cerebral_infarction admission without prior chronic AC condition.

    Post-fix expectation:
      - exactly one antithrombotic strategy in every patient's discharge_rx:
        an anticoagulant when the patient carries AF, else aspirin, never both
        (Issue #3277: secondary prevention after ischemic stroke)
      - Atorvastatin (statin) present in every patient (implicit prob 1.0)
      - antihypertensive present (Amlodipine + Candesartan JP, both always)

    Pre-fix state: continue_at_discharge loop doesn't exist yet →
    discharge_rx omits ALL four categories → this test FAILS (0/N cohort
    hits for each). That FAIL is the required TDD signal.
    """
    # Seeds 901 and 905 reach the sudden-deterioration stay admitted after noon whose bleed hold is
    # decided before the plan's first aspirin; the planned start is recorded as held (Issue #4566).
    cfg = SimulatorConfig(random_seed=seed, country="JP")
    scenario = ForcedScenario(
        disease_id="cerebral_infarction",
        count=8,
        severity="moderate",
        archetype=archetype,
        patient_overrides={"chronic_conditions": []},
        force_complications=[{"name": n, "day": d} for n, d in forced.items()],
    )
    ds = run_forced(scenario, cfg)
    assert ds.patients, "run_forced produced no records"

    # Deceased patients get no discharge prescription — exclude from the
    # invariant. Their absence is orthogonal to this test's target.
    survivors = [r for r in ds.patients if not r.deceased]
    assert survivors, "cohort had no survivors — test is vacuous"

    per_patient_names = [_drug_names_lower(r) for r in survivors]

    anticoag_counts = [_distinct_anticoag_tokens(names) for names in per_patient_names]
    aspirin_seen = sum(1 for names in per_patient_names if any("アスピリン" in n or "aspirin" in n for n in names))
    statin_seen = sum(
        1 for names in per_patient_names if any("アトルバスタチン" in n or "atorvastatin" in n for n in names)
    )
    antihyp_seen = sum(
        1
        for names in per_patient_names
        if any(
            (t in n)
            for n in names
            for t in ("アムロジピン", "amlodipine", "カンデサルタン", "candesartan", "lisinopril")
        )
    )

    # One antithrombotic strategy per patient (Issue #3277): an anticoagulant
    # (AF) or aspirin, never both and never neither, except after a bleed
    # (Issue #4294): a hemorrhagic transformation held the stay's antithrombotic
    # with a complication-hold stop marker and the drug was not given after it,
    # so the discharge prescription carries none.
    has_aspirin = [any("アスピリン" in n or "aspirin" in n for n in names) for names in per_patient_names]
    # Issue #4457: a hemorrhagic transformation holds the stay's antithrombotics also when
    # it came before the plan's aspirin and no marker held an order.
    bled = [
        _bleed_held_antithrombotic(r)
        or any(isinstance(c, dict) and c.get("name") == "hemorrhagic_transformation" for c in r.complications_occurred)
        for r in survivors
    ]
    missing = [
        i
        for i, (c, a, b) in enumerate(zip(anticoag_counts, has_aspirin, bled, strict=True))
        if c == 0 and not a and not b
    ]
    held_but_prescribed = [
        i for i, (c, a, b) in enumerate(zip(anticoag_counts, has_aspirin, bled, strict=True)) if b and (c or a)
    ]
    assert not held_but_prescribed, f"antithrombotic after a bleed held it in patients {held_but_prescribed}"
    both = [i for i, (c, a) in enumerate(zip(anticoag_counts, has_aspirin)) if c >= 1 and a]
    assert not missing, f"no antithrombotic in patients {missing}. names_per_patient={per_patient_names}"
    assert not both, f"anticoagulant plus aspirin in patients {both}. names_per_patient={per_patient_names}"
    assert aspirin_seen + sum(1 for c in anticoag_counts if c >= 1) + sum(bled) == len(survivors)
    # Statin, antihypertensive: independent-always → every patient.
    assert statin_seen == len(survivors), f"Atorvastatin absent in {len(survivors) - statin_seen} patients"
    assert antihyp_seen == len(survivors), f"antihypertensive absent in {len(survivors) - antihyp_seen} patients"

    # No patient may have 2 different anticoagulant tokens (would be the
    # #432 dangerous 2-agent regimen re-emerging).
    dangerous = [(i, c) for i, c in enumerate(anticoag_counts) if c >= 2]
    assert not dangerous, (
        f"{len(dangerous)} patient(s) received 2+ distinct anticoagulant tokens. anticoag_counts={anticoag_counts}"
    )


@pytest.mark.integration
def test_cerebral_infarction_with_chronic_af_no_cross_source_anticoag_duplication():
    """cerebral_infarction admission WITH prior I48 (chronic AF).

    The chronic transcription (path 2) MUST contribute one anticoagulant
    (from chronic_medications.yaml I48 exclusive draw). The new
    continue_at_discharge loop (path 3) MUST detect that ``anticoagulant``
    class is already covered via patient.chronic_conditions → skip the
    ``drugs.anticoagulation`` category. Result: exactly 1 anticoagulant
    token per patient.

    Pre-fix state: path 3 doesn't exist. Path 2 gives 1 anticoag from
    chronic. Test PASSES (regression guard for post-fix implementation
    forgetting the covered_classes derivation).
    """
    # every survivor of this seed goes home on an anticoagulant: with seed 902 one has it held for a bleed,
    # with seed 903 one has it stopped when the course turns to a sudden decline
    cfg = SimulatorConfig(random_seed=904, country="US")
    scenario = ForcedScenario(
        disease_id="cerebral_infarction",
        count=6,
        severity="moderate",
        patient_overrides={"chronic_conditions": ["I48"]},
    )
    ds = run_forced(scenario, cfg)
    assert ds.patients
    survivors = [r for r in ds.patients if not r.deceased]
    assert survivors, "cohort had no survivors — test is vacuous"

    per_patient_names = [_drug_names_lower(r) for r in survivors]
    counts = [_distinct_anticoag_tokens(names) for names in per_patient_names]

    bad = [(i, c) for i, c in enumerate(counts) if c != 1]
    assert not bad, (
        f"cross-source anticoagulant count != 1 in {len(bad)}/{len(counts)} "
        f"patients. counts={counts}. names_per_patient={per_patient_names}"
    )
