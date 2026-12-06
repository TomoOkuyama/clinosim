"""The hook types are exported from ``clinosim.api`` as the objects the registries use (Issue #4590)."""

from __future__ import annotations

import subprocess
import sys
import typing

import pytest

pytestmark = pytest.mark.unit

_SCRIPT = """
import clinosim.api as api
from clinosim.simulator import enrichers
from clinosim.modules.output import adapter
from clinosim.modules.output.fhir_r4 import builder
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim import seeding

assert api.Enricher is enrichers.Enricher
assert api.register_enricher is enrichers.register_enricher
assert (api.POST_POPULATION, api.POST_ENCOUNTER, api.POST_RECORDS) == (
    enrichers.POST_POPULATION, enrichers.POST_ENCOUNTER, enrichers.POST_RECORDS)
assert api.derive_sub_seed is seeding.derive_sub_seed
assert api.BundleContext is BundleContext
assert api.OutputContext is adapter.OutputContext and api.OutputAdapter is adapter.OutputAdapter
enrichers.register_builtin_enrichers()
assert enrichers._ENRICHERS and all(type(e) is api.Enricher for e in enrichers._ENRICHERS.values())
print("ok")
"""


def test_names_resolve_in_a_fresh_interpreter_to_the_registry_objects() -> None:
    proc = subprocess.run([sys.executable, "-c", _SCRIPT], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"


def test_enricher_context_fields_are_typed() -> None:
    from clinosim.api import EnricherContext
    from clinosim.types.config import SimulatorConfig
    from clinosim.types.output import CIFPatientRecord
    from clinosim.types.staff import StaffRoster

    hints = typing.get_type_hints(EnricherContext)
    assert hints["config"] is SimulatorConfig
    assert hints["master_seed"] is int
    assert hints["records"] == list[CIFPatientRecord]
    assert hints["roster"] == typing.Optional[StaffRoster]  # noqa: UP045 - get_type_hints spells it Optional
    assert "persons" in typing.get_type_hints(hints["population"].__args__[0])
