"""``known_disease_ids`` lists the disease reference YAML stems without loading anything."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from clinosim.modules import disease
from clinosim.modules.disease import disease_yaml_path, known_disease_ids

pytestmark = pytest.mark.unit

_DIR = Path(disease.__file__).resolve().parent / "reference_data"


def test_lists_exactly_the_file_stems_in_file_name_order() -> None:
    names = sorted(p.name for p in _DIR.glob("*.yaml"))
    assert known_disease_ids() == tuple(n.removesuffix(".yaml") for n in names)
    assert len(known_disease_ids()) > 30


def test_the_path_names_the_reference_file() -> None:
    for disease_id in known_disease_ids():
        assert disease_yaml_path(disease_id) == _DIR / f"{disease_id}.yaml"
        assert disease_yaml_path(disease_id).is_file()


def test_unknown_ids_are_not_listed() -> None:
    assert "sepsiss" not in known_disease_ids()


def test_does_not_import_the_protocol_loader() -> None:
    code = (
        "import sys; from clinosim.modules.disease import known_disease_ids; known_disease_ids();"
        "sys.exit(1 if 'clinosim.modules.disease.protocol' in sys.modules else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
