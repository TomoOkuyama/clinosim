# 診療科別の臨床内容

英語版: [`specialties.md`](specialties.md)。目次: [`README.ja.md`](README.ja.md)。

診療科ごとに、入院疾患、救急 (ED)・外来の病態、慢性疾患とその長期経過、そして疾患を変更するときに併せて必要になることがある付随表を示します。ファイル名の stem は疾患の識別子です (`sepsis.yaml` は疾患 `sepsis`)。全科で共有する検査、薬剤、画像、文書の内容は [領域横断のページ](cross-cutting.ja.md)、看護は [看護のページ](nursing.ja.md) にあります。

ファイルの場所:

- 入院疾患: `clinosim/modules/disease/reference_data/` (36 ファイル、1 ファイルが 1 つの完結したプロトコル)。
- 救急・外来の病態: `clinosim/modules/encounter/reference_data/` (47 ファイル、1 ファイルが 1 つの病態)。
- 慢性疾患と長期経過: `clinosim/locale/shared/longitudinal/` (後述の「慢性疾患と長期経過」)。

疾患ファイルの構成は [編集と確認](editing-and-checking.ja.md) に説明があります。括弧内は ICD-10 の主コードです。

## 疾患の付随表

疾患 ID は次の表にも現れます。疾患を変更するとき、その一部も合わせて直す必要があるかもしれません。どれかが欠けても生成は止まりませんが、出力が貧弱になります (疾患を追加する場合は、[疾患の追加](../recipes/disease.ja.md) の完全性テストが欠落を検出します)。

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 発生率、季節性、危険因子、体格分布 | `clinosim/locale/us/demographics.yaml`、`clinosim/locale/jp/demographics.yaml` | 国別の年間発生率と出典、季節補正、喫煙・飲酒・年齢による乗数、年齢階級別の慢性疾患有病率 |
| 記録中の疾患名・合併症名 | `clinosim/locale/shared/narrative_complications.yaml` | 英語と日本語の表示名 |
| 主訴の文言 (日本語の言い換え) | `clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml` | 主訴の別表現 |
| 入院時の身体所見 | `clinosim/modules/document/reference_data/disease_exam.yaml` | 疾患別の診察所見 |
| 現病歴の重要な陰性所見 | `clinosim/modules/document/reference_data/hpi_pertinent_negatives.yaml` | 現病歴に記載する陰性所見 |
| 看護診断、看護計画、患者教育 | `clinosim/modules/document/reference_data/clinosim-nursing-content.yaml` | 疾患別の看護内容 ([看護](nursing.ja.md) を参照) |
| 退院指導 | `clinosim/modules/document/reference_data/clinosim-discharge-instruction.yaml` | 共通の文面と疾患別の文面 |
| 在院日数の時間尺度 | `clinosim/modules/clinical_course/reference_data/course_time_scale.yaml` | 疾患・重症度別の、日本と米国の在院日数の比 |
| 放射線レポートの文面 | `clinosim/modules/imaging/reference_data/impression_templates.yaml` | 疾患・モダリティ別のレポート雛形 (新しい疾患はコード側の一覧にも追記が必要。[編集と確認](editing-and-checking.ja.md) を参照) |
| 危険因子・修飾因子の期待有病率 | `clinosim/modules/clinical_course/reference_data/archetype_modifier_prevalence.yaml`、`risk_factor_expectation.yaml`、`severity_modifier_expectation.yaml`、`prior_history_prevalence.yaml` | 疾患ファイルに書かれた危険因子の較正目標 |
| 鑑別診断 | `clinosim/modules/diagnosis/reference_data/builtin_differentials.yaml` | 競合する診断の事前確率 |
| 起因菌別の診断コード | `clinosim/modules/diagnosis/reference_data/organism_pneumonia_codes.yaml`、`organism_sepsis_codes.yaml` | 起因菌ごとの退院時コード |
| ベッドサイド・インターベンション処置 | `clinosim/modules/procedure/reference_data/procedure_rules.yaml` | 疾患や ED 病態が引き起こす処置 |
| 在院日数のベンチマーク | `clinosim/modules/validator/reference_data/los_benchmarks.yaml` | 検証レポートで使う、疾患・国別の基準在院日数 |
| 入院で明らかになる併存症 | `clinosim/simulator/reference_data/implied_chronic_prevalence.yaml`、`chronic_propagation.yaml` | 問題リストに加わる慢性疾患の診断 |
| 混合入院での併存疾患 | `clinosim/simulator/reference_data/mixed_condition.yaml` | 2 つ目の疾患の管理方法 |
| 入院時の検査計画 | `clinosim/modules/order/reference_data/admission_order_sets.yaml` | オーダーセット (検査、画像、支持療法) |

