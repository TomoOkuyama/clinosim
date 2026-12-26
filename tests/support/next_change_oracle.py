"""Oracle for the next-change dates (Issue #5183): recompute everything at a series of end dates and compare.

One saved run is resumed from end date to end date, so each step is exactly what a daily run does. At every end the
whole output is written (CIF, narratives, FHIR R4, CSV) and split by patient. A patient whose output differs from the
previous end although none of its records is new or modified must have had a next change date on or before the later
end; anything else is a miss, reported with the file or resource and the field.

"Modified" is decided on the records as the forward loop left them, before the output view: the CIF content of a
record (``cif_record_dict``) is compared between the two ends.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from clinosim.modules.output.cif_writer import _CIFEncoder, cif_record_dict
from clinosim.modules.output.fhir_r4.demographics.patient import resolve_patient_id
from clinosim.next_change import collecting
from clinosim.simulator.cli_simulate import _write_outputs
from clinosim.simulator.engine import finish_run, resume_forward, simulate_forward
from clinosim.simulator.state.engine_state import restore_forward_result, save_engine_state
from clinosim.simulator.state.ledger import resource_hash
from clinosim.types.config import SimulatorConfig

_PATIENT_REF = re.compile(r'"Patient/([^"/]+)"')
#: Patient key of the output no single patient owns (organizations, practitioners, locations).
SHARED = ""

Item = tuple[str, ...]  # ("fhir", type, id) / ("cif", record key) / ("note", encounter, file) / ("csv", table, key)


@dataclass
class Day:
    """One end date: the raw records and the output, per patient, and the next change dates reported."""

    end: date
    raw: dict[str, dict[str, str]]
    out: dict[str, dict[Item, str]]
    next_change: dict[str, date]


@dataclass
class Miss:
    """An output item of a patient that changed with no new or modified record and no next change date due."""

    patient_id: str
    previous_end: date
    end: date
    reported: date | None
    item: Item
    detail: str

    def __str__(self) -> str:
        return (
            f"{self.patient_id} {self.previous_end} -> {self.end} (next change {self.reported}): "
            f"{' '.join(self.item)}: {self.detail}"
        )


@dataclass
class Result:
    """What a series found."""

    misses: list[Miss] = field(default_factory=list)
    #: fields of earlier records that differ between two ends: the places that modify a record that is not new.
    record_mutations: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    #: the same for patients that got no new record, the case a recompute of affected patients must mark itself.
    mutations_without_new_record: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    changed: int = 0  # patients whose output changed without a new or modified record, over all pairs
    due: int = 0  # patients with a next change date on or before the later end, over all pairs
    patients: int = 0  # patients compared, over all pairs


def _raw_records(records: list[Any]) -> dict[str, dict[str, str]]:
    raw: dict[str, dict[str, str]] = defaultdict(dict)
    for index, record in enumerate(records):
        pid = record.patient.patient_id
        key = record.encounters[0].encounter_id if record.encounters else f"{pid}-{index:04d}"
        raw[pid][key] = json.dumps(cif_record_dict(record), cls=_CIFEncoder, sort_keys=True, ensure_ascii=False)
    return dict(raw)


def _split_output(out: Path, raw: dict[str, dict[str, str]]) -> dict[str, dict[Item, str]]:
    """The output under ``out`` as {patient: {item: canonical text}}."""
    split: dict[str, dict[Item, str]] = defaultdict(dict)
    owner = {key: pid for pid, records in raw.items() for key in records}
    encounter_owner: dict[str, str] = {}
    for path in sorted((out / "cif" / "structural" / "patients").glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        pid = record["patient"]["patient_id"]
        owner[path.stem] = pid
        split[pid][("cif", path.stem)] = json.dumps(record, sort_keys=True, ensure_ascii=False)
        for holder in (*record.get("encounters", []), *record.get("documents", [])):
            encounter_owner[holder.get("encounter_id", "")] = pid
    fhir_owner = {resolve_patient_id(pid): pid for pid in {*owner.values(), *raw}}
    documents = out / "cif" / "narratives" / "template" / "documents"
    for path in sorted(documents.rglob("*.json")):
        enc = path.relative_to(documents).parts[0]
        split[encounter_owner.get(enc, SHARED)][("note", enc, path.name)] = path.read_text(encoding="utf-8")
    for path in sorted((out / "fhir_r4").glob("*.ndjson")):
        with open(path, encoding="utf-8") as f:
            for line in f:
                resource = json.loads(line)
                if resource["resourceType"] == "Patient":
                    pid = resource["id"]
                else:
                    found = _PATIENT_REF.search(line)
                    pid = found.group(1) if found else SHARED
                split[fhir_owner.get(pid, pid)][("fhir", resource["resourceType"], resource["id"])] = line
    for path in sorted((out / "csv").glob("*.csv")):
        rows: dict[tuple[str, str], list[str]] = defaultdict(list)
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                key = row.get("record_id") or row.get("patient_id") or ""
                pid = owner.get(key, row.get("patient_id") or SHARED)
                rows[(pid, key)].append(json.dumps(row, sort_keys=True, ensure_ascii=False))
        for (pid, key), texts in rows.items():
            split[pid][("csv", path.stem, key)] = "\n".join(sorted(texts))
    return dict(split)


def _same(item: Item, a: str, b: str) -> bool:
    if a == b:
        return True
    if item[0] != "fhir":
        return False
    return resource_hash(json.loads(a)) == resource_hash(json.loads(b))


def _field_paths(a: Any, b: Any, path: str = "") -> list[str]:
    """The paths at which two JSON values differ (list positions written as ``[]``)."""
    if a == b:
        return []
    if isinstance(a, dict) and isinstance(b, dict):
        out: list[str] = []
        for key in sorted(a.keys() | b.keys()):
            out += _field_paths(a.get(key), b.get(key), f"{path}.{key}" if path else str(key))
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [p for x, y in zip(a, b) for p in _field_paths(x, y, path + "[]")]
    return [path or "(value)"]


def _describe(before: str | None, after: str | None) -> str:
    if before is None:
        return "appears"
    if after is None:
        return "disappears"
    try:
        x, y = json.loads(before), json.loads(after)
    except json.JSONDecodeError:
        x, y = before.split("\n"), after.split("\n")
    paths = sorted(set(_field_paths(x, y)))[:4]
    values = []
    for p in paths:
        values.append(f"{p}: {_value(x, p)} => {_value(y, p)}")
    return "; ".join(values)


def _value(obj: Any, path: str) -> str:
    for part in path.replace("[]", "").split("."):
        while isinstance(obj, list):
            obj = obj[0] if len(obj) == 1 else obj
            if isinstance(obj, list):
                break
        obj = obj.get(part) if isinstance(obj, dict) else obj
    return json.dumps(obj, ensure_ascii=False)[:120]


def _compare(previous: Day, day: Day, result: Result) -> None:
    for pid in sorted(previous.out.keys() | day.out.keys()):
        if pid == SHARED:
            continue  # never deleted or resent per patient: the export of a subset handles shared resources itself
        result.patients += 1
        before_raw, after_raw = previous.raw.get(pid, {}), day.raw.get(pid, {})
        reported = previous.next_change.get(pid)
        due = reported is not None and reported <= day.end
        result.due += due
        if before_raw != after_raw:
            no_new = not after_raw.keys() - before_raw.keys()
            for key in before_raw.keys() & after_raw.keys():
                for p in set(_field_paths(json.loads(before_raw[key]), json.loads(after_raw[key]))):
                    result.record_mutations[p] += 1
                    if no_new:
                        result.mutations_without_new_record[p] += 1
            continue
        before, after = previous.out.get(pid, {}), day.out.get(pid, {})
        differing = [
            i
            for i in sorted(before.keys() | after.keys())
            if i not in before or i not in after or not _same(i, before[i], after[i])
        ]
        if not differing:
            continue
        result.changed += 1
        if not due:
            for item in differing:
                result.misses.append(
                    Miss(pid, previous.end, day.end, reported, item, _describe(before.get(item), after.get(item)))
                )


def run_series(
    country: str,
    population: int,
    start: date,
    ends: list[date],
    workdir: Path,
    *,
    modules: dict[str, bool] | None = None,
    seed: int = 42,
    quiet: bool = True,
) -> Result:
    """Run to ``ends[0]``, resume to each later end in turn and compare each end with the one before."""
    formats = ["fhir-r4", "csv"]
    result = Result()
    previous: Day | None = None
    state = workdir / "state"
    for end in ends:
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink) if quiet else contextlib.nullcontext():
            if previous is None:
                forward = simulate_forward(
                    SimulatorConfig(
                        catchment_population=population,
                        time_range=(start.isoformat(), end.isoformat()),
                        random_seed=seed,
                        country=country,
                        snapshot_date=end.isoformat(),
                        jp_insurance_numbers=country == "JP",
                        modules=modules or {},
                    )
                )
            else:
                forward = restore_forward_result(state, end=end)
                resume_forward(forward, previous.end + timedelta(days=1))
            raw = _raw_records(forward.ctx.patient_records)
            shutil.rmtree(state, ignore_errors=True)
            save_engine_state(forward, state, formats=formats)
            out = workdir / "out"
            shutil.rmtree(out, ignore_errors=True)
            with collecting(end) as changes:
                dataset = finish_run(forward)
                _write_outputs(
                    dataset,
                    output=str(out),
                    formats=formats,
                    country=country,
                    seed=seed,
                    config=None,
                    decision_arg=None,
                )
            day = Day(end, raw, _split_output(out, raw), dict(changes.dates))
        if previous is not None:
            _compare(previous, day, result)
        previous = day
    shutil.rmtree(workdir / "out", ignore_errors=True)
    shutil.rmtree(state, ignore_errors=True)
    return result


def report(result: Result, limit: int = 40) -> str:
    """The misses grouped by kind of output and field, then examples."""
    groups: dict[str, int] = defaultdict(int)
    example: dict[str, Miss] = {}
    for miss in result.misses:
        kind = miss.item[0] + " " + (miss.item[1] if miss.item[0] in ("fhir", "csv") else "")
        fields = re.sub(r": .*?(; |$)", r"\1", miss.detail)
        key = f"{kind}: {fields}"
        groups[key] += 1
        example.setdefault(key, miss)
    lines = [
        f"patients compared {result.patients}, due {result.due}, changed without a record {result.changed}, "
        f"misses {len(result.misses)}"
    ]
    for key, count in sorted(groups.items(), key=lambda kv: -kv[1])[:limit]:
        lines.append(f"  {count} x {key}\n      e.g. {example[key]}")
    return "\n".join(lines)
