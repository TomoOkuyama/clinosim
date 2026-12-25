"""The public format normaliser shared by the CLI and the resume settings."""

from __future__ import annotations

from clinosim.simulator.cli_common import normalize_formats


def test_normalize_formats_replaces_aliases_and_keeps_order() -> None:
    """``fhir`` becomes ``fhir-r4``; other names and the order are kept."""
    assert normalize_formats(["cif", "fhir", "csv"]) == ["cif", "fhir-r4", "csv"]
