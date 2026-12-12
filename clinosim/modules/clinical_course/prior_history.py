"""Adds the history that precedes the simulated window: for each disease, the share of admitted
patients known from published epidemiology to have an earlier stay for the same condition is given
one earlier hospitalization. It affects the history that rules and documents of the generated data
read.

History that precedes the simulated window (Issue #4677).

``reference_data/prior_history_prevalence.yaml`` gives, per disease and history name, the share of the disease's
admitted patients with a history that published epidemiology reports and the record of a simulated window cannot
hold (no stay before the window). :func:`seed_prior_history` writes it at the admission of a patient of the disease:
one earlier stay on ``visit_ledger.hospitalizations``, which the history names of
``archetype_history_conditions.yaml`` read like any earlier stay, in every vocabulary.

``share`` is the share of the disease's admitted patients that holds the history in total; the record already holds a
part of it (``recorded_share``: the stays of the window, measured without this seeding), so a patient that does not
hold it yet is given it with the probability ``(share - recorded_share) / (1 - recorded_share)`` by one draw of the
stay's generator per name, at the person's first admission for the disease (the name is then marked decided on the
ledger), which makes the total the published share. The stay is dated before the window
(:data:`PRE_WINDOW_DATE`) and is not added to ``PersonRecord.hospitalization_history``: the readmission and
recurrence rules read that list and are about the stays the simulation ran.
"""

from __future__ import annotations

import functools
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count
from clinosim.modules.clinical_course.modifier_conditions import person_history_condition
from clinosim.types.population import HospitalizationSummary

PRE_WINDOW_DATE = date(1900, 1, 1)
"""The date of a stay that precedes the window: only its order before every simulated admission matters."""

SEEDED_ID_PREFIX = "pre-window:"
"""``HospitalizationSummary.encounter_id`` prefix of a seeded stay (the rest is the history name)."""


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

    @model_validator(mode="after")
    def _share_exceeds_recorded(self) -> PriorHistory:
        if self.recorded_share >= self.share:
            raise ValueError("`recorded_share` must be below `share`: the record would hold more than the source")
        return self

    @property
    def added_share(self) -> float:
        """The probability that a patient who does not hold the history yet is given it."""
        return (self.share - self.recorded_share) / (1.0 - self.recorded_share)


class PriorHistoryPrevalence(BaseModel):
    """Schema of ``reference_data/prior_history_prevalence.yaml``: disease -> history name -> entry."""

    model_config = ConfigDict(extra="forbid")
    prevalence: dict[str, dict[str, PriorHistory]]


@functools.cache
def prior_history_prevalence() -> PriorHistoryPrevalence:
    return PriorHistoryPrevalence.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "prior_history_prevalence.yaml")
    )


def seed_prior_history(patient: Any, disease_id: str, rng: np.random.Generator) -> None:
    """Write the earlier stays that precede the window for a patient admitted for ``disease_id``.

    One draw of ``rng`` (the stay's generator) per history name of the disease, at the first admission of the
    person for it; the name is then marked decided on the ledger, so a later admission neither draws again nor
    gives a second chance."""
    entries = prior_history_prevalence().prevalence.get(disease_id)
    ledger = getattr(patient, "visit_ledger", None)
    if not entries or ledger is None:
        return
    for name, entry in entries.items():
        if name in ledger.prior_history_decided:
            continue
        ledger.prior_history_decided.add(name)
        draw = rng.random()
        if person_history_condition(name)(patient) or draw >= entry.added_share:
            continue
        stay_id = SEEDED_ID_PREFIX + name
        ledger.hospitalizations.append(
            HospitalizationSummary(
                encounter_id=stay_id,
                disease_id=entry.stay.disease_id,
                admission_date=PRE_WINDOW_DATE,
                discharge_date=PRE_WINDOW_DATE,
                los_days=1,
                outcome="discharged",
                discharge_diagnoses=[entry.stay.discharge_diagnosis],
            )
        )
        count(f"prior_history.seeded.{name}")
