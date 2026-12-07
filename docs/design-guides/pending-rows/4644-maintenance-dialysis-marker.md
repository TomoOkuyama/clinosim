---
target: docs/design-guides/data-model-and-completeness-conventions.md
section: "### 4.4 A code that the problem list contradicts is resolved at emit, through one function"
section_ja: "### 4.4 問題リストが否定する code は emit 時に単一の関数で解決する"
kind: paragraph
---

## en

A CKD stage G5 person on maintenance dialysis carries a typed marker, `PersonRecord.maintenance_dialysis` / `PatientProfile.maintenance_dialysis` (Issue #4644; the CIF writes it only when true, so the record of any other patient is unchanged). `modules/patient/dialysis_marker.py::mark_maintenance_dialysis` sets it when the person has an `N18` problem at stage `CKD G5` and the person's own draw (`sha_bernoulli` of `patient.maintenance_dialysis.v1|<person id>`, no random stream) falls below the country's share (`locale/<country>/maintenance_dialysis_share.yaml`: US 0.62 from USRDS 2018 ADR dialysis prevalence over dialysis plus NHANES G5; JP 0.81 from the JSDT working-group estimate of 290,661 dialysis patients and 67,000 non-dialysis G5 in 2009); the mark is sticky. The profile then lists `Z99.2` beside the CKD problem and a record that lists it emits the `N18` problem as `N18.6` (JP folds it to `N18.5` through `locale/jp/code_mapping_diagnosis.yaml`; Issue #4648 makes it a Condition of its own from the dialysis onset). The marker is the only thing the outpatient dialysis visits (`dialysis_session` protocol) and the hemodialysis dose rows read to tell a dialysis patient: they do not re-derive it from the stage. Guard: `tests/unit/modules/patient/test_maintenance_dialysis_marker_4644.py`.

## ja

CKD ステージ G5 で維持透析を受ける人は型付きのマーカー `PersonRecord.maintenance_dialysis` / `PatientProfile.maintenance_dialysis` を持つ (Issue #4644。CIF は true のときだけ書くので、他の患者のレコードは変わらない)。`modules/patient/dialysis_marker.py::mark_maintenance_dialysis` は、`N18` の問題がステージ `CKD G5` で、本人の抽選 (`patient.maintenance_dialysis.v1|<person id>` の `sha_bernoulli`、乱数ストリームは使わない) が国別の割合 (`locale/<country>/maintenance_dialysis_share.yaml`: US は USRDS 2018 ADR の透析有病数と NHANES の G5 から 0.62、JP は日本透析医学会ワーキンググループの 2009 年推計 (透析 290,661 人、非透析 G5 67,000 人) から 0.81) を下回るときに設定し、一度設定したら外さない。プロファイルは CKD の問題の隣に `Z99.2` を載せ、それを載せる記録は `N18` の問題を `N18.6` として出す (JP は `locale/jp/code_mapping_diagnosis.yaml` で `N18.5` に写す。Issue #4648 で透析開始時点から独立した Condition になる)。外来透析受診 (`dialysis_session` プロトコル) と血液透析の用量行が透析患者を判別するために読むのはこのマーカーだけで、ステージから導き直さない。Guard: `tests/unit/modules/patient/test_maintenance_dialysis_marker_4644.py`。
