---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 2. Reference data, configuration and age bands"
section_ja: "## 2. 参照データ・設定・年齢帯"
kind: row
---

## en

| `clinosim/modules/clinical_course/predicates.py` `NAMED_CONDITIONS` / `NamedCondition(name, owner, kind, used_in)` / `named_conditions(used_in)` / `DEVICE_PLACEMENT` / `ROS_CONTRADICTION` | The condition names of the vocabularies evaluated by the module that owns their inputs (the device placement criteria of `devices.yaml`, the `contradicted_by` rules of `hpi_pertinent_negatives.yaml`) in the named-predicate registry, with their owner, kind and the file/key that may write them; the load checks of `device` (`INDICATION_TOKENS`) and `document` read their allowed names here. The rules of every condition vocabulary are `docs/design-guides/condition-vocabulary-spec.md` (Issue #4490). |

## ja

| `clinosim/modules/clinical_course/predicates.py` `NAMED_CONDITIONS` / `NamedCondition(name, owner, kind, used_in)` / `named_conditions(used_in)` / `DEVICE_PLACEMENT` / `ROS_CONTRADICTION` | 入力を持つモジュールが評価する語彙 (`devices.yaml` のデバイス留置条件、`hpi_pertinent_negatives.yaml` の `contradicted_by` 規則) の条件名を、所有者・種類・その名前を書けるファイルとキーとともに名前付き述語レジストリに載せたもの。`device` (`INDICATION_TOKENS`) と `document` の読み込み時の検査は、許可する名前をここから読む。すべての条件語彙の規則は `docs/design-guides/condition-vocabulary-spec.ja.md` (Issue #4490)。 |
