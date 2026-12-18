# diagnosis — 診断推論エンジン

## 目的
encounter にわたってベイズの鑑別診断を保持する。疾患プロトコルの事前確率から候補を作り、所見が届くたびに更新し、作業診断・確定診断・退院診断のコードを決める。モジュールの概要と公開 API: [`README.ja.md`](README.ja.md)。

## 入力
- 疾患 ID、患者の年齢と性別、プロトコルの `diagnostic` の節 (`differential`・`diagnosis_progression`・尤度比)。フォールバックとして `reference_data/builtin_differentials.yaml` の組み込みの表を使う。
- 観察のストリームからの `(所見名, 陽性か)` の組としての所見 (`update_differential`)。
- 肺炎と敗血症の菌種特異的なコードのための、入院の培養。

## 出力
- `DifferentialDiagnosis` (`clinosim/types/diagnosis.py`): 確率と根拠を持つ候補、作業診断、`confirmed`、すでに数えた所見。
- 現在の作業診断 (`get_current_diagnosis_code`) と入院の退院診断 (`discharge_diagnosis_code`) の `(ICD-10 コード, 表示名)` の組。
- 乱数は引かず、CIF へ直接は何も書かない (simulator が結果を保存する)。

## 依存
- `clinosim.codes` (ICD の表示名)、`clinosim.datafiles`、`clinosim.types.diagnosis`。このモジュールは患者・疾患・観察 (分離株コードの抗菌薬 LOINC の参照を除く)・医療システムのモジュールを import しない。疾患プロトコルは呼び出し側が渡す。

## 確定仕様

### 診断のプロセス
1. 仮説の生成: `initialize_differential` はプロトコルの `diagnostic.differential` のリスト (または疾患 ID をキーとする組み込みの表) から候補を作り、事前確率を正規化する。年齢による調整は `heart_failure` (75 歳以上、事前確率 x1.5) だけ。
2. 仮説の検定: `update_differential` は各候補の確率に、所見の陽性または陰性の尤度比を掛けて正規化する。所見の比は、鑑別診断ごとに最初の結果で一度だけ適用する (`DifferentialDiagnosis.applied_findings`)。一つの検査の連続した結果は独立した根拠ではないためである。
3. 収束: 確定の閾値 (0.90) 以上の最上位候補が `confirmed` を設定し、0.5 以上であれば作業診断になる。
4. コードの進展: `get_current_diagnosis_code` はプロトコルの、確信度をキーとする `diagnosis_progression` の表をたどり (確信度が高まるほど特異的なコード)、もう一方の性に限定された候補を飛ばす。

### 未実装
紹介に基づく事前確率の調整、治療的試験、誤診・二重病理・偶発所見のドリフトのシミュレーション、フォローアップでの `review_status()` の呼び出し、LLM による推論のナラティブは、エンジンの一部ではない。

### 入院の退院診断

入院の退院診断は `discharge_diagnosis_code(diff, *, disease_id, primary_code, ...)` から得る。これはたどる範囲を、ground-truth の疾患の候補に限る。鑑別診断の最上位の候補はほかの疾患であってもよく、それが退院診断になることはない。

### 進展の行は精緻化するだけで置き換えない

