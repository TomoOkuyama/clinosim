"""Adds the history that precedes the simulated window: for each disease, the share of admitted
patients known from published epidemiology to have an earlier stay for the same condition is given
that earlier hospitalization (or several, when the published share is of a number of earlier stays). It affects
the history that rules and documents of the generated data
read.

``reference_data/prior_history_prevalence.yaml`` gives, per disease and history name, the share of the disease's
admitted patients with a history that published epidemiology reports and the record of a simulated window cannot
hold (no stay before the window). :func:`seed_prior_history` writes it at the admission of a patient of the disease:
one earlier stay (``count`` of them when the entry gives a number) on ``visit_ledger.hospitalizations``, which
the history names of
``archetype_history_conditions.yaml`` read like any earlier stay, in every vocabulary.

``share`` is the share of the disease's admitted patients that holds the history in total; the record already holds a
part of it (``recorded_share``: the stays of the window, measured without this seeding), so a patient that does not
hold it yet is given it with the probability ``(share - recorded_share) / (1 - recorded_share)`` by one draw of the
stay's generator per name, at the person's first admission for the disease (the name is then marked decided on the
ledger), which makes the total the published share. The stay is dated before the window
(:data:`PRE_WINDOW_DATE`) and is not added to ``PersonRecord.hospitalization_history``: the readmission and
recurrence rules read that list and are about the stays the simulation ran.

An entry with ``countries`` applies to those countries only (the published share is not known for the others): elsewhere
nothing is drawn or written.

See Issues #4677 and #4714.
"""

from __future__ import annotations

from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.clinical_course.modifier_conditions import SEVERITY_MODIFIER_PREDICATES
from clinosim.types.population import HospitalizationSummary

PRE_WINDOW_DATE = date(1900, 1, 1)
"""The date of a stay that precedes the window: only its order before every simulated admission matters."""

SEEDED_ID_PREFIX = "pre-window:"
"""``HospitalizationSummary.encounter_id`` prefix of a seeded stay (the rest is the history name, and the
number of the stay when the entry writes several)."""


class PriorStay(BaseModel):
    """The earlier stay written for a history."""

    model_config = ConfigDict(extra="forbid")
    disease_id: str
    discharge_diagnosis: str


class PriorHistory(BaseModel):
    """One sourced history of a disease's admitted patients."""

    model_config = ConfigDict(extra="forbid")
    share: float = Field(gt=0.0, lt=1.0)
    recorded_share: float = Field(ge=0.0, lt=1.0)
    stay: PriorStay
    count: int = Field(default=1, ge=1)
    countries: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _share_exceeds_recorded(self) -> PriorHistory:
        if self.recorded_share >= self.share:
            raise ValueError("`recorded_share` must be below `share`: the record would hold more than the source")
        return self

    def applies_to(self, country: str) -> bool:
        """True when the entry gives no countries (every country) or names ``country``."""
        return not self.countries or country.upper() in self.countries

    @property
    def added_share(self) -> float:
        """The probability that a patient who does not hold the history yet is given it."""
        return (self.share - self.recorded_share) / (1.0 - self.recorded_share)


class PriorHistoryPrevalence(BaseModel):
    """Schema of ``reference_data/prior_history_prevalence.yaml``: disease -> history name -> entry."""

    model_config = ConfigDict(extra="forbid")
    prevalence: dict[str, dict[str, PriorHistory]]


@cache
def load_prior_history_prevalence() -> PriorHistoryPrevalence:
    return PriorHistoryPrevalence.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "prior_history_prevalence.yaml")
    )


def _holds(name: str, patient: Any) -> bool:
    """True when the record already holds the history name or the comparison on the number of earlier stays."""
    predicate = SEVERITY_MODIFIER_PREDICATES.resolve(name)
    if predicate is None:
        raise ValueError(f"prior_history_prevalence.yaml: unknown history {name!r}")
    return bool(predicate.evaluate(patient))


def seed_prior_history(patient: Any, disease_id: str, rng: np.random.Generator, country: str) -> None:
    """Write the earlier stays that precede the window for a patient admitted for ``disease_id`` in ``country``.

    One draw of ``rng`` (the stay's generator) per history name of the disease that applies to the country,
    at the first admission of the person for it; the name is then marked decided on the ledger, so a later admission
    neither draws again nor gives a second chance."""
    entries = load_prior_history_prevalence().prevalence.get(disease_id)
    ledger = getattr(patient, "visit_ledger", None)
    if not entries or ledger is None:
        return
    for name, entry in entries.items():
        if name in ledger.prior_history_decided or not entry.applies_to(country):
            continue
        ledger.prior_history_decided.add(name)
        draw = rng.random()
        if _holds(name, patient) or draw >= entry.added_share:
            continue
        stay_id = SEEDED_ID_PREFIX + name
        ledger.hospitalizations.extend(
            HospitalizationSummary(
                encounter_id=stay_id if entry.count == 1 else f"{stay_id}:{i}",
                disease_id=entry.stay.disease_id,
                admission_date=PRE_WINDOW_DATE,
                discharge_date=PRE_WINDOW_DATE,
                los_days=1,
                outcome="discharged",
                discharge_diagnoses=[entry.stay.discharge_diagnosis],
            )
            for i in range(1, entry.count + 1)
        )
        count(f"prior_history.seeded.{name}")
