"""The one lab-panel definition (``lab_panels.yaml``): its location and its schema.

The observation module owns the file. It reads the panel components for result
generation (``engine.lab_panel_components``); the order module reads the whole
definition to group lab orders into panels (``order/panel_grouping.py``) and the
FHIR diagnostic report groups results by it. Every reader gets the path from
:func:`lab_panels_yaml_path` and the shape check from :class:`LabPanels`
(Issue #2332).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from clinosim.codes import code_exists
from clinosim.datafiles import load_validated_yaml
from clinosim.locale.localized import language_slot

_PANEL_YAML = Path(__file__).resolve().parent / "reference_data" / "lab_panels.yaml"


def lab_panels_yaml_path() -> Path:
    """The one panel definition (``lab_panels.yaml``)."""
    return _PANEL_YAML


PANEL_PRIORITY_ORDER: tuple[str, ...] = ("ABG", "CBC", "BMP", "LFT", "Lipid", "Coag", "UA", "Checkup")
"""Priority order for panel matching (header of lab_panels.yaml).

Verified against the YAML header comment at import time via
the ``LabPanels`` model (forward + reverse coverage and order against YAML keys).
"""


class _Panel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    loinc: str
    display: Any
    components: list[Any] = Field(min_length=1)
    min_components: StrictInt = Field(ge=1)
    # Component-name -> LOINC override inside this panel (coding_strategy).
    component_loinc: dict[str, str] = Field(default_factory=dict)
    # Drop the panel report when none of its components were resulted (diagnostic_report).
    skip_if_no_components_present: bool = False

    @field_validator("loinc")
    @classmethod
    def _registered(cls, code: str) -> str:
        """PR-90 lesson: a typo'd LOINC passes the required-field check, so it
        must resolve in codes/data/loinc.yaml at load time."""
        if not code_exists("loinc", code, exact=True):
            raise ValueError(f"unknown LOINC code {code!r} (not in clinosim/codes/data/loinc.yaml)")
        return code

    @field_validator("display")
    @classmethod
    def _has_an_english_display(cls, display: Any) -> Any:
        if not language_slot(display, "en"):
            raise ValueError("empty display string")
        return display


class LabPanels(BaseModel):
    """Shape of lab_panels.yaml: exactly the PANEL_PRIORITY_ORDER panels, in
    that order, each with a registered LOINC code, an English display, a
    non-empty component list and a positive ``min_components``."""

    model_config = ConfigDict(extra="forbid")

    panels: dict[str, _Panel]

    @model_validator(mode="before")
    @classmethod
    def _not_empty(cls, data: Any) -> Any:
        if not (data or {}).get("panels"):
            raise ValueError("lab_panels.yaml panels section is empty")
        return data

    @field_validator("panels")
    @classmethod
    def _priority_order(cls, panels: dict[str, _Panel]) -> dict[str, _Panel]:
        keys, expected = set(panels), set(PANEL_PRIORITY_ORDER)
        if expected - keys:
            raise ValueError(
                f"lab_panels.yaml missing panels declared in PANEL_PRIORITY_ORDER: {sorted(expected - keys)}"
            )
        if keys - expected:
            raise ValueError(
                f"lab_panels.yaml has panels NOT in PANEL_PRIORITY_ORDER (silent-no-op risk): {sorted(keys - expected)}"
            )
        # group_lab_orders iterates panels.items() — a hand-reorder of the YAML
        # would silently break priority grouping (BMP would steal HCO3 from ABG).
        if tuple(panels) != PANEL_PRIORITY_ORDER:
            raise ValueError(
                f"lab_panels.yaml key order {tuple(panels)} does not match "
                f"PANEL_PRIORITY_ORDER {PANEL_PRIORITY_ORDER}. "
                f"Iteration-order is load-bearing for grouping priority."
            )
        return panels


@lru_cache(maxsize=1)
def load_lab_panels() -> dict[str, dict[str, Any]]:
    """The panels of ``lab_panels.yaml`` (cached, validated), keyed by panel name in
    the file's order, which is the grouping priority.

    Raises:
        ValueError: if the file fails schema / coverage validation.
        FileNotFoundError: if the file is missing.
    """
    panels: dict[str, dict[str, Any]] = load_validated_yaml(_PANEL_YAML, LabPanels)["panels"]
    return panels
