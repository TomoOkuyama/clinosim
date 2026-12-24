"""Compare two CIF cohorts generated with the same options, before and after the end-date independence change.

Usage: ``python scripts/compare_end_date_independence.py OLD_COHORT NEW_COHORT [--end YYYY-MM-DD]``

Reads ``cif/structural/patients`` of both cohort directories, pairs the records by file name (one file is one
encounter) and counts the records that differ by class. A record that differs in several classes counts once, under
the first class of this list that matches; ``also`` counts every record that shows the class at all:

1. open-at-end stay changed: an encounter's status, discharge, disposition, discharging physician or discharge
   prescription differs, or a stay open at the end date (either side) differs in its hospital course;
2. item after the end day removed: a dated list (orders, vital signs, administrations, procedures, ...) differs in
   length;
3. result withheld: an order's result or status differs (a result reported after the end day);
4. death date changed: the death fields of the patient or the record differ;
5. newborn name: the patient's name differs;
6. record only in old; 7. record only in new;
8. other: any other difference; every example prints the fields that differ.

The script prints three example encounter ids per class, so a class can be inspected by hand.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

CLASSES = [
    "open-at-end stay changed",
    "item after the end day removed",
    "result withheld",
    "death date changed",
    "newborn name",
    "record only in old",
    "record only in new",
    "other",
]

ENCOUNTER_FIELDS = ("status", "discharge_datetime", "discharge_disposition", "discharging_physician_id")
COURSE_FIELDS = (
    "complications_occurred",
    "clinical_diagnosis",
    "physiological_states",
    "icu_transferred",
    "icu_transferred_day",
    "icu_discharge_day",
)
DATED_LISTS = (
    "orders",
    "vital_signs",
    "lab_results",
    "procedures",
    "rehab_sessions",
    "documents",
    "medication_administrations",
    "intake_output_records",
    "adl_assessments",
    "nursing_risk_assessments",
    "microbiology",
    "immunizations",
)
DEATH_RECORD_FIELDS = ("deceased", "death_day")
DEATH_PROFILE_FIELDS = ("date_of_death", "death_datetime")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _load(path: Path) -> dict[str, Any]:
    """The JSON record in ``path``."""
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _is_open(rec: dict[str, Any], end: str) -> bool:
    """Whether any encounter of ``rec`` has no discharge, or one after the end day."""
    for enc in rec.get("encounters", []):
        discharge = enc.get("discharge_datetime")
        if not discharge or str(discharge)[:10] > end:
            return True
    return False


def _differs(a: Any, b: Any) -> bool:
    """Whether two JSON values differ."""
    return json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True)


def _first_date(item: Any) -> str:
    """The earliest date string among the top-level values of a dated item ('' when it has none)."""
    if not isinstance(item, dict):
        return ""
    dates = [v[:10] for v in item.values() if isinstance(v, str) and DATE.match(v)]
    return min(dates) if dates else ""


def _only_in_one(old: list[Any], new: list[Any]) -> list[Any]:
    """The items present on one side only (compared as sorted JSON)."""
    ko = Counter(json.dumps(x, sort_keys=True) for x in old)
    kn = Counter(json.dumps(x, sort_keys=True) for x in new)
    return [json.loads(k) for k in list((ko - kn).elements()) + list((kn - ko).elements())]


def classify(old: dict[str, Any], new: dict[str, Any], end: str) -> tuple[set[str], list[str], list[str]]:
    """The classes in which two records differ, the paths no class explains, and removed items dated by the end day.

    Every top-level field and every encounter field is taken into account by one class; what no class takes is
    listed in the second element. The third lists the items that exist on one side only and carry a date by the
    end day (a removal would then not be a cut at the end day).
    """
    found: set[str] = set()
    unexplained: list[str] = []
    early: list[str] = []
    seen = set(old) | set(new)
    open_stay = _is_open(old, end) or _is_open(new, end)

    old_enc, new_enc = old.get("encounters", []), new.get("encounters", [])
    if len(old_enc) != len(new_enc):
        found.add(CLASSES[0])
    for eo, en in zip(old_enc, new_enc):
        for key in set(eo) | set(en):
            if _differs(eo.get(key), en.get(key)):
                if key in ENCOUNTER_FIELDS:
                    found.add(CLASSES[0])
                else:
                    unexplained.append(f"encounters[].{key}")
    seen.discard("encounters")

    if _differs(old.get("discharge_prescription"), new.get("discharge_prescription")):
        found.add(CLASSES[0])
    seen.discard("discharge_prescription")
    for key in COURSE_FIELDS:
        seen.discard(key)
        if _differs(old.get(key), new.get(key)):
            if open_stay:
                found.add(CLASSES[0])
            else:
                unexplained.append(key)

    withheld = _differs(old.get("orders"), new.get("orders")) and len(old.get("orders", [])) == len(
        new.get("orders", [])
    )
    if withheld:
        found.add(CLASSES[2])
        for oo, no in zip(old["orders"], new["orders"]):
            changed = {k for k in set(oo) | set(no) if _differs(oo.get(k), no.get(k))}
            if not changed <= {"result", "status"}:
                unexplained.append("orders[]." + ",".join(sorted(changed - {"result", "status"})))
    seen.discard("orders")
    for key in DATED_LISTS:
        if key == "orders":
            continue
        seen.discard(key)
        lo, ln = old.get(key, []), new.get(key, [])
        if key == "lab_results" and withheld and _differs(lo, ln):
            found.add(CLASSES[2])  # a lab result is the result of an order: withheld together
        elif len(lo) != len(ln):
            found.add(CLASSES[1])
            early += [
                f"{key}:{_first_date(i)}" for i in _only_in_one(lo, ln) if _first_date(i) and _first_date(i) <= end
            ]
        elif _differs(lo, ln):
            unexplained.append(key)
    if len(old.get("orders", [])) != len(new.get("orders", [])):
        found.add(CLASSES[1])
        early += [
            f"orders:{_first_date(i)}"
            for i in _only_in_one(old.get("orders", []), new.get("orders", []))
            if _first_date(i) and _first_date(i) <= end
        ]

    po, pn = old.get("patient", {}), new.get("patient", {})
    for key in set(po) | set(pn):
        if _differs(po.get(key), pn.get(key)):
            if key in DEATH_PROFILE_FIELDS:
                found.add(CLASSES[3])
            elif key == "name":
                found.add(CLASSES[4])
            else:
                unexplained.append(f"patient.{key}")
    seen.discard("patient")
    for key in DEATH_RECORD_FIELDS:
        seen.discard(key)
        if _differs(old.get(key), new.get(key)):
            found.add(CLASSES[3])
    for key in sorted(seen):
        if _differs(old.get(key), new.get(key)):
            unexplained.append(key)
    if unexplained:
        found.add(CLASSES[7])
    return found, sorted(set(unexplained)), early


def _patients(cohort: Path) -> dict[str, Path]:
    """The record files of a cohort by file name."""
    folder = cohort / "cif" / "structural" / "patients"
    return {p.name: p for p in sorted(folder.glob("*.json"))}


def compare(old_cohort: Path, new_cohort: Path, end: str) -> int:
    """Print the counts per class and the examples; return the number of differing records."""
    old, new = _patients(old_cohort), _patients(new_cohort)
    first: Counter[str] = Counter()
    also: Counter[str] = Counter()
    examples: dict[str, list[str]] = {c: [] for c in CLASSES}
    other_fields: Counter[str] = Counter()
    other_examples: list[tuple[str, list[str]]] = []
    early_removed: list[str] = []
    same = 0
    for name in sorted(set(old) | set(new)):
        if name not in new:
            classes, unexplained = {CLASSES[5]}, []
        elif name not in old:
            classes, unexplained = {CLASSES[6]}, []
        else:
            classes, unexplained, early = classify(_load(old[name]), _load(new[name]), end)
            early_removed += [f"{name}: {e}" for e in early]
        if not classes:
            same += 1
            continue
        for c in classes:
            also[c] += 1
        top = next(c for c in CLASSES if c in classes)
        first[top] += 1
        stem = name.removesuffix(".json")
        if len(examples[top]) < 3:
            examples[top].append(stem)
        if CLASSES[7] in classes:
            other_fields.update(unexplained)
            if len(other_examples) < 30:
                other_examples.append((stem, unexplained))
    total = len(set(old) | set(new))
    print(f"records: {total} (old {len(old)}, new {len(new)}), identical {same}, differing {total - same}")
    print("class: counted once under the first matching class (also = records showing the class at all)")
    for c in CLASSES:
        print(f"{c}: {first[c]} (also {also[c]}) examples: {', '.join(examples[c]) or '-'}")
    if other_fields:
        print("other: fields that differ (records): " + ", ".join(f"{k}={v}" for k, v in other_fields.most_common()))
        for stem, fields in other_examples:
            print(f"other example {stem}: {', '.join(fields)}")
    print(f"removed items dated by the end day: {len(early_removed)}")
    for e in early_removed[:10]:
        print(f"  {e}")
    return total - same


def main(argv: list[str] | None = None) -> int:
    """Command line entry: compare two cohorts and print the classes."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old_cohort", type=Path)
    ap.add_argument("new_cohort", type=Path)
    ap.add_argument("--end", default="2025-12-31", help="end date of both runs (YYYY-MM-DD)")
    args = ap.parse_args(argv)
    compare(args.old_cohort, args.new_cohort, args.end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
