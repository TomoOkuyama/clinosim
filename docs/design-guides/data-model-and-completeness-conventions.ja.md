# Data-Model & Completeness Conventions — 別セッション遵守規約

**Status:** Active(2026-07-06 から)
**Audience:** FHIR completeness fix-point registry(`docs/design-notes/2026-07-06-fix-point-registry.md`)の
各 chain を実装するセッション/実装 AI。
**位置づけ:** 既存の [`implementation-rules.md`](implementation-rules.ja.md)(全域の不変則)と
[`fhir-data-generation-logic.md`](fhir-data-generation-logic.ja.md)(Layer 4)の**補遺**。ここには
completeness 修正に固有の新規約だけを書く — 既存規約は**再掲せず cross-link**する(重複はこの
プロジェクト自身の禁則)。迷ったら判断 4 軸:**データ品質 / 臨床整合性 / メンテ性 / コンセプト適切性**。

---

## 0. まず読む(前提)

1. [`implementation-rules.md`](implementation-rules.ja.md) — 全域の不変則(canonical helpers / 決定性 /
   silent-no-op 防御 / 検証 gate)。**本補遺の規約はこれを上書きしない、追加する。**
2. [`../design-notes/2026-07-06-fhir-completeness-and-data-model-unification.md`](../design-notes/2026-07-06-fhir-completeness-and-data-model-unification.md) — 考察・ゴール(なぜこの規約が要るか)。
3. `docs/design-notes/2026-07-06-fix-point-registry.md` — 着手する FP の Status/依存/検証。

---

## 1. FHIR Completeness Contract(このプロジェクトの新しい第一原理)

**「著者が YAML に書いた臨床意図は、必ず FHIR 出力に到達する」**を不変則に格上げする。
不完全状態を 3 クラスで定義(考察 §1)、いずれも新規混入禁止:

- **C1 Silent-drop 禁止**: YAML キーが読まれず default に化ける / 破棄されることを許さない。
- **C2 Degenerate 禁止**: FHIR 要素が no-op / placeholder / 全患者同一の退化値を持つことを許さない。
- **C3 Missing-structure 禁止**: 疾患/encounter が期待する resource / event の欠落を許さない。

新機能・修正が新たな C1/C2/C3 を作らないことを、実装者は自分で証明する(§6 チェックリスト)。

---

## 2. YAML キーのライフサイクル規約(C1 対策)

### 2.1 「読まれない YAML キーを ship しない」

新しい YAML キーを追加したら、**同一 PR 内で消費コードを配線するか、追加しない**。
`implementation-rules.md` §9-5「aspirational scaffold 禁止」の YAML 版。

### 2.2 `extra="forbid"` を YAML-loaded Pydantic モデルの既定にする

- `PatientProfile`(`clinosim/types/config.py::PatientProfile`)が前例。新しい YAML-loaded `BaseModel` は
  `model_config = ConfigDict(extra="forbid")` を**最初から**付ける。
- `extra="ignore"`(= silent-drop)は使わない。`DiseaseProtocol` は `extra="forbid"`。
- `extra="allow"` も使わない。開いたマップは型付きの `dict[str, X]` フィールドにする
  (`EncounterConditionProtocol` は issue #2845 で `extra="forbid"` に移行。ガードは
  `test_configuration_spec_guards.py::test_no_extra_allow_models`)。

### 2.3 モデルを通さない生 dict 経路にも防御を効かせる

`DiseaseProtocol` の `extra="forbid"` が拒否するのは**最上位**の未知キーだけである。`dict[str, Any]` 型の
ネストしたコンテナ(薬剤エントリ、complication エントリなど)は `.get()` で読まれるので、その中のタイプミスは
黙って捨てられる。これには 2 つの防御がある:`clinosim/modules/disease/protocol_blocks.py` にモデルがある
ネストブロックは load 時に検証され、`tests/unit/modules/disease/test_disease_yaml_key_coverage.py` は
complication エントリと encounter YAML のキー許可リストを持つ。新しいネストキーは先にモデルか許可リストへ
入れる。その差分がレビューの要点になる。

### 2.4 キーを削除するときも意図を記録

