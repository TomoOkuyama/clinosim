"""Output module: writes the simulation result as CIF files and converts it to export formats (FHIR R4, CSV) through
pluggable format adapters.

It re-exports the public entry points that register adapters and build FHIR bundles."""

from clinosim.modules.output.adapter import register_output_adapter
from clinosim.modules.output.fhir_r4 import (
    available_builders,
    register_bundle_builder,
)

__all__ = [
    "register_output_adapter",
    "register_bundle_builder",
    "available_builders",
]
