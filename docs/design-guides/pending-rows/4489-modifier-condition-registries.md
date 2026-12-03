---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 2. Reference data, configuration and age bands"
section_ja: "## 2. 参照データ・設定・年齢帯"
kind: row
---

## en

| `clinosim/modules/clinical_course/modifier_conditions.py` `SEVERITY_MODIFIER_PREDICATES` / `ARCHETYPE_MODIFIER_PREDICATES` / `PERSON_CONDITIONS` / `evaluate_person_condition(condition, person)` | The severity-modifier and archetype-modifier condition vocabularies of the disease protocols on the named-predicate registry: the patient-level names (age thresholds, BMI, smoking, comorbidity count, patient value sets) are one table shared by the severity modifiers, the archetype modifiers and the complication risk factors; the scenario names that cannot be evaluated yet and comparisons on unmodelled variables are `planned`; an unknown name fails at load naming the file and `severity.modifiers[i].condition` or `archetype_modifiers[i].condition`. `disease.severity.evaluate_condition` delegates here (Issue #4489). |

## ja

| `clinosim/modules/clinical_course/modifier_conditions.py` `SEVERITY_MODIFIER_PREDICATES` / `ARCHETYPE_MODIFIER_PREDICATES` / `PERSON_CONDITIONS` / `evaluate_person_condition(condition, person)` | disease プロトコルの severity modifier と archetype modifier の条件語彙を名前付き述語レジストリに載せたもの。患者レベルの名前 (年齢閾値・BMI・喫煙・併存疾患数・患者 value set) は severity modifier・archetype modifier・合併症 risk factor が共有する 1 つの表。まだ評価できないシナリオ名と未モデル化変数の比較式は `planned`。未知の名前はファイルと `severity.modifiers[i].condition` または `archetype_modifiers[i].condition` を示してロード時に失敗する。`disease.severity.evaluate_condition` はここに委譲する (Issue #4489)。 |