孤児キーが臨床文献引用(TIMI / ACC-AHA / Tokyo Guidelines 等)を含む場合、削除前に commit message
または ADR に「なぜ配線せず削除したか」を残す。データ資産の意図の消失を防ぐ。

---

## 3. 重症度 single-source-of-truth 規約(FP-SEV-MODEL / AD-67 で確定)

- 重症度の canonical source は **疾患 YAML `severity.distribution` × `modifiers`**。owner は
  `clinosim/modules/disease/severity.py`。locale `severity_beta` / `severity_minimum` は撤廃済 —
  **復活禁止**(`test_completeness_invariants.py` が reader 0 を強制)。
- サンプリングは `sample_severity(protocol, person, rng) -> (category, score)`(入院、連続 score も返す)
  / `sample_severity_category(distribution, modifiers, person, rng, minimum) -> category`(ED 共用)。
  カテゴリ↔score 境界は `SEVERITY_SCORE_RANGES` + `category_from_score` が**唯一定義**。
- **禁止**: call-site の 0.3/0.7 ハードコード閾値(`category_from_score` を使う)。下限を 2 箇所で持つこと
  (下限は protocol の `minimum_severity` にあり、`sample_severity_category` 内で適用する)。
- 入院(`population/engine`→`inpatient`)と ED(`emergency`)は同じプリミティブに載せる。
- modifier condition は person 由来(EVALUABLE)と疾患内在(RESERVED_INTRINSIC、現状 skip)に分離、
  未知 condition は load 時 `_validate_severity_block` で raise。

---

## 4. 「生成したが機能しない」を作らない(C2 対策)

### 4.1 stage / severity は生理消費者とセットで配線

graded-stage 疾患(`modules/patient/reference_data/stage_severity.yaml` にキーがある code:`N18` CKD、`I50` HF、
`J44` COPD、`J45` 喘息、`I25` IHD、`I10`、そのほかの病期付き慢性疾患 code)は、
`STAGE_SEVERITY` エントリ**単独追加を禁止**。必ず (1) stage → severity_score マッピング、
(2) `physiology/engine.py:initialize_state` の消費分岐、(3) vitals/labs/処方への波及、
(4) FHIR resource の適切な code、まで一貫させる。「誰も読まない severity_score」は C2。

### 4.2 as-of-age パターン(FP-AGE の参照実装)

時間依存の属性(age など)を複数年シミュレーションで正しく表示・計算するには、**as-of 日付関数**
`_age_on(dob, on, fallback)`(`immunization/engine.py`。他の箇所は as-of age をその場で計算している)を使う。
call-site は event 日(`event.timestamp`)を渡す。

- **seed 経路を変えない群**(出力/narrative/LLM/labs)= as-of 化しても golden は表示値のみ差分 → 低リスク。
- **seed 経路を変える群**(incidence 判定 = rng 分岐が変わる)= golden 全再生成 + AD 追記が必須 → 別フェーズ。
- 生成スナップショット時点で確定してよい群(identity / 世帯 / 身長 shrinkage)は as-of 化しない。

**この「seed 経路を変えるか否かで 2 フェーズに割る」判断は、決定論に触る全修正に一般化して適用する。**

### 4.3 FHIR の code は退化流用しない

`Condition.stage` の SNOMED type に "Tumor stage finding"(385356007)を高血圧へ流用するような
「近いから使う」を禁止。適切なコードが codes YAML に無ければ authoritative source(NLM/WHO)で
検証して追加(`implementation-rules.md` §6、捏造禁止)。

### 4.4 問題リストが否定する code は emit 時に単一の関数で解決する

