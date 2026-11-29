"""Drift report of the complication blocks that several protocols share (Issue #4131).

Several disease protocols list a complication under the same ``name``. A block
copied into a new protocol and then edited diverges from its siblings without
anyone noticing. This test computes, per complication name and per field, the
values the sharing protocols hold, and pins the result to a committed snapshot,
so a NEW divergence (or a removed one) shows in the diff and fails the test.

The drift itself is not a defect: most of it is disease-specific (design
``2026-11-28-modular-hooks-design.md`` section 5.4). Nothing here asserts that it
is zero and no value is reconciled. ``probability_per_day`` and
``onset_day_range`` are per-protocol by design and are left out of the report.
Every other key a block can hold is reported as data, the keys the engine never
reads included (tracked in #4155; not judged here).

Update the snapshot after an intended change, and justify the divergence in the
pull request::

    PYTHONPATH=. python -m tests.unit.modules.clinical_course.test_complication_drift_report --write

The snapshot is ``complication_drift_report.json`` beside this file: sorted,
one report entry per physical line, so pull requests that touch different
complications do not conflict. A line reads: the complication, the field, then
every distinct value with the protocols that hold it (``<absent>`` = the block
does not write the key).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from clinosim.modules.clinical_course.complication_entry import ComplicationEntry
from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.disease.reference_ids import known_disease_ids

pytestmark = pytest.mark.unit

SNAPSHOT = Path(__file__).with_name("complication_drift_report.json")
WRITE_COMMAND = "PYTHONPATH=. python -m tests.unit.modules.clinical_course.test_complication_drift_report --write"

# Accepted as per-protocol by design 5.4.
PER_PROTOCOL_FIELDS = frozenset({"probability_per_day", "onset_day_range"})
ABSENT = "<absent>"

Entry = dict[str, Any]
Key = tuple[str, str]  # (complication name, field)


def _blocks_by_name() -> dict[str, dict[str, Entry]]:
    """complication name -> protocol -> the block as the simulator reads it."""
    by_name: dict[str, dict[str, Entry]] = {}
    for disease_id in known_disease_ids():
        for block in load_disease_protocol(disease_id).complications:
            name = ComplicationEntry.model_validate(block).name
            by_name.setdefault(name, {}).setdefault(disease_id, block)
    return by_name


def compute_report() -> list[Entry]:
    """One entry per (complication name, field) whose value differs between the
    protocols sharing the name, sorted by name then field."""
    report: list[Entry] = []
    for name, blocks in sorted(_blocks_by_name().items()):
        if len(blocks) < 2:
            continue
        for field in sorted({key for block in blocks.values() for key in block} - PER_PROTOCOL_FIELDS):
            groups: dict[str, tuple[Any, list[str]]] = {}  # canonical JSON -> (value, protocols)
            for protocol, block in sorted(blocks.items()):
                value = block[field] if field in block else ABSENT
                groups.setdefault(_canonical(value), (value, []))[1].append(protocol)
            if len(groups) > 1:
                values = [{"protocols": protocols, "value": value} for _, (value, protocols) in sorted(groups.items())]
                report.append({"complication": name, "field": field, "values": values})
    return report


def render_snapshot(report: list[Entry]) -> str:
    """A JSON list with one entry per physical line."""
    lines = [json.dumps(entry, sort_keys=True, ensure_ascii=False) for entry in report]
    return "[\n" + ",\n".join(lines) + "\n]\n" if lines else "[]\n"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _index(report: list[Entry]) -> dict[Key, dict[str, tuple[str, ...]]]:
    return {
        (e["complication"], e["field"]): {_canonical(v["value"]): tuple(v["protocols"]) for v in e["values"]}
        for e in report
    }


def _describe(values: dict[str, tuple[str, ...]]) -> str:
    return "; ".join(f"{', '.join(protocols)} = {value}" for value, protocols in sorted(values.items()))


def diff_reports(committed: list[Entry], current: list[Entry]) -> list[str]:
    """Human-readable differences, each naming the complication, the field and the protocols."""
    old, new = _index(committed), _index(current)
    messages: list[str] = []
    for key in sorted(old.keys() | new.keys()):
        name, field = key
        if key not in old:
            messages.append(f"NEW divergence: {name}.{field}: {_describe(new[key])}")
        elif key not in new:
            messages.append(f"REMOVED divergence: {name}.{field} (was: {_describe(old[key])})")
        elif old[key] != new[key]:
            moved = sorted(
                {p for v, ps in old[key].items() for p in ps if new[key].get(v) != ps}
                | {p for v, ps in new[key].items() for p in ps if old[key].get(v) != ps}
            )
            messages.append(
                f"CHANGED divergence: {name}.{field}: protocols {', '.join(moved)}; "
                f"now {_describe(new[key])} (was {_describe(old[key])})"
            )
    return messages


def test_complication_drift_matches_committed_snapshot() -> None:
    committed = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    problems = diff_reports(committed, compute_report())
    assert not problems, (
        "The complication blocks that several protocols share differ from the committed drift snapshot:\n  "
        + "\n  ".join(problems)
        + f"\nIf the divergence is intended, regenerate the snapshot with `{WRITE_COMMAND}` "
        "and justify the divergence in the pull request."
    )


def test_snapshot_is_the_canonical_rendering() -> None:
    """Sorted, one entry per line: the committed text is exactly what ``--write`` produces from it."""
    text = SNAPSHOT.read_text(encoding="utf-8")
    assert text == render_snapshot(json.loads(text)), f"snapshot is not canonical; regenerate with `{WRITE_COMMAND}`"


def test_report_excludes_per_protocol_fields_and_is_deterministic() -> None:
    report = compute_report()
    assert report == compute_report()
    assert {e["field"] for e in report}.isdisjoint(PER_PROTOCOL_FIELDS)
    assert [(e["complication"], e["field"]) for e in report] == sorted((e["complication"], e["field"]) for e in report)


def test_diff_names_complication_field_and_protocols() -> None:
    committed = [{"complication": "x", "field": "actions", "values": [{"protocols": ["a", "b"], "value": 1}]}]
    current = [
        {
            "complication": "x",
            "field": "actions",
            "values": [{"protocols": ["a"], "value": 1}, {"protocols": ["b"], "value": 2}],
        },
        {
            "complication": "y",
            "field": "note",
            "values": [{"protocols": ["c"], "value": 1}, {"protocols": ["d"], "value": ABSENT}],
        },
    ]
    messages = diff_reports(committed, current)
    assert len(messages) == 2
    assert "CHANGED divergence: x.actions" in messages[0] and "protocols a, b" in messages[0]
    assert "NEW divergence: y.note" in messages[1] and "c = 1" in messages[1]
    assert diff_reports(current, current) == []


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        sys.exit(f"usage: {WRITE_COMMAND}")
    SNAPSHOT.write_text(render_snapshot(compute_report()), encoding="utf-8")
    print(f"wrote {SNAPSHOT}")
