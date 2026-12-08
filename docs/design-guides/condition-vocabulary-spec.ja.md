# 条件の語彙 — 仕様

位置づけ: **規範**。参照 YAML に書く条件名 (合併症の危険因子、重症度・アーキタイプの修飾因子、デバイスの留置条件、ROS の矛盾規則) を追加・改名・評価・検証する変更は、すべて本書に従う。従えない変更は、同じ PR で理由とともに本書を改訂する。

英語版: [`condition-vocabulary-spec.md`](condition-vocabulary-spec.md)。

関連仕様(本書では繰り返さずリンクする):
- 参照 YAML の読み込みと検証 (Pydantic モデル、`extra="forbid"`、`in <path>` の注記、プロトコルの `planned:` ブロック): [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md) §2。
- 値集合で解決する名前付きの患者の病態 (`diabetes`、`ckd` …): [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md) §3 と [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) §3.6。
- 乱数を引かない fired counter: [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md)。

## 1. 原則

1. **レジストリは一つ。** 参照 YAML が書ける条件名は、すべて一つの名前付き述語レジストリ (`clinosim/modules/clinical_course/predicates.py`) の項目である。項目は名前、種類 (kind)、評価する所有者、その名前を書けるファイルとキーを持つ。許可する名前の表はほかに無い。
2. **ミニ言語ではなく名前。** 条件は一つの名前 (または §3 の比較式一つ) で、論理式にはしない。`and`・`or`・`not` は無い。臨床的に意味のある組み合わせは、意味をコードに書いてテストした新しい名前付き述語にする。
3. **評価は所有者が行う。** 名前は、その入力を持つモジュールが評価する。レジストリは名前と仕組みだけを持ち、ドメインのモジュールを import しない。
4. **未知の名前は読み込みで失敗する。** どの項目も知らない名前は、ファイルとキーのパスを示すエラーで読み込みを止める。綴りの誤りで条件が黙って無効になることはもう無い。
5. **planned は見える。** 受け付けるがまだ評価できない名前は `planned` として登録する。False と評価され、レポートに列挙され、未知の名前とは区別される。
6. **規則には必ずガードがある。** 各規則はそれを強制するテストを示す。テストの無い規則は §6 に挙げる。

## 2. 語彙

