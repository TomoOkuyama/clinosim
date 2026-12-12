"""FHIR R4 builders of the medications domain: each module builds the FHIR resources of one resource type (or a small
group). See `../README.md` for the mapping from FHIR resource to domain.

The package is a namespace; import from the sibling modules.

Each module in this package produces FHIR fragments for one resource type
(or a tightly-scoped group). See `../README.md` for the FHIR resource →
domain mapping.

Namespace stub — the public surface for this clinical domain is each
sibling module's own exports (``from clinosim.modules.output.fhir_r4.
PACKAGE.MODULE import ...``). The empty ``__all__`` is intentional:
``from clinosim.modules.output.fhir_r4.PACKAGE import *`` does nothing.

Background: see Issue #555 for the discussion behind this module.
"""

from __future__ import annotations

__all__: list[str] = []
