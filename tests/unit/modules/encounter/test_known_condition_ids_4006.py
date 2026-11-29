"""``known_condition_ids`` lists the ED / outpatient condition YAML stems without loading anything."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.modules import encounter
from clinosim.modules.encounter import encounter_yaml_path, known_condition_ids

pytestmark = pytest.mark.unit

_DIR = Path(encounter.__file__).resolve().parent / "reference_data"


def test_lists_exactly_the_file_stems_in_file_name_order() -> None:
    names = sorted(p.name for p in _DIR.glob("*.yaml"))
    assert known_condition_ids() == tuple(n.removesuffix(".yaml") for n in names)
    assert len(known_condition_ids()) > 30


def test_the_path_names_the_reference_file() -> None:
    for condition_id in known_condition_ids():
        assert encounter_yaml_path(condition_id) == _DIR / f"{condition_id}.yaml"
        assert encounter_yaml_path(condition_id).is_file()


def test_does_not_import_the_protocol_loader() -> None:
    code = (
        "import sys; from clinosim.modules.encounter import known_condition_ids; known_condition_ids();"
        "sys.exit(1 if 'clinosim.modules.encounter.protocol' in sys.modules else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
