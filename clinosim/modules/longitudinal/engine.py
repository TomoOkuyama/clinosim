"""Longitudinal engine entry points.

Three callables form the public surface:

- :func:`initial_snapshot` — build the sim-start ``YearSnapshot`` for a
  person. Appends to ``person.longitudinal_history`` and returns it.
- :func:`advance_one_year` — advance one year's state. Appends a new
  snapshot and returns it. Idempotent-raising on duplicate year;
  monotonic-raising on backward year.
- :func:`state_at` — pure lookup. Returns the ``YearSnapshot`` whose
  year matches the given point in time.

See the Phase 1 spec at
``docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md``
§5.1 for the API contract.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import TYPE_CHECKING

import numpy as np

from clinosim import determinism
from clinosim.codes.drugs import drug_key
from clinosim.locale.loader import load_demographics
from clinosim.locale.loaders.clinical import load_onset_rate_bands, load_stage_initial_mix
from clinosim.modules._shared import get_attr_or_key
from clinosim.modules.clinical_course.person_attributes import level_probabilities
from clinosim.modules.clinical_course.risk_factors import country_multipliers
from clinosim.modules.longitudinal.loader import (
    AttributeSpec,
    load_attribute_specs,
    topological_order,
)
from clinosim.modules.longitudinal.patterns import PATTERN_REGISTRY
from clinosim.modules.longitudinal.patterns.ar1 import AR1Spec
from clinosim.modules.longitudinal.patterns.event import AgeBandRate, EventSpec
from clinosim.modules.longitudinal.patterns.markov import AgeBandDistribution, MarkovSpec
from clinosim.modules.longitudinal.snapshot import YearSnapshot

if TYPE_CHECKING:
    from clinosim.types.population import PersonRecord


def _has_matching_chronic_codes(person_codes: list[str], required_prefixes: list[str]) -> bool:
    """A required prefix matches when any person-code starts with it.
    An empty requirement list is satisfied by every person."""
    if not required_prefixes:
        return True
    for required in required_prefixes:
        for code in person_codes:
            if code.startswith(required):
                return True
    return False


def _age_at_year(person: PersonRecord, year: int) -> int:
    """Age on Jan 1 of ``year`` by DOB-year arithmetic."""
    if person.date_of_birth is None:
        return person.age
    return year - person.date_of_birth.year


def _is_attribute_in_scope(spec: AttributeSpec, person: PersonRecord, year: int) -> bool:
    """``clinical_scope`` evaluation. Sex-lock, chronic-code prefix
    match, and age-band containment must all hold."""
    if spec.clinical_scope.requires_sex and person.sex != spec.clinical_scope.requires_sex:
        return False
    if not _has_matching_chronic_codes(person.chronic_conditions, spec.clinical_scope.requires_chronic_codes):
        return False
    age = _age_at_year(person, year)
    lo, hi = spec.clinical_scope.requires_age_band
    return lo <= age <= hi


def _attribute_specificity(spec: AttributeSpec, person_codes: list[str]) -> int:
    """Longest matching required-prefix length for this person's chronic
    codes. Used to break ties when two Markov attributes target the same
    icd_base but have different ``requires_chronic_codes`` specificity
    (I69.3 sub-code vs I69 base-code fallback). An empty requirement
    list matches length 0 — intentionally lowest priority."""
    best = 0
    for required in spec.clinical_scope.requires_chronic_codes:
        for code in person_codes:
            if code.startswith(required):
                best = max(best, len(required))
    return best


def _select_markov_winners(
    specs: dict[str, AttributeSpec],
    in_scope: set[str],
    person: PersonRecord,
) -> set[str]:
    """Group in-scope Markov attributes by icd_base; return the single
    winning attribute_id per group under longest-prefix specificity
    (ties broken alphabetically on attribute_id for determinism).
    Non-Markov attributes always pass through — they live under their
    own latent_name / event namespace, not icd_base."""
    winners: set[str] = set()
    markov_by_icd: dict[str, list[str]] = {}
    for aid in in_scope:
        spec = specs[aid]
        if spec.pattern != "markov":
            winners.add(aid)
            continue
        assert isinstance(spec.body, MarkovSpec)
        markov_by_icd.setdefault(spec.body.icd_base, []).append(aid)
    for icd, candidates in markov_by_icd.items():
        if len(candidates) == 1:
            winners.add(candidates[0])
            continue
        candidates.sort(
            key=lambda aid: (
                -_attribute_specificity(specs[aid], person.chronic_conditions),
                aid,
            ),
        )
        winners.add(candidates[0])
    return winners


def _add_base_chronic_meds_for_new_icd(
    person: PersonRecord, new_icd: str, *, country: str, patient_age: int | None
) -> None:
    """Phase 4b.2.δ — invoke the chronic-medication activation sampler
    for a single newly-acquired ICD and merge any sampled drugs into
    ``person.current_medications``.

    Issue #3253: samples with the person's ``country`` (``locale_exclude``
    keeps drugs not marketed there, e.g. fluoxetine in JP, off the list) and
    ``patient_age`` (the age bands of the drug entries).

    Uses the per-patient ``chronic_medication_seed`` stream that the
    activator uses at base-year, so a person's home regimen for a code does
    not depend on which year the person is activated in.
    """
    if not new_icd:
        return
    # Lazy imports: activator pulls in the full patient module graph; the
    # longitudinal engine is intentionally lean. Also breaks any import
    # cycle risk with population → longitudinal.
    from clinosim.locale.loader import load_chronic_medications
    from clinosim.modules.patient.activator import derive_home_medications
    from clinosim.types.patient import ChronicCondition

    icd_base = new_icd.split(".")[0]
    yaml_data = load_chronic_medications()
    if new_icd not in yaml_data and icd_base not in yaml_data:
        return
    sampled = derive_home_medications(
        [ChronicCondition(code=new_icd, system="icd-10-cm")],
        patient_id=person.person_id,
        country=country,
        patient_age=patient_age,
        # Issue #2924: not a drug the person is allergic to.
        allergies=list(getattr(person, "allergies", None) or []),
    )
    if not sampled:
        return
    from clinosim.modules import drug_safety

    # Issue #2713: a new condition's medication that duplicates the class of
    # one the person already takes (DOAC + warfarin, two P2Y12 inhibitors,
    # ACE inhibitor + ARB) is not added; the existing agent stays.
    existing_drug_names = {hm.drug_name for hm in person.current_medications if hm.drug_name}
    for hm in sampled:
        if not hm.drug_name or hm.drug_name in existing_drug_names:
            continue
        verdicts = drug_safety.check_candidate_against_active(hm.drug_name, sorted(existing_drug_names))
        if any(drug_safety.reconciliation_drops_candidate(v, hm.drug_name) for v in verdicts):
            continue
        person.current_medications.append(hm)
        existing_drug_names.add(hm.drug_name)


def _latent_effects(latent: str) -> dict[str, float]:
    """``{fire marker: delta}`` of the event attributes whose drug changes
    ``latent`` (``latent_effect``, Issue #4550)."""
    out: dict[str, float] = {}
    for spec in load_attribute_specs().values():
        body = spec.body
        if isinstance(body, EventSpec) and body.latent_effect is not None and body.latent_effect.latent == latent:
            out[body.fire_marker or body.event_name] = body.latent_effect.delta
    return out


def _treatment_effects(person: PersonRecord | None, prev_snapshot: YearSnapshot, latent: str) -> tuple[float, float]:
    """``(new, total)`` effect of fired treatment events on ``latent``
    (Issue #4550): ``new`` sums the events fired in ``prev_snapshot`` (the
    year just ended), ``total`` every event fired up to it. The AR(1) step
    adds ``new`` to the previous value and ``total`` to the target, so the
    expected value drops by the effect the year after the event and stays
    lower while the drug is taken. Draws nothing."""
    effects = _latent_effects(latent)
    if not effects:
        return 0.0, 0.0
    history = list(getattr(person, "longitudinal_history", None) or []) if person is not None else []
    if not any(s is prev_snapshot for s in history):
        history.append(prev_snapshot)
    total = sum(effects.get(m, 0.0) for s in history if s.year <= prev_snapshot.year for m in s.med_additions)
    new = sum(effects.get(m, 0.0) for m in prev_snapshot.med_additions)
    return new, total


def _country_stage_body(body: MarkovSpec, country: str) -> MarkovSpec:
    """``body`` with the country's own starting stage mix when the country has one
    (``locale/<country>/stage_initial_distribution.yaml``, Issue #5065); the shared
    spec unchanged otherwise. The yearly transitions stay shared."""
    mix = load_stage_initial_mix(country, body.icd_base)
    if mix is None:
        return body
    return body.model_copy(
        update={
            "initial_distribution": dict(mix.initial_distribution),
            "initial_distribution_by_age": [
                AgeBandDistribution(min_age=b.min_age, max_age=b.max_age, distribution=dict(b.distribution))
                for b in mix.initial_distribution_by_age
            ],
        }
    )


def _level_probabilities_of(country: str, sex: str, age: int) -> Callable[[str], dict[str, float]]:
    """For one person: the function that gives the probability of each level of a by-sex person attribute
    in the person's country at the person's sex and age (read when an event has a line that keeps the
    overall rate, so the country file is not opened otherwise)."""

    def probabilities(attribute_id: str) -> dict[str, float]:
        return level_probabilities(attribute_id, load_demographics(country), sex, age)

    return probabilities


_COUNTRY_EVENT_BODIES: dict[tuple[str, str], tuple[EventSpec, object, EventSpec]] = {}
"""The event of each (country, event name) as the country draws it, with the shared event and the country's
rate bands it was made from; both are compared by identity, so a reloaded event or rate file is made again."""


def _country_multipliers_of(country: str) -> Callable[[str, str], dict[str, float]]:
    """For one country: the function that gives the multiplier of each level for a chronic code in a table
    of the country's demographics (``lifestyle_risk_multipliers.alcohol``)."""

    def multipliers_of(key: str, code: str) -> dict[str, float]:
        return country_multipliers(load_demographics(country), key, code)

    return multipliers_of


def _country_event_body(body: EventSpec, country: str) -> EventSpec:
    """``body`` as ``country`` draws it: with the country's own yearly onset rates by age when the country has
    them (``locale/<country>/chronic_onset_rates.yaml``, Issue #5065), and with the risk factors that name a
    country table compiled from that country's numbers (``multipliers_from``, Issue #5409). The shared spec
    unchanged when the country has neither."""
    bands = load_onset_rate_bands(country, body.event_name)
    if bands is None and not body.has_country_multipliers:
        return body
    made = _COUNTRY_EVENT_BODIES.get((country, body.event_name))
    if made is not None and made[0] is body and made[1] is bands:
        return made[2]
    of_country = body
    if bands is not None:
        of_country = body.model_copy(
            update={
                "base_rate_by_age_band": [AgeBandRate(min_age=b.min_age, max_age=b.max_age, rate=b.rate) for b in bands]
            }
        )
    of_country = of_country.of_country(_country_multipliers_of(country))
    _COUNTRY_EVENT_BODIES[(country, body.event_name)] = (body, bands, of_country)
    return of_country


def _apply_pattern(
    spec: AttributeSpec,
    snapshot: YearSnapshot,
    rng: np.random.Generator,
    *,
    prev_snapshot: YearSnapshot | None,
    multiplier: float = 1.0,
    person: PersonRecord | None = None,
    country: str,
    new_case: bool = False,
) -> None:
    """Dispatch to the pattern's `initial` (prev is None) or `step`
    (prev provided). Mutates ``snapshot`` in place. Event-pattern
    attributes also mutate ``person.chronic_conditions`` on fire.

    ``multiplier`` is passed into the Markov step as a per-icd rate
    scalar (AR1 ignores it in Phase 2; could compose later as drift
    multiplier if ever needed). Default 1.0 preserves pre-Phase 2 behavior.

    ``new_case`` marks a staged disease that joined this very year, in the first
    snapshot too; a stage missing in ``prev_snapshot`` is one as well. Its first
    stage is limited to the ``new_case_states`` of the disease (Issue #5318).
    """
    handler = PATTERN_REGISTRY[spec.pattern]
    if spec.pattern == "ar1":
        assert isinstance(spec.body, AR1Spec)
        latent = spec.body.latent_name
        ar1_value: float
        if prev_snapshot is None:
            ar1_value = handler["initial"](rng, spec.body)
        else:
            prev_cont = prev_snapshot.continuous.get(latent)
            if prev_cont is None:
                # mid-sim scope entry: fall through to initial draw
                ar1_value = handler["initial"](rng, spec.body)
            else:
                new_effect, total_effect = _treatment_effects(person, prev_snapshot, latent)
                ar1_value = handler["step"](prev_cont + new_effect, rng, spec.body, target_shift=total_effect)
        snapshot.continuous[latent] = ar1_value
    elif spec.pattern == "markov":
        assert isinstance(spec.body, MarkovSpec)
        icd = spec.body.icd_base
        stage_value: str
        age = _age_at_year(person, snapshot.year) if person is not None else None
        body = _country_stage_body(spec.body, country)
        if prev_snapshot is None:
            stage_value = handler["initial"](rng, body, age=age, new_case=new_case)
        else:
            prev_stage = prev_snapshot.chronic_stages.get(icd)
            if prev_stage is None:
                # mid-sim scope entry: fall through to initial draw
                stage_value = handler["initial"](rng, body, age=age, new_case=True)
            else:
                stage_value = handler["step"](prev_stage, rng, spec.body, multiplier=multiplier)
        snapshot.chronic_stages[icd] = stage_value
    elif spec.pattern == "event":
        # Events read same-year AR1 latents via the just-filled
        # snapshot.continuous; the engine iterates attributes in topo
        # order, so hba1c executes before any event depending on it.
        if person is None:
            raise ValueError("event pattern dispatch requires person argument")
        prior = person.longitudinal_history or []
        # The context is what the risk factors of the event are evaluated on
        # (``patterns.event.OnsetFacts``): the latents and the age of the year,
        # the problem list and the person record. ``age`` also selects the
        # age-band base rate.
        _age = snapshot.year - person.date_of_birth.year if person.date_of_birth else 0
        context = {
            "continuous": dict(snapshot.continuous),
            "age": _age,
            "chronic_conditions": list(person.chronic_conditions),
            "person": person,
            # The share of each level of an attribute among the people of the person's country, sex
            # and age: a line that keeps the overall rate is divided by what it is expected to multiply to.
            "level_probabilities": _level_probabilities_of(country, person.sex, _age),
        }
        event_body = spec.body
        if not isinstance(event_body, EventSpec):
            raise TypeError(f"event pattern {spec.attribute_id!r} carries a {type(event_body).__name__} body")
        result = handler["step"](
            person.chronic_conditions,
            prior,
            rng,
            _country_event_body(event_body, country),
            context=context,
        )
        if result.fired:
            if result.emits_icd:
                # A diabetic complication code is appended beside the stored
                # E11.9 on purpose: E11.9 stays the CIF driver of the diabetes
                # follow-up spec and base regimen, and the emit sites hide it
                # through ``condition_mutex`` (Issue #3873).
                snapshot.new_complications.append(result.emits_icd)
                if result.emits_icd not in person.chronic_conditions:
                    person.chronic_conditions.append(result.emits_icd)
                # Clinical-coherence mutex: F33 (recurrent depressive
                # disorder) subsumes F32 (depressive episode, single)
                # per ICD-10-CM §F30-F39. When the F33 onset event
                # fires on a person already carrying F32 from the
                # initial-cohort sampler, drop F32 so the problem list
                # reflects the subsumption. The sampler applies the
                # same mutex at generation time; this call covers
                # mid-sim onset (no draw).
                # See ``clinosim/modules/population/condition_mutex.py``.
                from clinosim.modules.population.condition_mutex import (
                    apply_depression_mutex,
                )

                apply_depression_mutex(person.chronic_conditions)

                # Phase 4b.2.δ — activate base chronic medications for the
                # newly-acquired ICD. The Phase 4b.2.β onset events (e.g.
                # i10_onset, e11_9_onset, e03_onset) append the ICD to
                # ``person.chronic_conditions`` mid-sim but nothing invoked
                # the chronic-medication activation sampler for that single
                # new code, so the base home regimen (Amlodipine for I10,
                # Metformin for E11.9, Levothyroxine for E03, …) never
                # populated. Then Phase 4a / 4b.1 escalation events — which
                # gate on vitals/labs, not drug prerequisites — fired on top
                # of nothing, producing implausible histories like HCTZ-only
                # monotherapy for new-onset HTN (cycle-2 audit finding
                # #1737, observed on POP-001334 in US seed=42 p=2000 5y).
                #
                # Mirror of the Phase 4b.2.γ scope re-evaluation pattern:
                # the activation call uses the patient-id-seeded stream
                # (``chronic_medication_seed``) shared with the activator. Dedup on
                # ``drug_name`` prevents a duplicate when a patient already
                # carries one of the base-regimen drugs from elsewhere.
                _add_base_chronic_meds_for_new_icd(person, result.emits_icd, country=country, patient_age=_age)
            # snapshot.med_additions carries the fire_marker when set (dedup
            # token for Task 2's prior-year scan + CIF emit resolves back
            # via fire_marker → spec lookup). When no fire_marker is set,
            # fall back to drug names so a yaml-authoring omission still
            # produces visible provenance.
            fire_marker = getattr(spec.body, "fire_marker", "") or ""
            if fire_marker:
                snapshot.med_additions.append(fire_marker)
            elif result.med_additions:
                snapshot.med_additions.extend(result.med_additions)
            snapshot.med_removals.extend(result.med_removals)
            # #1754: retract baseline agents replaced by this event (e.g.
            # Atorvastatin removed when Rosuvastatin fires in the
            # high-intensity statin switch). Removals happen BEFORE
            # additions so a substitution where the add is the same as
            # the removal is a no-op rather than a double-remove.
            if result.med_removals:
                # Matched by drug identity (Issue #2377), not the exact name.
                _retract = {drug_key(str(name)) for name in result.med_removals}
                person.current_medications = [
                    hm
                    for hm in person.current_medications
                    if (hm.drug_id or drug_key(hm.drug_name or "")) not in _retract
                ]
            if result.med_additions:
                from clinosim.modules.longitudinal.med_lookup import resolve_med_name

                existing = {hm.drug_id or drug_key(hm.drug_name or "") for hm in person.current_medications}
                from clinosim.modules import drug_safety

                allergies = list(getattr(person, "allergies", None) or [])
                for drug_name in result.med_additions:
                    if drug_key(drug_name) in existing:
                        continue
                    if drug_safety.allergy_skip_verdict(drug_name, allergies) is not None:
                        continue  # Issue #2924: ruled out by a recorded allergy
                    person.current_medications.append(resolve_med_name(drug_name))
                    existing.add(drug_key(drug_name))
    else:  # pragma: no cover — guarded by _IMPLEMENTED_PATTERNS
        raise NotImplementedError(f"pattern {spec.pattern!r} not implemented")


def initial_snapshot(
    person: PersonRecord,
    year: int,
    init_rng: np.random.Generator,
    *,
    country: str,
) -> YearSnapshot:
    """Build the sim-start YearSnapshot for ``person`` at ``year``.

    Appends to ``person.longitudinal_history`` and returns the new snapshot.
    Raises ``ValueError`` when the person already has history for
    this year.
    """
    if person.longitudinal_history:
        raise ValueError(
            f"person {person.person_id!r} already has state_history "
            f"(last year={person.longitudinal_history[-1].year}); "
            f"use advance_one_year to extend"
        )
    snap = YearSnapshot(year=year)
    specs = load_attribute_specs()
    order = topological_order(specs)
    in_scope = {aid for aid in order if _is_attribute_in_scope(specs[aid], person, year)}
    winners = _select_markov_winners(specs, in_scope, person)
    for aid in order:
        if aid not in winners:
            continue
        _apply_pattern(specs[aid], snap, init_rng, prev_snapshot=None, person=person, country=country)
    # Phase 4b.2.γ: see `advance_one_year` — an event may have added a
    # chronic code mid-pass; dispatch any newly-in-scope Markov on the
    # same snapshot via its initial draw.
    post_scope = {aid for aid in order if _is_attribute_in_scope(specs[aid], person, year)}
    newly_in_scope = post_scope - in_scope
    if newly_in_scope:
        post_winners = _select_markov_winners(specs, post_scope, person)
        for aid in order:
            if aid not in newly_in_scope or aid not in post_winners:
                continue
            spec = specs[aid]
            if spec.pattern != "markov":
                continue
            assert isinstance(spec.body, MarkovSpec)
            if spec.body.icd_base in snap.chronic_stages:
                continue
            _apply_pattern(spec, snap, init_rng, prev_snapshot=None, person=person, country=country, new_case=True)
    person.longitudinal_history.append(snap)
    return snap


def advance_one_year(
    person: PersonRecord,
    year: int,
    year_rng: np.random.Generator,
    *,
    multiplier_fn: Callable[[PersonRecord, str, int], float] | None = None,
    country: str,
) -> YearSnapshot:
    """Advance ``person`` one year to ``year``.

    Appends a new YearSnapshot and returns it. Raises:
    - ``ValueError`` when ``state_history`` is empty (use ``initial_snapshot``).
    - ``ValueError`` on duplicate year (idempotency contract).
    - ``ValueError`` on backward year (monotonicity contract).

    Year gaps (``year > last+1``) are PERMITTED: the production
    ``advance_population`` pipeline legitimately jumps from
    ``initial_snapshot(base_year)`` to the sim window's start year,
    which may be several years later. A per-call gap guard would
    break that flow. ``state_at`` only resolves years that have been
    advanced through, so an unvisited year raises ``IndexError`` on
    lookup rather than silently returning stale state.

    ``multiplier_fn`` scales Markov transition probabilities per-icd
    per-year. Phase 2 wires ``aging._comorbidity_multiplier`` here so
    comorbidity-interaction rules in
    ``comorbidity_progression_multipliers.yaml`` compose with the Markov
    step. ``None`` → multiplier 1.0 (base rate).
    """
    if not person.longitudinal_history:
        raise ValueError(f"person {person.person_id!r} has empty state_history — call initial_snapshot first")
    last_year = person.longitudinal_history[-1].year
    if year == last_year:
        raise ValueError(f"person {person.person_id!r} already advanced to year {year}")
    if year < last_year:
        raise ValueError(
            f"person {person.person_id!r} cannot advance backward: "
            f"last year {last_year}, requested {year} (prior to last)"
        )
    snap = YearSnapshot(year=year)
    prev = person.longitudinal_history[-1]
    specs = load_attribute_specs()
    order = topological_order(specs)
    in_scope = {aid for aid in order if _is_attribute_in_scope(specs[aid], person, year)}
    winners = _select_markov_winners(specs, in_scope, person)
    for aid in order:
        if aid not in winners:
            continue
        spec = specs[aid]
        if spec.pattern == "markov" and multiplier_fn is not None:
            assert isinstance(spec.body, MarkovSpec)
            mult = float(multiplier_fn(person, spec.body.icd_base, year))
        else:
            mult = 1.0
        _apply_pattern(spec, snap, year_rng, prev_snapshot=prev, multiplier=mult, person=person, country=country)
    # Phase 4b.2.γ: an event dispatched above may have appended a new
    # chronic code to `person.chronic_conditions`; re-evaluate scope so a
    # Markov attribute newly gated-in by that code dispatches its initial
    # stage draw on this same year's snapshot, not next year's. RNG draws
    # are strictly additive — attributes already dispatched above don't
    # re-draw. Cohorts without a mid-sim event→Markov acquisition stay
    # byte-identical.
    post_scope = {aid for aid in order if _is_attribute_in_scope(specs[aid], person, year)}
    newly_in_scope = post_scope - in_scope
    if newly_in_scope:
        post_winners = _select_markov_winners(specs, post_scope, person)
        for aid in order:
            if aid not in newly_in_scope or aid not in post_winners:
                continue
            spec = specs[aid]
            if spec.pattern != "markov":
                continue
            assert isinstance(spec.body, MarkovSpec)
            if spec.body.icd_base in snap.chronic_stages:
                continue
            _apply_pattern(spec, snap, year_rng, prev_snapshot=prev, multiplier=1.0, person=person, country=country)
    # Issue #4764: a stage no yearly ladder walks keeps being stated.
    if _FIXED_STAGE_CODE in prev.chronic_stages:
        snap.chronic_stages[_FIXED_STAGE_CODE] = prev.chronic_stages[_FIXED_STAGE_CODE]
    person.longitudinal_history.append(snap)
    return snap


# The continuous latent that states the stage of a diabetes problem ("HbA1c x.x%"), and the staged problem whose
# stage is drawn at activation instead of walked by a Markov ladder (Issue #4686).
_SEEDED_STAGE_LATENTS: frozenset[str] = frozenset({"hba1c"})
_FIXED_STAGE_CODE = "I10"


def seed_missing_stages(
    history: list[YearSnapshot],
    *,
    person_id: str,
    sex: str,
    date_of_birth: date | None,
    age: int,
    codes: list[str],
    year: int,
    country: str,
) -> dict[str, str]:
    """Seed the stage of every staged chronic code in ``codes`` that no snapshot
    of ``history`` holds yet (Issue #4669); return the stages written.

    A chronic code that joins the problem list during a run (an implied
    comorbidity of an admission, a diagnosis of a stay) has no entry in the
    yearly snapshots drawn before, so its records stated no stage until the
    next year boundary advanced the person. The ladder starts at ``year``, the
    year the code is first on the list: the stage is drawn from the code's own
    ``initial_distribution`` (the one the engine draws a mid-run scope entry
    from, by age when the YAML gives bands, limited to its ``new_case_states``) with a generator seeded by
    ``seeding.longitudinal_stage_seed(person_id, code)``, so no shared stream
    moves, and written into the first snapshot of ``year`` or later (the latest
    one when none), where the next yearly step continues from it. A code that
    already has a stage, or has no Markov stage attribute in scope for the
    person, is left alone. ``codes`` are the person's whole chronic list (the
    scope rules read it).

    Two staged problems are not a Markov ladder and are seeded here too, from
    the same per-person-and-code generator (Issue #4686): the HbA1c latent of a
    diabetes problem (``_SEEDED_STAGE_LATENTS``, drawn from the latent's own
    ``initial`` distribution into the snapshot of ``year``, returned under the
    latent name) and the stage of an implied essential hypertension (``I10``,
    drawn by the activation's own ``_generate_stage`` so both read one
    distribution, written like a ladder stage). ``country`` selects the country's own
    starting stage mix where the locale has one (Issue #5065)."""
    if not history:
        return {}
    from types import SimpleNamespace

    from clinosim.seeding import longitudinal_stage_seed

    snap = next((s for s in history if s.year >= year), history[-1])
    view: PersonRecord = SimpleNamespace(  # type: ignore[assignment]
        sex=sex, chronic_conditions=list(codes), date_of_birth=date_of_birth, age=age
    )
    specs = load_attribute_specs()
    order = topological_order(specs)
    in_scope = {aid for aid in order if _is_attribute_in_scope(specs[aid], view, snap.year)}
    winners = _select_markov_winners(specs, in_scope, view)
    written: dict[str, str] = {}
    for aid in order:
        spec = specs[aid]
        if aid not in winners or spec.pattern != "markov":
            continue
        assert isinstance(spec.body, MarkovSpec)
        icd = spec.body.icd_base
        if any(icd in s.chronic_stages for s in history):
            continue
        rng = determinism.default_rng(longitudinal_stage_seed(person_id, icd))
        stage = PATTERN_REGISTRY["markov"]["initial"](
            rng, _country_stage_body(spec.body, country), age=_age_at_year(view, snap.year), new_case=True
        )
        snap.chronic_stages[icd] = stage
        written[icd] = stage
    for aid in order:
        spec = specs[aid]
        if aid not in in_scope or spec.pattern != "ar1":
            continue
        assert isinstance(spec.body, AR1Spec)
        latent = spec.body.latent_name
        if latent not in _SEEDED_STAGE_LATENTS or any(latent in s.continuous for s in history):
            continue
        rng = determinism.default_rng(longitudinal_stage_seed(person_id, latent))
        snap.continuous[latent] = PATTERN_REGISTRY["ar1"]["initial"](rng, spec.body)
        written[latent] = f"{snap.continuous[latent]:.1f}"
    if any(c.split(".")[0] == _FIXED_STAGE_CODE for c in codes) and not any(
        _FIXED_STAGE_CODE in s.chronic_stages for s in history
    ):
        from clinosim.modules.patient.activator import sample_chronic_stage

        rng = determinism.default_rng(longitudinal_stage_seed(person_id, _FIXED_STAGE_CODE))
        written[_FIXED_STAGE_CODE] = sample_chronic_stage(_FIXED_STAGE_CODE, "moderate", rng)
        record_fixed_stage(history, _FIXED_STAGE_CODE, written[_FIXED_STAGE_CODE], from_year=snap.year)
    return written


def record_fixed_stage(history: list[YearSnapshot], code_base: str, stage: str, *, from_year: int | None) -> None:
    """State ``stage`` in every snapshot of ``history`` from ``from_year`` on (all
    when None) that holds none, for a staged problem no yearly ladder walks
    (essential hypertension, Issue #4764): the history then agrees with the
    chronic condition in every year the problem is on the list.
    :func:`advance_one_year` carries it into later years. Another code is left
    alone. Draws nothing."""
    if code_base != _FIXED_STAGE_CODE:
        return
    for snap in history:
        if from_year is None or snap.year >= from_year:
            snap.chronic_stages.setdefault(code_base, stage)


def state_at(
    person: PersonRecord,
    when: datetime | date | int,
) -> YearSnapshot:
    """Return the YearSnapshot matching ``when.year`` (or ``when`` if
    int). Pure lookup; no RNG. Raises ``IndexError`` on empty history
    or out-of-range year.

    Duck-typed on ``.longitudinal_history`` + ``.person_id`` /
    ``.patient_id`` so both PersonRecord (Layer-1) and PatientProfile
    (Layer-2, mirrored via activator) can be passed in."""
    # bool is a subclass of int in Python — reject explicitly so a
    # mistaken ``state_at(person, True)`` doesn't silently become
    # ``year=1``.
    if isinstance(when, bool):
        raise TypeError(f"state_at: unsupported when type {type(when).__name__}")
    _pid = getattr(person, "person_id", None) or getattr(person, "patient_id", "?")
    if not person.longitudinal_history:
        raise IndexError(f"person {_pid!r} has empty longitudinal_history")
    if isinstance(when, datetime):
        target_year = when.year
    elif isinstance(when, date):
        target_year = when.year
    elif isinstance(when, int):
        target_year = when
    else:
        raise TypeError(f"state_at: unsupported when type {type(when).__name__}")
    for snap in person.longitudinal_history:
        if snap.year == target_year:
            return snap
    raise IndexError(
        f"person {_pid!r} has no state for year {target_year} "
        f"(range: {person.longitudinal_history[0].year}..{person.longitudinal_history[-1].year})"
    )


def latent_at(person: object, when: datetime | date | int, name: str) -> float | None:
    """The continuous latent ``name`` (``"bmi"``, ``"sbp"``, ``"ldl"``) of
    ``person`` in the year of ``when`` (Issue #4550): the value an encounter
    of that year reads. A year before the first snapshot reads the first
    snapshot (the population is built at its base year and has no earlier
    state); ``None`` without a history, after the last snapshot, or when the
    person is outside the latent's scope that year. Pure lookup, no RNG."""
    history = getattr(person, "longitudinal_history", None) or []
    if not history:
        return None
    year = when if isinstance(when, int) and not isinstance(when, bool) else getattr(when, "year", None)
    if not isinstance(year, int):
        return None
    # A record reloaded from CIF JSON (incremental snapshot) holds the
    # snapshots as dicts, a simulated one as YearSnapshot objects.
    first_year = get_attr_or_key(history[0], "year")
    snap = history[0] if year < first_year else next((s for s in history if get_attr_or_key(s, "year") == year), None)
    if snap is None:
        return None
    value = (get_attr_or_key(snap, "continuous") or {}).get(name)
    return None if value is None else float(value)


__all__ = ["advance_one_year", "state_at", "latent_at", "initial_snapshot", "YearSnapshot"]
