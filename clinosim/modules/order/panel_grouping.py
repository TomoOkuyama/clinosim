"""Groups lab tests into panels for ordering: reads the lab panel definitions and sorts a list of lab
specs into panel groups and stand-alone tests, with a priority order when a test belongs to two
panels (bicarbonate is assigned to the blood-gas panel first). It sets how lab service requests are
grouped in the generated output.

Panel detection for lab Order grouping.

Reads ``lab_panels.yaml`` (owned by the order module because a panel is an ordering concept) and
classifies a list of lab specs into panel groups and stand-alone tests.

Priority order is critical for HCO3 dual-membership (ABG ∧ BMP) — HCO3 is
assigned to ABG first (priority winner), then ABG's min_components is checked.
If ABG falls below min_components, HCO3 stays orphaned in ABG bucket and the
whole ABG group becomes stand-alone (conservative; no BMP fallback).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from clinosim.modules.observation.lab_panels import PANEL_PRIORITY_ORDER, lab_panels_yaml_path, load_lab_panels

# The one panel definition, shared with result generation (Issue #2332).
_PANEL_YAML = lab_panels_yaml_path()


@lru_cache(maxsize=1)
def load_panel_definitions() -> dict[str, dict[str, Any]]:
    """Return panel definitions from lab_panels.yaml (cached, validated).

    Key order matches the YAML insertion order, which is the grouping priority
    (ABG > CBC > BMP > LFT > Lipid > Coag > UA) — this order is load-bearing
    for ``classify_lab_specs`` and for ``group_lab_orders`` in
    ``fhir_r4/labs/diagnostic_report.py`` (both iterate panels.items()).

    Returns:
        Validated dict mapping panel name → panel definition dict.

    Raises:
        ValueError: if YAML fails schema/coverage validation.
        FileNotFoundError: if lab_panels.yaml is missing.
    """
    return load_lab_panels()


def classify_lab_specs(
    lab_specs: list[dict[str, Any]],
    panels: dict[str, dict[str, Any]],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Classify lab specs into panel groups + stand-alone tests.

    2-pass deterministic algorithm:

    - Pass A: For each lab_spec, try each panel in PANEL_PRIORITY_ORDER;
      first match wins (handles HCO3 dual-membership: ABG > BMP).
    - Pass B: For each panel, check len(matches) >= min_components.
      If yes, panel is accepted; else its matches become stand-alone.
      No cross-panel fallback (conservative rule — avoids double-assignment).

    Args:
        lab_specs: List of test specs (dicts with a ``"test"`` key naming the analyte).
        panels: Panel definitions from ``load_panel_definitions()``.

    Returns:
        Tuple of:
        - ``panel_groups``: ``{panel_name: [lab_spec, ...]}`` — accepted panels
          in PANEL_PRIORITY_ORDER insertion order.
        - ``stand_alones``: list of lab_specs not assigned to any accepted panel,
          in original input order.
    """
    # Pass A: priority-first matching — iterate specs, assign to first matching panel
    panel_match_candidates: dict[str, list[dict[str, Any]]] = {}
    for lab_spec in lab_specs:
        test_name = lab_spec.get("test", "")
        for panel_name in PANEL_PRIORITY_ORDER:
            if panel_name not in panels:
                continue
            if test_name in panels[panel_name]["components"]:
                panel_match_candidates.setdefault(panel_name, []).append(lab_spec)
                break  # priority-first: stop at first matching panel

    # Pass B: min_components gate — reject panels below threshold
    panel_groups: dict[str, list[dict[str, Any]]] = {}
    accepted_ids: set[int] = set()
    for panel_name, matches in panel_match_candidates.items():
        min_required = panels[panel_name]["min_components"]
        if len(matches) >= min_required:
            panel_groups[panel_name] = matches
            accepted_ids.update(id(s) for s in matches)
    # Specs not in any accepted panel (unmatched + rejected-panel members) → stand-alone
    stand_alones = [s for s in lab_specs if id(s) not in accepted_ids]
    return panel_groups, stand_alones
