"""The validation bridges take the validator and the IGs from the terminology cache (Issue #4815)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(("cc", "workflow"), [("jp", "jp-validate.yml"), ("us", "us-validate.yml")])
def test_workflow_fetches_through_the_command_and_defaults_to_auto_fail(cc: str, workflow: str) -> None:
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text())
    on = doc["on"] if "on" in doc else doc[True]
    inputs = on["workflow_dispatch"]["inputs"]
    assert inputs["run_validator"]["default"] is True
    assert inputs["strict"]["default"] is True
    job = next(iter(doc["jobs"].values()))
    uses = [s for s in job["steps"] if s.get("uses") == "./.github/actions/fetch-terminology"]
    assert len(uses) == 1 and uses[0]["with"]["args"] == f"--country {cc} --with-validation"


@pytest.mark.parametrize(("cc", "script"), [("jp", "validate_jp.sh"), ("us", "validate_us.sh")])
def test_script_installs_the_packages_from_the_cache(cc: str, script: str) -> None:
    text = (ROOT / "scripts" / script).read_text()
    assert f"clinosim terminology validator --country {cc} --home" in text
    assert f"CLINOSIM_{cc.upper()}_VAL_STRICT" in text
    assert "VALIDATOR_JAR" in text
    assert "curl" not in text and "shasum" not in text


def test_action_runs_fetch_and_caches_on_the_manifest_hash() -> None:
    doc = yaml.safe_load((ROOT / ".github" / "actions" / "fetch-terminology" / "action.yml").read_text())
    steps = doc["runs"]["steps"]
    cache = next(s for s in steps if str(s.get("uses", "")).startswith("actions/cache@"))
    assert "hashFiles('clinosim/codes/sources.yaml')" in cache["with"]["key"]
    assert any("clinosim terminology fetch" in s.get("run", "") for s in steps)
