"""Contract test (Issue #4590): a plug-in written with ``clinosim.api`` imports only.

Registers an enricher at each of the three stages, a bundle builder and an output
adapter, and runs the contributor-guide recipes A, B and C as written. The test body
imports nothing from clinosim except ``clinosim.api``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest

from clinosim.api import (
    POST_ENCOUNTER,
    POST_POPULATION,
    POST_RECORDS,
    BundleContext,
    Enricher,
    EnricherContext,
    OutputAdapter,
    OutputContext,
    SimulatorConfig,
    available_builders,
    available_formats,
    derive_sub_seed,
    register_bundle_builder,
    register_enricher,
    register_output_adapter,
    run_alpha,
    run_beta,
)

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[3]
_GUIDES = ("docs/CONTRIBUTING-modules.md", "docs/CONTRIBUTING-modules.ja.md")


def _recipe(guide: str, name: str) -> str:
    """The python block that follows ``<!-- recipe-test: <name> -->`` in a guide."""
    text = (_ROOT / guide).read_text(encoding="utf-8")
    m = re.search(rf"<!-- recipe-test: {re.escape(name)} -->\n```python\n(.*?)```", text, re.S)
    assert m, f"{guide}: no recipe-test block {name!r}"
    return m.group(1)


def _cohort_config(seed: int) -> SimulatorConfig:
    return SimulatorConfig(country="US", random_seed=seed, catchment_population=100, time_range=("2026-01", "2026-03"))


def test_enrichers_run_per_stage_in_order_with_expected_context() -> None:
    calls: list[tuple[str, str, int, bool, int, bool]] = []

    def make(name: str, stage: str, order: int) -> Enricher:
        def run(ctx: EnricherContext) -> None:
            calls.append(
                (
                    stage,
                    name,
                    ctx.master_seed,
                    ctx.population is not None,
                    len(ctx.records),
                    isinstance(ctx.config, SimulatorConfig),
                )
            )

        return Enricher(name=name, stage=stage, run=run, order=order)

    # registered out of order on purpose; the run order is (order, name)
    for stage in (POST_POPULATION, POST_ENCOUNTER, POST_RECORDS):
        register_enricher(make(f"zz_{stage}_b", stage, 2))
        register_enricher(make(f"zz_{stage}_a", stage, 2))
        register_enricher(make(f"zz_{stage}_first", stage, 1))

    # POST_ENCOUNTER: one forced stay (run_alpha: one pneumonia admission, no population / records stage)
    ds = run_alpha(SimulatorConfig(country="US", random_seed=7))
    enc = [c for c in calls if c[0] == POST_ENCOUNTER]
    assert [c[1] for c in enc] == [f"zz_{POST_ENCOUNTER}_first", f"zz_{POST_ENCOUNTER}_a", f"zz_{POST_ENCOUNTER}_b"]
    assert all(c[2] == 7 and c[3] is False and c[4] == 1 and c[5] for c in enc)
    assert len(ds.patients) == 1

    # POST_POPULATION and POST_RECORDS: a small cohort
    calls.clear()
    cohort = run_beta(_cohort_config(11))
    for stage, with_population in ((POST_POPULATION, True), (POST_RECORDS, True)):
        got = [c for c in calls if c[0] == stage]
        assert [c[1] for c in got] == [f"zz_{stage}_first", f"zz_{stage}_a", f"zz_{stage}_b"]
        assert all(c[2] == 11 and c[3] is with_population and c[5] for c in got)
    pop = next(c for c in calls if c[0] == POST_POPULATION)
    assert pop[4] == 0
    rec = next(c for c in calls if c[0] == POST_RECORDS)
    # Later built-in POST_RECORDS passes add records (a vaccination visit, a health checkup).
    assert 0 < rec[4] <= len(cohort.patients)


def test_bundle_builder_prefix_and_listing() -> None:
    def _bb_contract_probe(ctx: BundleContext) -> list[dict]:
        return []

    def contract_probe_without_prefix(ctx: BundleContext) -> list[dict]:
        return []

    register_bundle_builder(_bb_contract_probe)
    assert "_bb_contract_probe" in available_builders()
    with pytest.raises(ValueError, match="_bb_"):
        register_bundle_builder(contract_probe_without_prefix)
    assert "contract_probe_without_prefix" not in available_builders()


def test_output_adapter_converts_a_cif_directory(tmp_path: Path) -> None:
    class _Memo:
        format_id = "api-contract-memo"
        description = "Sentinel memo (api contract test)"
        subdir = "api_contract_memo"

        def convert(self, cif_dir: str, out_dir: str, ctx: OutputContext) -> None:
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            (out / "memo.json").write_text(
                json.dumps({"cif_dir": cif_dir, "country": ctx.country, "narrative": ctx.narrative_version}),
                encoding="utf-8",
            )

    adapter: OutputAdapter = _Memo()
    register_output_adapter(adapter)
    assert ("api-contract-memo", "Sentinel memo (api contract test)") in available_formats()
    # an empty CIF directory is enough for the sentinel adapter
    cif_dir = tmp_path / "cif"
    cif_dir.mkdir()
    out_dir = tmp_path / "out"
    adapter.convert(str(cif_dir), str(out_dir), OutputContext(country="JP"))
    data = json.loads((out_dir / "memo.json").read_text(encoding="utf-8"))
    assert data == {"cif_dir": str(cif_dir), "country": "JP", "narrative": "current"}


@pytest.mark.parametrize("guide", _GUIDES)
def test_recipe_a_bundle_builder_runs_as_written(guide: str) -> None:
    ns: dict = {}
    exec(compile(_recipe(guide, "bundle-builder"), guide, "exec"), ns)  # noqa: S102
    assert "_bb_my_resource" in available_builders()
    ctx = BundleContext(
        record={},
        country="JP",
        roster_map={},
        hospital_config={},
        patient_data={},
        patient_id="p1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="enc1",
        patient_sex="F",
    )
    assert ns["_bb_my_resource"](ctx) == [
        {"resourceType": "Basic", "id": "my-resource-enc1", "code": {"text": "my resource"}}
    ]
    ctx.country = "US"
    assert ns["_bb_my_resource"](ctx) == []


@pytest.mark.parametrize("guide", _GUIDES)
def test_recipe_b_output_adapter_runs_as_written(guide: str, tmp_path: Path) -> None:
    ns: dict = {}
    exec(compile(_recipe(guide, "output-adapter"), guide, "exec"), ns)  # noqa: S102
    assert ("my-format", "My export format") in available_formats()
    ns["adapter"].convert(str(tmp_path / "cif"), str(tmp_path / "out"), OutputContext(country="US"))
    assert json.loads((tmp_path / "out" / "my_format.json").read_text(encoding="utf-8")) == {"country": "US"}


@pytest.mark.parametrize("guide", _GUIDES)
def test_recipe_c_enricher_runs_as_written(guide: str) -> None:
    exec(compile(_recipe(guide, "enricher"), guide, "exec"), {})  # noqa: S102
    cohort = run_beta(_cohort_config(13))
    assert cohort.patients
    for rec in cohort.patients:
        seed = derive_sub_seed(13, 0, f"my_module:{rec.patient.patient_id}")
        assert rec.extensions["my_module"] == {"draw": float(np.random.default_rng(seed).random())}
