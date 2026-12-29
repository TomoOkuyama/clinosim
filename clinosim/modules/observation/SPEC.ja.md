# observation — 検査値・フラグ・観測層のレコード

> 英語版 [`SPEC.md`](SPEC.md) の日本語版です。内容は英語版と同じです。

## 目的
隠れた生理学的状態を、レコードに現れる観測値に変える。observation モジュールは、physiology と出力の間の最後の層を担う。実際の測定が加えるノイズ、丸め、単位、基準範囲のフラグ、そして検査と並んで作られる観測系のレコード (看護スコア、微生物培養、日々の In/Out) である。

このページはコードが実際に行うことを記述する。公開 API とファイル一覧は [`README.ja.md`](README.ja.md) にあり、検査項目ごとの定数はすべて `reference_data/lab_constants.yaml` にある。

## 入力
- 正準の検査項目ごとの「真の」検査値。physiology エンジン (`physiology.engine.derive_lab_values`、`observation.true_labs.patient_true_labs` 経由) が導出する。physiology が扱わない項目は `lab_constants.yaml` の `baseline_normals` の基準値を使う。
- 乱数生成器 (呼び出し側の stream)。
- フラグ用の患者 (性別、年齢、内服薬) と国。

## 出力
- 観測された検査値 (丸めた数値、または定性検査のカテゴリ文字列) とそのフラグ (`L`、`H`、`critical`、溶血検体は `H*`)。
- 看護フローシートのスコア (`nursing.py`、`nursing_enricher.py`)、微生物培養と感受性 (`microbiology.py`)、日々の In/Out の平均値 (`fluid_balance_model.py`)。

## 依存
- `physiology` (真の値)、`order` (オーダーと薬剤コースの型)、`locale` (国別の基準範囲)、`codes` (治療域のための薬剤カタログ)。

---

## 3 つの層

1. **生理学的状態** (physiology モジュール): 隠れ変数で、出力には出ない。
2. **状態から真の値へ** (physiology モジュール): `derive_lab_values` と `derive_vital_signs` が状態を真の値にする。下の時間効果はこの層に含まれる。
3. **真の値から観測値へ** (このモジュール): ノイズ、clamp、丸め、フラグ。

### 層 2 の時間効果 (physiology 側。観測値を形づくるのでここに記す)

- **遅れ。** CRP の結果は、採血の `CRP_STATE_LAG_HOURS` = 24 時間前の生理学的状態を読む (`physiology.engine.lab_state_lag`)。それ以外の項目は採血時刻の状態を読む。他に遅れを持つ項目は無い。
- **WBC** には振幅 `WBC_CIRCADIAN_AMPLITUDE` = 0.10 の日内変動 (cosine、最低 04:00、最高 16:00) が、採血時刻 (`hour`、呼び出し側が与えないときの既定は 6) で掛かる。
- **体温** には、炎症による上昇に加えて `TEMPERATURE_CIRCADIAN_SCALE` = 0.3 度の日内変動項が付く。
- **血糖** は 9〜10 時 (+25 mg/dL)、13〜14 時 (+20)、19〜20 時 (+20) に食後の上昇が加わる。それ以外の時間帯には食後上昇は無い。

これ以外の日内・絶食・季節の効果はモデル化していない (「未実装」を参照)。

### 層 3: 観測ノイズ (`engine.py`)

`generate_lab_result(lab_name, true_value, rng, *, serial=False)`:

