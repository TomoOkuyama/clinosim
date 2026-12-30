"""The context object that every enricher receives (the configuration, the master seed, the patient records and a view
of the population); it is part of the public API, and the fields an out-of-tree enricher may rely on are stated per
field.

``EnricherContext`` is part of the public API (``clinosim.api``). Which of its
fields an out-of-tree enricher may rely on is stated per field below: ``config``,
``master_seed`` and ``records`` are promised across MINOR releases; ``roster`` and
the members of ``population`` beyond :class:`PopulationView` are internal detail.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from clinosim.types.config import SimulatorConfig
from clinosim.types.output import CIFPatientRecord
from clinosim.types.population import PersonRecord
from clinosim.types.staff import StaffRoster

__all__ = ["EnricherContext", "PopulationView"]


class PopulationView(Protocol):
    """What an enricher may use of the population: ``persons`` and ``get_person``.

    The concrete object is the population module's ``PopulationRegistry``, which has
    more members (households, counters); those are internal and not promised.
    """

    persons: dict[str, PersonRecord]

    def get_person(self, person_id: str) -> PersonRecord | None: ...


@dataclass
class EnricherContext:
    """The inputs of one enricher run.

    Fields:

    * ``config`` — the run's :class:`SimulatorConfig` (promised). The enricher's
      ``enabled`` callable receives this same object; use
      ``config.is_module_enabled("name", default=...)`` for an opt-in module.
    * ``master_seed`` — the run's master seed (promised). Derive the enricher's own
      RNG sub-stream from it with ``clinosim.api.derive_sub_seed``; never draw from
      the main simulation stream (AD-16).
    * ``population`` — the population registry; set only in the ``post_population``
      stage, ``None`` in the others. Only the members of :class:`PopulationView` are
      usable; mutate persons in place, do not replace the registry.
    * ``records`` — the ``CIFPatientRecord`` list (promised): every simulated
      record in ``post_records``, exactly one partial record (the encounter just
      simulated) in ``post_encounter``, empty in ``post_population``. Write results
      to ``record.extensions[<name>]``.
    * ``roster`` — the staff roster; passed only by the inpatient simulator for the
      nursing enricher, otherwise ``None``. Internal detail, not promised.
    """

    config: SimulatorConfig
    master_seed: int
    population: PopulationView | None = None
    records: list[CIFPatientRecord] = field(default_factory=list)
    roster: StaffRoster | None = None
