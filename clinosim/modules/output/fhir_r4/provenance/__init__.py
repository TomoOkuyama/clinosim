"""Provenance: who authored each clinical record, when and for which organization.

This package adds the FHIR ``Provenance`` resource to a US export so that the
USCDI v6 *Provenance* data class (author, author role, author time stamp,
author organization) is present, in the shape of the US Core 9.0.0
``us-core-provenance`` profile. It affects only the ``Provenance.ndjson`` file
of a US cohort; no other resource and no JP output changes.
"""

from __future__ import annotations

from clinosim.modules.output.fhir_r4.provenance.builder import build_provenance_resources

__all__ = ["build_provenance_resources"]
