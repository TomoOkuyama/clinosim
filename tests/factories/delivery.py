"""Pin the mode of a delivery by construction.

The cesarean roll is the first draw of the delivery's generator, so a test
that needs a cesarean (or a vaginal) delivery sets the configured cesarean
probability to 1.0 (or 0.0) instead of searching for a generator state that
happens to land on the wanted side.
"""

from __future__ import annotations

import copy

import pytest

from clinosim.locale.loader import load_perinatal_config


def force_delivery_mode(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """Make every delivery simulated in this test a ``cesarean`` or a ``vaginal`` one."""
    assert mode in ("cesarean", "vaginal")
    cfg = copy.deepcopy(load_perinatal_config())
    probability = cfg["cesarean"]["probability"]
    pinned = 1.0 if mode == "cesarean" else 0.0
    cfg["cesarean"]["probability"] = {key: pinned for key in probability}
    monkeypatch.setattr("clinosim.simulator.perinatal.load_perinatal_config", lambda *a, **k: cfg)