## 循環器

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 急性心筋梗塞 [I21.9] | `clinosim/modules/disease/reference_data/acute_mi.yaml` | 症状、重症度、オーダー、抗血栓療法、在院日数、経過 |
| 頻脈性心房細動 [I48.91] | `clinosim/modules/disease/reference_data/atrial_fibrillation_rvr.yaml` | `ventricular_rate` と `antithrombotic_plan` のブロックを含む |
| 心不全の急性増悪 [I50.9] | `clinosim/modules/disease/reference_data/heart_failure_exacerbation.yaml` | 利尿薬・血管拡張薬による治療、うっ血の経過 |
| 心臓リハビリテーション (外来) | `clinosim/modules/encounter/reference_data/cardiac_rehabilitation.yaml` | 外来リハビリの受診 |
| 非心原性胸痛 (ED) | `clinosim/modules/encounter/reference_data/chest_pain_noncardiac.yaml` | ED での精査と転帰 |
| 失神 (ED) | `clinosim/modules/encounter/reference_data/syncope.yaml` | ED での精査と転帰 |
| 慢性疾患の発症: 高血圧、虚血性心疾患、心房細動、心不全 | `clinosim/locale/shared/longitudinal/event/i10_onset.yaml`、`i25_onset.yaml`、`i48_onset.yaml`、`i50_onset.yaml` | 年齢階級・性別の発生率と出典 |
| 病期の階段 | `clinosim/locale/shared/longitudinal/stage/heart_failure_i50.yaml`、`atrial_fib_i48.yaml`、`ischemic_heart_i25.yaml` | 病期間の遷移確率 |
| 降圧薬の追加 | `clinosim/locale/shared/longitudinal/med/htn_escalate_third_agent_i10.yaml`、`htn_escalate_fourth_agent_i10.yaml` | 3 剤目・4 剤目が追加される条件 |
| 血圧・脂質の目標値 | `clinosim/modules/document/reference_data/chronic_control_targets.yaml` | 外来の記録で使う国別の目標値 |

## 呼吸器

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 細菌性肺炎 [J18.9] | `clinosim/modules/disease/reference_data/bacterial_pneumonia.yaml` | 国別の抗菌薬、酸素・換気の経過 |
| 誤嚥性肺炎 [J69.0] | `clinosim/modules/disease/reference_data/aspiration_pneumonia.yaml` | |
| COPD 増悪 [J44.1] | `clinosim/modules/disease/reference_data/copd_exacerbation.yaml` | |
| 喘息発作 (入院) [J45.21] | `clinosim/modules/disease/reference_data/asthma_exacerbation.yaml` | |
| インフルエンザ [J10.1] | `clinosim/modules/disease/reference_data/influenza.yaml` | |
| 肺塞栓症 [I26.9] | `clinosim/modules/disease/reference_data/pulmonary_embolism.yaml` | 抗凝固療法と血栓溶解 |
| 軽症の喘息発作、COPD 増悪 (ED) | `clinosim/modules/encounter/reference_data/asthma_attack_mild.yaml`、`copd_exacerbation_ed.yaml` | 治療して帰宅する ED 版 |
| 慢性疾患の発症と病期 | `clinosim/locale/shared/longitudinal/event/j44_onset.yaml`、`j45_onset.yaml`、`clinosim/locale/shared/longitudinal/stage/copd_j44.yaml` | 発生率と COPD の病期 |
| 喘息コントロールの評価票 | `clinosim/modules/document/reference_data/asthma-control-instruments.yaml` | 外来の記録で使うコントロール質問票 |
| 睡眠時無呼吸の検査 | `clinosim/simulator/reference_data/sleep_study.yaml` | |
| 酸素の離脱 | `clinosim/modules/critical_care/reference_data/oxygen_course.yaml` | 回復に伴う酸素の減量方法 ([領域横断](cross-cutting.ja.md) を参照) |

