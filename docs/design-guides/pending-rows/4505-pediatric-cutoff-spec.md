---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 3. Shared tables"
section_ja: "## 3. 共有の表"
kind: row
---

## en

| The age below which a patient is a child is one value in `clinosim/config/pediatric_cutoff.yaml`, read through `age_bands.pediatric_upper_age_years()` / `pediatric_upper_age_months()` by every clinical "is a child" decision (reference ranges, weight-based dosing, growth-chart sampling and emit, the pediatric VTE-prophylaxis gate, the baseline SpO2 draw, child visit reasons and vaccination, the adult-only OSA enricher); a YAML table does not restate it (the growth tables are checked against it at load). Legal adulthood (`LEGAL_ADULT_AGE`), the marital-status and insurance-subscriber ages, the allergy epidemiology ages, per-schedule age bands, the eval plausibility ceiling and the other ages near 18 are separate concepts and are not read from it. | `clinosim/age_bands.py` (`pediatric_upper_age_years`) | `tests/unit/age_bands/test_pediatric_cutoff_4505.py` (`test_no_literal_pediatric_cutoff_outside_the_shared_config`) |

## ja

| 患者が小児である年齢の上限は `clinosim/config/pediatric_cutoff.yaml` の 1 つの値で、臨床上の「小児か」の判断 (参照範囲、体重ベースの用量、成長曲線のサンプリングと出力、小児の VTE 予防の gate、ベースライン SpO2 の抽選、小児の来院理由とワクチン、成人のみの OSA enricher) はすべて `age_bands.pediatric_upper_age_years()` / `pediatric_upper_age_months()` から読む。YAML の表は値を重ねて持たない (成長表は読み込み時にこの値と照合する)。法的な成人年齢 (`LEGAL_ADULT_AGE`)、婚姻状況・保険の被保険者の年齢、アレルギー疫学の年齢、スケジュールごとの年齢帯、eval の妥当性上限、18 前後のほかの年齢は別概念で、ここからは読まない。 | `clinosim/age_bands.py` (`pediatric_upper_age_years`) | `tests/unit/age_bands/test_pediatric_cutoff_4505.py` (`test_no_literal_pediatric_cutoff_outside_the_shared_config`) |