`E11.9` (合併症を伴わない 2 型糖尿病) は、同じ患者の `E11.2` / `E11.3` / `E11.4` 等の entry と矛盾する (Issue #3873)。CIF は `E11.9` を `chronic_conditions` に残す。糖尿病フォローアップ spec (完全一致 lookup)・基本処方・`has_condition(..., "diabetes")` を駆動するため、削除するとシミュレーション自体が変わる。全ての *emit* 箇所は `clinosim/modules/population/condition_mutex.py` (`redundant_uncomplicated_diabetes_indices`・`without_redundant_uncomplicated_diabetes`・`principal_code_for_problem_list`) を通して解決する: FHIR Condition 一覧 (index は維持するので他の id は動かない)、`Encounter.diagnosis`、主病名の照合、外来受診の主病名 (`_visit_diagnosis_code`: 合併症 code)、narrative の問題リスト (既往歴・A&P の整列済み問題リスト・JP-CLINS の既往歴・死亡診断書の併存症・LLM 向けの慢性疾患一覧)。`chronic_conditions` を列挙する新しい emit 箇所は同じ関数を呼ぶ。規則を各所で再実装しない。合併症が初めて記録される前に書かれたレコードは自身のスナップショットに合併症が無く、`E11.9` を列挙する。Condition builder はその問題リスト項目を `inactive` とし、`abatementDateTime` を合併症 code を持つ最初のレコード (`first_seen`) の日時にするので、合併症と並ぶ有効な `E11.9` は残らない。Guard: `tests/unit/output/test_e119_diabetes_mutex_3873.py`。

相互排他ルール (F31 は F32 / F33 を、F33 は F32 を除去; E11.9 の emit ルール) は reference data の表 `clinosim/modules/population/reference_data/condition_mutex.yaml` で、import 時に Pydantic model で検証する。上の関数がこれを読み、新しい code の組は分岐ではなく表の行として足す。Guard: `tests/unit/modules/population/test_condition_mutex_table_4194.py`。

### 4.5 維持透析は型付きのマーカーで持つ

CKD ステージ G5 で維持透析を受ける人は型付きのマーカー `PersonRecord.maintenance_dialysis` / `PatientProfile.maintenance_dialysis` を持つ (Issue #4644。CIF は true のときだけ書くので、他の患者のレコードは変わらない)。`modules/patient/dialysis_marker.py::mark_maintenance_dialysis` は、`N18` の問題がステージ `CKD G5` で、本人の抽選 (`patient.maintenance_dialysis.v1|<person id>` の `sha_bernoulli`、乱数ストリームは使わない) が国別の割合 (`locale/<country>/maintenance_dialysis_share.yaml`: US は USRDS 2018 ADR の透析有病数と NHANES の G5 から 0.62、JP は日本透析医学会ワーキンググループの 2009 年推計 (透析 290,661 人、非透析 G5 67,000 人) から 0.81) を下回るときに設定し、一度設定したら外さない。プロファイルは CKD の問題の隣に `Z99.2` を載せ、それを載せる記録は `N18` の問題を `N18.6` として出す (JP は `locale/jp/code_mapping_diagnosis.yaml` で `N18.5` に写す。Issue #4648 で透析開始時点から独立した Condition になる)。外来透析受診 (`dialysis_session` プロトコル) と血液透析の用量行が透析患者を判別するために読むのはこのマーカーだけで、ステージから導き直さない。Guard: `tests/unit/modules/patient/test_maintenance_dialysis_marker_4644.py`。

### 4.6 記録はそのときの患者のステージで符号化する

記録はその記録の時点で真だったことを述べるので、CKD の問題はそのときの患者のステージで符号化する (Issue #4648, #4649)。ステージ付きの `N18` の問題は、記録の年の longitudinal history からステージを取る。実行の最初のスナップショットより前の年 (スナップショットは母集団の基準年に置かれ、最初の模擬年より後になりうる) については、すでにその問題を持つ人は空のステージではなく最初のスナップショットのステージを取る (`patient/activator.py::_stage_at_year`。すべてのステージ付き code に同じ規則を適用する。Issue #4668)。末期腎不全の診断は CKD の Condition の付け替えではなく独立した Condition とする。Condition の code は 1 つで、問題は患者の全記録で 1 つの id を保つ (Encounter の参照が読む) ので、付け替えると末期腎不全が始まる前の記録にも末期と書くことになる (FHIR R4 Condition は `code` を状態・問題・診断の識別、`onset[x]` / `abatement[x]` をその開始と解消と定義するので、独自の code と発症日を持つ診断は独立した Condition になる)。透析依存の `Z99.2` は依存が始まった時点から記録する (`patient/dialysis_marker.py::dialysis_onset`: 先行するスナップショットの CKD ステージがより低かった場合は最初の G5 スナップショットの年の 1 月 1 日、そうでなければ CKD の発症日)。`Z99.2` を載せる記録は `N18` の問題を `N18.6` (JP は `N18.5`) として述べ、その code と `Z99.2` の発症日を発症日として id・参照を作る (`output/fhir_r4/conditions/conditions.py::_end_stage_problem_list`、`conditions/primary_ref.py::end_stage_aware_codes`。list から id を作る唯一の箇所なので Condition・Encounter の diagnosis・Procedure の参照は一貫する)。それ以前の記録はステージ付きの `N18` Condition を保ち、これは末期の Condition を持つ最初の記録の時点で inactive (abatement) になる。Guard: `tests/unit/modules/patient/test_end_stage_condition_history_4648.py`、`tests/unit/modules/patient/test_ckd_stage_before_first_snapshot_4649.py`。

## 5. clinical authoring 規約(C3 対策)

### 5.1 course_archetypes と complications はセットで考える

急性期疾患に course_archetypes を追加するとき、悪化 event(ICU 転送・DVT・せん妄・SSI)の源は
`complications:` ブロックである(course archetype は trajectory 形状、complications は離散 event)。
外傷/術後系は fallback trajectory(炎症性内科向けチューニング)が臨床不整合なので、**course_archetypes
より先に/併せて complications** を書く。テンプレート = `bacterial_pneumonia.yaml` の `course_archetypes:` と `complications:` ブロック。

### 5.2 疾患 authoring の per-disease 検証

新しい course_archetypes / complications を書いたら、その疾患の cohort を生成し (a) 悪化コースが
非ゼロ率で発火、(b) 悪化日の追加 Observation / narrative が実出力に現れることを grep(test green
だけでは C3 を検出できない、`implementation-rules.md` §8「実出力 grep」)。

---

## 6. 実装セッションのチェックリスト(completeness fix 固有)

`implementation-rules.md` §0 の workflow に加えて:

1. **着手前**: registry の該当 FP の Status/依存を確認。依存 FP が未 DONE なら順序を守る
   (特に FP-YAML-1 → 2 → 3、FP-SEV-MODEL → archetype_modifiers/I10)。
2. **C1 チェック**: 触った YAML の全キーが消費されているか(最上位キーとネストキーの両方)。`extra="forbid"` を
   入れた/入っているモデルで全既存 YAML が load 成功するか。
3. **C2 チェック**: 追加した FHIR 要素が cohort 内で非退化(患者間で分散、default fall-back でない)か。
4. **C3 チェック**: 疾患/encounter が期待する resource が実出力に出るか(grep)。
5. **決定論**: seed 経路を変えるか判定 → byte 保存 refactor か golden 再生成 new-feature かを宣言。
6. **DONE 時**: registry の Status を DONE に更新 + PR/commit を追記。completeness gate
   (FP-COMPLETENESS-GATE、`tests/unit/output/test_completeness_invariants.py`)を green に保つ。

---

## 7. 入出力インターフェース早見(このfix群が触る境界)

| 境界 | 入力 | 出力 | canonical seam |
| --- | --- | --- | --- |
| 疾患 YAML → simulation | `reference_data/*.yaml` | `DiseaseProtocol` | `load_disease_protocol`(最上位キーは `extra="forbid"`、ネストキーは `protocol_blocks.py` のモデルとキー網羅テスト) |
| severity 決定 | `event.severity`(float)/ protocol 分布 | `"mild |moderate |severe"` + score | `sample_severity` / `category_from_score`(`disease/severity.py`、FP-SEV-MODEL) |
| age 参照 | `dob` + event 日 | as-of age(int) | `_age_on`(`immunization/engine.py`、FP-AGE) |
| code → display | (system, code, lang) | display 文字列 | `display(system, code, lang)` + 明示的な fallback / `system_key_for`(code-mapping spec §4) |
| CIF → FHIR | structural + narrative CIF | FHIR R4 NDJSON | `fhir_r4/<theme>/` builders(registry 登録、既存) |
| completeness 検証 | CIF / reference data | test 結果 | `tests/unit/output/test_completeness_invariants.py`(FP-COMPLETENESS-GATE。cohort 統計の audit 軸は未実装) |
</content>
