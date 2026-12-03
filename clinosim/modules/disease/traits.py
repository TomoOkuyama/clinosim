"""Disease traits: the clinical properties of a disease that core code reads
(Issue #4499; modular-hooks design sections 3.2 and 8.1 scenario (c)).

A disease protocol states under ``traits:`` the properties that used to be
written in Python as a set of disease ids, so a new disease that should behave
like an existing one sets the trait in its YAML instead of editing core code.
Each trait is read by one decision in the owning module, through the loaded
protocol (``DiseaseProtocol.traits``) or by disease id through
:func:`traits_of`. A protocol without a ``traits:`` block, and an id that has no
disease protocol (an ED condition, an unknown-condition stay, ``""``), has every
trait at its default, which is the behavior of a disease that was in no set.

The block is checked at load like the blocks of ``protocol_blocks.py``
(:func:`validate_traits`): an unknown or misspelled trait fails naming the file
and the key path (``extra="forbid"``), and a quoted value is a wrong type
(``strict=True``). Traits are read; authored data that nothing reads yet
belongs under ``planned:``, not here.
"""

from __future__ import annotations

from collections.abc import Iterator, Set
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, TypeAdapter

from clinosim.modules.disease.protocol_blocks import block_problems
from clinosim.modules.disease.reference_ids import known_disease_ids

__all__ = [
    "DiseaseTraits",
    "DiseasesWithTrait",
    "NO_TRAITS",
    "diseases_with_trait",
    "traits_of",
    "validate_traits",
]


class DiseaseTraits(BaseModel):
    """``traits``: the clinical properties of a disease read by core code."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    # The inpatient admission is an emergency (``Encounter.priority = "EM"``,
    # ``simulator/inpatient.py`` through ``disease.acuity.EMERGENCY_PRIORITY_DISEASES``).
    emergency_priority: bool = False
    # Vital signs every one to two hours during the first days of the stay
    # (``simulator/vitals_pipeline.monitoring_tier``). Issue #563: keep it
    # aligned with ``emergency_priority``.
    critical_monitoring_days: bool = False
    # Continuous SpO2 monitoring and respiratory rechecks whatever the state
    # (``simulator/vitals_pipeline._generate_vitals``).
    respiratory_monitoring: bool = False
    # Mild hypoperfusion lowers the level of consciousness
    # (``observation.avpu.avpu_from_state``).
    neurological_hypoperfusion: bool = False
    # Issue #4500: the SpO2 target of oxygen therapy
    # (``critical_care.oxygen_therapy``). ``hypercapnic_risk`` (a COPD
    # exacerbation): oxygen starts below 88 %, no high-flow mask under severe
    # hypoxemia, and the SpO2 on oxygen is capped at 94 % (GOLD / BTS 88-92 %
    # band); ``standard``: the ward trigger and cap.
    oxygen_target: Literal["standard", "hypercapnic_risk"] = "standard"
    # Issue #4500: on day 0 the labs are derived from the state before the
    # day's update, so the admission labs show the presenting acid-base
    # disturbance (DKA: bicarbonate below the ADA threshold, Issue #1988;
    # ``simulator/daily_loop.py``). A workaround: design section 7.2 item 3
    # (Stage 4) reads every lab at its own time and removes this trait.
    admission_labs_from_pre_update_state: bool = False


NO_TRAITS = DiseaseTraits()
"""The traits of a disease that states none (every trait at its default)."""

_TRAITS = TypeAdapter(DiseaseTraits)


def validate_traits(data: dict[str, Any], *, source: str) -> None:
    """Fail loud on a ``traits`` block of the protocol YAML ``data`` that
    :class:`DiseaseTraits` rejects, naming the file ``source`` and the key path
    of every error (the form of ``protocol_blocks.validate_blocks``). An absent
    block is not checked."""
    if "traits" not in data:
        return
    problems = block_problems("traits", _TRAITS, data["traits"])
    if problems:
        raise ValueError(f"{source}: invalid protocol blocks: " + "; ".join(problems))


@lru_cache(maxsize=1)
def _disease_ids() -> frozenset[str]:
    return frozenset(known_disease_ids())


def traits_of(disease_id: str) -> DiseaseTraits:
    """The traits of the protocol of ``disease_id``; :data:`NO_TRAITS` for an id
    that has no disease protocol."""
    if disease_id not in _disease_ids():
        return NO_TRAITS
    from clinosim.modules.disease.protocol import load_disease_protocol

    return load_disease_protocol(disease_id).traits


def _boolean_trait(trait: str) -> str:
    field = DiseaseTraits.model_fields.get(trait)
    if field is None or field.annotation is not bool:
        raise ValueError(f"unknown disease trait {trait!r} (not a boolean trait of DiseaseTraits)")
    return trait


def diseases_with_trait(trait: str) -> frozenset[str]:
    """The disease ids whose protocol sets the boolean ``trait``."""
    _boolean_trait(trait)
    return frozenset(d for d in _disease_ids() if getattr(traits_of(d), trait))


class DiseasesWithTrait(Set[str]):
    """The disease ids whose protocol sets ``trait``, as a read-only set that
    loads the protocols on its first use, not when it is created (so a module
    can bind one at import without loading any protocol)."""

    def __init__(self, trait: str) -> None:
        self._trait = _boolean_trait(trait)

    def _ids(self) -> frozenset[str]:
        return diseases_with_trait(self._trait)

    def __contains__(self, disease_id: object) -> bool:
        return isinstance(disease_id, str) and getattr(traits_of(disease_id), self._trait)

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._ids()))

    def __len__(self) -> int:
        return len(self._ids())

    def __repr__(self) -> str:
        return f"DiseasesWithTrait({self._trait!r})"
