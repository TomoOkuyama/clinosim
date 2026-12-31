# `clinosim.modules.longitudinal` — 患者状態の年次 trajectory engine

## 目的

この module は、属性ごと・aging pass ごとの trajectory コードを置き換える 1 本の engine で、少数の数学パターン (AR(1) / Markov / event) を属性別 yaml に適用する形で記述する。alive な人物 1 人・sim 年 1 年ごとに `YearSnapshot` が 1 件 `PersonRecord.longitudinal_history` に書き込まれ、encounter emit 側は `state_at(person, when)` でその年のスナップショットを引く。

属性は HbA1c (AR(1))、Markov stage transition (CKD / COPD / 心不全 / IHD / 認知症 / 肝 / Parkinson / AF / MS / 脳卒中後遺症 / 癌 stage)、event firing (成人慢性疾患 onset、DM 合併症 onset、治療エスカレーション)、追加の AR(1) latent (BMI drift、LDL、SBP) で、3 pattern すべて稼働している。

## スコープ

- **担当**: `YearSnapshot` dataclass、trajectory の 3 pattern (AR(1) 連続・Markov stage transition・event firing)、属性別 yaml loader と依存グラフの topological sort、`advance_one_year` / `state_at` / `initial_snapshot` の 3 エントリ、Layer-1 seed + aging driver からの呼び出し。
- **担当外**: encounter 内の sub-year 補間 (未対応)、地域死亡 (`population.aging.advance_population` が `population.mortality` 経由で 1 人 1 年 1 回 draw)、小児 growth chart (`anthropometric_reference.yaml` + per-encounter FHIR anthropometric emit が担当)。

## 公開 API

```python
from clinosim.modules.longitudinal import (
    YearSnapshot,           # 年次状態コンテナ
    advance_one_year,       # (person, year, year_rng, *, multiplier_fn=None, country) -> 新 YearSnapshot
    state_at,               # (person, when) -> YearSnapshot
    latent_at,              # (person, when, name) -> float | None (Issue #4550)
    initial_snapshot,       # (person, year, init_rng, *, country) -> 初回 YearSnapshot
    yearsnapshot_from_dict, # dict -> YearSnapshot (deserialise helper)
    record_fixed_stage,     # (history, code_base, stage, *, from_year): ladder を持たない stage を記録する
)
```

