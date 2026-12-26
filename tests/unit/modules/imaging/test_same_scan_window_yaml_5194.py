"""The same-scan window is read from modalities.yaml and checked at load (Issue #5194)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from clinosim.datafiles import load_data_yaml
from clinosim.modules.imaging import engine

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.pop("same_scan_window_minutes"),
        lambda t: t.update(same_scan_window_minutes=-1),
        lambda t: t.update(same_scan_window_minutes="60"),
    ],
)
def test_a_malformed_window_fails(change) -> None:
    table = load_data_yaml(engine._REF_DIR / "modalities.yaml")
    change(table)
    with pytest.raises(ValidationError):
        engine.ImagingModalities.model_validate(table)


def test_the_shipped_window() -> None:
    assert engine.same_scan_window_minutes() == 60
