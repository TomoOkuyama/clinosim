"""Every coding and every UCUM unit of a dataset is in its used-codes catalog (Issue #5128).

A generated US and JP dataset is scanned independently of the accumulator: every
Coding and CodeableConcept coding the FHIR writer emitted, at any element and
inside any extension, and every Quantity with a UCUM code. Each must be a line of
``catalog/codes-used.ndjson`` for the same resource type (a ``coded-element``,
``unit`` or a specific kind). The only codings left out are those at the
status-like elements bound to fixed FHIR value sets.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.fhir_r4 import convert_cif_to_fhir
from clinosim.modules.output.fhir_r4.lib.used_codes import FIXED_VALUE_SET_ELEMENTS
from clinosim.simulator import run_beta
from clinosim.types.config import SimulatorConfig

pytestmark = pytest.mark.integration

UCUM_SYSTEM = "http://unitsofmeasure.org"


def _ndjson(path: str):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def _scan(node: Any, key: str, rtype: str, codings: set[tuple], units: set[tuple]) -> None:
    """Collect ``(resource, system, code)`` of codings and of UCUM quantities under ``node``."""
    if isinstance(node, list):
        for item in node:
            _scan(item, key, rtype, codings, units)
        return
    if not isinstance(node, dict):
        return
    if "value" in node and node.get("system") == UCUM_SYSTEM and node.get("code"):
        units.add((rtype, UCUM_SYSTEM, node["code"]))
        return
    if key.lstrip("_") not in FIXED_VALUE_SET_ELEMENTS:
        for coding in node.get("coding") or []:
            if isinstance(coding, dict) and coding.get("code"):
                codings.add((rtype, coding.get("system") or "", coding["code"]))
        # A bare Coding names its system (``Encounter.class``, ``valueCoding``).
        if "system" in node and isinstance(node.get("code"), str) and "value" not in node:
            codings.add((rtype, node["system"], node["code"]))
    for k, v in node.items():
        if k != "coding":
            _scan(v, k, rtype, codings, units)


@pytest.mark.parametrize("country", ["US", "JP"])
def test_every_coding_and_unit_is_in_the_catalog(tmp_path, country: str) -> None:
    config = SimulatorConfig(
        country=country, catchment_population=300, time_range=("2024-04-01", "2025-03-31"), random_seed=7
    )
    write_cif(run_beta(config), str(tmp_path / "cif"))
    fhir_dir = str(tmp_path / "fhir_r4")
    convert_cif_to_fhir(str(tmp_path / "cif"), fhir_dir, country=country)

    codings: set[tuple] = set()
    units: set[tuple] = set()
    for name in sorted(os.listdir(fhir_dir)):
        if not name.endswith(".ndjson"):
            continue
        for resource in _ndjson(os.path.join(fhir_dir, name)):
            _scan(resource, "", resource["resourceType"], codings, units)
    assert codings and units

    listed_codings: set[tuple] = set()
    listed_units: set[tuple] = set()
    kinds: set[str] = set()
    for line in _ndjson(str(tmp_path / "catalog" / "codes-used.ndjson")):
        kinds.add(line["kind"])
        entry = (line["resource"], line["system"], line["code"])
        (listed_units if line["kind"] == "unit" else listed_codings).add(entry)
    assert {"coded-element", "unit"} <= kinds
    assert sorted(codings - listed_codings)[:20] == []
    assert sorted(units - listed_units)[:20] == []
