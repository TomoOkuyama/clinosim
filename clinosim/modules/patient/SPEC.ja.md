# patient — Layer 1→2 活性化と臨床詳細

> 英語版 [`SPEC.md`](SPEC.md) の日本語版です。内容は英語版と同じです。

## 目的
軽量な Layer 1 の人物レコードを、その人物に臨床記録が必要になった時点で、完全な Layer 2 の患者プロファイルに変換する。activator は、隠れた生理学的素因 (臓器予備能、薬物代謝の表現型、各種の易罹患性)、ベースラインのバイタルサイン、段階 (stage) と重症度を付けた慢性疾患、自宅内服薬、そして連絡先・保険・人口統計の各項目を抽選する。

このページはコードが実際に行うことを記述する。定数は `_patient_activator_thresholds.py`、`_severity_activation.py`、`reference_data/stage_severity.yaml` にあり、公開 API とファイルの一覧はモジュールの [`README.ja.md`](README.ja.md) にある。

## 入力
- `PersonRecord`: population モジュール由来の Layer 1 レコード (年齢、性別、BMI、慢性疾患コード、longitudinal history、`allergy` enricher が設定したアレルギー、引き継いだ内服薬、identity、緊急連絡先と保護者の項目)。
- `rng`: 呼び出し側の `np.random.Generator` (simulator が人物ごとに導出する。「決定性」を参照)。
- `demo`: 国別の人口統計 dict (`clinosim/locale/<cc>/demographics.yaml` と `_country`)。
- `as_of_year` (任意): 受診年。longitudinal history からその年の stage、BMI、SBP を読むのに使う。
- `master_seed` (キーワード、既定 0): ベースラインバイタル用 stream の実行 seed。

## 出力
- `PatientProfile`: Layer 2 プロファイル (`clinosim/types/patient.py`)。

## 依存
- `population` (`PersonRecord`、`pediatric_height_params`、連絡先の氏名・電話番号のための `person_identity`、`sample_active_chemo_regimen`)
- `longitudinal` (その年の stage、BMI、SBP の潜在値)
- `drug_safety` (自宅内服薬のゲート)、`observation` (`pediatric_vital_range`)、`locale` の loader

---

## 実装

### エントリポイントと活性化

エントリポイントは `activator.activate_patient(person, rng, demo, as_of_year=None, *, master_seed=0)` の 1 つである。simulator は `simulator/_setup.py::_activate_cached_person` 経由でこれを呼び、`(person_id, as_of_year)` ごとに 1 つのプロファイルを保持して、キャッシュミス時に活性化する。独立した「再活性化」経路は無い。後年の活性化は新しい活性化であり、その人物が既に持っているもの (longitudinal の stage、人種、民族、配偶関係、緊急連絡先) は読むだけで、それらのための乱数は引かない。

手順 (順序どおり):

1. **身長と体重。** `age_bands.pediatric_upper_age_years` (18) 未満の小児は、国・性別・年齢の成長曲線の平均と SD (`pediatric_height_params`) から身長を引く。成人は `demographics.yaml` の `physiology.height_cm.<male|female>` (`mean`、`std`) から引く。キーが無いときはコード側の既定値 (男性 170.0 cm、女性 157.5 cm、SD 5.5) を使い、60 歳を超えると身長を `(age - 60) / 10 * shrinkage_per_decade_after_60` (既定 0.5 cm) だけ減らす。どちらも `rng.normal` を 1 回引く。BMI は Layer 1 の BMI。人物の longitudinal history に BMI の潜在値 (Layer 1 の BMI から seed したもの) があるときは `as_of_year` の潜在値 (`longitudinal/anthropometry/bmi_drift.yaml`) を使う。体重 = BMI x (身長 m)²。
2. **生理学的プロファイル** (下の表)。
3. **慢性疾患**。人物の各コードにつき 1 つの `ChronicCondition` (下記)。
4. CKD stage G5 の **維持透析マーカー** (`dialysis_marker.py`、下記)。
5. **アレルギー** は `person.allergies` (`allergy` の POST_POPULATION enricher が設定) からコピーする。enricher が走らない場合 (デバッグ用の test-encounter 経路) は空リスト。activator はアレルギーを抽選しない。
6. **ベースラインバイタル** (下記)。
7. **氏名**。表記順は国プロファイルに従う (JP は姓が先)。
8. **自宅内服薬** (下記)。
9. **住所、配偶関係、緊急連絡先 / 保護者、使用言語、就業状況、保険、人種・民族、ヘルスリテラシー。**

### 生理学的プロファイル

