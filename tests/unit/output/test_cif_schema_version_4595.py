"""``cif_schema_version`` on ``CIFMetadata``: default, written file, later rewrites."""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.cohort_summary import write_cohort_summary
from clinosim.modules.output.fhir_r4.lib.used_codes import register_in_cif_metadata
from clinosim.types.output import CIF_SCHEMA_VERSION, CIFDataset, CIFMetadata

pytestmark = pytest.mark.unit


def test_version_is_a_positive_integer_and_the_default() -> None:
    assert isinstance(CIF_SCHEMA_VERSION, int) and not isinstance(CIF_SCHEMA_VERSION, bool)
    assert CIF_SCHEMA_VERSION >= 1
    assert CIFMetadata().cif_schema_version == CIF_SCHEMA_VERSION


def test_version_follows_clinosim_version_in_the_written_key_order() -> None:
    names = [f.name for f in fields(CIFMetadata)]
    assert names.index("cif_schema_version") == names.index("clinosim_version") + 1


def test_write_cif_writes_the_key_as_an_integer(tmp_path: Path) -> None:
    write_cif(CIFDataset(metadata=CIFMetadata(country="US")), str(tmp_path))
    meta = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
    assert meta["cif_schema_version"] == CIF_SCHEMA_VERSION
    keys = list(meta)
    assert keys.index("cif_schema_version") == keys.index("clinosim_version") + 1


def test_later_rewrites_of_metadata_keep_the_key(tmp_path: Path) -> None:
    write_cif(CIFDataset(metadata=CIFMetadata(country="US")), str(tmp_path))
    write_cohort_summary(str(tmp_path))
    register_in_cif_metadata(str(tmp_path), str(tmp_path.parent / "catalog" / "codes-used.ndjson"))
    meta = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
    assert meta["cif_schema_version"] == CIF_SCHEMA_VERSION
    assert "cohort_summary" in meta
