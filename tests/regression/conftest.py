"""AD-66 α-min-2c: narrative regression pytest suite configuration."""

from __future__ import annotations

from pathlib import Path

import pytest

from clinosim.simulator.cli_regenerate import golden_variant_dir

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "patient_profiles"

_HERE = Path(__file__).resolve().parent

_OPT_IN_SKIP = pytest.mark.skip(
    reason="regression suite is opt-in: run with -m regression (subprocess latency + β-JP-1 LLM cost budget)"
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Make the regression suite genuinely opt-in (adv-1 F-3).

    A plain `pytest` run (or a directory-targeted `pytest tests/regression`)
    collects these tests; without this hook they would EXECUTE despite the
    documented opt-in contract. Skip every item in this directory unless the
    run's -m expression selects the regression marker.
    """
    markexpr = config.getoption("-m", default="") or ""
    if "regression" in markexpr:
        return
    for item in items:
        if _HERE in Path(str(item.path)).resolve().parents:
            item.add_marker(_OPT_IN_SKIP)


def profile_ids() -> list[str]:
    """Return sorted list of all profile ids (from the profile ``*.yaml`` files).

    Deterministic order (sorted) for parametrize stability.
    """
    return sorted(p.stem for p in FIXTURE_DIR.glob("*.yaml") if not p.name.endswith(".llm-expectations.yaml"))


def golden_document_files(profile_id: str, variant: str) -> list[Path]:
    """Per-document golden files of one profile and variant, sorted (Issue #3982).

    Layout: ``<profile>/<variant>/<document_id>.json`` with ``<variant>`` =
    ``template`` or ``llm-<tag>``.
    """
    return sorted(golden_variant_dir(FIXTURE_DIR, profile_id, variant).glob("*.json"))


def llm_mock_profile_ids() -> list[str]:
    """Profile ids that carry an llm-mock golden (β-JP-1 chain 1b T1).

    The llm-mock leg only runs for profiles whose ``<name>/llm-mock/`` directory
    holds at least one document file — bootstrap via ``clinosim
    regenerate-goldens --profile <name> --provider mock``. Sorted for
    parametrize stability.
    """
    return sorted(p.name for p in FIXTURE_DIR.iterdir() if p.is_dir() and golden_document_files(p.name, "llm-mock"))
