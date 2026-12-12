"""The HL7 validator workflows run nightly and the bridges run under bash 3 (Issue #3123).

The pins moved to the manifest (Issue #4815); see ``test_terminology_sources_4815.py``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(("workflow", "job"), [("us-validate.yml", "us-validate"), ("jp-validate.yml", "jp-validate")])
def test_the_workflow_runs_nightly_with_the_validator(workflow: str, job: str) -> None:
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text())
    on = doc["on"] if "on" in doc else doc[True]
    assert on["schedule"][0]["cron"]
    assert "workflow_dispatch" in on and "pull_request" in on
    spec = doc["jobs"][job]
    assert "schedule" in spec["if"]
    for step in spec["steps"]:
        cond = str(step.get("if", ""))
        if "run_validator" in cond:
            assert "github.event_name == 'schedule'" in cond, step.get("name")


@pytest.mark.parametrize("script", ["validate_us.sh", "validate_jp.sh"])
def test_the_bridge_runs_under_bash_3(script: str) -> None:
    text = (ROOT / "scripts" / script).read_text()
    assert "declare -A" not in text
    bash = shutil.which("bash")
    if bash:
        assert subprocess.run([bash, "-n", str(ROOT / "scripts" / script)]).returncode == 0