| 語彙 | 書く場所 (ファイル: キー) | レジストリ | 評価する関数 | 受け付ける形 |
|---|---|---|---|---|
| 合併症の危険因子 | 疾患 YAML: `complications[i].risk_factors[j].condition` | `clinosim/modules/clinical_course/engine.py::RISK_FACTOR_PREDICATES` (`complication_risk_conditions.py::build_risk_factor_registry` が組み立てる) | `clinosim/modules/clinical_course/engine.py::_evaluate_risk_condition` (読む事実: 状態、患者、入院日、重症度、入院の文脈) | 完全一致の名前、名前の族 `age_over_<N>`・`age_under_<N>`・`immobility_days > <n>`、比較式、履歴の名前と過去の入院数の比較式 (Issue #4676)、`planned` の名前 |
| 重症度の修飾因子 | 疾患 YAML: `severity.modifiers[i].condition` | `clinosim/modules/clinical_course/modifier_conditions.py::SEVERITY_MODIFIER_PREDICATES` | `clinosim/modules/disease/severity.py::evaluate_condition` (読む事実: 人の記録一つ) | 完全一致の名前、履歴の名前と過去の入院数の比較式 (Issue #4676)、`planned` の名前 |
| アーキタイプの修飾因子 | 疾患 YAML: `archetype_modifiers[i].condition` | `clinosim/modules/clinical_course/modifier_conditions.py::ARCHETYPE_MODIFIER_PREDICATES` | `clinosim/modules/clinical_course/engine.py::_apply_archetype_modifiers` (読む事実: 生理プロファイル、患者、入院日) | 完全一致の名前、比較式 (年齢、プロファイル、過去の入院の回数)、`planned` の名前は無い |
| デバイスの留置条件 | `clinosim/modules/device/reference_data/devices.yaml`: `devices.<device>.placement_criteria[i].any[j]` | `clinosim/modules/clinical_course/predicates.py::NAMED_CONDITIONS` (`used_in` = `DEVICE_PLACEMENT`) | `clinosim/modules/device/engine.py::_evaluate_indications` (入院中の最悪の状態、GCS、挿管) | 完全一致の名前。`any` の名前のどれか一つが成り立てばデバイスを留置する |
| ROS の矛盾規則 | `clinosim/modules/document/reference_data/hpi_pertinent_negatives.yaml`: `<disease>[i].contradicted_by[j]` | `clinosim/modules/clinical_course/predicates.py::NAMED_CONDITIONS` (`used_in` = `ROS_CONTRADICTION`) | `clinosim/modules/document/narrative/_ros_contradictions.py::contradicted` (受診の画像検査、来院時のバイタル) | 完全一致の名前。規則のどれか一つが成り立てば陰性所見を除く |

名前を組み合わせる方法は、デバイスの条件の (`any`) と `contradicted_by` のリストだけで、どちらも常に「どれか一つが成り立つ」を意味する。式ではなく、名前の YAML リストである。

## 3. 規則

| 規則 | 正準コード | ガード |
|---|---|---|
| 疾患プロトコルの語彙は一つの `PredicateRegistry` である。段の順序付きリストで、各段は一つの種類の完全一致の名前の表か、名前の形を認識する族である。名前を知っている最初の段が勝つ。名前は `Predicate(name, kind, evaluate)` に解決する。 | `clinosim/modules/clinical_course/predicates.py` (`PredicateRegistry`、`Predicate`) | `tests/unit/modules/clinical_course/test_predicate_registry_4488.py` |
| 疾患プロトコルの外の語彙で、所有モジュールが評価する名前は `NAMED_CONDITIONS` の項目 (`NamedCondition(name, owner, kind, used_in)`) である。所有者の読み込み時の検査は、許可する名前を `named_conditions(used_in)` で読み、自前の名前の集合を持たない。所有者の評価関数は登録された名前をちょうど生成する。 | `clinosim/modules/clinical_course/predicates.py` (`NAMED_CONDITIONS`、`named_conditions`、`DEVICE_PLACEMENT`、`ROS_CONTRADICTION`)、`clinosim/modules/device/engine.py::INDICATION_TOKENS`、`clinosim/modules/document/reference_data_loaders.py::HpiPertinentNegative` | `tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py::test_device_load_check_reads_the_registry`、`::test_device_evaluator_produces_exactly_the_registered_names`、`::test_ros_load_check_reads_the_registry`、`tests/unit/modules/document/test_ros_contradictions_3391.py` |
| 条件は式ではなく名前である。書かれた名前は単語としての `and`・`or`・`not` を含まず、どのレジストリもそれを解決しない。 | 設計の反目標 (modular-hooks 設計 §1) | `tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py::test_no_condition_mini_language` |
| 比較式 `<変数> <演算子> <数値>` のパーサは一つで、各語彙は受け付ける変数パターンと演算子を渡し、どの変数を読むかを決める。合併症の危険因子: 変数 `[a-z_]+`、演算子 `<`・`<=`・`>`・`>=`。プロファイルの `delirium_susceptibility` / `dvt_susceptibility`、次に正準の生理状態変数を読む。アーキタイプの修飾因子: 変数 `\w+`、演算子 `<`・`<=`・`>`・`>=`・`==`。`age` (患者) と `immune_reactivity` / `treatment_sensitivity` (プロファイル) と、疾患ごとの過去の入院の回数 (`prior_dka_episodes`、`reference_data/archetype_history_conditions.yaml`) を読む。重症度の修飾因子は過去の入院数の比較式だけを受け付け (Issue #4676)、デバイスの条件と矛盾規則は比較式を受け付けない。語彙が読まない変数の比較式は未知である。 | `clinosim/modules/clinical_course/predicates.py` (`parse_comparison`、`compare`)、`complication_risk_conditions.py` (`RISK_FACTOR_COMPARISON_VARS`、`RISK_FACTOR_COMPARISON_OPS`、`PROFILE_SUSCEPTIBILITIES`)、`modifier_conditions.py` (`ARCHETYPE_COMPARISON_VARS`、`ARCHETYPE_COMPARISON_OPS`、`ARCHETYPE_COUNT_VARS`) | `tests/unit/modules/clinical_course/test_predicate_registry_4488.py`、`tests/unit/modules/clinical_course/test_modifier_conditions_4489.py` |
| 数値を含む名前の族 (`age_over_<N>`、`age_under_<N>`、`immobility_days > <n>`。`<N>` と `<n>` は整数、`>` の前後の空白は可) は名前全体に一致する。先頭だけが族に似た名前 (`age_over_x`、`age_under_`、`immobility_days >= 3`) は未知で、読み込みで失敗する (Issue #4490。以前は受け付けて常に False と評価していた。出荷した YAML に使っているものは無かった)。 | `clinosim/modules/clinical_course/complication_risk_conditions.py` (`_age_over`、`_age_under`、`_immobility_days`) | `tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py::test_malformed_family_names_are_rejected_at_load`、`::test_well_formed_family_names_resolve`、`tests/unit/modules/clinical_course/test_risk_factor_characterization_4488.py` |
| 受け付けるがまだ評価できない名前の種類は `planned` である。False と評価され、「評価できる」(supported) には含まれず、レポートに列挙される。疾患の語彙の planned の名前は、評価関数がまだ持たない入院やシナリオの文脈の名前である (`CONTEXT_CONDITIONS`、`RESERVED_INTRINSIC_CONDITIONS`)。アーキタイプの修飾因子の語彙は Issue #4641 以降 planned の名前を持たず、入院時に記録で決まらない名前は読み込み時に拒否される。`reference_data/archetype_history_conditions.yaml` の履歴の名前は、Issue #4676 以降、重症度の修飾因子と危険因子の語彙でも評価される (同じ名前は同じ記録から同じ答えになる)。デバイスと矛盾規則の語彙には planned の名前が無い。 | `clinosim/modules/clinical_course/predicates.py::PLANNED`、`clinosim/modules/clinical_course/engine.py::planned_risk_factor_report` | `tests/unit/modules/clinical_course/test_predicate_registry_4488.py`、`tests/unit/modules/clinical_course/test_modifier_conditions_4489.py`、`tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py::test_named_condition_entries_are_well_formed` |
| 未知の名前は読み込みで失敗する。エラーはファイルとキーのパスを示す: `<disease>.yaml: complications[i].risk_factors[j].condition: ...`、`<disease>.yaml: severity.modifiers[i].condition: ...`、`<disease>.yaml: archetype_modifiers[i].condition: ...`。`devices.yaml: unknown placement tokens [...]` と `hpi_pertinent_negatives.yaml: unknown contradicted_by rule(s) [...]` は、Pydantic のエラー位置がキーのパスを示す (`devices.<device>.placement_criteria.<i>.any`、`<disease>.<i>.contradicted_by`)。 | `clinosim/modules/clinical_course/engine.py` (`validate_complication_risk_factors`、`validate_archetype_modifiers`)、`clinosim/modules/disease/severity.py` (重症度ブロックの検証)、`clinosim/modules/device/engine.py::load_devices_config`、`clinosim/modules/document/reference_data_loaders.py::load_hpi_pertinent_negatives` | `tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py`、`tests/unit/modules/clinical_course/test_predicate_registry_4488.py`、`tests/unit/modules/clinical_course/test_modifier_conditions_4489.py` |
| 一つのレポートが、出荷した参照 YAML のすべての条件名を語彙・ファイル・キーのパス・種類とともに列挙し、すべての名前が解決する (`PYTHONPATH=. python -m tests.unit.modules.clinical_course.test_condition_vocabulary_4490`)。Issue #4490 の時点で 806 件 (危険因子 544 件うち planned 160、重症度の修飾因子 135 件うち planned 37、アーキタイプの修飾因子 89 件うち planned 29、デバイスの条件 4、矛盾規則 34)。 | `tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py::authored_condition_report` | `tests/unit/modules/clinical_course/test_condition_vocabulary_4490.py::test_every_authored_name_is_registered` |
| 各評価の経路は評価した種類を fired counter で数える。counter は乱数を引かず、出力にも含まれない: `complication.risk_factor.<kind>`、`severity.modifier.<kind>`、`archetype.modifier.<kind>` (それぞれ `.holds` 付き)、`device.placement_condition.<name>` (成り立った名前ごと)、`ros.contradicted_by.<rule>` (`.holds` 付き)。 | §2 の評価関数での `clinosim/fired_counters.py::count` | `scripts/refactor-diff.sh` (counter のレポート) |

## 4. 述語の追加

1. **所有者を見つける。** 名前は、その入力を持つモジュールが評価する。生理状態や患者の事実は `clinical_course` (名前付きの患者の病態は値集合)、入院中のデバイスは `device`、文書の事実は `document`。レジストリのモジュールで評価してはならない。
2. **名前を登録する。** 疾患プロトコルの語彙: 語彙の組み立て関数 (`build_risk_factor_registry`、`build_severity_modifier_registry`、`build_archetype_modifier_registry`) の、その種類の段に解決順を守って足す。数値は名前の族か比較式に入れ、値ごとに新しい完全一致の名前を作らない。デバイスの条件や矛盾規則: 同じ変更で `NAMED_CONDITIONS` に `NamedCondition` を足し、所有者の評価関数に評価を足す。まだ評価できない名前は語彙の `planned` の集合に入れ、評価関数に定数 False として書かない。
3. **テストする。** 所有者の単体テストが、名前が成り立つ事実と成り立たない事実で評価する。上のレジストリのガード (評価関数が登録された名前をちょうど生成する) も通ること。
4. **仕様に書く。** 読み手が知るべき規則 (新しい種類、新しい形、新しい語彙) を伴う名前なら、§3 か §2 の行を保留中の断片 (`docs/design-guides/pending-rows/`) として英語と日本語で足す。

新しい語彙は、新しいレジストリ (`PredicateRegistry`) か `NAMED_CONDITIONS` の新しい `used_in` キーで、読み込み時の検査がそこから名前を読み、§2 に行を持ち、レポートに項目が出る。

## 5. 禁止パターン

- レジストリと並ぶ、許可する名前の第二の集合 (検証関数が自前で持つ名前の `frozenset`)。
- レジストリの段の外で条件を解決する `if name == ...` の連鎖や接頭辞の判定 (`name.startswith(...)`)。
- 条件の文字列の中の `and` / `or` / `not`、またはそれを解析するパーサ。
- 未知の名前を読み込みで拒否せず、実行時に False と評価すること。
- 名前の族や比較式で表せる臨床的な閾値を、値ごとの新しい完全一致の名前 (`age_over_67`、`age_over_68` …) にすること。

## 6. 未対応

| 未対応 | 場所 |
|---|---|
| 名前付きの状態の条件の閾値 (`STATE_ALIASES`。例: `renal_impairment` = `renal_function < 0.6`) とデバイスの名前の閾値 (`hypoxia`: `perfusion_status < 0.4` または `oxygenation_impairment >= 0.6`、`high_respiratory_demand`: `respiratory_fraction > 0.7`) は Python の定数で、一つの YAML の語彙になっていない (modular-hooks 設計 §6.3)。 | `clinosim/modules/clinical_course/complication_risk_conditions.py`、`clinosim/modules/device/engine.py` |
| `high_respiratory_demand` は算出されデバイスの留置理由に記録されるが、`devices.yaml` のどの条件もこの名前を使わない。 | `clinosim/modules/device/engine.py::_evaluate_indications` |
| `planned` の名前は False と評価される: 危険因子 112 名 (144 件)、重症度の修飾因子 29 名 (34 件) が、評価に必要な入院やシナリオの文脈を待っている。アーキタイプの修飾因子には無い (Issue #4641)。 | `planned_risk_factor_report`、§3 のレポート |