## 腎臓内科

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 急性腎障害 [N17.9] | `clinosim/modules/disease/reference_data/acute_kidney_injury.yaml` | 腎機能の経過、腎毒性薬の扱い、在院日数 |
| AKI に対する透析 | `clinosim/modules/renal/reference_data/renal_replacement.yaml`、`aki_response.yaml` | 腎代替療法の開始時期と腎臓の反応 |
| 抗菌薬の腎機能別用量 | `clinosim/modules/renal/reference_data/renal_antibiotic_dosing.yaml` | クレアチニンクリアランス別の用量 |
| 腎結石疝痛、尿閉 (ED) | `clinosim/modules/encounter/reference_data/renal_colic.yaml`、`urinary_retention.yaml` | ED の病態 |
| 外来透析 | `clinosim/modules/encounter/reference_data/dialysis_session.yaml` | 維持透析の受診 |
| 維持透析の割合 | `clinosim/locale/us/maintenance_dialysis_share.yaml`、`clinosim/locale/jp/maintenance_dialysis_share.yaml` | 進行した CKD のうち透析に至る割合 (国別) |
| CKD に伴う貧血 | `clinosim/modules/physiology/reference_data/ckd_anemia.yaml` | CKD でのヘモグロビンの経過 |
| CKD の発症と病期 | `clinosim/locale/shared/longitudinal/event/n18_onset.yaml`、`clinosim/locale/shared/longitudinal/stage/ckd_n18.yaml` | 発生率と病期遷移 (出典リストは書き方の良い見本) |
| 糖尿病性腎症 | `clinosim/locale/shared/longitudinal/event/dm_nephropathy_e11_21.yaml` | |
| 腎機能に応じた薬剤ルール | `clinosim/modules/drug_safety/reference_data/renal_medication_rules.yaml` | 腎機能により避ける・減量する薬剤 |
| 推算 GFR の式 | `clinosim/locale/us/egfr_equation.yaml`、`clinosim/locale/jp/egfr_equation.yaml` | 国別の使用式 |

電解質や酸塩基の異常は、患者の状態から導かれる検査値です ([領域横断](cross-cutting.ja.md) を参照)。

## 感染症・総合内科

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 敗血症 [A41.9] | `clinosim/modules/disease/reference_data/sepsis.yaml` | [編集と確認](editing-and-checking.ja.md) の説明で見本として使うファイル |
| 蜂窩織炎 [L03.90] | `clinosim/modules/disease/reference_data/cellulitis.yaml` | |
| 尿路感染症 [N10] | `clinosim/modules/disease/reference_data/urinary_tract_infection.yaml` | |
| 深部静脈血栓症 [I80.20] | `clinosim/modules/disease/reference_data/deep_vein_thrombosis.yaml` | |
| アルコール離脱 [F10.239] | `clinosim/modules/disease/reference_data/alcohol_withdrawal.yaml` | |
| ウイルス性上気道炎、胃腸炎、食中毒 (ED) | `clinosim/modules/encounter/reference_data/viral_uri.yaml`、`viral_gastroenteritis.yaml`、`food_poisoning.yaml` | |
| 単純性尿路感染症、予防接種、禁煙 (外来) | `clinosim/modules/encounter/reference_data/uti_uncomplicated.yaml`、`flu_vaccination.yaml`、`smoking_cessation.yaml` | |
| 抗菌薬の選択 | [領域横断](cross-cutting.ja.md) を参照 | 経験的治療、絞り込み、経口への切り替え |
| 感染対策 | [領域横断](cross-cutting.ja.md) を参照 | デバイス関連感染の発生率と起因菌 |