| 項目 | 抽選 | 備考 |
|---|---|---|
| `immune_reactivity` | `Beta(5, 5)` | 0.5 を中心とする。疾患による補正は無い |
| `drug_metabolism_rate` | `locale/<cc>/population_genetics.yaml` の `drug_metabolism_phenotypes` による `poor / normal / rapid / ultra_rapid` のカテゴリ抽選 | JP 0.15 / 0.65 / 0.15 / 0.05、US 0.07 / 0.70 / 0.15 / 0.08 |
| `renal_reserve`、`cardiac_reserve` | `max(0.1, Beta(30, 2) - age_penalty)` | `RESERVE_FLOOR` = 0.1 |
| `hepatic_reserve` | `max(0.1, Beta(30, 2) - 0.7 * age_penalty)` | `AGE_PENALTY_HEPATIC_RATIO` = 0.7 |
| `cardiac_reserve_expected` | `max(0.1, 30/32 - age_penalty)` | 乱数なし。慢性疾患による低下を測る健常者の基準 |
| `treatment_sensitivity` | `Normal(1.0, 0.15)` | |
| `symptom_reporting_bias` | `Normal(1.0, 0.25)` | 性別やヘルスリテラシーによる補正は無い |
| `delirium_susceptibility` | `Beta(2, 8)` + 75 歳以上で 0.15 + 認知症で 0.25 + パーキンソン病 (G20) で 0.10 | clamp しない |
| `dvt_susceptibility` | `Beta(2, 8)` + 70 歳以上で 0.10 | clamp しない |

`age_penalty = max(0, (age - 40) * 0.005)`。予備能の Beta は `(30, 2)` (中央値は約 0.92) で、健常な若年成人が検査基準範囲に収まるように選ばれている。CKD、心不全、肝硬変によって予備能がここでさらに下がることは無い。これらの疾患は physiology エンジンの stage 重症度の分岐 (`physiology/engine.py`、`initialize_state` が予備能を腎・心・肝機能の初期値として受け取る) を通じて作用する。

### 慢性疾患

人物の `chronic_conditions` の各コードについて、`_derive_chronic_conditions` が決まった数の乱数を消費して `ChronicCondition` を作る。

- **発症日**: 基準年より 1〜14 年前を一様に抽選 (基準年は、シミュレーション実行中は最初のシミュレーション年、それ以外は 2024 年。1950 年より前にはしない)。月は 1〜12、日は 1〜28。実行中に追加された疾患は、問題リストに初めて載る年の前年とする。発症日は出生日と疾患ごとの最小発症年齢 (`locale/shared/chronic_onset_min_age.yaml`) で下限を切り、基準時点でその年齢に達していない人物はその疾患を持たない。発症日は `person.chronic_onset` に一度だけ保存され、以後のすべてのプロファイルで同じ日付になる。
- **重症度** は確率 0.6 で `mild`、それ以外は `moderate`。**コントロール良好** (`controlled`) は確率 0.7。
- **Stage**: 糖尿病は、その年の longitudinal history から HbA1c の stage 文字列を読む。longitudinal エンジンが stage を持つ疾患 (Markov stage YAML) も history から読む。それ以外は `_generate_stage` が `_severity_activation.py` のコードごとの重みタプル (CKD、NYHA、GOLD、喘息、高血圧 stage 1/2 を 0.6/0.4、CCS、CDR、Child-Pugh、Hoehn-Yahr、心房細動、EDSS、mRS、PHQ-9、GAD-7) から引く。stage の尺度が無いコードの stage は空。
- **重症度スコア**: stage が表にあれば `STAGE_SEVERITY[code][stage]` (`reference_data/stage_severity.yaml`、0〜1)、無ければ 0.1〜0.4 の一様抽選。

### ベースラインバイタル

バイタルは stream `seeding.baseline_vitals_seed(master_seed, person_id)` から引くので、年ごとのプロファイルの間に疾患が追加されても変わらない (呼び出し側の `rng` は同じ乱数を引いて捨てる)。

| バイタル | 平均 | SD |
|---|---|---|
| 体温 (C、小数 1 桁) | 36.4 | 0.2 |
| 心拍数 | 72 (男性) / 78 (女性) | 8 |
| 収縮期血圧 | `110 + 0.5 * max(0, age - 30)` | 10 |
| 拡張期血圧 | `70 + 0.2 * max(0, age - 30)` | 7 |
| 呼吸数 | 16 | 2 |
| SpO2 (%、小数 1 桁) | 97.5、上限 99 | 1.0 |

