# 縦断属性カタログ

臨床属性ごとに 1 yaml。各ファイルは共通 frontmatter (`attribute_id`, `pattern`, `depends_on`, `clinical_scope`) とパターン固有の本体を持つ。スキーマの詳細は設計書 `docs/superpowers/specs/2026-10-20-longitudinal-state-evolution-design.md` を参照。

`clinosim/modules/longitudinal/loader.py` が本ディレクトリ配下の `*.yaml` をすべて再帰的に (`rglob`) ロードする。現在の内容 (64 ファイル。パターン内訳: `ar1` 4 / `markov` 19 / `event` 41):

- `hba1c_trajectory.yaml` — E11 / E10 成人の AR(1) HbA1c 潜在値
- `labs/` (1) — LDL 推移
- `vitals/` (1) — 収縮期血圧推移
- `anthropometry/` (1) — BMI の drift
- `stage/` (19) — Markov ステージ遷移 (CKD、COPD、心不全、虚血性心疾患、心房細動、認知症、パーキンソン病、多発性硬化症、肝線維化 / アルコール性肝疾患、脳卒中後遺症、がんステージ)
- `event/` (35) — イベント発火属性: 慢性疾患の発症 (`*_onset.yaml`) と糖尿病合併症の発症 (腎症 / 神経障害 / 網膜症)
- `med/` (6) — 治療強化 (糖尿病: インスリン / SGLT2 阻害薬、高血圧: 第 3 / 第 4 剤、脂質: 高強度スタチン切替とエゼチミブ追加は rate 0 で廃止 — スタチンの増量とエゼチミブ追加は実測 LDL に基づき `modules/metabolic/statin_monitoring.py` が行う)

## これらのファイルの読み方

ここにある各ファイルは、人が年ごとに変化する 1 つの事柄 (疾患ステージ、検査値、新規診断、薬剤の追加) を表す。シミュレータは各人を 1 年ずつ進め、その人が条件を満たすファイルをすべて適用する。全ファイルの上位キーは共通で、個々のファイルの YAML ヘッダにはそのファイル固有の内容だけを書く。

共通キー (全ファイル):

| キー | 意味 |
|---|---|
| `attribute_id` | シミュレータ内での属性の一意な名前。 |
| `pattern` | ファイルの種類: `ar1` / `markov` / `event` (下記)。 |
| `depends_on` | 先に計算すべき他の属性 (例: `hba1c`)。空 = なし。 |
| `clinical_scope` | 適用対象: `requires_chronic_codes` (その ICD-10 コードの慢性疾患を持つ人。`E11` は `E11.9` も含む)、`requires_age_band` (`[下限, 上限]` 歳)、`requires_sex` (`M` / `F`)。 |
| `narrative_label` | 生成される経過記録に出る名称 (英語 `en` / 日本語 `ja`)。 |
| `source` | 数値の根拠とした文献・ガイドライン。 |

`pattern: ar1` (HbA1c、LDL、収縮期血圧、BMI などの連続値): 翌年の値 = `phi` x (今年の値と `mean_reversion_target` の差) + 標準偏差 `sigma` のランダムな変化。`clamp` は上下限、`initial` は開始値 (対数正規分布。`mu` と `sigma` は自然対数スケール)。AR(1) は 1 次の自己回帰 (前年だけが効く) の意味。

`pattern: markov` (疾患ステージ): `states` は軽い順のステージ一覧、`initial_distribution` は各ステージで開始する人の割合 (合計 1.0)、`new_case_states` (任意) は期間中に発症した場合に始まりうるステージ、`transitions` は各ステージから次のステージへ 1 年で進む確率。`{}` は終末ステージ。`initial_distribution_by_age` は年齢帯ごとに開始時の割合を上書きする。`icd_base` は対応する ICD-10 コード。

`pattern: event` (新規診断や薬剤追加など 1 回だけ起こる事象): `event_name` は事象名、`emits_icd` は追加される診断、`emits_meds` / `removes_meds` は処方リストへ追加 / 削除する薬剤、`base_annual_rate` は年間確率、`base_rate_by_age_band` は年齢別の確率 (`min_age` から `max_age`、`rate`)、`risk_factors` は確率に掛ける条件の一覧で、各行は `{condition: <名前>, multiplier: <数>}`。条件は人の語彙の名前 (`diabetes`、`heart_failure`、`age >= 75`) か、同じ年の追跡値との比較 (`"hba1c > 9.0"`、`"sbp <= 140.0"`)。`{by: <属性>, multipliers_from: lifestyle_risk_multipliers.<属性>, keeps_overall_rate: true}` の行は、発症する人数を変えずに、事象を属性の水準 (大量飲酒者) へ寄せる。数は各国の `demographics.yaml` から取る。倍率 0.0 は、条件が成り立つ人で発火を止める (規則は `docs/design-guides/decision-points-spec.ja.md` §3)、`one_shot: true` は 1 人 1 回のみ、`fire_marker` は発火時に残す印、`latent_effect` は事象後に追跡値を `delta` だけ動かす (その値自身の単位)。

単位: 確率・発生率は 1 人 1 年あたり、0.0 から 1.0。
