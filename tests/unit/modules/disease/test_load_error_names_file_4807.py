"""A disease file the model rejects is named in the load error (Issue #4807)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease import protocol

pytestmark = pytest.mark.unit


def test_an_unknown_top_level_key_names_the_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    data = load_data_yaml(protocol._REF_DIR / "acute_appendicitis.yaml")
    data["no_such_key"] = 1
    path = tmp_path / "acute_appendicitis.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    monkeypatch.setattr(protocol, "_REF_DIR", tmp_path)
    protocol.load_disease_protocol.cache_clear()
    try:
        with pytest.raises(ValueError, match="no_such_key") as err:
            protocol.load_disease_protocol("acute_appendicitis")
    finally:
        protocol.load_disease_protocol.cache_clear()
    assert str(err.value).startswith(f"{path}: ")
