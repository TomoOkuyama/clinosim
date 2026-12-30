"""Rename-aware ratchet on names (Issue #5358, naming-spec).

The counter in ``tests/unit/naming.py`` reads the Python and YAML files under
``clinosim/`` and the test file names, and counts per rule of
``docs/design-guides/naming-spec.md`` the names that deviate. A total may not
rise; a decrease passes without editing the baseline, and moving a definition is
not a raise. The stored totals are lowered by
``python -m tests.unit.naming --write``, never inside a feature change.
"""

from __future__ import annotations

import json
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

from tests.unit import naming as nm
from tests.unit.ratchet_baseline import Ratchet

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]

FOLLOWS = """
from datetime import date, datetime
from enum import Enum
from functools import cache, lru_cache

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count

MAX_STAY_DAYS = 3


class Kind(Enum):
    FIRST = "first_kind"


class Stay:
    admission_date: date
    discharge_datetime: datetime | None
    stay_start: datetime
    date_of_birth: date
    wait_minutes: int
    readmission_probability: float


@cache
def load_rules():
    return load_data_yaml("x.yaml")


@lru_cache(maxsize=2)
def load_table(country):
    return load_data_yaml(country)


def is_adult(age) -> bool:
    return age >= 18


def holds_for(person) -> bool:
    return True


def sample_stay_days(rng, min_days):
    count("stay.days.sampled")
    return rng.integers(min_days, MAX_STAY_DAYS)


def select_ward(wards):
    return wards[0]


def order_id(encounter_id):
    if not encounter_id:
        raise ValueError(f"{encounter_id!r}: the encounter id is empty")
    return f"ORD-{encounter_id}"
"""

DEVIATES = """
from datetime import date, datetime
from enum import Enum
import functools
from functools import cache, lru_cache

from clinosim.datafiles import load_data_yaml
from clinosim.fired_counters import count


class Kind(Enum):
    FIRST = "First-Kind"


class Stay:
    admitted_on: date
    discharge_time: datetime
    wait_min: int
    readmission_prob: float


@lru_cache(maxsize=1)
def rules():
    return load_data_yaml("x.yaml")


@functools.cache
def load_table(country):
    return load_data_yaml(country)


@cache
def load_other(country):
    return load_data_yaml(country)


def adult(age) -> bool:
    return age >= 18


def pick_ward(wards, rng):
    count("Stay.Ward")
    return wards[0]


def sample_days():
    return 1


def select_bed(beds, rng):
    return beds[0]


def order_id(encounter_id, age_max):
    if not encounter_id:
        raise ValueError("The encounter id is empty.")
    return f"ord-{encounter_id}"
"""

FHIR = """
def resource_id(key):
    return f"OBS-{key}"


def other_id(key):
    return f"obs-{key}"
"""

DISEASE_YAML = """
severity:
  modifiers:
    - {condition: ckd, multiplier: 1.2}
    - {condition: "age >= 80", multiplier: 1.5}
    - {condition: "volume_status < -0.3", multiplier: 1.1}
    - {condition: CKD, multiplier: 1.2}
    - {condition: age_over_75, multiplier: 1.5}
    - {condition: BUN_above_80, multiplier: 1.3}
triggers:
  - {condition: "SBP < 90 or lactate > 4", day: 1}
bands:
  - {min_age: 0, max_age: 17, wait_minutes: 10, admit_probability: 0.1}
  - {age_lo: 18, age_hi: 64, wait_min: 20, admit_prob: 0.2}
references: [a]
"""


def _pkg(root: Path, files: dict[str, str]) -> Path:
    pkg = root / "clinosim"
    for rel, text in {"__init__.py": "", **files}.items():
        (pkg / rel).parent.mkdir(parents=True, exist_ok=True)
        (pkg / rel).write_text(text, encoding="utf-8")
    return pkg


def _names(pkg: Path, tests: Path | None = None) -> dict[str, list[str]]:
    found = nm.scan(pkg, tests)
    return {k: sorted(key.split("::")[-1] for key in found[k].elements()) for k in nm.KINDS if found[k]}


def test_names_that_follow_the_rules_are_not_counted(tmp_path: Path) -> None:
    assert _names(_pkg(tmp_path, {"m.py": FOLLOWS})) == {}


def test_each_python_rule_counts_its_deviations(tmp_path: Path) -> None:
    assert _names(_pkg(tmp_path, {"m.py": DEVIATES})) == {
        "predicate_prefix": ["adult"],
        "loader_prefix": ["rules"],
        "draw_verb": ["pick_ward", "sample_days", "select_bed"],
        "cache_spelling": ["load_other@cache", "load_table@functools.cache", "rules@lru_cache(maxsize=1)"],
        "time_field": ["admitted_on", "discharge_time"],
        "unit_suffix": ["age_max", "readmission_prob", "wait_min"],
        "enum_value": ["First-Kind"],
        "id_prefix": ["ord"],
        "counter_path": ["Stay.Ward"],
        "error_message": ["The encounter id is empty."],
    }