## 消化器・肝臓

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 急性膵炎 [K85.9] | `clinosim/modules/disease/reference_data/acute_pancreatitis.yaml` | |
| 消化管出血 [K92.2] | `clinosim/modules/disease/reference_data/gi_bleeding.yaml` | |
| イレウス [K56.6] | `clinosim/modules/disease/reference_data/ileus.yaml` | |
| 非代償性肝硬変 [K74.60] | `clinosim/modules/disease/reference_data/liver_cirrhosis_decompensated.yaml` | |
| 腹痛、胃腸炎、異物誤飲 (ED) | `clinosim/modules/encounter/reference_data/abdominal_pain_nonspecific.yaml`、`viral_gastroenteritis.yaml`、`foreign_body_ingestion.yaml` | |
| 大腸内視鏡スクリーニング (外来) | `clinosim/modules/encounter/reference_data/colonoscopy_screening.yaml` | |
| 慢性疾患の発症と病期 | `clinosim/locale/shared/longitudinal/event/k21_onset.yaml`、`clinosim/locale/shared/longitudinal/stage/alcoholic_liver_k70.yaml`、`fibrosis_liver_k74.yaml` | 逆流性食道炎の発症、アルコール性肝疾患と肝線維化の病期 |
| 消化器・肝臓のがん | `clinosim/locale/shared/longitudinal/event/c15_onset.yaml`、`c16_onset.yaml`、`c18_onset.yaml`、`c22_onset.yaml`、`c25_onset.yaml` | 後述の「入院疾患がまだない診療科」の腫瘍を参照 |

## 内分泌・糖尿病

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 糖尿病性ケトアシドーシス [E11.10] | `clinosim/modules/disease/reference_data/diabetic_ketoacidosis.yaml` | `acid_base_type` を含む |
| DKA でのインスリン静注の終了 | `clinosim/modules/metabolic/reference_data/ketoacidosis_resolution.yaml` | インスリン持続静注を止める時期 |
| 慢性疾患の発症 | `clinosim/locale/shared/longitudinal/event/e11_9_onset.yaml`、`e03_onset.yaml`、`e78_onset.yaml` | 2 型糖尿病、甲状腺機能低下症、脂質異常症の発生率 |
| 糖尿病の合併症 | `clinosim/locale/shared/longitudinal/event/dm_nephropathy_e11_21.yaml`、`dm_neuropathy_e11_42.yaml`、`dm_retinopathy_e11_311.yaml` | |
| HbA1c と LDL の推移 | `clinosim/locale/shared/longitudinal/hba1c_trajectory.yaml`、`clinosim/locale/shared/longitudinal/labs/ldl_trajectory.yaml` | 年ごとの経過 |
| 糖尿病・脂質の治療強化 | `clinosim/locale/shared/longitudinal/med/dm_escalate_sglt2i_e11.yaml`、`dm_escalate_insulin_e11.yaml`、`lipid_escalate_ezetimibe_e78.yaml`、`lipid_escalate_high_intensity_e78.yaml` | 開始の閾値と追加される薬剤 |
| 血糖の閾値、インスリン開始 | `clinosim/modules/physiology/reference_data/chronic_glycemic_thresholds.yaml`、`clinosim/modules/order/reference_data/insulin_initiation.yaml` | |
| スタチン | `clinosim/modules/metabolic/reference_data/statin_monitoring.yaml`、`clinosim/modules/physiology/reference_data/statin_ldl_response.yaml` | モニタリング検査と LDL の反応 |
| 網膜症スクリーニング (外来) | `clinosim/modules/encounter/reference_data/diabetic_retinopathy_screening.yaml` | |

## 神経内科・脳神経外科

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 脳梗塞 [I63.9] | `clinosim/modules/disease/reference_data/cerebral_infarction.yaml` | |
| 出血性脳卒中 [I61.9] | `clinosim/modules/disease/reference_data/hemorrhagic_stroke.yaml` | |
| 硬膜下血腫 [S06.5] (手術) | `clinosim/modules/disease/reference_data/subdural_hematoma.yaml` | `procedure` ブロックを持つ |
| 脳卒中の発症から来院までの時間 | `clinosim/simulator/reference_data/stroke_onset_to_arrival.yaml` | 発症から来院までの遅れ |
| 片頭痛、めまい、脳振盪 (ED) | `clinosim/modules/encounter/reference_data/migraine.yaml`、`vertigo.yaml`、`concussion.yaml` | |
| 慢性疾患の発症と病期 | `clinosim/locale/shared/longitudinal/event/g20_onset.yaml`、`g35_onset.yaml`、`f00_onset.yaml`、`clinosim/locale/shared/longitudinal/stage/parkinson_g20.yaml`、`multiple_sclerosis_g35.yaml`、`dementia_f00.yaml`、`stroke_sequela_i69.yaml` | パーキンソン病、多発性硬化症、認知症、脳卒中後遺症 |
| 脳腫瘍 | `clinosim/locale/shared/longitudinal/event/c71_onset.yaml` | |

