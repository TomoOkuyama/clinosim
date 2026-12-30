"""The per-patient decision log (Issue #4594): off by default, one JSON object per decision when on."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from clinosim import decision_log

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_KEYS = ["rule", "patient_id", "encounter_id", "day", "fired", "reason"]


@pytest.fixture(autouse=True)
def _off():
    decision_log.configure(None)
    yield
    decision_log.configure(None)


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class _Exploding:
    """A value that fails if the log ever formats it."""

    def __str__(self) -> str:
        raise AssertionError("formatted while the log is off")

    __repr__ = __str__


def test_off_by_default_writes_nothing_and_does_not_format_its_values(tmp_path: Path) -> None:
    assert not decision_log.is_enabled()
    decision_log.decision("a.b", patient_id="P1", encounter_id="E1", fired=True, reason=_Exploding(), x=_Exploding())
    assert list(tmp_path.iterdir()) == []


def test_on_writes_one_json_object_per_line_with_the_documented_keys(tmp_path: Path) -> None:
    path = tmp_path / "decisions.log"
    decision_log.configure(path)
    assert decision_log.is_enabled()
    decision_log.decision("discharge.criterion.ventilation", patient_id="P1", encounter_id="E1", fired=True, day=3)
    decision_log.decision("drug_safety.gate", patient_id="P1", encounter_id="E1", fired=False, reason="ok", drug="x")
    decision_log.configure(None)
    first, second = _lines(path)
    assert list(first) == _KEYS
    assert first == {
        "rule": "discharge.criterion.ventilation",
        "patient_id": "P1",
        "encounter_id": "E1",
        "day": 3,
        "fired": True,
        "reason": None,
    }
    assert list(second) == [*_KEYS, "drug"] and second["drug"] == "x" and second["fired"] is False


def test_a_rule_filter_keeps_only_the_named_prefixes(tmp_path: Path) -> None:
    path = tmp_path / "decisions.log"
    decision_log.configure(path, rules={"discharge.criterion", "drug_safety.gate"})
    for rule in ("discharge.criterion.ventilation", "discharge.early_release", "drug_safety.gate"):
        decision_log.decision(rule, patient_id="P", encounter_id="E", fired=True)
    decision_log.configure(None)
    assert [d["rule"] for d in _lines(path)] == ["discharge.criterion.ventilation", "drug_safety.gate"]


def test_reconfiguring_replaces_the_sink_and_none_closes_it(tmp_path: Path) -> None:
    one, two = tmp_path / "one.log", tmp_path / "two.log"
    decision_log.configure(one)
    decision_log.decision("a", patient_id="P", encounter_id="E", fired=True)
    decision_log.configure(two)
    decision_log.decision("b", patient_id="P", encounter_id="E", fired=True)
    decision_log.configure(None)
    assert not decision_log.is_enabled()
    decision_log.decision("c", patient_id="P", encounter_id="E", fired=True)
    assert [d["rule"] for d in _lines(one)] == ["a"]
    assert [d["rule"] for d in _lines(two)] == ["b"]


def test_a_value_that_is_not_json_is_written_as_text(tmp_path: Path) -> None:
    path = tmp_path / "decisions.log"
    decision_log.configure(path)
    decision_log.decision("a", patient_id="P", encounter_id="E", fired=True, when=Path("x"))
    decision_log.configure(None)
    assert _lines(path)[0]["when"] == "x"


def test_the_module_imports_nothing_from_clinosim() -> None:
    code = (
        "import sys\n"
        "from clinosim import decision_log\n"
        "loaded = sorted(m for m in sys.modules if m.startswith('clinosim.') and m != 'clinosim.decision_log')\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=_ROOT,
        env={**os.environ, "PYTHONPATH": str(_ROOT)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


#: The only files that import ``clinosim.decision_log``: the instrumented call sites and the command that
#: configures it. No simulation code reads the log (the same rule as ``fired_counters``).
_IMPORTERS = {
    "clinosim/simulator/cli_simulate.py",
    "clinosim/simulator/daily_loop.py",
    "clinosim/simulator/discharge_rx.py",
    "clinosim/simulator/medication_pipeline.py",
    "clinosim/modules/clinical_course/complication_handlers/stop_orders.py",
}


_IMPORT = re.compile(
    r"^\s*(from clinosim import [^\n]*\bdecision_log\b|(from|import) clinosim\.decision_log)", re.MULTILINE
)


def test_only_the_instrumented_sites_import_the_decision_log() -> None:
    found = set()
    for path in (_ROOT / "clinosim").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name != "decision_log.py" and _IMPORT.search(text):
            found.add(path.relative_to(_ROOT).as_posix())
    assert found == _IMPORTERS


def test_a_forced_stay_logs_its_decisions_and_the_cif_is_the_same_with_the_log_on(tmp_path: Path) -> None:
    """The log is read by no simulation code: the same stay written as CIF with the log on and off is byte-identical,
    the log is the only extra file, and nothing in the CIF names it (Issue #4594)."""
    from clinosim import fired_counters
    from clinosim.modules.output.cif_writer import write_cif
    from clinosim.simulator.engine import run_forced
    from clinosim.types.config import ForcedComplication, ForcedScenario, SimulatorConfig

    scenario = ForcedScenario(
        disease_id="acute_mi",
        severity="moderate",
        archetype="smooth_recovery",
        patient_overrides={"age": 74, "sex": "M", "chronic_conditions": ["I48", "I25"]},
        force_complications=[ForcedComplication(name="gi_bleeding", day=3)],
        force_alive_through_day=3,
    )
    trees = {}
    counters = {}
    for mode in ("off", "on"):
        if mode == "on":
            decision_log.configure(tmp_path / mode / "decisions.log")
        dataset = run_forced(scenario, SimulatorConfig(country="US", random_seed=42))
        decision_log.configure(None)
        write_cif(dataset, str(tmp_path / mode / "cif"))
        counters[mode] = fired_counters.snapshot()
        trees[mode] = {
            p.relative_to(tmp_path / mode): p.read_bytes()
            for p in (tmp_path / mode / "cif").rglob("*")
            if p.is_file() and p.name != "metadata.json"
        }
    assert trees["on"] == trees["off"] and counters["on"] == counters["off"]
    assert not [rel for rel, data in trees["on"].items() if b"decision" in data and b"decision_log" in data]
    rules = {d["rule"] for d in _lines(tmp_path / "on" / "decisions.log")}
    assert {"drug_safety.gate", "complication.hold.hold_anticoagulation"} <= rules
    assert {d["patient_id"] for d in _lines(tmp_path / "on" / "decisions.log")} == {"FORCED-0001"}


def test_no_generated_record_refers_to_the_log() -> None:
    sources = [
        _ROOT / "clinosim" / "modules" / "output" / "cif_writer.py",
        _ROOT / "clinosim" / "types" / "output.py",
    ]
    assert not [p for p in sources if "decision_log" in p.read_text(encoding="utf-8")]
