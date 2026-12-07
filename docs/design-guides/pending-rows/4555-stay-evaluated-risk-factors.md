---
target: docs/design-guides/condition-vocabulary-spec.md
section: "## 3. Rules"
section_ja: "## 3. 規則"
kind: row
---

## en

| A risk-factor name the stay's own record decides is listed in `clinical_course/reference_data/stay_risk_factors.yaml`, not in `CONTEXT_CONDITIONS`: a laboratory name (kind `stay_lab`) reads the latest or first non-hemolyzed result of one lab from the stay's results so far against a limit, a medication name (kind `stay_medication`) reads the medications in effect and the home medications against drug classes; a lab never resulted, or no stay context, makes it False. Its multiplier is applied with the rescaling of `reference_data/risk_factor_expectation.yaml` (`evaluate_complications` divides the draw probability by the measured mean product of the multipliers of these names, per disease and complication), so the cohort rate of the complication is the authored `probability_per_day`; adding a name to the YAML means re-measuring the table with `scripts/measure_risk_factor_expectation.py`. | `clinosim/modules/clinical_course/stay_risk_conditions.py` (`lab_holds`, `expected_risk_multiplier`), `complication_risk_conditions.py::stay_medication_holds`, `engine.py::evaluate_complications` | `tests/unit/modules/clinical_course/test_stay_risk_conditions_4555.py` |

## ja

| 入院自身の記録で決まる危険因子の名前は `CONTEXT_CONDITIONS` ではなく `clinical_course/reference_data/stay_risk_factors.yaml` に載せる。検査の名前 (種別 `stay_lab`) は入院のそこまでの結果から 1 つの検査の最新または最初の溶血でない結果を限界値と比べ、薬剤の名前 (種別 `stay_medication`) は有効な薬剤と持参薬を薬剤クラスと照らす。結果のない検査、または入院の文脈がなければ False。乗数は `reference_data/risk_factor_expectation.yaml` の補正と一緒に適用する (`evaluate_complications` は抽選確率を、疾患と合併症ごとに測定した、これらの名前の乗数の積の平均で割る) ので、合併症のコホート発生率は記述された `probability_per_day` のままである。名前を YAML に足すときは `scripts/measure_risk_factor_expectation.py` で表を測り直す。 | `clinosim/modules/clinical_course/stay_risk_conditions.py` (`lab_holds`、`expected_risk_multiplier`)、`complication_risk_conditions.py::stay_medication_holds`、`engine.py::evaluate_complications` | `tests/unit/modules/clinical_course/test_stay_risk_conditions_4555.py` |