小児の心拍数、収縮期・拡張期血圧、呼吸数は、成人の式ではなく `observation.pediatric_ranges` の年齢帯の中央値 (月齢 = `age * 12 + 6`) を中心にする。小児の SpO2 平均は 99.0、上限は 100。`reference_age_months` は小児の心拍数・呼吸数を設定した月齢を記録し、後の測定は受診時の年齢に追従する。小児の収縮期・拡張期血圧の SD は、成人の 10 と 7 ではなく、年齢帯の `(high - median) / 1.645` を使う (`PEDIATRIC_BASELINE_PRESSURE_LIMIT_Z`。上限を 95 パーセンタイルとみなすので、年齢の範囲を超える小児はおよそ 20 人に 1 人。Issue #5328)。

2 つの血圧は別々に引くので、下の高血圧の補正のあと、拡張期血圧が `SBP - ceil(0.25 * SBP)` を上回るときはそこまで下げる。ふだんの脈圧は収縮期血圧の 4 分の 1 以上になる (`BASELINE_MIN_PULSE_PRESSURE_RATIO`、Issue #5332)。乱数は引かない。

疾患による補正 (疾患の有無にかかわらず乱数は同じだけ消費する):

- 高血圧 (`I10`): 収縮期 + `round(8 + 20 * severity_score)`、拡張期 + `round(4 + 10 * severity_score)` (疾患レコードに値が無いときの severity は stage 1 で 0.30、stage 2 で 0.60)。その年の SBP 潜在値 (`longitudinal/vitals/sbp_trajectory.yaml`) があるときは、ベースラインの収縮期血圧をその潜在値のまわりで引き、収縮期の加算は行わない。
- 心房細動 (`I48`): 心拍数 + 5〜19 の一様整数。
- COPD (`J44`): SpO2 は、抽選値と `Normal(94.0, 1.5)` のうち低い方。
- 喘息 (`J45`): 呼吸数 + 0〜2 の一様整数。
- 甲状腺機能低下症 (`E03`): 心拍数 - 3〜7 の一様整数。

### 自宅内服薬

`derive_home_medications` は `clinosim/locale/shared/chronic_medications.yaml` (ICD コードをキーとし、完全一致、次に基底コード) から一覧を作る。人物ごとの stream (`seeding.chronic_medication_seed(patient_id)`) を使うので、YAML を編集しても他の患者は変わらない。疾患ブロックごとの処理:

- `locale_exclude` に患者の国が載る薬は除く。`min_age` / `max_age` を持つ薬はその年齢帯だけで使う (喘息: ブデソニド 2〜5 歳、フルチカゾンプロピオン酸エステル 6〜11 歳、フルチカゾン/サルメテロール 12 歳以上)。うつ病・不安障害 (`F32`、`F33`、`F41`) では `requires_stage_in` が薬を載せた重症度帯に限る。
- `exclusive_classes` の薬クラスは 1 回のカテゴリ抽選 (そのクラスから多くて 1 剤)、それ以外はエントリの `probability` (既定 1.0) による独立のベルヌーイ抽選。ガイドラインがその stage で薬を使うとする場合 (`required_coverage`) は、乱数なしで 1 剤を補う。
- がんコード (`C..`) では、`chemo_regimens.yaml` の実施中の化学療法レジメンと薬剤クラスが重なる経口薬を無効にする。
- 各候補は `drug_safety` で、既に選んだ薬、患者の慢性疾患 (stage を考慮)、記録されたアレルギーと照合する。skip 判定の候補は除き、`safety_skip_log` に記録する。ペア規則に残す側がある場合 (抗凝固薬と NSAID) は、どちらを先に導出しても残す薬が残り、他方は外される。
- 導出した一覧を、人物が既に持つ内服薬と (薬名で) 統合する。人物が既に服用するクラスの薬は追加し直さない。未解除の hold (`held_medications`) の薬とアレルギーのある薬は外し、3 剤の抗血栓療法は減らす (`drug_safety.limit_triple_antithrombotic`)。
- 妊娠中ビタミン・鉄剤 (`Z34` エントリ) は、妊娠中、または終了後 `perinatal.yaml` の `lifecycle.prenatal_supplement_postpartum_days` 以内の間だけ導出する (`as_of_year` ごとに評価)。
- 活性化時点の一覧は `baseline_chronic_medications` にも保存する (腎機能による hold の再開ロジックが使う)。

### 連絡先、配偶関係、人口統計

- **配偶関係** は `locale/<cc>/marital_status.yaml` の国勢調査の表 (性別と年齢帯別) から、人物単位の stream で一度だけ引き、人物に保持する。表の `adult_min_age` 未満の人物には、表の未成年用コードを付ける。
- **緊急連絡先** (成人): 人物単位の stream (`seeding.emergency_contact_seed`) から一度だけ、配偶関係に条件付けて引き (未婚・離別・死別の人は配偶者を連絡先にしない)、人物に保持する。連絡先は氏名、性別、v3-RoleCode、姓・名の分割を持つ。連絡先の携帯電話は専用の stream から引く。
- **保護者** (未成年): 未成年は親を連絡先とし (`emergency_contact.minor_relationships`)、`seeding.guardian_contact_seed` から一度だけ引いて人物の `guardian_contact_*` に保持する。シミュレーション内で出生した子は母のままとする。
- **就業状況**: 6 歳未満は空、6〜17 歳は `student` (`demographics.yaml` の `employment_status.minor`)、65 歳以上は `retired`、それ以外は `employed`。
- **保険種別**: `insurance_distribution` の該当年齢帯の重みから `rng.choice` を 1 回。identity レコードを持つ人物では、identity の現在の加入区分で上書きする。
- **人種・民族**: 人物に保存された値を読む。`demographics.yaml` の `race_distribution` / `ethnicity_distribution` から引くのは、これらを持たない手組みの人物だけ。
- **ヘルスリテラシー**: `Normal(0.6, 0.15)` を小数 2 桁に丸める (clamp しない)。
- **喫煙、飲酒、職業、血液型、Rh 因子** は人物から引き継ぐ。

### 維持透析マーカー

`N18` の stage が `CKD G5` の人物は、国別の割合 (`locale/<cc>/maintenance_dialysis_share.yaml`) で維持透析中として印を付ける。どの人物に付くかは人物 ID と salt の SHA-256 値で決まるので、乱数 stream は動かない。印は一度付くと外れない。印の付いた人物には、CKD の問題に並べて `Z99.2` の状態 Condition が付く。印の付く人数は `N18` の有病率と開始ステージ構成で決まる。日本は診断済み CKD の有病率が低く、その約半数が透析中であるため、独自の開始構成 (`locale/jp/stage_initial_distribution.yaml`、`CKD G5` 約 60 %) を持つ (Issue #5065)。米国も診断済み CKD (成人の約 2.4 %) を持ち、透析人口を全国の人数に保つため独自の開始構成 (`locale/us/stage_initial_distribution.yaml`、`CKD G5` 約 14 %) を持つ (Issue #5069)。

### 決定性

プロファイルは、人物、呼び出し側の `rng`、`as_of_year`、`master_seed` の関数である。simulator は呼び出し側の stream を人物ごとに導出する (`derive_phase_rng(master_seed, PHASE_INPATIENT_SIM, "activate|<person_id>")`)。バイタル、自宅内服薬、配偶関係、緊急連絡先、保護者、透析マーカーは各自の stream を持つので、後の年に疾患が追加されても変わらない。

---

## モジュール間の注記

- **physiology**: `initialize_state` は `renal_reserve`、`cardiac_reserve`、`hepatic_reserve` を臓器機能の初期値として受け取り、各慢性疾患の `STAGE_SEVERITY` スコアを疾患別の分岐で適用する。
- **clinical_course**: `immune_reactivity` と `treatment_sensitivity` が経過の変化量を調整し、せん妄・DVT の合併症ルールが `delirium_susceptibility` と `dvt_susceptibility` を読む。
- **order / drug_safety**: `allergies`、`current_medications`、`drug_metabolism_rate` が薬剤選択を制約する。
- **observation**: `baseline_vitals` は受診時のバイタルサインの基準になる。

## 未実装

このページの以前の設計は、コードが行わないことをいくつか述べていた。探す人がいないよう、ここに挙げる。

- 再来患者のための独立した再活性化アルゴリズム (年齢による予備能の低下)。後年の活性化は新しい活性化である。
- このモジュールの関数としての `generate_physiological_profile`、`generate_body_metrics`、`derive_baseline_vitals`、`apply_pregnancy_adjustments`、`create_newborn`。妊娠によるベースラインバイタルやプロファイルの補正はここでは行わない。新生児は `simulator/perinatal.py::_build_newborn_patient` が作り、`population/newborn.py::register_newborn` が登録する。
- 疾患別の予備能の乗数 (CKD、心不全、肝硬変)、自己免疫疾患・免疫抑制患者の免疫反応性の補正、性別やリテラシーによる症状報告バイアスの変化、静脈血栓症の既往や BMI による DVT 易罹患性の加算、β遮断薬や年齢によるベースラインバイタルの補正。
- activator でのアレルギーの抽選と家族歴。アレルギーは `allergy` モジュール、家族歴は `family_history` モジュールが扱う。
- 紹介状の文脈、過去受診の取り込み、小児プロファイルの項目 `guardian_required` と `vaccination_history`。
- 自宅内服薬の割り当てにおける CYP2C19 表現型による用量調整と国別の処方集の選好 (YAML は国と年齢で薬を除外するだけ)。