- 定性検査 (`Urinalysis`、`Urine_culture`、`Rapid_Strep`、`Tetanus_status`、`Urine_drug_screen`) は、`_variability_defaults.py` の固定分布からカテゴリ文字列を返す (例: `Rapid_Strep` は 85 % が `Negative`、15 % が `Positive`)。
- 数値検査で真の値が 0 以下なら 0 を返す。そうでなければ `apply_realistic_variability` が独立な 2 つの正規乱数 `Normal(0, true * CVi)` (生物学的、日間変動) と `Normal(0, true * CVa)` (分析的、機器の精度) を足し、合計を項目の生理的限界 (`clamp_to_physiologic_limits`、`lab_constants.yaml` の `physiologic_limits`。負の値にはならない) に clamp し、`round_to_precision` が項目の小数桁数 (`precision`、既定 1) に丸める。
- `CVi` は項目の `biological_cv`、`CVa` は `analytical_cv`。エントリの無い項目は 0.05 (`DEFAULT_BIOLOGICAL_CV`) と 0.03 (`DEFAULT_ANALYTICAL_CV`) を使う。`serial=True` (入院 1 回の中での繰り返し採血) では、`serial_biological_cv` を持つ項目はそちらを使う。現在は CRP だけが持ち (0.11。選ばれていない被験者の 0.423 に対して)、入院中の経過は生理学的状態から既に来ているためである。どちらの場合も 2 つの正規乱数を引くので、乱数列は `serial` に依存しない。
- `log_scale_variation` に名前のある項目 (現在は BNP) は、同じ 2 つの乱数を対数スケールの 1 つの係数に変える。`CV = sqrt(CVi² + CVa²)`、`s = sqrt(ln(1 + CV²))`、`z = (bio_noise + analytical_noise) / (true × CV)` として `observed = true × exp(s × z − s² / 2)`。結果の平均は `true`、ばらつきは `CV` のままで、0 を下回らない。そのままのノイズでは BNP のばらつき 0.40 で 0.0 pg/mL の結果が出ていた (Issue #5337)。

係数の例 (割合。値は YAML による):

| 項目 | CVi | CVa |
|---|---|---|
| Na | 0.006 | 0.008 |
| K | 0.046 | 0.015 |
| Creatinine | 0.056 | 0.030 |
| WBC | 0.110 | 0.025 |
| ALT | 0.195 | 0.050 |
| CRP | 0.423 (serial は 0.11) | 0.050 |
| Lactate | 0.278 | 0.040 |

CVi は Ricos らと EFLM の個体内生物学的変動データに従う。モデル上の選択である項目は、YAML のその項目の脇にそう書いてある。CRP のように変動の大きい項目で CVi が効くのは意図的である。そのような項目は 1 回の値が大きくばらつき、情報を持つのは 1 点ではなく推移である。

### フラグ (`determine_flag`)

数値の結果は、国の基準範囲 (`locale/<cc>/reference_range_lab.yaml`、性別別。FHIR の基準範囲を作るのと同じファイル) と比べる。範囲を置き換える規則は、適用順に次のとおり。

1. 小児は `pediatric_reference_ranges.yaml` の年齢帯の区間で判定する (`pediatric_lab_range`)。
2. locale ファイルの `therapeutic_ranges` に載る薬 (ワルファリンの INR) を服用中の患者は、その治療域で判定する (`therapeutic_range`)。薬は、開始後の立ち上がりから中止後の washout の終わりまで効いているとみなし、その効果は直線的に増減する (`medication_effect_onset.yaml`、`medication_effect_washout.yaml`)。治療域の行は、抗凝固の適応を指定できる。

そのうえで、値が `lab_constants.yaml` の `panic_thresholds` の下限を下回るか上限以上のとき `critical` を返す (K 2.5 / 6.5 mmol/L、Hb は下限 7.0 g/dL のみ、血糖 40 / 500 mg/dL、Na 120 / 160 mmol/L、pH 7.1 / 7.6)。そうでなければ範囲より低いと `L`、高いと `H`、範囲内ならフラグ無し。定性結果にはフラグが付かない。

### 検体前処理の誤り (入院の検査パイプライン)

`simulator/lab_pipeline.py` (入院のみ。定数は `pre_analytical.py`):

- 検体は確率 `SPECIMEN_REJECTION_RATE` = 0.02 で却下される (オーダーは `CANCELLED` になる)。パネルは 1 検体なので、1 回の抽選でその全構成項目が取り消される。
- K または LDH の結果 (`HEMOLYSIS_PRONE_LABS`) は確率 `HEMOLYSIS_RATE` = 0.03 で溶血する。真の値に `HEMOLYSIS_LIFT_RANGE` = 1.2〜1.8 の一様な倍率を掛け、生理的限界に clamp し、`H*` を付ける (これ以上のノイズは加えない)。
- 溶血した K は再採血される。日次ループが結果の 30 分後に緊急オーダーを出し (`reference_data/hemolysis_redraw.yaml` の `labs`、`delay_minutes`、`max_redraws` = 3。オーダー ID は `ORD-<encounter>-REDRAW-<n>`)、再採血も溶血または却下なら繰り返す。

救急、外来、原因不明疾患の受診は `generate_lab_result` のばらつきと丸めを適用するが、検体却下と溶血は適用しない。

### 結果時刻

結果の時刻は `order.engine.calculate_result_time_from_state` が、病院の状態と病院運営の設定から決める。値は報告時刻ではなく、採血時点の生理学的状態を反映する。

### eGFR

`relate_egfr_to_creatinine` は、結果の出た eGFR を、同時に測ったクレアチニン (時刻が最も近いもの) への国の式として報告する。どの式も対象としない年齢の小児は、eGFR のオーダーが取り消される。

### 検査名とパネル

`canonical_lab_name` はプロトコルの検査名を正準の項目名に解決する (`lab_aliases.yaml`)。`lab_panel_components` はパネルを展開する (`lab_panels.yaml`。FHIR のグルーピングと共有する唯一のパネル定義)。

---

## 日々の In/Out

日々の記録は physiology と連動する (`fluid_balance_model.py`、パラメータは `reference_data/fluid_balance.yaml`。乱数の抽選は `simulator/vitals_pipeline.py::_generate_daily_io` に残る)。静注、経口、尿の抽選は順序と回数を保ち、平均値が臨床状況に従う。水分制限の患者 (リストにある制限対象の疾患、または、脱水でない限り、体液量状態 0.15 以上、心機能 0.5 未満、腎機能 0.3 未満) には、担体量の静注 (100 mL) と上限付きの経口摂取 (1000 mL) を与える。蘇生が必要な疾患は急性期の量を保ち、その他は急性期の静注量を少なめ (800 mL) にする。尿は、他の経路で失われなかった摂取量 (不感蒸泄は 70 kg で 1 日 800 mL、「その他」の排出として記録) に従い、腎の能力を上限とし、体液量状態と灌流で調整する。腎不全では KDIGO の乏尿基準 0.5 mL/kg/h の半分の上限を超えない。その日にループ利尿薬を投与された反応性の患者は、純バランス -1000 mL に向かう。その日の純バランスは `volume_status` を (基準体重で) 10 000 mL につき 1 だけ動かす。

## モジュールのその他のレコード

- **看護スコア**: バイタルと活動のデータから NEWS2、GCS、Braden、Morse を計算する。閾値は `reference_data/nursing_scores.yaml` と `_nursing_score_thresholds.py` にある。
- **微生物**: `reference_data/microbiology.yaml` から、受診ごとの seed で培養の菌種と感受性を抽選する。
- **所見と小児基準範囲**: バイタルサインの cut-off を 1 つの表 (`clinical_findings.yaml`) にまとめ、小児のバイタルと検査の年齢帯別基準範囲を持つ。
- **画像検査の結果** はこのモジュールではなく [`clinosim.modules.imaging`](../imaging/README.ja.md) が持つ。

## 未実装

このページの以前の設計は、コードに無い機能を述べていた。探す人がいないよう、ここに挙げる。

- 結果単位の欠測: 夜間、患者拒否、採血困難による検査の欠落は無い (依頼した項目は結果が出るか、2 % で検体却下になる)。抗菌薬投与後の培養感度低下も無い。
- 駆血時間、体位、処理遅延、点滴ライン汚染、上記の血糖上昇以外の食後採血の影響、ビオチン干渉の検体前処理モデル。
- コルチゾール、TSH、鉄、テストステロンの日内変動、絶食に依存する中性脂肪、季節変動 (ビタミン D、ヘモグロビン、血圧、IgE)。
- CRP 以外の項目の状態の遅れ (以前のカスケード案にあった WBC、ESR、プロカルシトニン、アルブミンの遅れ)。
- 溶血の経路以外の 2 % のランダムな外れ値。
- 出力型 `LabResult`、`VitalSigns`、`ImagingResult`、`ObservationTimeline`、および関数 `check_anomaly_pattern`、`should_be_missing`、`apply_pre_analytical_effects`、`apply_measurement_noise`。
- 生成した時系列の基準変化値 (RCV) の検査。データのばらつきは構成上のもので、RCV の規則によるものではない。
