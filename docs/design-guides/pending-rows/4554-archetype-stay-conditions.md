---
target: docs/design-guides/condition-vocabulary-spec.md
section: "## 3. Rules"
section_ja: "## 3. 規則"
kind: row
---

## en

| An archetype-modifier name the patient record decides at admission (`modifier_conditions.ARCHETYPE_STAY_KINDS`: `home_medication`, `anticoagulant_use` = a home direct oral anticoagulant or vitamin K antagonist; `history` and `stay_count`, Issue #4641) is centred on its share: `select_archetype` subtracts `share * delta` from each archetype the modifier names for every patient and adds `delta` for the patients it holds for, with `share` the measured share of the disease's admitted patients (`reference_data/archetype_modifier_prevalence.yaml`, per disease), so the archetype mix of the disease is the authored one. No random number is added. | `clinosim/modules/clinical_course/engine.py::_apply_archetype_modifiers`, `modifier_conditions.py::archetype_modifier_prevalence` | `tests/unit/modules/clinical_course/test_archetype_stay_conditions_4554.py` |

## ja

| 入院時に患者記録で決まるアーキタイプ修飾因子の名前 (`modifier_conditions.ARCHETYPE_STAY_KINDS`: `home_medication` は `anticoagulant_use` = 持参の直接経口抗凝固薬またはビタミン K 拮抗薬、`history` と `stay_count` は Issue #4641) は、その割合を中心に補正する。`select_archetype` は修飾因子が挙げる各アーキタイプから、全患者について `share * delta` を引き、該当する患者に `delta` を足す。`share` は疾患の入院患者での測定割合 (`reference_data/archetype_modifier_prevalence.yaml`、疾患ごと) で、疾患のアーキタイプ構成は記述どおりに保たれる。乱数は増えない。 | `clinosim/modules/clinical_course/engine.py::_apply_archetype_modifiers`、`modifier_conditions.py::archetype_modifier_prevalence` | `tests/unit/modules/clinical_course/test_archetype_stay_conditions_4554.py` |