## 外科・整形外科・外傷

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 急性虫垂炎 [K35.80] | `clinosim/modules/disease/reference_data/acute_appendicitis.yaml` | 手術。`procedure` ブロック |
| 急性胆嚢炎 [K81.0] | `clinosim/modules/disease/reference_data/acute_cholecystitis.yaml` | 手術 |
| 重症の労働災害熱傷 [T21.0] | `clinosim/modules/disease/reference_data/industrial_burn_severe.yaml` | |
| 大腿骨近位部骨折 [S72.0] | `clinosim/modules/disease/reference_data/hip_fracture.yaml` | |
| 手関節骨折 (手術) [S52.50] | `clinosim/modules/disease/reference_data/wrist_fracture_surgical.yaml` | |
| 手の挫滅損傷 [S67.2] | `clinosim/modules/disease/reference_data/crush_injury_hand.yaml` | |
| 待機的人工膝関節置換 [M17.9] | `clinosim/modules/disease/reference_data/elective_knee_arthroplasty.yaml` | |
| 椎体圧迫骨折 (非手術) [M80.08] | `clinosim/modules/disease/reference_data/vertebral_compression_fracture.yaml` | |
| 重症の交通外傷 [T07] | `clinosim/modules/disease/reference_data/traffic_accident_severe.yaml` | `external_cause` を持つ |
| 高所からの転落 [T07] | `clinosim/modules/disease/reference_data/fall_from_height.yaml` | |
| 電撃傷 [T75.4] | `clinosim/modules/disease/reference_data/electrical_injury.yaml` | |
| ED の外傷 | `clinosim/modules/encounter/reference_data/elderly_fall.yaml`、`traffic_accident_minor.yaml`、`minor_laceration.yaml`、`minor_burn.yaml`、`animal_bite.yaml`、`rib_fracture.yaml`、`eye_foreign_body.yaml`、`low_back_pain.yaml`、`chemical_exposure.yaml`、`epistaxis.yaml` | |
| ED の整形外科 | `clinosim/modules/encounter/reference_data/ankle_sprain.yaml`、`shoulder_dislocation.yaml`、`wrist_fracture.yaml` | |
| 外来の整形外科・外科 | `clinosim/modules/encounter/reference_data/orthopedic_injection.yaml`、`preoperative_assessment.yaml`、`wound_care_followup.yaml`、`burn_dressing_followup.yaml`、`rehabilitation_outpatient.yaml` | |
| 手術の記載文言 | `clinosim/locale/shared/narrative_op_approach.yaml`、`narrative_op_implants.yaml` | 手術記録の到達法とインプラント |
| 手術までの待機、リハビリの時間 | `clinosim/locale/us/care_practice.yaml`、`clinosim/locale/jp/care_practice.yaml` | 国別の `time_to_surgery_hours`、`rehab_session_minutes` |
| 変形性関節症・骨粗鬆症の発症 | `clinosim/locale/shared/longitudinal/event/m17_onset.yaml`、`m81_onset.yaml` | |
| 退院後のリハビリ、機能の上限 | `clinosim/simulator/reference_data/post_discharge_rehab.yaml`、`adl_functional_ceilings.yaml` | |

## 精神科・中毒

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| うつ病 (入院) [F32.2] | `clinosim/modules/disease/reference_data/depression_inpatient.yaml` | |
| 精神病 (入院) [F20.9] | `clinosim/modules/disease/reference_data/psychosis_inpatient.yaml` | |
| 不安・パニック発作 (ED) | `clinosim/modules/encounter/reference_data/anxiety_panic_attack.yaml` | |
| うつ病に伴う希死念慮 (ED) | `clinosim/modules/encounter/reference_data/suicidal_ideation_depression.yaml` | |
| 精神病性・躁性の危機 (ED) | `clinosim/modules/encounter/reference_data/psychotic_manic_crisis.yaml` | |
| オピオイド過量・離脱 (ED) | `clinosim/modules/encounter/reference_data/opioid_overdose.yaml`、`opioid_withdrawal.yaml` | |
| 慢性疾患の発症 | `clinosim/locale/shared/longitudinal/event/f20_onset.yaml`、`f31_onset.yaml`、`f32_onset.yaml`、`f33_onset.yaml`、`f41_1_onset.yaml` | 統合失調症、双極性障害、うつ病、全般性不安障害 |
| せん妄 | `clinosim/modules/clinical_course/reference_data/delirium_derivation.yaml` | 入院中のせん妄の導出方法 |

