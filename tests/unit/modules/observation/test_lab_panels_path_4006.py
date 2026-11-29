"""``lab_panels_yaml_path`` is the one location of the panel definition (result generation and order grouping)."""

from __future__ import annotations

import pytest

from clinosim.modules.observation.lab_panels import lab_panels_yaml_path, load_lab_panels
from clinosim.modules.order import panel_grouping

pytestmark = pytest.mark.unit


def test_the_path_is_the_observation_panel_file() -> None:
    path = lab_panels_yaml_path()
    assert path.is_file()
    assert path.parts[-3:] == ("observation", "reference_data", "lab_panels.yaml")


def test_order_grouping_reads_the_same_file_and_definitions() -> None:
    assert panel_grouping._PANEL_YAML == lab_panels_yaml_path()
    assert panel_grouping.load_panel_definitions() is load_lab_panels()


def test_the_engine_panel_components_are_the_definitions_components() -> None:
    from clinosim.modules.observation.engine import _lab_panels

    assert _lab_panels() == {name: list(spec["components"]) for name, spec in load_lab_panels().items()}
