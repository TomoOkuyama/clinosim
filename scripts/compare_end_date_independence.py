"""Compare two CIF cohorts generated with the same options, before and after the end-date independence change.

Usage: ``python scripts/compare_end_date_independence.py OLD_COHORT NEW_COHORT [--end YYYY-MM-DD]``

Reads ``cif/structural/patients`` of both cohort directories, pairs the records by file name (one file is one
encounter) and counts the records that differ by class. A record that differs in several classes counts once, under
the first class of this list that matches; ``also`` counts every record that shows the class at all:

1. open-at-end stay changed: on a stay open at the end date (either side), an encounter's status, discharge,
   disposition or discharging physician, the discharge prescription or the hospital course differs;
2. item after the end day removed: a dated list (orders, vital signs, administrations, procedures, ...) lost items,
   every one dated after the end day, and gained none;
3. result withheld: an order differs only in its result and status, and the new order holds no result where the old
   one held one;
4. death date changed: the death fields of the patient or the record differ;
5. newborn name: the patient's name differs;
6. record only in old; 7. record only in new;
8. other: any difference no class above explains, including a stay-level change on a closed stay, an order field
   other than result and status, and items removed that are dated by the end day or added. It is also counted
   independently of the first-match order ("records with any unexplained field"), split into the open stay itself,
   another record of a patient with an open stay, and neither.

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


def _only_in_one(old: list[Any], new: list[Any]) -> tuple[list[Any], list[Any]]:
    """The items present only in ``old`` and only in ``new`` (compared as sorted JSON)."""
    ko = Counter(json.dumps(x, sort_keys=True) for x in old)
    kn = Counter(json.dumps(x, sort_keys=True) for x in new)
    return [json.loads(k) for k in (ko - kn).elements()], [json.loads(k) for k in (kn - ko).elements()]


def classify(old: dict[str, Any], new: dict[str, Any], end: str) -> tuple[set[str], list[str], list[str]]:
    """The classes in which two records differ, the paths no class explains, and removed items dated by the end day.

    Every top-level field and every encounter field is taken into account by one class, and only when the
    class's own condition holds: a stay-level change counts as "open-at-end" only for a stay open at the end date
    (either side), an order change as "result withheld" only when every changed order field is ``result`` or
    ``status``, a length difference of a dated list as "item removed" only when the items exist only in the old
    record and every one is dated after the end day. What no class takes is listed in the second element (an
    unexplained path, which makes the record "other"). The third lists the one-sided items dated by the end day
    (``list:date``), which are never a cut at the end day.
    """
    found: set[str] = set()
    unexplained: list[str] = []
    early: list[str] = []
    seen = set(old) | set(new)
    open_stay = _is_open(old, end) or _is_open(new, end)

    def stay_level(path: str) -> None:
        """A stay-level difference: the open-stay class on an open stay, else unexplained."""
        if open_stay:
            found.add(CLASSES[0])
        else:
            unexplained.append(path)

    old_enc, new_enc = old.get("encounters", []), new.get("encounters", [])
    if len(old_enc) != len(new_enc):
        unexplained.append("encounters (count)")
    for eo, en in zip(old_enc, new_enc):
        for key in set(eo) | set(en):
            if _differs(eo.get(key), en.get(key)):
                if key in ENCOUNTER_FIELDS:
                    stay_level(f"encounters[].{key}")
                else:
                    unexplained.append(f"encounters[].{key}")
    seen.discard("encounters")

    seen.discard("discharge_prescription")
    if _differs(old.get("discharge_prescription"), new.get("discharge_prescription")):
        stay_level("discharge_prescription")
    for key in COURSE_FIELDS:
        seen.discard(key)
        if _differs(old.get(key), new.get(key)):
            stay_level(key)

    old_orders, new_orders = old.get("orders", []), new.get("orders", [])
    withheld = False
    if len(old_orders) == len(new_orders):
        for oo, no in zip(old_orders, new_orders):
            changed = {k for k in set(oo) | set(no) if _differs(oo.get(k), no.get(k))}
            if (
                changed
                and changed <= {"result", "status"}
                and oo.get("result") is not None
                and no.get("result") is None
            ):
                withheld = True
            elif changed:
                unexplained.append("orders[]." + ",".join(sorted(changed - {"status"}) or ["status"]))
        if withheld:
            found.add(CLASSES[2])
    seen.discard("orders")
    for key in DATED_LISTS:
        seen.discard(key)
        lo, ln = (old_orders, new_orders) if key == "orders" else (old.get(key, []), new.get(key, []))
        if not _differs(lo, ln) or (key == "orders" and len(lo) == len(ln)):
            continue
        only_old, only_new = _only_in_one(lo, ln)
        if key == "lab_results" and withheld and only_old and not only_new:
            found.add(CLASSES[2])  # a lab result is the result of an order: withheld together
            continue
        early += [f"{key}:{d}" for i in only_old + only_new if (d := _first_date(i)) and d <= end]
        after = all(_first_date(i) > end for i in only_old)
        if only_old and not only_new and after:
            found.add(CLASSES[1])
        else:
            unexplained.append(f"{key} (items by the end day or added)" if (only_new or not after) else key)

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


def _person_of(file_name: str) -> str:
    """The person id (``POP-000123``) a record file name starts with after ``ENC-``."""
    match = re.match(r"ENC-(POP-\d+)", file_name)
    return match.group(1) if match else file_name


def _patients(cohort: Path) -> dict[str, Path]:
    """The record files of a cohort by file name."""
    folder = cohort / "cif" / "structural" / "patients"
    return {p.name: p for p in sorted(folder.glob("*.json"))}


def _open_stays(files: dict[str, Path], end: str) -> tuple[set[str], set[str]]:
    """The file names of the records that are a stay open at the end date, and the patient ids that have one."""
    stays: set[str] = set()
    patients: set[str] = set()
    for name, path in files.items():
        rec = _load(path)
        if _is_open(rec, end):
            stays.add(name)
            patients.add(str(rec.get("patient", {}).get("patient_id", "")))
    return stays, patients


def compare(old_cohort: Path, new_cohort: Path, end: str) -> int:
    """Print the counts per class and the examples; return the number of differing records."""
    old, new = _patients(old_cohort), _patients(new_cohort)
    open_old, pats_old = _open_stays(old, end)
    open_new, pats_new = _open_stays(new, end)
    open_names, open_patients = open_old | open_new, pats_old | pats_new
    first: Counter[str] = Counter()
    also: Counter[str] = Counter()
    examples: dict[str, list[str]] = {c: [] for c in CLASSES}
    other_fields: Counter[str] = Counter()
    other_examples: list[tuple[str, list[str]]] = []
    early_removed: list[str] = []
    early_by_where: Counter[str] = Counter()
    unexplained_where: Counter[str] = Counter()
    unexplained_total = 0
    same = 0
    moved_patients: set[str] = set()
    unexplained_patients: dict[str, str] = {}
    for name in sorted(set(old) | set(new)):
        unexplained: list[str] = []
        if name not in new:
            classes = {CLASSES[5]}
        elif name not in old:
            classes = {CLASSES[6]}
        else:
            rec_old, rec_new = _load(old[name]), _load(new[name])
            classes, unexplained, early = classify(rec_old, rec_new, end)
            early_removed += [f"{name}: {e}" for e in early]
            where = "open stay" if name in open_names else "patient with an open stay"
            if name not in open_names and str(rec_new.get("patient", {}).get("patient_id", "")) not in open_patients:
                where = "neither"
            early_by_where.update(f"{where}: {e.split(':')[0]}" for e in early)
            if unexplained:
                unexplained_total += 1
                unexplained_where[where] += 1
                unexplained_patients[name] = _person_of(name)
        if not classes:
            same += 1
            continue
        if classes & {CLASSES[3], CLASSES[5], CLASSES[6]}:
            moved_patients.add(_person_of(name))
        for c in classes:
            also[c] += 1
        top = next(c for c in CLASSES if c in classes)
        first[top] += 1
        stem = name.removesuffix(".json")
        if len(examples[top]) < 3:
            examples[top].append(stem)
        if unexplained:
            other_fields.update(unexplained)
            if len(other_examples) < 30:
                other_examples.append((stem, unexplained))
    total = len(set(old) | set(new))
    print(f"end date {end}")
    print(f"records: {total} (old {len(old)}, new {len(new)}), identical {same}, differing {total - same}")
    print("class: counted once under the first matching class (also = records showing the class at all)")
    for c in CLASSES:
        print(f"{c}: {first[c]} (also {also[c]}) examples: {', '.join(examples[c]) or '-'}")
    print(
        f"records with any unexplained field (independent of the first-match count): {unexplained_total} "
        + "("
        + ", ".join(f"{k} {v}" for k, v in sorted(unexplained_where.items()))
        + ")"
    )
    linked = sum(1 for person in unexplained_patients.values() if person in moved_patients)
    print(
        f"of those, records of a patient who also has a death date change or a record only on one side: {linked} "
        f"(not linked: {unexplained_total - linked})"
    )
    if other_fields:
        print("unexplained fields (records): " + ", ".join(f"{k}={v}" for k, v in other_fields.most_common()))
        for stem, fields in other_examples:
            print(f"unexplained example {stem}: {', '.join(fields)}")
    print(f"one-sided items dated by the end day: {len(early_removed)}")
    for k, v in sorted(early_by_where.items()):
        print(f"  {k} = {v}")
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
