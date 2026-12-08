---
target: docs/design-guides/shared-helpers-catalog.md
section: "## 7. Clinical domain helpers"
section_ja: "## 7. 臨床ドメインのヘルパー"
kind: row
---

## en

| `clinosim/modules/longitudinal/engine.py` `seed_missing_stages` (extension) and `clinosim/modules/patient/activator.py` `chronic_stage_at_year` | The two staged problems that are not a Markov ladder are seeded by the same call, from the generator it already makes for the person and the code (no new seed): the HbA1c latent of a diabetes problem added during the run (`ar1` `initial` of `hba1c_trajectory.yaml`, written into the snapshot of the year it joins the list) and the stage of an implied `I10` (`draw_chronic_stage`, the distribution the activation draws from, written into `chronic_stages["I10"]`). `chronic_stage_at_year` is the one lookup the attach step uses: a diabetes code states `"HbA1c x.x%"` from the snapshot (`_diabetes_stage_at_year`, shared with the activation), other codes their ladder stage (Issue #4686). The HbA1c lab reads the latent through `hba1c_latent_at` = `longitudinal.latent_at` (a year before the first snapshot takes the first snapshot) and only for a record that carries diabetes, so one series states every record of a person. Guard: `tests/unit/modules/longitudinal/test_implied_stage_seed_4686.py`. |

## ja

| `clinosim/modules/longitudinal/engine.py` `seed_missing_stages` (拡張) と `clinosim/modules/patient/activator.py` `chronic_stage_at_year` | Markov 階段ではない 2 つのステージ付き問題を同じ呼び出しで、人物と code のために既に作る生成器から (新しいシードなしで) 引く。実行中に加わった糖尿病問題の HbA1c 潜在変数 (`hba1c_trajectory.yaml` の `ar1` `initial`、問題リストに加わった年のスナップショットへ書く) と、暗示された `I10` のステージ (`draw_chronic_stage`、活性化が引く分布と同じ、`chronic_stages["I10"]` へ書く)。`chronic_stage_at_year` は付与段階が使う唯一の参照で、糖尿病 code はスナップショットから `"HbA1c x.x%"` を (活性化と共通の `_diabetes_stage_at_year` で)、他の code は階段のステージを述べる (Issue #4686)。HbA1c 検査は `hba1c_latent_at` (= `longitudinal.latent_at`、最初のスナップショットより前の年は最初のスナップショットを取る) で潜在変数を読み、糖尿病を持つ記録にだけ使うので、一人の全記録が 1 つの系列で述べられる。ガード: `tests/unit/modules/longitudinal/test_implied_stage_seed_4686.py`。 |
