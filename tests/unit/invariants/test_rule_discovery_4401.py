"""A rule module dropped into ``tests/invariants/rules/`` is registered without touching a shared file (Issue #4401)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.invariants import registry, rules, run

_RULE = """
from tests.invariants.registry import Invariant, register_invariant

register_invariant(Invariant("throwaway.rule_4401", "a throwaway rule", lambda view: []))
"""


@pytest.fixture
def clean_registry(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(registry, "INVARIANTS", dict(registry.INVARIANTS))
    yield
    sys.modules.pop("tests.invariants.rules.throwaway_4401", None)


def test_a_rule_module_is_discovered_and_its_missing_baseline_entry_is_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_registry: None
) -> None:
    (tmp_path / "throwaway_4401.py").write_text(_RULE, encoding="utf-8")
    monkeypatch.setattr(rules, "__path__", [*rules.__path__, str(tmp_path)])
    registry.load_rule_modules()
    assert "throwaway.rule_4401" in registry.rule_ids()
    assert "cohort_US/throwaway.rule_4401" in run.kinds()
    stored = run.ratchet().load_baseline()  # the committed baseline does not name the new rule
    assert stored["totals"]["cohort_US/throwaway.rule_4401"] == 0
    assert stored["entries"]["fhir_cohort_JP/throwaway.rule_4401"] == {}


def test_loading_the_rule_modules_twice_registers_once(clean_registry: None) -> None:
    before = registry.rule_ids()
    registry.load_rule_modules()
    registry.load_rule_modules()
    assert registry.rule_ids() == before