本態性高血圧には年次の ladder が無い (Issue #4764)。stage は 1 回だけ引き (活性化、または実行中に加わった code は `seed_missing_stages`)、その問題が最初にリストに載った年以降の snapshot に書き、`advance_one_year` が後の年へ引き継ぐ。

`patterns/` (`ar1.py` / `markov.py` / `event.py`、`PATTERN_REGISTRY` で dispatch)、`loader.py` (yaml → `AttributeSpec`)、`med_lookup.py` (event の `emits_meds` 薬剤名 → `chronic_medications.yaml` 由来の `HomeMedication`)、`snapshot.py` (`clinosim.types.longitudinal` で定義された `YearSnapshot` dataclass と deserialiser の再 export) は内部実装で、3 つの entry 関数が安定した契約。

## 決定性

- 毎年 1 本の `np.random.Generator` を caller が渡す (`advance_population` / `generate_population`)。属性は `depends_on` の topological order で逐次 draw。event yaml はすべて同じ generator から引く。新規 ICD 獲得時の base 常用薬追加は patient 単位の `chronic_medication_seed` を使い、その年の本人の `country` と年齢で選ぶ (Issue #3253: `locale_exclude` と薬剤の年齢帯が効くので、JP の新規うつ病に fluoxetine は付かない)。
- `population.aging.advance_population` は `advance_one_year` に、その年の life-event generator から人ごとに spawn した子 (registry 内の位置で決まる) を渡す。Layer-1 の `initial_snapshot` は集団の generator から引く。
- `state_at(person, when)` は純関数 (RNG なし、`longitudinal_history` を走査して該当年を返し、無ければ `IndexError`)。
- `advance_one_year` は空 history / duplicate year / backward year で `ValueError`。前方への年 gap は許容。

## 依存

- `clinosim.modules.longitudinal.patterns` — pattern registry。
- `clinosim.modules.longitudinal.loader` — yaml → `AttributeSpec`。
- `clinosim.types.population.PersonRecord` — mutation target、`clinosim.types.longitudinal` — `YearSnapshot`、`clinosim.types.patient` — `ChronicCondition`, `HomeMedication`。
- `clinosim.seeding` — `longitudinal_stage_seed` (実行中に加わった code の最初のステージ、`seed_missing_stages`)、`clinosim.determinism` — `default_rng`。
- `clinosim.modules.patient.activator` — `derive_home_medications` (lazy import。新規 ICD 獲得時の base 常用薬)。
- `clinosim.modules.drug_safety` — `discharge_reconciliation_rules`, `check_candidate_against_active` (lazy import。既に服用中の class と重複する新規薬は追加しない)。
- `clinosim.modules.population.condition_mutex` — `apply_depression_mutex` (lazy import。F33 onset で F32 を除去)。
- `clinosim.locale.loader` — `load_chronic_medications`、`clinosim.codes.drugs` — `drug_key`, `find_drug`。
- `clinosim.datafiles` — `load_data_yaml` (loader)。
- `clinosim.modules.clinical_course` — `risk_factors` (`compile_risk_factors`, `resolve_person_risk_condition`) と `predicates` (`parse_comparison`, `compare`)。イベントの `risk_factors` の一覧 (`docs/design-guides/decision-points-spec.ja.md` §3)。
- `clinosim.locale.shared.longitudinal/` — 属性別 yaml。
- `pydantic` — yaml schema 検証。
- `numpy` — RNG + math。
- `clinosim.modules.observation` — `canonical_lab_name`（関数内の遅延 import）。
- `clinosim.modules.physiology` — `estimated_gfr`（関数内の遅延 import）。
- `clinosim.modules.renal` — `aki_course`, `load_aki_response_rules` (`aki_response.py`、関数内の遅延 import): CKD stage の再記述は、その record の AKI 経過が活動中に採取した eGFR 結果を除く (Issue #4549)。

## データファイル

`clinosim/locale/shared/longitudinal/` 配下の属性別 yaml (loader は `*.yaml` を再帰 glob):

- `hba1c_trajectory.yaml` — E11 / E10 成人向け HbA1c AR(1) latent。DCCT/EDIC、ADVANCE、Wu 2023 meta-analysis で calibrate。詳細は yaml 内の `source:` ブロック。
- `anthropometry/bmi_drift.yaml`、`labs/ldl_trajectory.yaml`、`vitals/sbp_trajectory.yaml` — 追加の AR(1) latent。
- `stage/*.yaml` — Markov stage 属性 19 件。国は `locale/<cc>/stage_initial_distribution.yaml` で、stage 付き疾患の開始ステージ構成 (年ごとの遷移は対象外) を置き換えられる (日本と米国は CKD で使用、Issue #5065・#5069)。期間中に発症した疾患は、stage ファイルの `new_case_states` のステージから始まる (CKD は G1〜G3a、Issue #5318)。発症イベントの年齢別の年間発症率も `locale/<cc>/chronic_onset_rates.yaml` で置き換えられる (日本と米国は CKD)。ファイルの無い国は共通の値のまま。
- `event/*.yaml` — event 属性 35 件 (慢性疾患 onset `*_onset.yaml` 32 件 + DM 合併症 3 件)。
- `med/*.yaml` — 治療エスカレーション event 6 件 (DM / HTN / 脂質)。

## ディレクトリ構造

```
clinosim/modules/longitudinal/
  __init__.py      公開 5 名を再 export
  engine.py        advance_one_year / state_at / initial_snapshot + event の副作用 (base 常用薬、うつ病 mutex)
  loader.py        yaml → AttributeSpec + depends_on の topological sort
  med_lookup.py    resolve_med_name — event の emits_meds 薬剤名 → HomeMedication
  stage_refresh.py post-records enricher `stage_refresh`: 各 record の CKD G 分類を、KDIGO の慢性期間にわたってその分類を保った eGFR 結果 (と各 creatinine 結果から計算した eGFR。`creatinine_egfr` を narrative と共有。AKI が活動中に採取した結果は除く、`chronic_ckd_stage`) から、HbA1c の stage を最新の HbA1c から再記述 (Issue #3273, #3466, #4549)
  ckd_stage_reserve.py `renal_reserve_for_ckd_stage` / `profile_for_ckd_stage`: 普段のクレアチニンの eGFR が、記載された CKD 病期の区分に入るような、その年の腎予備能 (`stage_from_labs.yaml` の `ckd.stage_egfr`)。患者の活性化と、病期のついた N18 を問題リストに加える入院が設定する。これにより下の病期更新が言い直すのは腎臓が変わった場合だけになる (Issue #5347)
  snapshot.py      YearSnapshot / yearsnapshot_from_dict の再 export (clinosim.types.longitudinal)
  patterns/
    __init__.py    PATTERN_REGISTRY
    ar1.py         AR(1) 連続 latent
    markov.py      Markov stage transition
    event.py       event firing
```

`audit.py` は存在しない。属性 yaml は `clinosim/locale/shared/longitudinal/` 配下にあり、`reference_data/stage_from_labs.yaml` が `stage_refresh.py` の検査から stage への規則 (eGFR からの KDIGO 2024 CKD G 分類、eGFR の計算元となる creatinine 検査と単位、HbA1c stage の書式) を持つ。`stage_refresh` enricher (POST_RECORDS、order 900、乱数を引かない) は各 record の `chronic_conditions[].stage` を、その record の終了時点で分かっている stage の検査結果から書き直す。HbA1c の stage は最新の HbA1c から、CKD の stage は `chronicity_days` (90。KDIGO 2024: CKD は「少なくとも 3 か月持続する」異常) を超える期間にわたる eGFR 結果だけから書き直し、その record の AKI 経過 (`renal.aki_response.aki_course`) が活動中に採取した結果は除く。より悪い (またはより良い) stage にするには期間内のすべての結果がその stage にあることを要する (Issue #4549)。後の record は前の record が記した stage から始めるので、期間が混在しても元の stage に戻らず、`severity_score` も書き直した stage に合わせる (Issue #4764)。該当する検査が無い、または期間が足りない record はエンジンの stage のままとする。

## Enricher 配線

年次 engine (`engine.py`) は enricher ではなく、[`clinosim/seeding.py`](../../seeding.py) の `ENRICHER_SEED_OFFSETS` にも entry を持たない。population 生成と aging の中で実行され (caller 統合を参照)、caller が渡す generator から引く。`stage_refresh.py` は [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) に `name="stage_refresh"`、`stage=POST_RECORDS`、`order=900` で登録される (読み取る検査が確定するよう他の全 POST_RECORDS enricher の後。常時 on、乱数を引かない)。

## caller 統合

- `clinosim.modules.population.engine.generate_population` — Layer-1 生成時に全 alive 人物で `initial_snapshot` を呼ぶ。
- `clinosim.modules.population.aging.advance_population` — 地域死亡 draw と残りの aging pass の後に `advance_one_year` を 1 人 1 年 1 回 (Markov 遷移率に `multiplier_fn=_comorbidity_multiplier` を渡す)。
- `clinosim.modules.physiology.engine.derive_lab_values` — `hba1c_latent` を `state_at(person, when).continuous["hba1c"]` から読み、yaml の per-encounter noise (sigma 0.20 %) を overlay。
- `clinosim.modules.patient.activator._derive_chronic_conditions` — DM stage 文字列を当該年スナップショットから構築。
- `clinosim.modules.patient.activator.activate_patient` と `clinosim.modules.physiology.engine.ldl_latent_at` — 受診年の BMI、SBP、LDL の latent を `latent_at` で読む (Issue #4550)。latent の AR(1) step は、前年までに発火した治療 event の `latent_effect` (SGLT2 阻害薬・基礎インスリン追加後の HbA1c 低下) を加える。

## 関連 module

- `clinosim.modules.population.aging` — 残りの aging pass (`_stroke_sequela_promotion`、`_allergy_drift`) と地域死亡 draw (`population.mortality.sample_community_death`) を保持。旧 `_annual_chronic_onset` / `_disease_progression` は本 engine の event / Markov 属性に移行済み。
- `clinosim.modules.physiology.engine` — HbA1c / glucose emit。
- `clinosim.modules.patient.activator` — Layer-2 PatientProfile 構築。

## テスト

`tests/unit/modules/longitudinal/` 配下。詳細は英語 README 参照。
