"""Initialises the per-person biology of a newborn registered during the simulation so that from
enrollment on it is simulated like every other person: a no-known-allergy baseline, the community
death draw for the rest of the birth year and a care-seeking threshold from the pediatric band. It
sets the baseline state of newborns.

Per-person biology initialisation for newborns.

A newborn registered mid-simulation via
:func:`clinosim.modules.population.newborn.register_newborn` must end up
with the same per-person state an age-0 citizen of the initial cohort
would have, so that from enrollment on it is simulated like everyone else.

:func:`initialize_newborn_biology` assigns a NKA allergy baseline, draws
the community death for the rest of the birth year (later years are drawn
by ``aging.advance_population`` like every other person, Issue #2167),
samples a care-seeking threshold from the locale's pediatric band, and
attaches an identity timeline. ABO / Rh and atopic predisposition are
inherited in ``register_newborn`` itself.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import numpy as np

from clinosim.modules.allergy.engine import load_allergen_config, make_no_known_allergy
from clinosim.modules.population.mortality import draw_community_death, sim_window


def _init_newborn_care_seeking_threshold(person: Any, config: Any, rng: np.random.Generator) -> None:
    """Sample a care-seeking severity threshold for the newborn from the
    locale's pediatric age-conditional band (same age-0 lookup the
    initial cohort generator in ``clinosim.modules.population.engine``
    performs for pediatric citizens). Matches the ``care_seeking``
    config layout: ``age_conditional["0-14"]`` or
    ``threshold_mean`` fallback, with ``threshold_sd`` from the same
    block or the module-level default. Clamped to the locale's
    operational band ``[CARE_SEEKING_CLAMP_MIN, CARE_SEEKING_CLAMP_MAX]``.

    The sample is drawn from ``rng``, the generator of the delivery that
    registers the newborn.
    """
    from clinosim.locale.loader import load_demographics
    from clinosim.modules.population.engine import (
        CARE_SEEKING_CLAMP_MAX,
        CARE_SEEKING_CLAMP_MIN,
        CARE_SEEKING_THRESHOLD_SD_DEFAULT,
        _care_seeking_threshold_mean,
    )

    country = getattr(config, "country", "US") or "US"
    try:
        demo = load_demographics(country)
    except Exception:
        return
    cs = (demo or {}).get("care_seeking") or {}
    mean = _care_seeking_threshold_mean(demo or {}, 0)
    sd = float(cs.get("threshold_sd", CARE_SEEKING_THRESHOLD_SD_DEFAULT))

    threshold = float(rng.normal(mean, sd))
    threshold = max(CARE_SEEKING_CLAMP_MIN, min(CARE_SEEKING_CLAMP_MAX, threshold))
    person.care_seeking_threshold = threshold


def _draw_birth_year_death(person: Any, country: str, window_start: date | None, rng: np.random.Generator) -> None:
    """Issue #2167: community-death draw for the rest of the birth year.

    ``advance_population`` draws each later year at its 1 January; a newborn
    registered mid-year missed that call, so the birth year is drawn here
    over [birth, 31 December], from ``rng``; the relative SMR
    is 1.0 (no cohort normalizer for a single newborn).
    """
    if window_start is None:
        return
    year = person.date_of_birth.year
    hi = date(year, 12, 31)
    draw_community_death(
        person,
        year,
        country,
        rng,
        exposure=(person.date_of_birth, hi),
    )


def initialize_newborn_biology(person: Any, config: Any, registry: Any = None, *, rng: np.random.Generator) -> None:
    """Attach the per-person state a newborn needs to be indistinguishable
    from an initial-cohort citizen at age 0.

    Currently populates two fields that ``register_newborn``
    leaves at their dataclass defaults:

    * ``person.allergies`` — set to a single NKA (no known allergies)
      positive-assertion record, matching the invariant the
      POST_POPULATION ``allergy_enricher`` enforces for every initial-
      cohort person. Real food / drug allergies for the newborn still
      emerge over time through ``aging._allergy_drift`` as the child
      ages (late-onset drug sensitivity for adults) and through a
      future childhood-onset pass; starting at NKA is the clinically
      correct baseline (true delivery-day allergies are rare).

    * ``person.date_of_death`` — the community-death draw for the rest
      of the birth year (Issue #2167). Later years are drawn by
      ``advance_population`` like every other citizen.

    * ``person.care_seeking_threshold`` — sampled from the locale's
      ``care_seeking.age_conditional["0-14"]`` pediatric band (same
      lookup the initial cohort generator uses for pediatric
      citizens), rather than falling through to the ``PersonRecord``
      dataclass default of 0.3 which was the adult-generator mean.
      Drawn, like the birth-year death, from ``rng`` (the generator of the
      delivery that registers the newborn).

    No-op branches (chosen so test fixtures that build a
    ``PatientProfile`` without a full config keep working):

    * ``config is None`` → return without any writes.
    * ``allergen_config`` yaml missing / empty → skip the allergy write.
    * ``sim_window`` unresolvable → skip the death draw.
    * ``demographics.yaml`` yaml missing → skip the care-seeking
      sample (``PersonRecord`` dataclass default retained).

    The function mutates ``person`` in place and returns None.
    """
    if config is None:
        return

    try:
        allergen_cfg = load_allergen_config()
    except Exception:
        allergen_cfg = {}
    nka_cfg = (allergen_cfg or {}).get("nka") or {}
    if nka_cfg and person.allergies is None:
        person.allergies = [make_no_known_allergy(nka_cfg)]

    country = getattr(config, "country", "US") or "US"
    window = sim_window(config)
    _draw_birth_year_death(person, country, window[0] if window else None, rng)

    _init_newborn_care_seeking_threshold(person, config, rng)
    _init_newborn_identity(person, config, registry)


def _init_newborn_identity(person: Any, config: Any, registry: Any) -> None:
    """Issue #1581 — give the newborn an ``IdentityTimeline`` by calling
    the single-person entry point exposed on the identity enricher.
    Reuses the intra-household latent persisted by the batch
    ``assign_identities`` pass so the newborn's card-holding sample
    stays correlated with the household's other members. No-op when
    the locale has no ``identity.yaml`` (e.g. US) or when the registry
    is None (test fixtures that bypass the engine entry point).
    """
    if registry is None:
        return
    country = getattr(config, "country", "US") or "US"
    master_seed = int(getattr(config, "random_seed", 0) or 0)
    try:
        from clinosim.modules.identity.assign import assign_identity_for_person, identity_enabled
    except Exception:
        return
    # Issue #3070: the newborn follows the run's identity switch
    # (--no-jp-insurance gives no one an enrollment), as the batch pass does.
    if not identity_enabled(config):
        return
    assign_identity_for_person(registry, person, country, master_seed)
