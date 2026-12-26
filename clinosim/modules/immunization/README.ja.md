# `clinosim.modules.immunization` — ワクチン接種歴合成

## 概要

国別 (CVX ベース) の接種スケジュール (最低年齢、プログラム開始日、頻度、
月、EHR 保持期間、年齢 × 性別 coverage) を元に、患者ごとの接種歴 (成人
スケジュール、小児定期 series、US では妊娠時の母体 Tdap) を生成し
`CIFPatientRecord.immunizations` に格納、可能なら各接種を encounter に
紐付ける AD-55 Base (always-on) モジュール。下流の FHIR + CSV adapter が `Immunization`
リソースと `immunizations.csv` を出力する。実 EHR 挙動に合わせ、
一部のスケジュール接種は明示的な拒否 (`status="not-done"`) として記録される。

## Scope

- **In scope**: schedule エントリごとの `annual` / `every_n_years` /
  `once` / `pediatric_series` サンプリング、年齢 × 性別 coverage lookup
  (小児 series は dose 単位の周辺接種率 `coverage_by_sex` を前の回の接種に
  条件付けて抽選 — Issue #3288)、接種日配置 (annual →
  `seasonal_distribution` から月を抽選、無ければ固定 `season_month`、
  その月の日は適格範囲内の診療日から患者・ワクチン・シーズンの sha256 で選ぶ
  (draw なし。enricher が呼ぶ `generate_immunizations_for_country` が country を取る、Issue #3683)、
  every_n_years → `interval_years` step、once → `wave_epochs` があれば
  epoch/月を抽選、無ければ資格期間内で uniform、pediatric_series →
  dose ごとの `[age_days_min, age_days_max]` 窓を標準 well-child 受診
  月齢に snap、1 回欠けた series は以降打ち切り、各回は前の回から
  `min_interval_days` 以上空ける — Issue #3001)、US 母体 Tdap (CVX 115、
  中絶以外の各妊娠の 27–36 週、coverage 0.78)、
  `IMMUNIZATION_NOT_DONE_RECORDING_RATE` レートでの拒否記録、既存
  encounter への紐付けと window 内 orphan への付随接種 encounter 合成
  (「Encounter 紐付け」節参照)、合成 lot number 生成 (構造 placeholder、
  正式 batch ではない)、閏日 (Feb 29) 生まれの非閏年 Feb 28 clamp、
  任意 `history_years` の EHR 保持期間 (flu → 10 y 等)。
- **Out of scope**: キャッチアップ受診以外での小児のキャッチアップ接種 (「Encounter 紐付け」節参照)、副反応 / 副作用生成、
  simulator の encounter loop での接種受診スケジューリング (接種
  encounter は enricher が事後合成するのみ)、
  FHIR / CSV serialization ([`clinosim.modules.output`](../output/README.ja.md))、
  CVX の表示テキスト
  ([`clinosim/codes/data/cvx.yaml`](../../codes/data/cvx.yaml))。

## Public API

`__init__.py` は空。呼び出し側は engine + enricher から直接 import:

```python
from clinosim.modules.immunization.engine import (
    generate_immunizations,          # (patient, schedule, as_of, rng, nurse_ids=None, record_start=None)
    generate_immunizations_for_country,  # (country, patient, schedule, as_of, rng, nurse_ids=None, record_start=None); 接種を診療日に置く (#3683)
                                     #   -> list[ImmunizationRecord] (接種日昇順)
    generate_pregnancy_tdap,         # (patient, as_of, rng, country, default_nurse="")
                                     #   -> list[ImmunizationRecord] (US のみ)
    load_schedule,                   # (country) -> {vaccine_name: {cvx, min_age, frequency, ...}}
    vaccine_yj,                      # (country, cvx) -> JP がそのワクチンの記録に使う YJ コード (無ければ "") (Issue #4978)
    IMMUNIZATION_NOT_DONE_RECORDING_RATE,  # 0.02
)
from clinosim.modules.immunization.enricher import enrich_immunizations
```

`load_schedule` は unsupported country に対して `{}` を返す。
enricher は空 map で no-op。

## 決定論

- サブ seed オフセット `0x494D` (`"IM"`)。
  [`clinosim/seeding.py`](../../seeding.py) の
  `ENRICHER_SEED_OFFSETS["immunization"]` に登録済み。
- 患者単位 RNG:
  `derive_sub_seed(master_seed, offset, patient_id)`。患者主 RNG 列は
  消費しない。`generate_immunizations_for_country` と
  `generate_pregnancy_tdap` はそこから 1 回だけ draw し、接種枠 (ワクチンと
  シーズン、系列の回、間隔年、1 回限りのワクチン、妊娠) ごとに独立した
  stream を与える。そのため終了日より前に入る枠の数は他の枠に影響しない
  (Issue #5163)。
- 小児 dose は well-child anchor 月齢 + 決定論的 0..+6 日 scatter
  (`_det_hash(pid, anchor) % 7`) に snap。
- 付随接種 encounter の id は
  `ENC-VAX-{patient_id}-{sha256(patient|date|synth-vax)[:12]}`。
  (患者, 日付) で key するため同日の接種は 1 encounter に集約される。
- **Lot number は SHA-256 で決定論化 (Python builtin `hash()` は使わない)**。
  Python 標準の文字列ハッシュは interpreter 起動ごとに salt される
  (`PYTHONHASHSEED`) ため、同一 seed でも lot number が run 間で変わる
  drift があった。`engine.py` の `_det_hash` が lot number 生成を担当する。
- **接種日を動かした接種は新しい日付の lot を持つ** (Issue #3282)。lot
  `L<MFR>-<YYYYMM>-<BATCH>` は接種月を含む。`occurrence_date` を動かす経路
  (接種 visit への紐付け、encounter への移動、診療日への移動) はすべて
  `engine.redate` を通り、実施済みの接種の lot をスケジュール項目の CVX
  (`lot_cvx_by_cvx`) で新しい日付から再生成する。接種日より後の月の lot は生じない。
- 担当看護師 (`administered_by`) の割り当ては
  `nurse_ids[sum(ord(c) for c in patient_id) % len(nurse_ids)]` で
  決定論的に選出 (実 JP practice に整合)。

## 累積記録レート vs シーズン単位レート

schedule YAML の `coverage_by_age_sex` は **1 回スケジュール分の接種確率**
を保持している。annual (flu) の場合は **per-season 接種率** (MHLW 接種率統計
/ CDC FluVaxView と一致)、`once` の場合は「これまでに接種済み」の生涯到達率。

**集計 audit 値を誤読しないこと。** `history_years=10` により annual flu の
10 年分が保持されるため、65+ 患者が flu の Immunization を ≥1 件持つ確率は
per-season 0.55 でも ≈1.0 に達する。COVID と PPSV23 の once 抽選と合わせて、
「65+ 患者のうち ≥1 Immunization 記録を持つ割合」の集計値は 100% に近づく。
これは正しい EHR 挙動 — 病院通院中の高齢患者は複数年の接種歴を carrying して
いるのが実態。

その集計値を per-season 統計 (MHLW インフルエンザ 65+ ~53% 等) と比較する
のは apples-to-oranges 誤り。正しい audit は per-vaccine, per-scheduled-dose
レートを比較する:

```python
# annual: 総接種数 / (対象患者数 × history_years)
# once:   接種済患者数 / 対象患者数
```

audit script
[`scripts/audit_realworld_stats_jp.py`](../../../scripts/audit_realworld_stats_jp.py)
はこの正しい metric を用いる。

## Snapshot (AD-32)

`as_of = ctx.config.snapshot_date` があればその日、なければレコード内
最終 encounter の入院日 (どちらも無ければ `ValueError`)。いずれも患者の
`date_of_death` で上限を切る。接種歴は `as_of` で終わり、確定した接種日が
それより後の接種は出力しない。

**ある日までの接種は、run の終了日がどれだけ後でも変わらない**
(Issue #5163。差分生成の前提)。E1 < E2 の任意の 2 つの終了日について、E1 以前の
日付の接種 (ワクチン、日付、lot、status、回数、encounter、担当者) は両方の run で
同一になる。

- engine は接種枠ごとに独立した stream から draw し、enricher は `as_of` の
  5 年先までスケジュールを引いて各接種の最終日付を決めてから `as_of` で切る。
- 基準日が必要な値 (`history_years` の保持期間、1 回限りのワクチンの coverage を
  読む年齢と配置する年) は、終了日ではなくレコードの開始日
  (`config.time_range[0]`) から測る。1 回限りのワクチン (`wave_epochs` があればその
  epoch、無ければ一様) は、その開始日の 2 年後 (資格を得た日の 1 年後の方が遅ければそちら) までに配置する。
- 接種は接種日以前の受診にだけ移し (下記)、予防接種受診は受診日以降が期日の
  接種だけを引き寄せる。
- インフルエンザ受診がシーズンを決めるかは、最新レコードではなくその年時点の
  患者 (年齢、1 月 1 日までに発症した疾患) で判定する。
- 退院がまだ無い入院は、その期間の日付の接種を受け持つ。

## Encounter 紐付け

`enrich_immunizations` は患者の全レコードから encounter を集約し、
各接種を紐付ける (決定論、rng なし):

1. 入院期間内の接種日はその入院に紐付け、日付は維持 (新生児室での
   B 型肝炎出生時接種など)。その接種は入院時のオーダーにもする
   (`_order_stay_doses`、Issue #3688: ワクチンの `order_drug_id` の薬剤オーダー。
   `Immunization` が投与記録なので薬剤投与記録は作らない。Issue #3831:
   オーダーは接種日付で、接種と同時に終了するので MedicationRequest は `completed`)。
2. `visits.bind_to_vaccination_visits` (Issue #2868): 受診理由 `Z23` の
   外来受診は、その受診で行った接種を記録する (接種日は受診日)。シーズンの
   インフルエンザ接種はそのシーズン最初のインフルエンザ予防接種受診
   (`flu_vaccination` encounter condition) に付け (engine が接種を引いて
   いなければ新規作成)、同シーズンの他のインフルエンザ記録は残さない。
   healthcare calendar が受診を提供する人 (その年の
   `visits.is_flu_visit_candidate`) では、受診期間 (10〜12 月) の開始が
   シミュレーション内にあるシーズンは受診で行った接種だけを持つ (受診抽選が
   そのシーズンの判断で、engine の接種は重ねない)。抽選された拒否は、受診が
   無ければ受診期間の最終診療日に記録する。それ以外では、受診日より前の日付の
   接種・拒否はそのまま残り、受診は何も追加しない。どのシーズンも
   インフルエンザ記録は最大 1 件。小児予防接種受診は、受診時の年齢が
   接種年齢窓に入る `pediatric_series` の接種を記録する (期日が受診日以降で、
   より早い受診が受け持たない engine の接種を前倒しするか、系列が継続中 —
   1 回目か前回接種済み — なら新規作成)。受診日より前の日付の接種・拒否は
   その時点のもので動かさない。何も接種しない受診は、期日の回を not-done と
   して記録する。小児スケジュールが `catch_up` とする受診 (就学前・思春期、
   Issue #3282) では、接種が遅れている系列 (受診前に 1..k 回接種済みで拒否の
   記録なし) に次の k+1 回目も接種する。条件は受診時の年齢がその回の接種窓の
   開始に達し、系列の `catch_up_max_age_days` 以内で、k 回目からの最小間隔を
   満たすこと。系列の継続であってやり直しではなく、1 受診で 1 系列 1 回まで。
3. それ以外は、接種日までの 120 日 (当日を含む) で**最も早い**外来 encounter に
   移して `encounter_id` を記録する。後の受診には移さない。最も早いものを
   選ぶことで、選択は選ばれた日までに行われた受診だけで決まる。インフルエンザは
   同じ月の中に限る。ワクチンの `min_age_days` 下限より前の encounter には
   移さない。同じワクチンの別の回がある日、系列の順序を崩す日、隣の回との
   間隔が `min_interval_days` 未満になる日にも移さず、該当する encounter が
   無ければ元の接種日のまま残す (Issue #3001)。系列の回は schedule の
   窓 (`age_days_min`〜`age_days_max`) の外へは移さない。engine が同じ日に
   した回 (同じ well-child 受診で同時期の乳児系列) は全て同じ受診へまとめて
   動かし、動かせなければ全て元の日のまま残す (Issue #3567)。急性疾患の受診・
   発熱のある受診にも移さない (Issue #3655): 小児受診の `visit_condition_id` が
   小児スケジュールの `presentations` のいずれか
   (`pediatric.calendar.is_acute_illness_condition`)、または当日の体温が
   `reference_data/vaccination_precautions.yaml` の `febrile_celsius` (38.0 C) 以上の
   受診 (`enricher.acute_visit_encounter_ids`)。その接種は well・予防接種・
   フォローアップ受診に付くか、無ければ専用の `ENC-VAX-*` 受診になる。

救急外来で行った破傷風トキソイド (1 回限りの指示で ED が投与を記録) も
Immunization にする (Issue #3685): `enricher.ed_vaccine_doses` が、
`reference_data/ed_vaccine_doses.yaml` の `drug_cvx` の薬 (`tetanus_toxoid` →
CVX 35) の投与済み記録ごとに、投与日付・指示の encounter に紐付けた completed の
接種を、合成ロットと投与した看護師付きで、複数レコードが持っていても患者ごとに 1 回だけ
追加する。その後 `after_wound_dose_days` (1826 日 = 5 年) 以内の予定された破傷風含有
接種 (`tetanus_containing_cvx`: 35・113・115) は行わない (`drop_wound_covered_doses`。
母体 Tdap と小児系列は対象外)。rng draw なし。

紐付かず simulation window 開始 (`config.time_range[0]`) より前の接種は
`primary_source=False` とし未紐付けのまま残す。window 内の orphan には
外来 `ENC-VAX-*` encounter (department `primary_care`、入院時診断 `Z23`、
attending は primary-care 医師 roster から決定論選出) を合成する。この受診は
それ自体が 1 つの CIF レコードで、受診・バイタルサイン・レコードが持つ接種を含み、
患者プロファイルは受診日以前の最新レコードのもの (Issue #5177)。追加があれば
`document.engine.document_enricher` を再実行して文書 stub を付与する。

**何も接種しない予防接種受診** (受けるべき接種が受診前にすべて済んでいて、接種も
拒否も記録しないもの) は、そのレコードごと出力に含めない (Issue #5185)。

**レコードが持つ接種** (Issue #5177): レコード自身の日付 (最初の encounter の退院日、
なければ入院日) 以前の接種と、そのレコードの encounter で行った接種。simulation window
より前の接種は全レコードが持つ。したがって後日の接種は過去のレコードを変えない。FHIR
出力は各接種を 1 回だけ書く (resource id は患者・ワクチン・日付から決まる)。
`immunizations.csv` はレコードと接種の組ごとに 1 行。

合成した `ENC-VAX-*` encounter は `duration_minutes` (15、`reference_data/vaccination_visit.yaml`、Issue #3656) の長さを持ち、接種前の確認と接種はその期間に入る。FHIR builder は、主 encounter の期間外に測定したバイタルセットを、その時刻を期間に含むレコード内の別の外来 encounter に付ける (`ed_reattribution.vital_sign_encounter_id`)。受診は接種日の `start_hour` (10:00) に始まるが、同日に患者の別 encounter と重なる場合は、その encounter の終了時刻 (重なりが続けば繰り返し) から始まる。それが `clinic_close_hour` を過ぎるときは `clinic_open_hour` 以降の最初の空き枠に置く (`vaccination_visit_start`、RNG なし、Issue #4781)。

合成した各 `ENC-VAX-*` encounter には接種前のバイタルサイン (Issue #3464) も
付く。受診時刻の `VitalSignRecord` 1 件で、小児は体温と脈拍、成人はさらに血圧
(`locale/shared/chronic_followup.yaml` の `_visit_vitals`)。患者の生理状態から
encounter id を seed とする sub-RNG で導出するため、既存 stream に draw は増えない。

`Z23` は CIF が予防接種受診に記録する ICD-10-CM の "Encounter for
immunization"。WHO ICD-10 (JP 出力) の `Z23` は単独の細菌性疾患のみを指すため、
`visits.vaccination_visit_reason_codes(country, cvx_codes)` が JP の受診に、
そこで接種したワクチンごとの予防接種の必要性コードを与える
(`locale/jp/code_mapping_vaccination_reason.yaml`: インフルエンザ Z25.1、
COVID-19・水痘・ロタウイルス Z25.8、日本脳炎 Z24.1、B型肝炎 Z24.6、MR Z27.8、
四種混合 Z27.3、BCG Z23.2、Hib・肺炎球菌 Z23.8、紐付くワクチンがなければ
Z26.9)。FHIR の Encounter・Procedure の `reasonCode` がこれを使い、US 出力は
`Z23` のまま (Issue #3008)。

## 依存

- `clinosim.modules._shared` — `get_attr_or_key` / `set_attr_or_key`。
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`。
- `clinosim.types.encounter` — `ImmunizationRecord` (engine 関数内で
  遅延 import)、付随 encounter 用の `Encounter` / `EncounterStatus` /
  `EncounterType`。
- `clinosim.codes` — `system_key_for` (enricher)。CVX 表示 lookup は
  FHIR builder 側で行う。
- `clinosim.countries` — `is_jp` (enricher)、`clinosim.locale.i18n`
  — `t`。
- `clinosim.age_bands` — `lookup_age_band`。
- `clinosim.datafiles` — `load_data_yaml` (schedule YAML)。
- `clinosim.determinism` — 患者単位 sub-RNG の生成。
- `numpy` — coverage サンプリングの `np.random.Generator`。
- `hashlib.sha256` — `_det_hash` 経由、lot number 決定論化。

他 module への依存は enricher 内の遅延 import のみ:
`clinosim.modules.staff.engine.scoped_nurses` (`administered_by` を
選ぶ外来 (primary care) / 病棟の看護師 pool) と
`clinosim.modules.document.engine.document_enricher` (付随 encounter
の文書生成)。
`visits.py` は `clinosim.modules.pediatric.calendar.catch_up_visit_reasons`
(キャッチアップ受診のラベル、Issue #3282)、`clinosim.modules.population`
(インフルエンザ受診の対象者と月)、`clinosim.modules.encounter.protocol`
(インフルエンザ受診の主訴) を遅延 import する。
- `clinosim.modules.encounter` — 追加で `load_encounter_condition`（関数内の遅延 import）。
- `clinosim.modules.observation` — `age_in_completed_months`（関数内の遅延 import）。
- `clinosim.modules.pediatric` — 追加で `is_acute_illness_condition`。
- `clinosim.modules.physiology` — `derive_observed_vitals`, `initialize_state`（関数内の遅延 import）。
- `clinosim.modules.population` — 追加で `FLU_VAX_MONTHS`, `is_flu_vaccination_candidate`（関数内の遅延 import）。

## 定数と設定

- module レベル定数 (`engine.py`):
  - `IMMUNIZATION_NOT_DONE_RECORDING_RATE = 0.02` — coverage draw
    失敗時に `status="not-done"` を明示記録する per-scheduled-dose
    確率。silent no-show と区別された、記録された拒否 / 延期を表す。
    `annual` / `every_n_years` / `pediatric_series` ブランチと母体
    Tdap に適用。`once` ブランチにも適用 (#2207)。
- Locale schedule (本 module の `reference_data/` は `ed_vaccine_doses.yaml`・`vaccination_visit.yaml`・`vaccination_precautions.yaml`):
  - [`clinosim/locale/us/immunization_schedule.yaml`](../../locale/us/immunization_schedule.yaml)
    — CDC ACIP schedule。現状 18 エントリ: 成人 5 (Influenza,
    COVID-19 mRNA, PPSV23, Tdap, RZV Shingrix) + 小児 13
    (`pediatric_series` 12 + 小児インフルエンザ annual)。
  - [`clinosim/locale/jp/immunization_schedule.yaml`](../../locale/jp/immunization_schedule.yaml)
    — MHLW 定期接種 schedule。現状 14 エントリ: 成人 3
    (Influenza, COVID-19 mRNA, PPSV23) + 小児 `pediatric_series` 11。
- Schedule エントリ shape:
  | キー | 意味 |
  | --- | --- |
  | `cvx` | CDC CVX コード (文字列)。 |
  | `products` | 任意の `[{cvx, from, until}]` (日付は両端含む): 接種日に使われていた製剤 (`engine.product_cvx`、Issue #2629)。US インフルエンザ / COVID-19 と JP COVID-19 (従来型 1価 CVX 208 は 2022-09-19 まで、2価 CVX 300 は 2022-09-20 から、CVX 309 は 2023-09-20 から。Issue #3014)。`cvx` は該当がないときの値。 |
  | `min_age` | 接種資格の最低年齢。 |
  | `min_age_days` | 任意。接種可能な下限 (出生からの日数、接種日で判定。Issue #2979: インフルエンザは 182 = 生後 6 か月)。これより前には接種も、予防接種受診での接種も、より早い encounter への snap も、healthcare calendar のインフルエンザ予防接種受診も無い。下限より前に引いた `annual` のシーズン月は、下限以降のシーズン最初の月へ移す。 |
  | `frequency` | `"annual"` / `"once"` / `"every_n_years"` / `"pediatric_series"`。 |
  | `interval_years` | `every_n_years` 時のみ。年間隔。 |
  | `season_month` | `annual` 時のみ。`seasonal_distribution` が無い場合の固定接種月 (既定 10)。 |
  | `seasonal_distribution` | `annual` 時のみ。シーズン内の月抽選用 `{month: weight}`。 |
  | `wave_epochs` | `once` 時のみ。`start` / `end` / `age_weight` / `monthly_curve` を持つ epoch 列。 |
  | `doses` | `pediatric_series` 時のみ。dose ごとに `age_days_min` / `age_days_max` / `dose_number` / `coverage_by_sex` (その回の周辺接種率 = その回を接種した子の割合。シリーズの後の回ほど小さいか等しい。前に抽選した回を接種した子は確率 `coverage_k / coverage_{k-1}` でこの回を接種し (`engine.conditional_dose_coverage`、Issue #3288)、シリーズ完了率が出典の全国値に一致する。US は NIS-Child / 幼稚園入園時 / NIS-Teen、JP は厚生労働省「定期の予防接種実施者数」)。2 回目以降は `min_interval_days` (前回接種からの最小日数。US は CDC General Best Practice Guidelines Table 3-1、JP は予防接種実施規則) と、前回以外の回から数える場合の起点 `min_interval_after_dose` (任意。例: JP B型肝炎 3 回目は 1 回目から 139 日)、その起点からの最大間隔 `max_interval_days` (任意。例: JP 日本脳炎 第1期初回 2 回目は 6〜28 日、Issue #3006)。生成・予防接種受診への紐付け・encounter への寄せのいずれもこの規則を守る (`engine.series_allows`)。Issue #3001。 dose に `independent_of_previous: true` と `coverage_if_previous_missed` を指定できる (JP MR 第2期: 第1期の接種歴によらず就学前 1 年間の全員に 1 回、実施要領 第2 各論 2 (1) イ、Issue #3301)。前の回を受けなかった子もこの回を抽選し (子と回から sha256 で seed した sub-RNG を使い、患者の乱数列は消費しない)、確率は `coverage_if_previous_missed` (仮定値 0.5、出典なし)。前の回を受けた子の確率は `engine.independent_dose_coverage` で、この回の周辺接種率が保たれるよう決める。`dose_number` は接種回数でなく schedule 上の位置 (第2期 = 2)。 |
  | `catch_up_max_age_days` | `pediatric_series` のみ、任意。接種が遅れた子を `catch_up` 受診でキャッチアップする上限日齢 (Issue #3282)。US は CDC Child and Adolescent Catch-up Immunization Schedule — DTaP 2555 (7 歳未満、7 歳以降は Tdap/Td)、IPV / MMR / 水痘 / B型肝炎 / A型肝炎 6938 (18 歳まで)。JP は予防接種法施行令の定期接種対象年齢 — 四種混合・五種混合と日本脳炎 第1期 2737 (生後 90 月未満)。開始が遅れると接種回数が変わる系列 (Hib、肺炎球菌) と対象年齢を過ぎる系列 (ロタウイルス、BCG、JP の B型肝炎 / MR 第1期 / 水痘) には設定しない (キャッチアップしない)。 |
  | `birth_from` / `birth_until` | 任意。その系列を適用する出生日の範囲 (両端を含む、`engine.schedule_for_birth`、生成と予防接種受診への紐付けで使う、Issue #3301)。JP: 2024-02-01 以降出生児は五種混合 DPT-IPV-Hib (`pediatric_dtap_ipv_hib`、CVX 120。定期接種実施要領 第2 各論 1 (1): 生後 2〜7 月に 20 日以上の間隔で初回 3 回、初回終了後 6〜18 月に追加 1 回)、それ以前の出生児は従来の四種混合 + Hib とし、1 人の系列を製剤をまたいで分けない (実施要領 第1 総論 (15))。 |
  | `available_from` | プログラム開始日 (`YYYY-MM-DD`)。 |
  | `history_years` | 任意。EHR 保持期間 (flu → 10 y 等)。 |
  | `program`, `routine_from_age` | JP のみ、任意 (Issue #3660): `program` は `routine` (既定) か `voluntary`。`voluntary` に併記する `routine_from_age` はその年齢から定期接種になる年齢 (インフルエンザ・新型コロナ: 65)。`engine.vaccine_program(country, cvx, age_years)` が FHIR Immunization の理由文言 (定期接種 / 任意接種) のために解決し、loader は他の値を拒否する。US ほか JP 以外は `routine`。 |
  | `first_season_second_dose` | `annual` のみ、任意: `{max_age_months, min_interval_days}` (Issue #3684。US 小児インフルエンザは 107 = 9 歳未満、28 日。ACIP: 2 回必要な 6 か月〜8 歳)。`engine.add_first_season_flu_doses` が `bind_to_vaccination_visits_for_country` (enricher の呼び出し。country 無しが `bind_to_vaccination_visits`) の最後に呼ばれ、最初の完了したインフルエンザ接種が `max_age_months` 以下で、かつ承認下限が `history_years` 内 (それ以前の接種が不明でない) の小児に、同一シーズンの診療日で `min_interval_days` 以上後に 2 回目を追加する (as-of 以後は追加なし)。`dose_number` は 1 と 2、日は sha256 選択で rng draw なし。間隔は `dose_intervals_by_cvx` に登録され、enricher の snap でも保たれる。JP は小児インフルエンザの entry が無く変更なし。 |
  | `administration` | 接種方法 (Issue #3005): `route` (`codes/data/snomed-maps.yaml` の route キー: `IM` / `SC` / `PO` / `PERCUTANEOUS`)、`dose_ml` (BCG のように添付文書に固定量がない場合は省略)、任意の `dose_ml_by_age` `[{max_age_months, ml}]` (例: JP 日本脳炎 3 歳未満 0.25 mL)。schedule 最上位の `administration_sites` が経路と月齢帯ごとの SNOMED 接種部位を与える (乳幼児の筋注は大腿、それ以外は上腕、経口は部位なし)。`engine.vaccine_administration(country, cvx, age_months)` が FHIR Immunization の `route` / `site` / `doseQuantity` に使う。 |
  | `coverage_by_age_sex` | `{"age_band": {sex: rate}}` (0-1、小児 series 以外)。 |
- CVX コード表:
  [`clinosim/codes/data/cvx.yaml`](../../codes/data/cvx.yaml)
  — 39 コード。
  FHIR system URI: `http://hl7.org/fhir/sid/cvx`。

## ディレクトリ構造

```
clinosim/modules/immunization/
  __init__.py                     空 (Public API 節参照)
  engine.py                       generate_immunizations + load_schedule + helpers
  enricher.py                     POST_RECORDS enrichment (患者単位サブ RNG)
  visits.py                       予防接種受診 (Z23) で行った接種の紐付け
  reference_data/
    ed_vaccine_doses.yaml         ED 1 回限りワクチン薬 → CVX、破傷風追加接種のリセット
    vaccination_visit.yaml        合成する予防接種受診の duration_minutes
    vaccination_precautions.yaml  febrile_celsius: 定期接種を行わない受診の基準
```

**`audit.py` は存在しない** — 国別スケジュールは `clinosim/locale/` 配下にあり
(本 module の `reference_data/` は ED のワクチン薬、予防接種受診の所要時間、接種の注意事項のみ)、`ModuleAuditSpec` は登録して
いない。検証は下記 test で担保。

## Enricher 配線

[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) の
`register_builtin_enrichers` で登録:

- `name="immunization"`, `stage=POST_RECORDS`, `order=30`,
  `enabled=lambda c: True`。
- `nursing` (order 20) の後、`family_history` (order 40) の前に実行。
  POST_ENCOUNTER の `document` enricher 実行後に `ENC-VAX-*` encounter
  を追加するため、自身で `document_enricher` を再実行する。

## Output surface (consumers)

| Consumer | 場所 | 役割 |
| --- | --- | --- |
| CSV adapter | [`clinosim/modules/output/csv_adapter.py`](../output/csv_adapter.py) (`convert_cif_to_csv`) | `record["immunizations"]` から `immunizations.csv` を書き出し。 |
| FHIR `Immunization` builder | [`clinosim/modules/output/fhir_r4/procedures/immunization.py`](../output/fhir_r4/procedures/immunization.py) | 記録ごとに FHIR R4 `Immunization` を 1 件出力。id は structural key `{patient_id}-{index}` (identifier に保持) から導出した `imm-<12hex>`、`vaccineCode` = CVX + locale 表示、`occurrenceDateTime` = 接種日、`primarySource` は記録値 (window 前の接種は `false`)、`encounter` は `encounter_id` から (emit 時キーワード照合が fallback)、`not-done` は `statusReason` PATOBJ、`dose_number` を `protocolApplied[0].doseNumberPositiveInt` に、`administered_by` が非空なら `performer` に反映、記録の `lot_number` が非空なら `lotNumber` に emit (`engine.synthetic_lot_number` が生成)。 |
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) `register_builtin_enrichers` | POST_RECORDS 登録。 |

## テスト

```bash
pytest tests/unit -k immunization -q         # engine
pytest tests/integration -k immunization -q  # enricher + FHIR 出力
```

個別ファイル:

- [`tests/unit/modules/immunization/test_immunization.py`](../../../tests/unit/modules/immunization/test_immunization.py)
  — engine サンプリング / lot-number 決定論。
- [`tests/integration/test_immunization_enricher.py`](../../../tests/integration/test_immunization_enricher.py)
  — enricher 決定論 + 看護師 roster 割り当て。
- [`tests/integration/test_fhir_immunization.py`](../../../tests/integration/test_fhir_immunization.py)
  — `Immunization` 出力の end-to-end。
- [`tests/unit/modules/immunization/`](../../../tests/unit/modules/immunization/)
  — encounter 紐付け、付随接種 encounter、同日統合、文書 dispatch、
  well-child 集約、US 小児 schedule、妊娠 Tdap、予防接種受診での接種。

## Ownership

`maintainers@` — 詳細は
[`CONTRIBUTING.md`](../../../CONTRIBUTING.ja.md)。

英語版: [`README.md`](README.md)。
