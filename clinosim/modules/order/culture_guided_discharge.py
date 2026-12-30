"""Judges the antibiotic of a discharge prescription against the stay's culture results: whether the
susceptibilities support a drug, and the days of intravenous therapy left. It changes the antibiotic of
generated discharge prescriptions.

The rule and its sources are in ``reference_data/culture_guided_discharge.yaml``. Draws nothing
(Issue #5260).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from clinosim.codes.drugs import drug_classes, drug_key
from clinosim.datafiles import load_data_yaml
from clinosim.modules.observation.microbiology import (
    antibiotic_loinc_lookup,
    culture_results,
    organism_snomed_by_name,
    stay_culture_draws,
)
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext, apply_renal_dose
from clinosim.types import MicrobiologyResult
from clinosim.types.encounter import Order, OrderStatus, OrderType

_PATH = Path(__file__).resolve().parent / "reference_data" / "culture_guided_discharge.yaml"
# The hold rule of a discharge antibiotic the cultures do not support.
DISCHARGE_CULTURE_RULE = "discharge-culture-not-supported"


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drug_id: str
    dose: str = Field(min_length=1)
    route: str


class _BloodRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_days: int = Field(gt=0)


class CultureGuidedDischarge(BaseModel):
    """Shape of culture_guided_discharge.yaml; every panel key must be a test of microbiology.yaml."""

    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, str | list[dict[str, str]]] = Field(default_factory=dict)
    not_judged: list[str]
    organisms: dict[str, dict[str, list[str]]]
    blood_parenteral_only: dict[str, _BloodRule]
    oral_alternatives: dict[str, list[_Entry]]
    parenteral: dict[str, list[_Entry]]

    @model_validator(mode="after")
    def _references_resolve(self) -> CultureGuidedDischarge:
        # Issue #5260: the file names an organism by the name microbiology.yaml gives it, so that no
        # SNOMED CT description stands beside a code here; the names become codes on load.
        codes = organism_snomed_by_name()
        unknown_organisms = (set(self.organisms) | set(self.blood_parenteral_only)) - set(codes)
        if unknown_organisms:
            raise ValueError(
                f"culture_guided_discharge.yaml: unknown organisms {sorted(unknown_organisms)}; "
                "name them as microbiology.yaml does"
            )
        self.organisms = {codes[name]: drugs for name, drugs in self.organisms.items()}
        self.blood_parenteral_only = {codes[name]: rule for name, rule in self.blood_parenteral_only.items()}
        panel = set(antibiotic_loinc_lookup())
        for organism, drugs in self.organisms.items():
            unknown = {key for keys in drugs.values() for key in keys} - panel
            if unknown:
                raise ValueError(f"culture_guided_discharge.yaml: {organism} names unknown tests {sorted(unknown)}")
        return self


@cache
def load_culture_guided_rules() -> CultureGuidedDischarge:
    return CultureGuidedDischarge.model_validate(load_data_yaml(_PATH))


@dataclass(frozen=True)
class Isolate:
    """One organism reported by the discharge: its specimen, collection time and S/I/R by panel key."""

    organism: str
    specimen: str
    collection_datetime: datetime
    results: Mapping[str, str]


def reported_isolates(cultures: Iterable[MicrobiologyResult], by: datetime) -> list[Isolate]:
    """The organisms of ``cultures`` whose result was reported by ``by``."""
    key_of = {loinc: key for key, loinc in antibiotic_loinc_lookup().items()}
    return [
        Isolate(
            organism=c.organism_snomed,
            specimen=c.specimen,
            collection_datetime=c.collected_datetime,
            results={key_of[s.antibiotic_loinc]: s.interpretation for s in c.susceptibilities},
        )
        for c in cultures
        if c.growth and c.collected_datetime and c.reported_datetime and c.reported_datetime <= by
    ]


def derived_culture_results(
    disease_id: str, orders: Iterable[Order], encounter_id: str, admission_datetime: datetime, seed: int
) -> list[MicrobiologyResult]:
    """The results of the stay's cultures, derived from its orders.

    Each draw has its own seed, so this records nothing and draws nothing from the stay's stream. The discharge
    prescription and the in-hospital step-down read the stay's cultures through this one derivation, so they
    cannot disagree about what grew (Issue #5271).
    """
    draws, _ = stay_culture_draws(disease_id, list(orders), encounter_id, admission_datetime, seed)
    return culture_results(disease_id, list(draws), encounter_id, seed)


def derived_isolates(
    disease_id: str, orders: Iterable[Order], encounter_id: str, admission_datetime: datetime, seed: int, by: datetime
) -> list[Isolate]:
    """The organisms of the stay's cultures whose result was reported by ``by``, from
    :func:`derived_culture_results`."""
    return reported_isolates(derived_culture_results(disease_id, orders, encounter_id, admission_datetime, seed), by)


def is_judged(drug: str) -> bool:
    """Whether the cultures judge ``drug``: an antibiotic not listed in ``not_judged``."""
    return "antibiotic" in drug_classes(drug) and drug_key(drug) not in load_culture_guided_rules().not_judged


def is_supported(drug: str, isolates: Iterable[Isolate], *, oral: bool) -> bool:
    """Whether every isolate supports ``drug``; an oral drug also needs no isolate that is treated
    intravenously only (``blood_parenteral_only``)."""
    rules = load_culture_guided_rules()
    key = drug_key(drug)
    for isolate in isolates:
        if oral and isolate.specimen == "blood" and isolate.organism in rules.blood_parenteral_only:
            return False
        tests = rules.organisms.get(isolate.organism, {}).get(key)
        if tests is None or any(isolate.results.get(test) != "S" for test in tests):
            return False
    return True


def _dose_text(quantity: float | None, unit: str, frequency: str) -> str:
    """For example "1g IV q8h" / "500mg IV daily", as the protocols write a dose."""
    every = frequency.lower() if frequency.upper().startswith(("Q", "DAILY")) else frequency
    return f"{quantity:g}{unit} IV {every}"


def stay_intravenous_doses(orders: Iterable[Order]) -> dict[str, str]:
    """By drug key, the dose text of each intravenous medication order of the stay still in force (not
    stopped or cancelled); the latest order of a drug wins."""
    from clinosim.modules.order.engine import parse_dose_string

    doses: dict[str, str] = {}
    for order in orders:
        if (
            order.order_type != OrderType.MEDICATION
            or order.status in (OrderStatus.STOPPED, OrderStatus.CANCELLED)
            or is_stop_marker(order)
        ):
            continue
        parsed = parse_dose_string(order.display_name)
        quantity = order.dose_quantity if order.dose_quantity is not None else parsed.get("dose_quantity")
        frequency = order.frequency or parsed.get("frequency")
        if (order.route or parsed.get("route")) != "IV" or quantity is None or not frequency:
            continue
        unit = order.dose_unit or parsed.get("dose_unit", "")
        doses[order.drug_id or drug_key(order.display_name)] = _dose_text(quantity, unit, frequency)
    return doses


def renal_dosed_text(
    drug: str,
    dose: str,
    patient: Any,
    encounter_id: str,
    admission_datetime: datetime,
    at: datetime,
    context: RenalDoseContext | None,
) -> str:
    """``dose`` of an intravenous antibiotic the stay did not give, for the creatinine clearance at ``at``
    (the inpatient renal dose rule of ``renal_antibiotic_dosing.yaml``)."""
    from clinosim.modules.order.engine import enrich_medication_order

    if context is None:
        return dose
    order = Order(
        order_id=f"RX-{encounter_id}-{drug}",
        encounter_id=encounter_id,
        order_type=OrderType.MEDICATION,
        display_name=f"{drug.capitalize()} {dose}",
        ordered_datetime=at,
    )
    enrich_medication_order(order)
    apply_renal_dose(order, patient, admission_datetime, at, context)
    return _dose_text(order.dose_quantity, order.dose_unit, order.frequency)


@dataclass(frozen=True)
class StayCultures:
    """What the discharge prescription reads of a stay's cultures: the isolates reported by the discharge
    and the intravenous doses in force."""

    isolates: tuple[Isolate, ...] = ()
    intravenous_doses: Mapping[str, str] = field(default_factory=dict)


def stay_cultures(cultures: Iterable[MicrobiologyResult], orders: Iterable[Order], by: datetime) -> StayCultures:
    """The :class:`StayCultures` of a stay discharged at ``by``."""
    return StayCultures(tuple(reported_isolates(cultures, by)), stay_intravenous_doses(orders))


def parenteral_days_left(isolates: Iterable[Isolate], at: datetime) -> int | None:
    """The days of therapy left at ``at`` for an organism of ``blood_parenteral_only`` grown in blood,
    counted from its last positive blood culture; None when there is none."""
    rules = load_culture_guided_rules().blood_parenteral_only
    left = [
        rules[i.organism].total_days - (at.date() - i.collection_datetime.date()).days
        for i in isolates
        if i.specimen == "blood" and i.organism in rules
    ]
    return max(left) if left else None
