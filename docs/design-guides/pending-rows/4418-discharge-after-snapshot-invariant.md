---
target: docs/design-guides/encounter-lifecycle-and-export-spec.md
section: "## 6. Record invariants"
section_ja: "## 6. レコード不変条件"
kind: row
table: 1
---

## en

| No encounter of a record is completed after the snapshot day (Issue #4418, AD-32): a stay that would end later is open at it, with no discharge. The invariant `encounter.discharge_after_snapshot` flags an encounter whose discharge (CIF `discharge_datetime`, FHIR `Encounter.period.end`) is after the end of the snapshot day, whatever the items of the encounter (they pass `window.after_end`, and `window.after_snapshot` applies only to an open encounter); the end-of-day bound is the one `result.after_snapshot` uses (`snapshot_end`). | `tests/invariants/temporal.py::discharge_after_snapshot_violations` | `tests/unit/invariants/test_discharge_after_snapshot_4418.py` |

## ja

| レコードのどの受診も、スナップショット日より後に完了しない (Issue #4418, AD-32)。それより後に終わる滞在はその時点で継続中であり、退院は持たない。不変条件 `encounter.discharge_after_snapshot` は、退院 (CIF の `discharge_datetime`、FHIR の `Encounter.period.end`) がスナップショット日の終わりより後の受診を、その受診の項目に関わらず検出する (項目は `window.after_end` を通り、`window.after_snapshot` は継続中の受診にしか効かない)。日の終わりの境界は `result.after_snapshot` と同じもの (`snapshot_end`) である。 | `tests/invariants/temporal.py::discharge_after_snapshot_violations` | `tests/unit/invariants/test_discharge_after_snapshot_4418.py` |