## プライマリケア・スクリーニング・予防 (外来)

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 年次の健康診断 | `clinosim/modules/encounter/reference_data/annual_health_screening.yaml` | |
| インフルエンザ予防接種 | `clinosim/modules/encounter/reference_data/flu_vaccination.yaml` | |
| マンモグラフィ検診 | `clinosim/modules/encounter/reference_data/mammography_screening.yaml` | |
| ワクチンと接種スケジュール | `clinosim/modules/immunization/reference_data/ed_vaccine_doses.yaml`、`vaccination_precautions.yaml`、`vaccination_visit.yaml`、`clinosim/locale/us/immunization_schedule.yaml`、`clinosim/locale/jp/immunization_schedule.yaml` | |
| アレルギー反応 (ED) | `clinosim/modules/encounter/reference_data/allergic_reaction_mild.yaml` | |
| 外来診療の記載内容 | `clinosim/modules/document/reference_data/visit_reason_soap.yaml`、`chronic_soap_templates.yaml` | 受診理由別・慢性疾患別の SOAP 記録の文言 |
| 通院ごとの対応、診療科の振り分けと受診間隔 | `clinosim/locale/shared/chronic_followup.yaml`、`specialty_routing.yaml` | 慢性疾患の通院で行うこと |
| 慢性疾患の常用薬 | `clinosim/locale/shared/chronic_medications.yaml` | ICD コード別の常用薬 |
| 家族歴・社会歴 | `clinosim/modules/family_history/reference_data/family_history.yaml`、`clinosim/modules/sdoh/reference_data/social_history.yaml` | |

## 慢性疾患と長期経過

慢性疾患は、年単位のパターンとして表現されます。発症イベント (年齢階級・性別の発生率)、病期の階段 (遷移確率)、薬剤の強化ルール、連続的な推移です。エンジンの説明は [`docs/reference/longitudinal.ja.md`](../reference/longitudinal.ja.md) と `clinosim/locale/shared/longitudinal/README.md` にあります。各パターンのファイルは、冒頭のコメントまたは末尾の `source:` リストに疫学の出典を書いています。

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 発症イベント (35) | `clinosim/locale/shared/longitudinal/event/` | ICD-10 に基づく名前 (例 `i50_onset.yaml`)。がん c15、c16、c18、c22、c25、c34、c50、c61、c67、c71、および代謝・精神・神経・呼吸器・消化器・筋骨格・腎臓・糖尿病合併症の発症 |
| 病期の階段 (19) | `clinosim/locale/shared/longitudinal/stage/` | CKD、COPD、心不全、心房細動、虚血性心疾患、肝疾患、認知症、パーキンソン病、多発性硬化症、脳卒中後遺症、がんの病期 |
| 薬剤の強化 (6) | `clinosim/locale/shared/longitudinal/med/` | 高血圧、糖尿病、脂質の治療強化 |
| 連続的な推移 | `clinosim/locale/shared/longitudinal/hba1c_trajectory.yaml`、`labs/ldl_trajectory.yaml`、`vitals/sbp_trajectory.yaml`、`anthropometry/bmi_drift.yaml` | |
| 検査値から導く病期 | `clinosim/modules/longitudinal/reference_data/stage_from_labs.yaml` | どの検査値でどの病期に置くか |
| 病期から重症度スコア | `clinosim/modules/patient/reference_data/stage_severity.yaml` | |
| 病期の文言 | `clinosim/locale/shared/condition_stage_labels.yaml`、`narrative_stage_tokens.yaml` | |
| 発症の最低年齢、併存症の進行、死亡率 | `clinosim/locale/shared/chronic_onset_min_age.yaml`、`comorbidity_progression_multipliers.yaml`、`condition_mortality_smr.yaml`、`actuarial_life_table.yaml` | |
| 単一遺伝子疾患 | `clinosim/locale/shared/single_gene_diseases.yaml` | |
| 併存しない診断の組 | `clinosim/modules/population/reference_data/condition_mutex.yaml` | |

