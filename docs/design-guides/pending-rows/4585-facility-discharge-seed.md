---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 1. Determinism and random draws"
section_ja: "## 1. 決定性と乱数"
kind: row
---

## en

| `clinosim/seeding.py` `facility_discharge_seed` | The per-encounter seed of the draw that sends a live discharge on to a nursing facility (`simulator/discharge_gate.py::sent_to_facility`); the stay's random stream is not read. |

## ja

| `clinosim/seeding.py` `facility_discharge_seed` | 生存退院を介護施設への退院に振り分ける抽選の入院ごとのシード (`simulator/discharge_gate.py::sent_to_facility`)。その入院の乱数列は読まない。 |
