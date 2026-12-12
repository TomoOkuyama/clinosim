"""Helpers shared by every domain builder of the FHIR R4 output: common functions, locale-aware display lookup,
cross-resource lookup tables, bundle-builder helpers, the generation-parameter snapshot writer and deterministic
Resource.id derivation.

The package is a namespace; import from the sibling modules.

- `common` — helpers previously at `output/fhir_common.py` (Issue #545 promotion).
- `localization` — locale-aware display resolution.
- `reference_data` — cross-resource lookup tables.
- `inline_bb` — inline bundle-builder helpers.
- `generator_metadata` — sim-params snapshot writer.
- `ids` — deterministic Resource.id derivation (Issue #349).

Namespace stub — the public surface for each helper is its sibling
module's own exports. The empty ``__all__`` is intentional.

Background: see Issue #555 for the discussion behind this module.
"""

from __future__ import annotations

__all__: list[str] = []