## 入院疾患がまだない診療科

以下の診療科には入院疾患のファイルがありません。追加は「編集」ではなく「新規追加」で、[疾患の追加](../recipes/disease.ja.md) に従います。すでに別の形で存在する内容は、調整できるようここに挙げます。

| 診療科 | 状況 | 既存の内容 |
|---|---|---|
| 産科 | 入院疾患なし。分娩は専用のロジックで生成される | `clinosim/locale/shared/perinatal.yaml` (分娩の受診、処置、スケジュール、産後うつのスクリーニング)、`clinosim/locale/shared/pregnancy_substitutions.yaml`。概要は [`docs/reference/oncology-obstetric-service-lines.ja.md`](../reference/oncology-obstetric-service-lines.ja.md)。分娩のロジックは Python: `clinosim/simulator/perinatal.py` |
| 新生児科 | 入院疾患なし | `clinosim/modules/newborn/reference_data/newborn_screening.yaml` (ビリルビン、先天性心疾患スクリーニング、点眼予防、代謝スクリーニング、聴覚、アプガー、ビタミン K)、ED の `clinosim/modules/encounter/reference_data/neonatal_fever.yaml` |
| 小児科 | 入院疾患なし | `clinosim/modules/pediatric/reference_data/pediatric_schedule.yaml` (乳幼児健診)、`clinosim/modules/order/reference_data/pediatric_dosing.yaml`、`clinosim/modules/observation/reference_data/pediatric_reference_ranges.yaml`、`clinosim/modules/population/reference_data/anthropometric_reference.yaml` (成長)、`clinosim/config/pediatric_cutoff.yaml` (小児とみなす年齢の上限) |
| 腫瘍 | 入院疾患なし。がんは慢性の発症・病期パターンと外来化学療法として存在する | 発症と病期は `clinosim/locale/shared/longitudinal/`、レジメンは `clinosim/locale/shared/chemo_regimens.yaml` (サイクル、薬剤、前投薬)、カルボプラチンの用量は `clinosim/modules/order/reference_data/calvert_dosing.yaml`、血球の最低値は `clinosim/modules/physiology/reference_data/chemo_myelosuppression.yaml`、`neutrophil_fraction.yaml` |
| 眼科 | スクリーニングのみ | `clinosim/modules/encounter/reference_data/diabetic_retinopathy_screening.yaml`、`eye_foreign_body.yaml` |
| リハビリテーション科 | 外来のみ | `clinosim/modules/encounter/reference_data/rehabilitation_outpatient.yaml`、`cardiac_rehabilitation.yaml` |
| 放射線科 | 検診のみ | `clinosim/modules/encounter/reference_data/mammography_screening.yaml` |
| 皮膚科、耳鼻咽喉科、泌尿器科、血液内科、膠原病内科などその他 | 専用の疾患・病態ファイルなし。診療科ラベルや ED の病態 (鼻出血、腎結石疝痛など) としてのみ現れる | 編集できるものはありません。新しい病態は追加になります (疾患または ED・外来病態の recipe) |

## トリアージと救急外来

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| トリアージのレベル | `clinosim/modules/triage/reference_data/triage_protocols.yaml` | 日本は JTAS 1〜5、米国は ESI、来院手段、重症度からトリアージへの分布 |
| 外来の診察時間 | `clinosim/locale/us/ambulatory_visit_length.yaml`、`clinosim/locale/jp/ambulatory_visit_length.yaml` | |
| 外来オーダーの時刻 | `clinosim/simulator/reference_data/outpatient_order_timing.yaml` | |
| 既定の転帰 | `clinosim/locale/shared/encounter_disposition_defaults.yaml` | |
| 治療の意図の文言 | `clinosim/locale/shared/treatment_intents.yaml` | |
| 受診終了後に許される時刻付き項目 | `clinosim/modules/encounter/reference_data/rules/temporal_allowances.yaml` | 病態ファイルではない |
| トリアージの疼痛モデル | コード内。[編集と確認](editing-and-checking.ja.md) を参照 | |
