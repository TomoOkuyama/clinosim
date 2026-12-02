---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| The complication an archetype day's `complication_treatment` treats is recorded as that complication, so the treatment has its indication in the record (Issue #4400): before the complication handlers run, the daily loop records it with the onset day and the noon-of-day onset through `_record_complication`, the one writer it shares with a complication the protocol draws (`_apply_complications`), so both write the same `build_complication(..., source="daily_loop")` entry and the stay gets the dated working diagnosis (`complication_diagnoses`: I26 for a pulmonary embolism), the FHIR Condition with `Encounter.diagnosis` and the narrative mention of a drawn complication of that name (counted `archetype.complication_treatment.recorded`). A complication the stay already has (active or on its record) is not recorded again (`archetype.complication_treatment.already_recorded`); when the protocol's own draw of a complication the course already recorded fires later (the fracture's embolism as a cascade of a deep vein thrombosis), it is not recorded, treated or applied again (`complication.already_recorded_by_course`). Recording does not touch the active set the protocol's draws read, so the draws of the stay are unchanged; nothing is drawn. | `simulator/daily_loop.py::_record_complication`, `_has_complication`, `_start_archetype_treatments`, `_apply_complications` | `tests/unit/simulator/test_archetype_complication_recorded_4400.py`; corpus scenario `760_archetype_pe_complication_treatment` |

## ja

| archetype の日の `complication_treatment` が治療する合併症は、その合併症として記録し、治療の適応が記録に残るようにする (Issue #4400)。合併症ハンドラを実行する前に、日次ループは発症日とその日の正午の発症時刻でこれを `_record_complication` で記録する。これはプロトコルが引いた合併症 (`_apply_complications`) と共通の唯一の書き手なので、両者は同じ `build_complication(..., source="daily_loop")` の項目を書き、入院には引かれた同名の合併症と同じく日付つきの作業診断 (`complication_diagnoses`。肺塞栓症では I26)、`Encounter.diagnosis` つきの FHIR Condition、文書での言及が付く (`archetype.complication_treatment.recorded` で数える)。入院がすでに持つ合併症 (活動中または記録済み) は再び記録しない (`archetype.complication_treatment.already_recorded`)。経過がすでに記録した合併症をプロトコル自身の抽選が後で引いたとき (深部静脈血栓症の続発としての骨折の肺塞栓症) は、再び記録も治療も状態への反映もしない (`complication.already_recorded_by_course`)。記録はプロトコルの抽選が読む活動中の集合に触れないので、入院の乱数の引きは変わらない。乱数は引かない。 | `simulator/daily_loop.py::_record_complication`、`_has_complication`、`_start_archetype_treatments`、`_apply_complications` | `tests/unit/simulator/test_archetype_complication_recorded_4400.py`;コーパスのシナリオ `760_archetype_pe_complication_treatment` |