def test_a_fhir_resource_id_prefix_is_lower_case(tmp_path: Path) -> None:
    pkg = _pkg(tmp_path, {"modules/output/fhir_r4/x.py": FHIR, "modules/newborn/fhir_emit.py": FHIR})
    assert _names(pkg) == {"id_prefix": ["OBS", "OBS"]}


def test_each_yaml_rule_counts_its_deviations(tmp_path: Path) -> None:
    pkg = _pkg(
        tmp_path,
        {
            "modules/disease/reference_data/some_disease.yaml": DISEASE_YAML,
            "modules/order/reference_data/dose-table.yaml": "a: 1\n",
            "modules/order/reference_data/llm_service.bedrock.yaml": "a: 1\n",
            "codes/data/icd-10-cm.yaml": "a: 1\n",
        },
    )
    assert _names(pkg) == {
        "yaml_file_name": ["dose-table.yaml"],
        "yaml_key_synonym": ["age_hi", "age_lo", "references"],
        "yaml_unit_suffix": ["admit_prob", "wait_min"],
        "condition_name": ["BUN_above_80", "CKD", "age_over_75"],
    }


def test_a_condition_outside_a_disease_protocol_or_an_evaluated_list_is_not_a_name(tmp_path: Path) -> None:
    other = _pkg(tmp_path, {"modules/order/reference_data/x.yaml": DISEASE_YAML})
    assert "condition_name" not in _names(other)


def test_the_issue_number_of_a_test_file_is_last(tmp_path: Path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    for name in ("test_a.py", "test_a_1234.py", "test_a_1234_1235.py", "test_a_1234_part.py"):
        (tests / name).write_text("", encoding="utf-8")
    assert _names(_pkg(tmp_path, {}), tests) == {"test_file_name": ["test_a_1234_part.py"]}


def test_moving_a_definition_keeps_its_content_key(tmp_path: Path) -> None:
    before = nm.scan(_pkg(tmp_path / "a", {"old/m.py": DEVIATES}))
    after = nm.scan(_pkg(tmp_path / "b", {"new/place/m.py": DEVIATES}))
    assert before == after


def test_a_new_deviation_raises_the_total_and_names_its_key(tmp_path: Path) -> None:
    baseline = nm.baseline_from(nm.scan(_pkg(tmp_path, {"m.py": FOLLOWS})))
    grown = _pkg(tmp_path, {"m.py": FOLLOWS + "\n\ndef adult(age) -> bool:\n    return True\n"})
    verdict = nm.compare(baseline, nm.scan(grown))
    assert verdict.raised == {"predicate_prefix": (1, 0)}
    assert verdict.new_keys == ["predicate_prefix::<module>::adult"]


def test_write_lowers_but_never_raises(tmp_path: Path) -> None:
    baseline = nm.baseline_from(nm.scan(_pkg(tmp_path, {"m.py": DEVIATES})))
    fewer = nm.scan(_pkg(tmp_path, {"m.py": FOLLOWS}))
    assert nm.lowered_baseline(baseline, fewer)["totals"]["predicate_prefix"] == 0
    with pytest.raises(ValueError, match="refusing to raise"):
        nm.lowered_baseline(nm.baseline_from(fewer), nm.scan(_pkg(tmp_path, {"m.py": DEVIATES})))


def test_ratchet_shares_the_baseline_machinery_and_every_rule_is_in_the_specification() -> None:
    assert isinstance(nm.RATCHET, Ratchet)
    for language in ("naming-spec.md", "naming-spec.ja.md"):
        text = (REPO / "docs" / "design-guides" / language).read_text(encoding="utf-8")
        missing = [kind for kind in nm.KINDS if f"`{kind}`" not in text]
        assert not missing, f"{language}: no row names the ratchet rule(s) {missing}"


@pytest.mark.parametrize("kind", nm.KINDS)
def test_the_total_of_a_rule_does_not_exceed_its_stored_total(kind: str) -> None:
    verdict = nm.compare(nm.load_baseline(), nm.current_scan())
    assert kind not in verdict.raised, (
        f"{nm.RULES[kind]} -- total rose (found, stored): {verdict.raised[kind]}. "
        f"New content keys: {[k for k in verdict.new_keys if k.startswith(kind + '::')]}. "
        "Name the new thing as docs/design-guides/naming-spec.md states; a move is not a raise."
    )


def test_new_content_keys_are_reported() -> None:
    verdict = nm.compare(nm.load_baseline(), nm.current_scan())
    if verdict.new_keys:
        warnings.warn(f"naming ratchet: new content keys: {verdict.new_keys}", stacklevel=1)
    if verdict.lowered:
        warnings.warn(f"naming ratchet: totals can be lowered with: {nm.REGENERATE} ({verdict.lowered})", stacklevel=1)


def test_the_printing_command_reports_the_current_totals() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "tests.unit.naming"], capture_output=True, text=True, check=True, cwd=REPO
    ).stdout
    assert out.splitlines()[0] == json.dumps(nm.totals(nm.current_scan()))
