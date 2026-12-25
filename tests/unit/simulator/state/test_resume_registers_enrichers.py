"""A resume registers the built-in enrichers itself, because a fresh process has not (the first run did)."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from clinosim.simulator import engine


def test_resume_forward_registers_builtin_enrichers(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(engine, "register_builtin_enrichers", lambda: calls.append("register"))
    monkeypatch.setattr(engine, "_derive_time_range_bounds", lambda config: SimpleNamespace(end_y=2025, end_m=3))
    monkeypatch.setattr(engine, "run_forward_loop", lambda ctx, months, resume_from: calls.append("loop"))
    ctx = SimpleNamespace(
        patient_records=[], n_hospital_events=0, dispatch_state=SimpleNamespace(concurrent_patients=0)
    )
    engine.resume_forward(SimpleNamespace(config=None, ctx=ctx), date(2025, 3, 1))
    assert calls == ["register", "loop"]
