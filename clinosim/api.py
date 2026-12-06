"""Pinned OSS-stable public API for **clinosim**.

Symbols re-exported here are guaranteed stable across MINOR releases; removals
require a MAJOR bump. Any breaking-change proposal starts with an Issue that
labels this file. See :doc:`docs/roadmap.md` for tracking.

The stability contract:

* Names in ``__all__`` will not disappear without a deprecation cycle.
* Signatures accept an ever-widening set of arguments over the MINOR line
  (added kwargs with defaults) but never lose a positional parameter.
* Return types stay type-compatible in the strict-covariant sense (never
  narrow to a non-Optional; never remove an attribute a caller could observe).

The hook types a plug-in is written against are part of the surface, with the
promise stated on each type's docstring (a field not named there is internal detail):

* enrichers — ``Enricher``, ``register_enricher``, the stage constants
  ``POST_POPULATION`` / ``POST_ENCOUNTER`` / ``POST_RECORDS`` and ``EnricherContext``
  (promised: ``config``, ``master_seed``, ``records``). An enricher never draws from
  the main simulation stream: it derives its own sub-stream with ``derive_sub_seed``
  from ``ctx.master_seed``, passing its own name as part of the key (for example
  ``f"{name}:{patient_id}"``) and ``module_offset=0``. The ``derive_sub_seed`` formula
  is fixed (golden output depends on it).
* FHIR bundle builders — ``register_bundle_builder`` and ``BundleContext`` (promised:
  ``record``, ``country``, ``patient_id``, ``patient_sex``, ``primary_enc_id``).
* output adapters — ``register_output_adapter``, ``OutputAdapter`` and
  ``OutputContext``.

Anything not in this module is internal — importing it directly (even if
technically possible) means opting into every refactor the maintainer ships.
"""

from __future__ import annotations

from clinosim import __version__

# Output adapter registry
from clinosim.modules.output.adapter import (
    OutputAdapter,
    OutputContext,
    available_formats,
    register_output_adapter,
)

# FHIR R4 bundle builder registry
from clinosim.modules.output.fhir_r4 import (
    available_builders,
    convert_cif_to_fhir,
    register_bundle_builder,
)
from clinosim.modules.output.fhir_r4.lib.context import BundleContext

# Deterministic sub-seed derivation for an enricher's own RNG stream
from clinosim.seeding import derive_sub_seed

# Simulation entry points
from clinosim.simulator.engine import run_alpha, run_beta, run_forced

# Enricher registry
from clinosim.simulator.enrichers import (
    POST_ENCOUNTER,
    POST_POPULATION,
    POST_RECORDS,
    Enricher,
    register_enricher,
)

# Configuration
from clinosim.types.config import SimulatorConfig
from clinosim.types.enricher import EnricherContext

__all__ = [
    "__version__",
    # Simulation
    "run_alpha",
    "run_beta",
    "run_forced",
    # Configuration
    "SimulatorConfig",
    # Output adapter registry
    "available_formats",
    "register_output_adapter",
    "OutputAdapter",
    "OutputContext",
    # FHIR R4
    "available_builders",
    "convert_cif_to_fhir",
    "register_bundle_builder",
    "BundleContext",
    # Enrichers
    "Enricher",
    "EnricherContext",
    "register_enricher",
    "POST_POPULATION",
    "POST_ENCOUNTER",
    "POST_RECORDS",
    "derive_sub_seed",
]
