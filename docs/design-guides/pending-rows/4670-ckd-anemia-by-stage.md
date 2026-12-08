---
target: docs/design-guides/lab-orders-and-results-spec.md
section: "## 2. True values"
section_ja: "## 2. 真値"
kind: row
---

## en

| The true hemoglobin of a person with kidney disease carries the anemia of kidney disease by stage (Issue #4670): `initialize_state` lifts `anemia_level` by the lift of the CKD problem's stage (G4 and G5, 0.15: a sex-averaged 12.5 g/dL, the mean of the anemia thresholds, as 50.3 % and 53.4 % of NHANES 2007-2010 persons at stages 4 and 5 are anemic, Stauffer and Fan, PLoS One 2014;9:e84943), and a person on maintenance dialysis (CKD G5 with the Z99.2 problem) by the lift of the treated dialysis population, 0.32 (a sex-averaged 10.9 g/dL; USRDS 2018 annual data report: mean 10.8 g/dL of hemodialysis patients in May 2017; JSDT 2022 survey: 11.0 ± 1.3 g/dL), not added to the stage lift. The target is the hemoglobin observed in treated patients (an erythropoiesis-stimulating agent partly corrects the anemia), not untreated anemia; one table serves both countries because the registries differ by 0.2 g/dL. The blood-count derivation (`_add_blood_count_labs`, which knows the sex) puts a person on maintenance dialysis (`on_maintenance_dialysis` of the state) at one hemoglobin for either sex, `maintenance_dialysis_hb_g_dl` 10.9 g/dL (the midpoint of the two registry means), by the sex-specific lift that reaches it, so the 15 / 13 g/dL sex baselines do not split the patients by 1.5 g/dL (Issue #4674); an acute anemia stays added. A CKD problem without a listed stage above severity 0.5 keeps the generic lift. | `physiology/engine.py::initialize_state`, `physiology/ckd_anemia.py::ckd_anemia_rules`; data `physiology/reference_data/ckd_anemia.yaml` | `tests/unit/modules/physiology/test_ckd_anemia_by_stage_4670.py` |

## ja

| 腎疾患のある人の真のヘモグロビンは病期ごとの腎性貧血を持つ (Issue #4670): `initialize_state` は CKD 問題の病期の加算 (G4 と G5 は 0.15: 性別平均 12.5 g/dL、貧血基準 (女性 12、男性 13) の平均。NHANES 2007-2010 で病期 4 と 5 の 50.3 % と 53.4 % が貧血, Stauffer and Fan, PLoS One 2014;9:e84943) で `anemia_level` を引き上げ、維持透析中の人 (CKD G5 と Z99.2 問題) には治療中の透析集団の値 0.32 (性別平均 10.9 g/dL。USRDS 2018 年次報告: 2017 年 5 月の血液透析患者の平均 10.8 g/dL、JSDT 2022 年調査: 11.0 ± 1.3 g/dL) を病期の加算に重ねずに用いる。目標は治療を受けた患者で観察されるヘモグロビンであり (赤血球造血刺激因子製剤が貧血を部分的に補正する)、未治療の貧血ではない。両国の登録の差は 0.2 g/dL のため 1 つの表を両国で用いる。血算の導出 (性別を知る `_add_blood_count_labs`) は維持透析中の人 (状態の `on_maintenance_dialysis`) を男女とも 1 つのヘモグロビン `maintenance_dialysis_hb_g_dl` 10.9 g/dL (両登録の平均の中点) に、それに達する性別ごとの加算で置くため、性別基準値 15 / 13 g/dL が患者を 1.5 g/dL に分けない (Issue #4674)。急性の貧血は加算されたまま。表にない病期で重症度 0.5 超の CKD 問題は従来の一律の加算を保つ。 | `physiology/engine.py::initialize_state`、`physiology/ckd_anemia.py::ckd_anemia_rules`、データ `physiology/reference_data/ckd_anemia.yaml` | `tests/unit/modules/physiology/test_ckd_anemia_by_stage_4670.py` |
