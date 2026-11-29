<!-- README.md から抽出 (Issue #568 PR A2)。本ファイルの見出しが変更されたら README のポインタを更新。 -->

# モジュール依存グラフ

主要モジュール間の概念的なデータフロー図。実際の import グラフではない: 図は `clinosim/simulator/` がモジュールを呼び出す順序を示す。モジュール同士の import が多数ある実際のグラフは、下の [import グラフ](#import-グラフ) にある。

```mermaid
flowchart TD
    codes["codes<br/>(国際コードシステム)"]
    locale["locale<br/>(国別)"]
    output["output<br/>(FHIR / CIF / CSV)"]
    patient["patient activator"]
    encounter["encounter"]
    disease["disease (YAML)"]
    facility["facility (queue)"]
    population["population"]
    staff["staff"]
    healthcare["healthcare_system"]
    identity["identity<br/>(保険番号)"]

    subgraph loop["daily simulation loop"]
        cc["clinical_course"] --> phys["physiology"]
        phys --> obs["observation"]
        phys --> dx["diagnosis"]
        dx --> cc
        obs --> proc["procedure + MAR"]
        dx --> order["order"]
        order --> proc
    end

    codes --> |lookup | output
    locale --> output
    locale --> patient
    patient --> encounter
    encounter --> loop
    disease --> loop
    facility --> loop
    loop --> output
    population --> disease
    population --> facility
    population --> staff
    healthcare --> staff
    population --> identity
    identity --> output
```

`llm_service` と `validator` は cross-cutting (専用フェーズで使用)。
`identity` は既定で有効な enricher (AD-54。JP は `--no-jp-insurance` で
無効化でき、US は常に実行): enricher registry (AD-56) 経由
の post-population pass として走行、そのデータは `output` が FHIR
`Coverage` として emit。

詳細は各モジュールの `clinosim/modules/<module>/README.md` 参照。

## import グラフ

モジュールは、基盤パッケージと、README の `## 依存` 節 (英語版は `## Dependencies`) が名指しするモジュールの公開名を import してよい (設計規則: 層 1 は層 0 と宣言したモジュールを import する)。表は各モジュールが import する他のモジュールを、モジュールレベルの import と、関数内の import (遅延 import。循環 import の回避や YAML 読み込みの遅延に使う) に分けて示す。`clinosim/modules/` の import 文から `python -m tests.unit.module_edges --markdown` で生成した (境界 ratchet と同じ走査。`modules/_shared` と基盤パッケージは除く。`python -m tests.unit.module_edges --tree` は基盤パッケージとそれ以外の `clinosim` パッケージも加える)。`tests/unit/docs/test_module_dependencies_declared.py` は、モジュールが README (英語版・日本語版) に載っていないモジュールを import すると失敗するので、各 `## 依存` 節はこの表と一致し続ける。

| Module | Imports (module level) | Imports (in a function) |
|---|---|---|
| `allergy` | — | `population` |
| `antibiotic` | `hai`, `observation`, `order`, `renal` | — |
| `care_level` | — | — |
| `clinical_course` | `disease`, `order`, `physiology` | — |
| `code_status` | — | — |
| `critical_care` | `physiology` | — |
| `device` | — | `critical_care` |
| `diagnosis` | — | `observation` |
| `disease` | — | `clinical_course`, `order`, `physiology` |
| `document` | `clinical_course`, `disease`, `drug_safety`, `encounter`, `llm_service`, `metabolic`, `observation`, `order`, `output`, `population`, `triage` | `health_checkup`, `imaging`, `immunization`, `longitudinal`, `newborn`, `nursing`, `pediatric`, `renal` |
| `drug_safety` | `observation`, `order` | `allergy`, `disease`, `renal` |
| `encounter` | — | `observation`, `population` |
| `facility` | — | — |
| `family_history` | — | — |
| `hai` | `antibiotic`, `observation`, `physiology` | `device` |
| `health_checkup` | `document`, `observation`, `physiology` | `order`, `patient`, `population` |
| `healthcare_system` | — | — |
| `identity` | — | — |
| `imaging` | `output` | `disease`, `document` |
| `immunization` | `pediatric` | `document`, `encounter`, `observation`, `physiology`, `population`, `staff` |
| `llm_service` | — | — |
| `longitudinal` | — | `drug_safety`, `observation`, `patient`, `physiology`, `population` |
| `metabolic` | `longitudinal`, `order`, `population` | `drug_safety` |
| `monitoring` | `observation` | `physiology` |
| `newborn` | — | `order`, `output` |
| `nursing` | — | `staff` |
| `observation` | `disease`, `order`, `physiology` | `clinical_course` |
| `order` | `facility`, `imaging`, `observation`, `output` | `disease`, `drug_safety`, `population`, `staff` |
| `output` | `allergy`, `clinical_course`, `code_status`, `diagnosis`, `disease`, `document`, `identity`, `imaging`, `immunization`, `newborn`, `observation`, `order`, `pediatric`, `population`, `resuscitation`, `sdoh`, `staff`, `triage` | `encounter` |
| `patient` | `population` | `drug_safety`, `longitudinal`, `observation` |
| `pediatric` | — | `immunization`, `physiology`, `population` |
| `physiology` | `observation` | `longitudinal` |
| `population` | `allergy`, `disease`, `immunization` | `encounter`, `identity`, `longitudinal`, `pediatric` |
| `procedure` | `disease`, `encounter` | `document`, `imaging` |
| `prophylaxis` | `observation` | `drug_safety`, `order`, `population`, `renal` |
| `renal` | — | `drug_safety`, `population` |
| `resuscitation` | — | `code_status`, `order` |
| `sdoh` | — | — |
| `staff` | — | — |
| `triage` | `observation`, `physiology` | `disease`, `encounter`, `staff` |
| `validator` | `clinical_course`, `observation` | `disease`, `encounter`, `pediatric` |

## 検査される import の境界

実際の import グラフは 6 つの規則で保たれる。規則と例外は
[実装ルール §2.1](../design-guides/implementation-rules.ja.md#21-モジュール境界)
に記し、`tests/unit/test_module_boundaries.py` が数える:

1. 基盤パッケージ (`datafiles`、`determinism`、`seeding`、`age_bands`、
   `timeutil`、`reference_data`、`log`、`countries/__init__`、`country_profile`、
   `codes`、`locale`、`types`、`modules/_shared`) は、モジュール、シミュレータ、
   eval、audit を import しない;
2. ドメインモジュール (`clinosim/modules/<m>/`、`output` を除く) は
   `clinosim.simulator` を import しない;
3. どのパッケージも、別のパッケージの `_` で始まるモジュールや名前を import しない
   (例外: 式定数モジュール `_<topic>_thresholds` / `_<topic>_defaults`、
   `output/fhir_r4/builder.py` または `audit.py` が import する `_bb_*` バンドル
   ビルダー、`modules/_shared`);
4. `clinosim/modules/output/` は `clinosim.simulator` を import しない;
5. `clinosim/eval/` と `clinosim/audit/` は `clinosim.simulator` を import しない;
6. どのパッケージも、別のパッケージの `reference_data` ディレクトリへのパスを
   組み立てない。

既存の違反は規則ごとの合計として記録し、合計は減ってよいが増えてはならない。
`python -m tests.unit.module_boundaries --clusters 10` は、現在の合計と、規則ごとに
件数の多い `<import 元パッケージ> -> <対象>` のまとまりを表示する。

---
