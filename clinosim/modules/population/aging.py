"""Annual population-aging hook (Issue #1564 Phase 2).

Called by the engine at the top of each simulated year. Walks every
alive person in the registry and lets per-person "aging passes" update
their state before the year's events are generated:

* Chronic onset — Phase 4b.2.β (Issue #1697) retired the former
  ``_annual_chronic_onset`` aging pass. All 30 adult-chronic ICDs now
  live as event-pattern yamls under
  ``locale/shared/longitudinal/event/<code>_onset.yaml`` and run from
  the longitudinal engine's ``advance_one_year`` dispatch (which runs
  after the aging passes). The band-diff formula + mental-health
  comorbidity multipliers were migrated verbatim.
* Stage progression — Phase 2 of the longitudinal subsystem (Issue
  #1696) retired the former ``_disease_progression`` aging pass and
  moved CKD / COPD / heart-failure / IHD / dementia / liver / Parkinson
  / AF / MS / stroke-sequela stage advancement into the Markov
  pattern under ``clinosim.modules.longitudinal.engine`` + the yamls
  at ``locale/shared/longitudinal/stage/*.yaml``. The engine's
  ``advance_one_year`` is called from ``advance_population`` after
  the aging passes finalise chronic_conditions for the year, with
  ``_comorbidity_multiplier`` threaded as ``multiplier_fn`` so
  comorbidity-interaction rules still compose.
* :func:`_allergy_drift` — childhood food-allergy resolution (flips
  ``clinical_status`` to ``resolved`` under the childhood resolution
  rate from ``allergens.yaml:aging``) and late-onset drug-sensitivity
  emergence (adds a new medication allergy with ``onset_date`` set).
* Community mortality (Issue #2167) — before the per-person passes, each
  living person gets one forward draw for a death outside this hospital's
  inpatient stays (:mod:`clinosim.modules.population.mortality`). The
  hazard is the life-table qx scaled by the person's relative comorbidity
  SMR and the locale's community share, over the part of the year inside
  the simulation window.

Determinism contract:

* Each pass receives a per-(person, year, pass_name) sub-RNG derived
  deterministically from ``(person_id, year, pass_name)`` — no shared
  stream between passes or between persons. This isolates each pass's
  draws so adding behaviour to one pass does not cascade into unrelated
  cohort output.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import numpy as np

from clinosim import determinism
from clinosim.fired_counters import count
from clinosim.modules.allergy.engine import load_allergen_config
from clinosim.modules.population.mortality import age_in_year, band_of, draw_community_death, smr_normalizers
from clinosim.seeding import text_seed
from clinosim.types.population import PersonRecord

__all__ = [
    "advance_population",
    "aging_sub_seed",
]


_AGING_SEED_SALT = "clinosim:aging:v1"
# Phase 4b.2.β (Issue #1697): `_MIN_INCIDENCE_AGE`,
# `_STATE_PERIOD_ONSET_SKIP_CODES`, `_ChronicIncidenceSpec`,
# `_derive_annual_incidence_from_prevalence`,
# `_load_annual_incidence_for_locale`, `_annual_chronic_onset`,
# `_mental_health_onset_multiplier` and the mental-health yaml loader
# were retired here when the 30 adult-chronic onset events migrated to
# `clinosim.modules.longitudinal`. The longitudinal engine's event
# dispatch now owns per-year Bernoulli onset via
# `locale/shared/longitudinal/event/<code>_onset.yaml`. See
# docs/superpowers/plans/2026-10-21-phase-4b2b-annual-chronic-onset-migration.md.


def aging_sub_seed(person_id: str, year: int, pass_name: str) -> int:
    """Deterministic 32-bit sub-seed for one person × year × aging pass.

    Derived from ``(person_id, year, pass_name)`` so every pass gets an
    isolated stream — a change inside one pass (or inside the Phase 2
    longitudinal engine) cannot shift one pass's draws for the same
    person, and a change for one person cannot shift anyone else's
    streams.
    """
    key = f"{_AGING_SEED_SALT}|{person_id}|{year}|{pass_name}"
    return text_seed(key)


# ---------------------------------------------------------------------------
# Allergy-drift config loaders
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _load_aging_allergy_config() -> dict:
    """Return the ``aging:`` block of ``allergens.yaml`` (empty dict
    when the yaml predates this field). Cached singleton."""
    data = load_allergen_config()
    aging = data.get("aging")
    if not isinstance(aging, dict):
        return {}
    return aging


@lru_cache(maxsize=1)
def _load_medication_allergen_entries() -> tuple[dict, ...]:
    """Return the ``allergens.medication`` list from ``allergens.yaml``
    as an immutable tuple of dicts (so ``@lru_cache`` is safe) — used
    by late-onset drug-sensitivity emergence to pick a candidate
    allergen uniformly."""
    data = load_allergen_config()
    meds = ((data.get("allergens") or {}).get("medication")) or []
    return tuple(meds)


def _current_age(person: PersonRecord, year: int) -> int:
    """Approximate age at Jan 1 of ``year`` from ``date_of_birth``.
    Birthday-exact comparison would require a month+day pivot; using
    ``year - dob.year`` for annual aging is both well-defined and
    conservative — a person born on Dec 31 appears to turn one year
    older on Jan 1 instead of Dec 31, acceptable for an annual
    Bernoulli draw."""
    return year - person.date_of_birth.year


# ---------------------------------------------------------------------------
# Stubs (Phase 2 follow-up PRs attach behaviour)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Disease stage progression (Issue #1572 Phase 2.5 — CKD + COPD, plus HF
# NYHA added as a yaml-pattern-fit extension)
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _load_comorbidity_multipliers() -> dict[str, dict]:
    """Return the per-target-ICD comorbidity-interaction rules from
    ``comorbidity_progression_multipliers.yaml``. Cached singleton.
    Empty dict when the yaml is missing — ``_comorbidity_multiplier``
    returns 1.0 for every lookup so pass behaviour is unchanged."""
    from clinosim.locale.loader import load_comorbidity_progression_multipliers

    data = load_comorbidity_progression_multipliers()
    return data.get("comorbidity_progression_multipliers") or {}


def _comorbidity_multiplier(person: PersonRecord, target_icd: str, year: int) -> float:
    """Multiplier for ``target_icd``'s stage-advance probability under
    the comorbidities the person already carries at the start of
    ``year``.

    Reads the previous year's ``glycemic_control`` (if any) to keep
    the computation order-independent of the chronic_conditions
    iteration inside ``_disease_progression``. Multiple applicable
    rules compound multiplicatively.

    Rule triggers (all supplied triggers must match for the rule to
    fire; a trigger key omitted from the yaml does not constrain
    the rule; a rule with NO triggers at all is skipped — otherwise
    it would blanket-apply, almost certainly a yaml bug):

    * ``requires_any_chronic`` — set-intersect against
      ``person.chronic_conditions``.
    * ``requires_smoking_in`` — set-membership on
      ``person.smoking_status`` (``"never"`` / ``"former"`` /
      ``"current"``).
    * ``requires_chronic_stage_in`` — map ``{icd: [stage, ...]}``.
      For every listed ICD the person's current stage from
      ``person.disease_stages[icd]`` must be in the configured
      list. Lets a rule fire only once a *different* chronic
      condition has progressed past a threshold (e.g. steeper
      cardiorenal multiplier when CKD has reached G4+).
    """
    rules = _load_comorbidity_multipliers().get(target_icd)
    if not rules:
        return 1.0
    chronic = set(person.chronic_conditions or [])
    smoking = str(getattr(person, "smoking_status", "") or "")
    # Phase 2 longitudinal (Issue #1696): stage lookup moved from
    # person.disease_stages (retired in Task 11) to the latest-year
    # YearSnapshot.chronic_stages. Pre-year-1 fixtures with empty
    # longitudinal_history return an empty stage map — matching the
    # previous "no stage set yet" behavior.
    stages: dict[str, str] = {}
    for snap in reversed(person.longitudinal_history or []):
        if snap.year <= year - 1:
            stages = dict(snap.chronic_stages)
            break
    # Phase 1 longitudinal migration (Issue #1695): the prior year's
    # glycemic control predictor now reads HbA1c from
    # PersonRecord.longitudinal_history and inverts the Layer-2
    # linearisation hba1c = 6 + (1 - gc) * 6, giving
    # gc = clamp((12 - hba1c) / 6, 0, 1). Fallback 0.7 ≈ moderate
    # control for a person without a longitudinal_history entry yet
    # (test fixtures / pre-engine cohorts).
    gc_prev = 0.7
    for snap in reversed(person.longitudinal_history or []):
        if snap.year > year - 1:
            continue
        hba1c = snap.continuous.get("hba1c")
        if hba1c is not None:
            gc_prev = max(0.0, min(1.0, (12.0 - float(hba1c)) / 6.0))
        break
    out = 1.0
    for _rule_name, rule in rules.items():
        trigger_chronic = set(rule.get("requires_any_chronic") or ())
        if trigger_chronic and not (trigger_chronic & chronic):
            continue
        trigger_smoking = set(rule.get("requires_smoking_in") or ())
        if trigger_smoking and smoking not in trigger_smoking:
            continue
        trigger_stage_map = rule.get("requires_chronic_stage_in") or {}
        stage_ok = True
        for icd, allowed in trigger_stage_map.items():
            if str(stages.get(icd, "")) not in set(allowed):
                stage_ok = False
                break
        if not stage_ok:
            continue
        # At least one trigger must have constrained the rule;
        # otherwise an empty-trigger rule would blanket-apply its
        # multiplier to every person — almost certainly a yaml bug,
        # so skip silently.
        if not (trigger_chronic or trigger_smoking or trigger_stage_map):
            continue
        mult = float(rule.get("default_multiplier", 1.0))
        for tier in rule.get("glycemic_tiers") or ():
            gc_lt = tier.get("gc_lt")
            if gc_lt is not None and gc_prev < float(gc_lt):
                mult = float(tier.get("multiplier", 1.0))
                break
        out *= mult
    return out


def _allergy_drift(
    person: PersonRecord,
    year: int,
    prng: np.random.Generator,
    locale: str,
) -> None:
    """Per-person annual allergy drift.

    Two behaviours, both parametrised by ``allergens.yaml:aging``:

    * **Childhood food-allergy resolution** — for each active food
      allergy on a person whose current age is below
      ``child_age_cutoff``, flip ``clinical_status`` to ``"resolved"``
      with annual probability ``annual_rate_child``. Models the
      well-documented outgrowth of egg / milk / soy allergy by
      adolescence (see yaml citation).
    * **Late-onset drug-sensitivity emergence** — if the person is at
      or above ``adult_age_floor`` and does not already carry a
      medication allergy, draw an annual Bernoulli at the age-tiered
      rate (``annual_rate_elderly`` for ≥ ``elderly_age_floor``, else
      ``annual_rate_adult``). On hit, pick a medication allergen
      uniformly from ``allergens.medication``, build an
      :class:`Allergy` with ``onset_date = date(year, 6, 15)`` and
      append it to ``person.allergies``. If the person previously
      had only an NKA record, that record is removed first — once
      a real allergy exists the NKA assertion is no longer valid.

    If ``person.allergies is None`` (newborn registered mid-sim before
    the allergy enricher runs for them), the pass is skipped —
    newborn allergy initialisation is a separate follow-up concern.
    All draws use the pass-isolated ``prng`` so toggling behaviour
    here cannot cascade into unrelated cohort output.
    """
    from datetime import date as _date

    from clinosim.types.allergy import Allergy, AllergyReaction

    if person.allergies is None:
        return

    cfg = _load_aging_allergy_config()
    if not cfg:
        return
    resolve_cfg = cfg.get("childhood_food_resolution") or {}
    emerge_cfg = cfg.get("late_onset_drug_sensitivity") or {}

    age = _current_age(person, year)

    # 1) Childhood food-allergy resolution.
    child_cutoff = int(resolve_cfg.get("child_age_cutoff", 18))
    if age < child_cutoff:
        rate = float(resolve_cfg.get("annual_rate_child", 0.0))
        if rate > 0.0:
            for allergy in person.allergies:
                if allergy.is_nka:
                    continue
                if allergy.category != "food":
                    continue
                if allergy.clinical_status != "active":
                    continue
                if prng.random() < rate:
                    allergy.clinical_status = "resolved"

    # 2) Late-onset drug sensitivity emergence.
    adult_floor = int(emerge_cfg.get("adult_age_floor", 18))
    if age < adult_floor:
        return
    elderly_floor = int(emerge_cfg.get("elderly_age_floor", 65))
    rate_key = "annual_rate_elderly" if age >= elderly_floor else "annual_rate_adult"
    emerge_rate = float(emerge_cfg.get(rate_key) or 0.0)
    # Issue #1581 Phase C.2: scale the emergence rate by the person's
    # atopic-predisposition multiplier (default 1.0 = no bump, no
    # cascade for initial-cohort persons; raised at register_newborn
    # time when the mother is atopic). Clamp at 1.0 upper bound after
    # scaling because the rate is a Bernoulli probability — a child
    # of two heavily-atopic parents could in theory push the raw rate
    # above 1.0 given a very high multiplier, which the Bernoulli draw
    # must still clip to a valid probability.
    emerge_rate = min(1.0, emerge_rate * float(getattr(person, "atopic_predisposition", 1.0) or 1.0))
    if emerge_rate <= 0.0:
        return
    has_medication_allergy = any(
        (not a.is_nka) and a.category == "medication" and a.clinical_status == "active" for a in person.allergies
    )
    if has_medication_allergy:
        return
    if prng.random() >= emerge_rate:
        return

    med_entries = _load_medication_allergen_entries()
    if not med_entries:
        return
    held_codes = {a.allergen_code for a in person.allergies if not a.is_nka}
    candidates = [e for e in med_entries if e["allergen_code"] not in held_codes]
    if not candidates:
        return
    pick = candidates[int(prng.integers(len(candidates)))]
    reactions = pick.get("common_reactions") or []
    rxn_payload = reactions[0] if reactions else {}
    new_allergy = Allergy(
        allergy_id=f"ALG-{person.person_id}-aging-{year}",
        allergen_code=str(pick["allergen_code"]),
        category="medication",
        criticality=str(pick.get("criticality", "low")),
        verification_status="confirmed",
        clinical_status="active",
        onset_date=_date(year, 6, 15),
        reactions=[
            AllergyReaction(
                manifestation_snomed=str(rxn_payload.get("manifestation_snomed", "")),
                severity=str(rxn_payload.get("severity", "mild")),
            )
        ]
        if rxn_payload
        else [],
        is_nka=False,
    )
    person.allergies[:] = [a for a in person.allergies if not a.is_nka]
    person.allergies.append(new_allergy)


# ---------------------------------------------------------------------------
# Stroke → chronic-sequela promotion (Issue #1581 extension — I63 → I69.3)
# ---------------------------------------------------------------------------


def _stroke_sequela_promotion(
    person: PersonRecord,
    year: int,
    prng: np.random.Generator,
    locale: str,
) -> None:
    """Promote past stroke hospitalization(s) to chronic sequela
    condition(s) on ``person.chronic_conditions``:

    * ``cerebral_infarction`` → ``I69.3`` (sequelae of cerebral
      infarction) — ischemic stroke sequela.
    * ``hemorrhagic_stroke`` → ``I69.1`` (sequelae of intracerebral
      haemorrhage) — the ICH subtype is by far the most common
      hemorrhagic stroke etiology (~85 % of hemorrhagic strokes in
      Benjamin 2019 Circ AHA Statistics), so a single catalog
      entry on I69.1 captures the vast majority of survivors.

    Idempotent on both arms. Does not consume RNG itself; mRS
    stage initialisation flows through ``_disease_progression``'s
    ``_INITIAL_STAGE_SAMPLERS["I69"]`` branch on first touch. Both
    sequela ICDs share base code "I69" so they inherit the same
    mRS staging and transition probabilities — a shared etiology-
    agnostic clinical convention (mRS is a functional-outcome
    scale, not an etiology-specific severity grader). Discharge
    mRS distribution differs modestly between ischemic and
    hemorrhagic survivors in the literature; a per-full-code
    sampler is a planned future refinement.

    Clinical rationale: ~70-80 % of stroke survivors have residual
    neurological deficit at 1 year (Benjamin 2019 Circulation AHA
    Heart Disease Statistics). Promoting to a chronic sequela at
    the year boundary following the index stroke encounter captures
    this deficit as a Layer-1 chronic condition and lets the
    standard stage-progression machinery handle year-on-year
    functional decline from recurrent events, cognitive impairment,
    and immobility complications.
    """
    history = person.hospitalization_history or []
    # Issue #4501: the sequela code of each disease is its protocol's
    # ``sequela_code`` (cerebral_infarction.yaml I69.3, hemorrhagic_stroke.yaml
    # I69.1), taken in disease-id order, so cerebral infarction is still
    # checked before hemorrhagic stroke.
    diseases = {getattr(h, "disease_id", "") for h in history}
    for disease_id, code in _sequela_codes():
        if code not in person.chronic_conditions and disease_id in diseases:
            count("population.sequela.promoted")
            person.chronic_conditions.append(code)


@lru_cache(maxsize=1)
def _sequela_codes() -> tuple[tuple[str, str], ...]:
    """``(disease_id, sequela_code)`` of every disease protocol that states a
    sequela code, in disease-id order."""
    from clinosim.modules.disease.protocol import load_all_disease_protocols

    return tuple(
        (disease_id, protocol.sequela_code)
        for disease_id, protocol in sorted(load_all_disease_protocols().items())
        if protocol.sequela_code
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def advance_population(
    registry: object,
    year: int,
    locale: str,
    window: tuple[date, date] | None = None,
) -> None:
    """Advance the population by one simulated year (Phase 2).

    Called by the forward loop at each year boundary, before that
    year's monthly events are generated. For every person alive on
    1 January it runs, in order: one community-mortality draw
    (:func:`draw_community_death`) over the part of the year inside the
    simulation window; the two aging passes (:func:`_stroke_sequela_promotion`,
    :func:`_allergy_drift`); and the longitudinal engine's
    ``advance_one_year`` step (chronic onset and stage progression).
    Each step uses its own per-(person, year, step) sub-RNG so it stays
    stream-isolated across runs with the same global seed.

    ``registry`` is typed as ``object`` to avoid a cyclic import with
    ``clinosim.modules.population.engine``; the runtime guard narrows
    it. ``locale`` selects the life-table qx and community death share
    used by the mortality draw, and is passed through to the aging
    passes.

    Newborns registered mid-sim become part of ``registry.persons``
    during the dispatch loop (Issue #1596 Step 2); the next-year
    primary call picks them up naturally so no catch-up filter is
    needed (Issue #1596 Step 3 / Step 4 removed the ``person_filter``
    kwarg that supported the former Phase-B catch-up pass).
    """
    from datetime import date as _date

    from clinosim.modules.population.engine import PopulationRegistry

    assert isinstance(registry, PopulationRegistry), "advance_population: registry must be a PopulationRegistry"

    year_start = _date(year, 1, 1)
    year_end = _date(year, 12, 31)
    # Issue #2167: the part of the year inside the simulation window.
    exposure_lo = max(year_start, window[0]) if window else year_start
    exposure_hi = min(year_end, window[1]) if window else year_end
    # Relative comorbidity SMR is measured against the persons alive on
    # 1 January, before this year's passes change anyone's conditions.
    normalizers = smr_normalizers(registry.persons.values(), year)

    for person in registry.persons.values():
        # Persons already dead by 1 January get no aging passes. Each
        # person's passes use their own sub-RNGs, so skipping one person
        # does not shift any other person's draws.
        if not person.is_alive_at(year_start):
            continue
        # Issue #2167: one forward draw for a community death this year,
        # over the part of the year the person is simulated and alive.
        lo = max(exposure_lo, person.date_of_birth)
        if lo <= exposure_hi and person.is_alive_at(lo):
            draw_community_death(
                person,
                year,
                locale,
                determinism.default_rng(aging_sub_seed(person.person_id, year, "mortality")),
                exposure=(lo, exposure_hi),
                normalizer=normalizers.get((band_of(age_in_year(person, year)), person.sex), 1.0),
            )
        # Phase 4b.2.β moved the retired chronic-onset pass out of this
        # tuple — the 30 adult-chronic onset events now dispatch from
        # the longitudinal engine's `advance_one_year` call below.
        for pass_fn in (
            _stroke_sequela_promotion,
            _allergy_drift,
        ):
            pass_rng = determinism.default_rng(aging_sub_seed(person.person_id, year, pass_fn.__name__))
            pass_fn(person, year, pass_rng, locale=locale)
        # Phase 1 longitudinal subsystem (Issue #1695) — advance the
        # per-year state_history snapshot once the aging passes have
        # finalised chronic_conditions for this year. Phase 4b.2.β
        # moved adult-chronic onset into this dispatch too.
        from clinosim.modules.longitudinal.engine import advance_one_year

        if person.longitudinal_history and person.longitudinal_history[-1].year < year:
            _ls_rng = determinism.default_rng(aging_sub_seed(person.person_id, year, "longitudinal"))
            advance_one_year(
                person,
                year=year,
                year_rng=_ls_rng,
                multiplier_fn=_comorbidity_multiplier,
                country=locale,
            )
        # Issue #2867: the year each chronic code is first on the list, so
        # the activator dates baseline onsets before the window and
        # incident onsets before the year they are first followed up.
        if person.chronic_tracked_from is None:
            person.chronic_tracked_from = year
        person.note_chronic_conditions(year)
