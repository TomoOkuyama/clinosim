"""Every reader of ``cif/metadata.json`` copes with a dataset from before ``cif_schema_version``
and with a dataset that has a key it does not know."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from clinosim.modules.output.cif_writer import write_cif
from clinosim.modules.output.cohort_summary import write_cohort_summary
from clinosim.modules.output.fhir_r4 import convert_cif_to_fhir
from clinosim.modules.output.fhir_r4.lib.generator_metadata import _load_cif_metadata
from clinosim.modules.output.fhir_r4.lib.used_codes import register_in_cif_metadata
from clinosim.simulator.cli_narrate import _country_from_cif_metadata
from clinosim.simulator.engine import run_beta
from clinosim.types.config import SimulatorConfig

pytestmark = pytest.mark.unit

_UNKNOWN = {"a_key_from_a_later_version": {"nested": [1, 2]}}


@pytest.fixture(scope="module")
def cif_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    ds = run_beta(
        SimulatorConfig(random_seed=42, catchment_population=30, country="US", time_range=("2026-01-01", "2026-03-31"))
    )
    path = tmp_path_factory.mktemp("cif_src") / "cif"
    write_cif(ds, str(path))
    return path


def _variant(cif_dir: Path, tmp_path: Path, kind: str) -> Path:
    """A copy of the dataset whose metadata is the original, without the version, or with an extra key."""
    dest = tmp_path / kind / "cif"
    shutil.copytree(cif_dir, dest)
    meta_path = dest / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert "cif_schema_version" in meta
    if kind == "no_version":
        del meta["cif_schema_version"]
    elif kind == "unknown_key":
        meta.update(_UNKNOWN)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return dest


@pytest.fixture(params=["no_version", "unknown_key"])
def variant(request: pytest.FixtureRequest, cif_dir: Path, tmp_path: Path) -> tuple[Path, Path]:
    # Both sides are fresh copies: the export and the registrations rewrite metadata.json.
    return _variant(cif_dir, tmp_path, "original"), _variant(cif_dir, tmp_path, request.param)


def test_narrate_country_is_unchanged(variant: tuple[Path, Path]) -> None:
    ref, var = variant
    assert _country_from_cif_metadata(str(var)) == _country_from_cif_metadata(str(ref)) == "US"


def test_generator_metadata_loader_does_not_raise_and_forwards_the_keys(variant: tuple[Path, Path]) -> None:
    ref, var = variant
    got, want = _load_cif_metadata(str(var)), _load_cif_metadata(str(ref))
    assert got["country"] == want["country"] and got["random_seed"] == want["random_seed"]
    expected = {k: v for k, v in want.items() if not (k == "cif_schema_version" and "cif_schema_version" not in got)}
    assert {k: v for k, v in got.items() if k not in _UNKNOWN} == expected
    assert all(got[k] == v for k, v in _UNKNOWN.items() if k in got)


def test_fhir_export_is_unchanged(variant: tuple[Path, Path], tmp_path: Path) -> None:
    """The snapshot date is read from the metadata; the exported resources are byte-identical."""
    ref, var = variant
    convert_cif_to_fhir(str(ref), str(tmp_path / "ref"), country="US")
    convert_cif_to_fhir(str(var), str(tmp_path / "var"), country="US")
    ref_files = sorted(p.name for p in (tmp_path / "ref").glob("*.ndjson"))
    assert ref_files and ref_files == sorted(p.name for p in (tmp_path / "var").glob("*.ndjson"))
    for name in ref_files:
        assert (tmp_path / "ref" / name).read_bytes() == (tmp_path / "var" / name).read_bytes(), name


def test_cohort_summary_is_unchanged_and_keeps_the_other_keys(variant: tuple[Path, Path], tmp_path: Path) -> None:
    ref, var = variant
    ref_copy = tmp_path / "refcopy" / "cif"
    shutil.copytree(ref, ref_copy)
    ref_summary = Path(write_cohort_summary(str(ref_copy))).read_text(encoding="utf-8")
    var_summary = Path(write_cohort_summary(str(var))).read_text(encoding="utf-8")
    assert var_summary == ref_summary
    meta = json.loads((var / "metadata.json").read_text(encoding="utf-8"))
    assert "cohort_summary" in meta
    assert ("cif_schema_version" in meta) == (var.parent.name == "unknown_key")


def test_cohort_summary_still_requires_the_metadata_file(tmp_path: Path) -> None:
    """Existing behavior, documented not changed: a CIF without metadata.json is not summarised."""
    (tmp_path / "cif").mkdir()
    with pytest.raises(FileNotFoundError):
        write_cohort_summary(str(tmp_path / "cif"))


def test_register_codes_keeps_unknown_keys_and_does_not_invent_the_version(
    variant: tuple[Path, Path], tmp_path: Path
) -> None:
    _, var = variant
    before = json.loads((var / "metadata.json").read_text(encoding="utf-8"))
    register_in_cif_metadata(str(var), str(tmp_path / "catalog" / "codes-used.ndjson"))
    after = json.loads((var / "metadata.json").read_text(encoding="utf-8"))
    assert "used_codes_catalog" in after
    for key, value in before.items():
        assert after[key] == value
    assert ("cif_schema_version" in after) == ("cif_schema_version" in before)


def test_register_codes_without_a_metadata_file_is_a_no_op(tmp_path: Path) -> None:
    (tmp_path / "cif").mkdir()
    register_in_cif_metadata(str(tmp_path / "cif"), str(tmp_path / "catalog.ndjson"))
    assert not (tmp_path / "cif" / "metadata.json").exists()
