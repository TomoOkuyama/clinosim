"""Pediatric encounter module: adds age-band-driven pediatric encounters (well-child visits,
immunization visits, acute pediatric visits) to the yearly healthcare calendar of the population.
See README.md for the overview and pediatric_schedule.yaml for the encounter types. It adds
pediatric encounters to the generated data.

Pediatric encounter emission module (Issue #760 META).

Adds age-band-driven pediatric encounters (well-child visits, immunization
visits, pediatric acute) to the population's yearly healthcare calendar.
See `README.md` for the pipeline overview and
`reference_data/pediatric_schedule.yaml` for the encounter-type registry.

The module is a foundation: a module scaffold, a YAML loader with an empty schema and an
integration point in `generate_healthcare_calendar`. With no encounter types registered no
events are emitted. Concrete encounter types (well-child, immunization, pediatric acute,
adolescent behavioural) are added by YAML edits (Issue #760).
"""

from __future__ import annotations

# The scaffold has no runtime exports yet; encounter-generator entry points here and extend ``__all__``.
__all__: list[str] = []