`diagnosis_progression` の表 (組み込みでもプロトコルのものでも) のすべてのコードは、`icd_codes.primary` として入院した入院について、それが primary であるか、それを延長するもの (同じ文字にさらに続く。`S72.0` -> `S72.00`)、またはプロトコルの `icd_codes.discharge_refinements` に挙げられているもの (特異性を加える菌種・病因・重症度: `I50.9` -> `I50.0`。細菌性肺炎では、菌種特異的な `J13` / `J14` / `J15.x` は確信度でなく入院の培養の分離株に従う: `organism_code.isolate_refined_code`、Issue #3645。同様に敗血症の `A41.9` は血液培養の分離株で `A40.3` / `A41.x` に精緻化される。Issue #3833) の場合にだけ許容される。より特異的でない、または別の病態 (DKA -> 高血糖、急性腎盂腎炎 -> 部位不明の UTI) は許容されない。`discharge_code_is_admissible` が正準の述語である。ガードのテスト `tests/unit/simulator/test_discharge_progression_refines_primary_3448.py` がすべてのプロトコルを検査し、`_derive_final_diagnosis` は、たどったコードが許容されないときに入院時のコードに戻る。敗血症の重症度 (R65.20 / R65.21) は全身感染のコードの後に順序づけられる追加のコードである (ICD-10-CM 公式ガイドライン FY2026、I.C.1.d.3: R65.2 のコードは主診断になれない)。そのため退院診断は感染のコードのままで、重症度は副診断のコードになる。

### 一般的な問題リストの項目の隣の特異的な受診診断 (Issue #4891)

同じ 3 文字のファミリーの受診診断と問題リストの項目は、一つの規則で比較する (`output/fhir_r4/conditions/primary_ref.py`: `is_general_code`・`_matching_chronic_index`・`specific_problem_code`)。コードが*一般的*であるとは、裸のカテゴリ (`N18`) または不特定の `.9` 形 (`F32.9`) であること。

| 受診のコード | 問題リストにあるもの | 結果 |
|---|---|---|
| 一般的 (`I50.9`、`N18`) | 同じコードまたはファミリーのどのコード | 受診はその問題リストの Condition についてのもの。入院の参照はそれを指し、項目がより特異的 (`N18.6`、`F32.2`) なら、受診の理由がそのコードを名指しする (Issue #4879) |
| 特異的 (`J44.1`、`F32.2`、`E11.10`、`N18.3`) | 一般的な項目 (`J44`、`F32`、`E11`、`N18`) | 受診は受診のコードの自前の Condition を持つ。`Encounter.diagnosis` (退院診断)・`reasonReference`・手技・オーダー・記録の参照はそれを指し、追加の入院時の Condition は作らない |

問題リストの項目はその隣に残る。参照データ `reference_data/visit_diagnosis_refinement.yaml` は、特異的な受診コードがどの種類の Condition かを決める。*エピソード* (既定: COPD の増悪 `J44.1`・重症のうつ病エピソード `F32.2`・ケトアシドーシス `E11.10`。入院が終わると解決する) か、進行中の疾患の*精緻化* (CKD の病期 `N18.x`・慢性の糖尿病合併症 `E11.2` から `E11.5`・心不全の型 `I50`・慢性虚血性心疾患 `I25`・心房細動の型 `I48`。入院後も有効のまま)。`refines_problem` にコードの接頭辞を加えるのは、疾患の持続する状態の場合だけである。Condition は一つのコードを持つため、問題リストの項目は再コード化しない (末期腎不全の問題と同じ理由。Issue #4648)。ガード: `tests/unit/output/test_specific_visit_diagnosis_4891.py`。

### `Encounter.diagnosis` のコードと役割ごとに一つの診断 (Issue #4911)

`_set_diagnoses` (`output/fhir_r4/encounters/encounter.py`) は、コードと役割ごとに一つの項目を並べる。判断は国の体系で出力したコード (国のコード対応づけの後) に対して行う。

| 場合 | 結果 |
|---|---|
| 退院診断のコードが、別の元のコードで問題リストにもある (ICD-10-CM の M54.50 と M54.59 は、JP ではどちらも M54.5) | 退院診断として一度だけ並べる |
| 一般的な併存症 (`primary_ref.py` の `generalises`: `F32.9`・`J44.9`・`E11.9`・不特定の `J45.909`) が、入院が退院診断または併存症として持つ、同じファミリーのより特異的なコード (`F32.2`・`J44.1`・`E11.10`・`J45.901`) の隣にある | 一般的な併存症は並べず、問題リストはそれを保つ |
| 一般的な入院時診断 (`A41.9`) が、特異的な退院診断 (`A41.81`) の隣にある | 両方を並べる。役割が異なり、診断は入院中により特異的になったため |

問題リストの併存症だけを外すため、すべての encounter の診断 Condition は、その Encounter から参照されたままになる (Issue #3597)。ガード: `tests/unit/output/test_encounter_diagnosis_roles.py`。
