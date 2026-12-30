"""Decides how an acute myocardial infarction stay is treated (stent, bypass operation or drugs only) and
when the procedure happens, from ``reference_data/revascularization.yaml``. The choice and the timing are
hashes of the encounter id, so they draw nothing from the stay's random stream.

See Issue #4699.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim import determinism
from clinosim.codes.snomed import load_snomed_map
from clinosim.countries import country_slot
from clinosim.datafiles import load_data_yaml

__all__ = [
    "PCI",
    "CABG",
    "MEDICAL",
    "RevascularizationPlan",
    "plan_revascularization",
    "revascularization_types",
    "align_pci_vessel",
    "cabg_operation",
]

PCI = "pci"
CABG = "cabg"
MEDICAL = "medical"

_FILE = Path(__file__).resolve().parent / "reference_data" / "revascularization.yaml"


class _Share(BaseModel):
    model_config = ConfigDict(extra="forbid")

    male: float = Field(ge=0, le=1)
    female: float = Field(ge=0, le=1)


class _Band(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    start: float = Field(alias="from", ge=0)
    to: float = Field(gt=0)
    share: float = Field(gt=0)


class _TimeToSurgery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mean_hours: float = Field(gt=0)
    sd_hours: float = Field(ge=0)


class _Country(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pci: _Share
    cabg: _Share
    angiography_without_revascularization: float = Field(ge=0, le=1)
    pci_delay_hours: list[_Band] = Field(min_length=1)
    cabg_time_to_surgery: _TimeToSurgery
    cabg_postoperative_days: int = Field(ge=1)

    @model_validator(mode="after")
    def _shares_fit(self) -> _Country:
        if max(self.pci.male + self.cabg.male, self.pci.female + self.cabg.female) > 1:
            raise ValueError("revascularization.yaml: pci + cabg of a sex exceeds 1")
        if any(b.to <= b.start for b in self.pci_delay_hours):
            raise ValueError("revascularization.yaml: a delay band ends before it starts")
        return self


class _Exclusions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_age: int = Field(gt=0)
    chronic_code_prefixes: list[str]
    excluded_share_of_stays: float = Field(ge=0, lt=1)


class _Spread(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mean: float = Field(gt=0)
    sd: float = Field(ge=0)


class _Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    procedure_code_jp: str
    procedure_code_us: str
    anesthesia: str
    typical_duration_minutes: _Spread
    estimated_blood_loss_ml: _Spread
    postoperative_pain_level: float = Field(ge=0, le=1)


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diseases: list[str]
    countries: dict[str, _Country]
    cabg_exclusions: _Exclusions
    cabg_operation: _Operation
    culprit_vessel_by_code: dict[str, str]

    @model_validator(mode="after")
    def _scaled_shares_fit(self) -> _Config:
        eligible = 1 - self.cabg_exclusions.excluded_share_of_stays
        for name, rules in self.countries.items():
            if max(rules.pci.male + rules.cabg.male / eligible, rules.pci.female + rules.cabg.female / eligible) > 1:
                raise ValueError(f"revascularization.yaml: pci + scaled cabg of a sex exceeds 1 ({name})")
        return self

    @model_validator(mode="after")
    def _known_vessels(self) -> _Config:
        unknown = sorted(set(self.culprit_vessel_by_code.values()) - set(load_snomed_map("coronary_vessel")))
        if unknown:
            raise ValueError(f"revascularization.yaml: unknown coronary vessels {unknown}")
        return self


@cache
def _load_config() -> _Config:
    return _Config.model_validate(load_data_yaml(_FILE))


def _country(country: str) -> _Country:
    return _load_config().countries[country_slot(country, scheme="legacy_japan")]


@dataclass(frozen=True)
class RevascularizationPlan:
    """The treatment chosen for one stay."""

    strategy: str  # PCI | CABG | MEDICAL
    angiography: bool  # a coronary angiogram is ordered
    pci_delay_hours: float = 0.0  # admission to the stent procedure (PCI only)
    postoperative_days: int = 0  # days the stay lasts after the operation (CABG only)


def revascularization_types() -> frozenset[str]:
    """The procedure types that open or bypass a coronary artery."""
    return frozenset({"coronary_pci", _load_config().cabg_operation.type})


def cabg_operation(country: str) -> dict[str, Any]:
    """The protocol ``procedure`` block of the bypass operation in ``country``, as ``simulate_surgery`` reads it."""
    slot = country_slot(country, scheme="legacy_japan")
    timing = _country(country).cabg_time_to_surgery.model_dump()
    return {**_load_config().cabg_operation.model_dump(), "time_to_surgery": {slot: timing}}


def align_pci_vessel(procedures: list[Any], diagnosis_code: str) -> None:
    """Set the treated artery of the stent procedure to the one an anterior, inferior or lateral infarction code
    names (I21.0, I21.1, I21.2), so the record does not contradict its own diagnosis."""
    vessel = _load_config().culprit_vessel_by_code.get(str(diagnosis_code)[:5])
    if not vessel:
        return
    for procedure in procedures:
        if procedure.procedure_type == "coronary_pci":
            procedure.target_vessel = load_snomed_map("coronary_vessel")[vessel]


def plan_revascularization(
    disease_id: str,
    *,
    encounter_id: str,
    sex: str,
    age: int,
    chronic_codes: list[str],
    country: str,
    needs_angiography: bool = False,
) -> RevascularizationPlan | None:
    """The plan of a stay of ``disease_id``, or None for a disease these rules do not cover.

    ``needs_angiography`` is set when the course of the stay orders a repeat angiogram, which follows a
    first one.
    """
    cfg = _load_config()
    if disease_id not in cfg.diseases:
        return None
    rules = _country(country)
    key = "female" if str(sex).upper().startswith("F") else "male"
    cabg, pci = getattr(rules.cabg, key), getattr(rules.pci, key)
    excluded = cfg.cabg_exclusions
    if age >= excluded.from_age or any(c.startswith(tuple(excluded.chronic_code_prefixes)) for c in chronic_codes):
        cabg = 0.0
    else:
        cabg = cabg / (1 - excluded.excluded_share_of_stays)  # so all stays together match the share
    quantile = determinism.sha_quantile(f"{encounter_id}|revascularization")
    strategy = PCI if quantile < pci else CABG if quantile < pci + cabg else MEDICAL
    if strategy == PCI:
        bands = rules.pci_delay_hours
        chosen = determinism.sha_weighted_choice(
            f"{encounter_id}|pci_delay_band", tuple(str(i) for i in range(len(bands))), tuple(b.share for b in bands)
        )
        band = bands[int(chosen)]
        delay = band.start + determinism.sha_quantile(f"{encounter_id}|pci_delay") * (band.to - band.start)
        return RevascularizationPlan(PCI, True, pci_delay_hours=delay)
    if strategy == CABG:
        return RevascularizationPlan(CABG, True, postoperative_days=rules.cabg_postoperative_days)
    angiography = needs_angiography or determinism.select_sha_bernoulli(
        f"{encounter_id}|angiography", rules.angiography_without_revascularization
    )
    return RevascularizationPlan(MEDICAL, angiography)
