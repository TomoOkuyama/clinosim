---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 6. Discharge and home medications"
section_ja: "## 6. 退院処方と在宅薬"
kind: row
---

## en

| The discharge prescription reads the stay's intracranial-bleed hold, also one that held no order (Issue #4457): the daily loop passes it (`DailyLoopResult.bleed_hold`) to `complication_discharge_effects(bleed_hold=)`, whose treatment handler puts it on the value (`ComplicationDischargeEffects.bleed_hold`). While `classes_held_for_stay` names classes, the stroke plan prescribes no antithrombotic (as after a held one, Issue #4294) and every home medication of such a class is left off and logged under `DISCHARGE_BLEED_WITHHOLD_RULE` with the hold's reason (`intracranial_hemorrhage_during_stay`), as the home drug a marker held (Issue #4337), even when no order of the stay gave it. A complication's anticoagulant the hold blocked was never ordered, so none is continued. Draws nothing. | `simulator/discharge_rx.py` (`_hold_bleed_antithrombotics`, `_add_continue_at_discharge`); `modules/clinical_course/complication_handlers/__init__.py::complication_discharge_effects`; `modules/clinical_course/complication_handlers/treatment.py::_discharge_effects`; `simulator/inpatient.py::_finalize_discharge`; type `types/complication_discharge.py` (`bleed_hold`) | `tests/unit/simulator/test_bleed_hold_blocks_later_anticoagulant_4457.py`, `tests/integration/test_stroke_bleed_blocks_anticoagulant_4457.py` |

## ja

| 退院処方は入院の頭蓋内出血による保留を読む。オーダーを保留しなかったものも含む (Issue #4457)。日次ループはそれを `complication_discharge_effects(bleed_hold=)` に渡し (`DailyLoopResult.bleed_hold`)、その治療ハンドラーが値に載せる (`ComplicationDischargeEffects.bleed_hold`)。`classes_held_for_stay` が薬効分類を返す間、脳卒中の計画は抗血栓薬を処方せず (保留した薬があるときと同じ、Issue #4294)、そのような分類の在宅薬はすべて外し、保留の理由 (`intracranial_hemorrhage_during_stay`) で `DISCHARGE_BLEED_WITHHOLD_RULE` として記録する。マーカーが保留した在宅薬 (Issue #4337) と同じであり、入院中にどのオーダーも投与しなかった薬にも適用する。保留によって止められた合併症の抗凝固薬はオーダーされていないので継続しない。乱数は引かない。 | `simulator/discharge_rx.py` (`_hold_bleed_antithrombotics`、`_add_continue_at_discharge`)、`modules/clinical_course/complication_handlers/__init__.py::complication_discharge_effects`、`modules/clinical_course/complication_handlers/treatment.py::_discharge_effects`、`simulator/inpatient.py::_finalize_discharge`、型 `types/complication_discharge.py` (`bleed_hold`) | `tests/unit/simulator/test_bleed_hold_blocks_later_anticoagulant_4457.py`、`tests/integration/test_stroke_bleed_blocks_anticoagulant_4457.py` |
