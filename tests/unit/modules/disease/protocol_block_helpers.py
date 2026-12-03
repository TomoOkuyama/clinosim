"""Load a shipped disease protocol with one edit, for the protocol-block model tests."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from clinosim.datafiles import load_data_yaml
from clinosim.modules.disease import disease_yaml_path
from clinosim.modules.disease import protocol as protocol_module
from clinosim.modules.disease.protocol import DiseaseProtocol


def load_edited(
    monkeypatch: pytest.MonkeyPatch, disease_id: str, edit: Callable[[dict[str, Any]], None]
) -> DiseaseProtocol:
    """``load_disease_protocol(disease_id)`` (uncached) of the shipped YAML after ``edit`` changed it."""
    data = deepcopy(load_data_yaml(Path(disease_yaml_path(disease_id))))
    edit(data)
    monkeypatch.setattr(protocol_module, "load_data_yaml", lambda _path: data)
    return protocol_module.load_disease_protocol.__wrapped__(disease_id)


def rejects(monkeypatch: pytest.MonkeyPatch, disease_id: str, edit: Callable[[dict[str, Any]], None]) -> str:
    """The load error of the edited protocol (the test fails when it loads)."""
    with pytest.raises(ValueError) as err:
        load_edited(monkeypatch, disease_id, edit)
    return str(err.value)
