# 領域横断の臨床内容

英語版: [`cross-cutting.md`](cross-cutting.md)。目次: [`README.ja.md`](README.ja.md)。

全科で共有する内容です。検査、薬剤、画像と処置、集中治療、感染対策、文書、診断コード、日本と米国の違いを扱います。新しい検査、薬剤、ルールの追加は recipe ([検査](../recipes/lab.ja.md)、[薬剤](../recipes/drug.ja.md)、[相互作用ルール](../recipes/interaction-rule.ja.md)、[文書種別](../recipes/document-type.ja.md)、[国](../recipes/country.ja.md)) にあります。このページは、既存の内容がどこにあるかを示します。

## 検査

検査値は患者ごとにファイルに保存されているわけではありません。各患者は隠れた生理状態の変数 (炎症、体液量、灌流、腎、肝、凝固、pH など) を持ち、検査値はそこからコード内の式で導かれます。したがって、ある疾患での検査の挙動を変えたいときは、その疾患ファイルの状態の経過 (`initial_state_impact`、`course_archetypes`、`complications`) を変えます。検査項目そのものの性質を変えるときは、下のファイルを編集します。

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 検査項目の一覧 | `clinosim/modules/observation/reference_data/lab_constants.yaml` | 項目ごとに、単位、生物学的・分析的変動、精度、基準となる正常値、生理的な限界、パニック値 |
| パネル | `clinosim/modules/observation/reference_data/lab_panels.yaml` | 各パネルの構成項目 |
| オーダー名の別名と振り分け | `clinosim/modules/observation/reference_data/lab_aliases.yaml`、`order_routing.yaml` | オーダー名がどの項目に解決されるか。ここの誤りは気付かれずに通る |
| 基準範囲 (米国) | `clinosim/locale/us/reference_range_lab.yaml` | 基準範囲 |
| 基準範囲 (日本) | `clinosim/locale/jp/reference_range_lab.yaml` | 基準範囲 (出典を記載したものとシミュレーション設定値)、治療域、健診の基準範囲 |
| 基準範囲 (小児) | `clinosim/modules/observation/reference_data/pediatric_reference_ranges.yaml` | 年齢別のバイタルサイン・検査の基準範囲 |
| 微生物検査 | `clinosim/modules/observation/reference_data/microbiology.yaml` | 培養、菌種、感受性を調べる抗菌薬 |
| 溶血と再採血 | `clinosim/modules/observation/reference_data/hemolysis_redraw.yaml` | 分析前の再採血の挙動 |
| 検査の表示名 | `clinosim/locale/shared/lab_display.yaml` | 英語と日本語の名称 |
| 定性結果の文言、異常フラグ | `clinosim/locale/shared/lab_result_terms.yaml`、`narrative_lab_flags.yaml` | 記録中の陽性・陰性の表現と H/L フラグ |
| コード | `clinosim/codes/data/loinc.yaml`、`loinc-maps.yaml`、`ucum-aliases.yaml` | LOINC (国際)、JLAC10 (日本)、単位。いずれも公式の出典と照合される: `clinosim/codes/upstream/` の無改変ファイル (LOINC)、取得した JLAC10 パッケージ、または `clinosim/codes/authoritative/` のスナップショット |
| 国別の名称からコードへの対応 | `clinosim/locale/us/code_mapping_lab.yaml`、`clinosim/locale/jp/code_mapping_lab.yaml` | 内部の検査名から国のコードへ |
| 慢性疾患の薬剤に対するモニタリング検査 | `clinosim/modules/monitoring/reference_data/medication_monitoring.yaml` | どの薬剤でどの検査を行うか |
| 薬剤が検査値に与える影響 | `clinosim/modules/observation/reference_data/medication_effect_onset.yaml`、`medication_effect_washout.yaml`、`medication_effect_reversal.yaml` | 薬剤が検査値に効き始めるまでの日数、洗い出し、反転 |
| 感染が検査値に与える影響 | `clinosim/modules/hai/reference_data/hai_lab_lift.yaml` | 院内感染による検査値の変化 |
| `eval` が使う妥当性の境界 | `clinosim/eval/reference_data/lab-plausibility-bounds.yaml`、`condition-lab-pairings.yaml` | 値の上下限と、疾患と検査の期待される組み合わせ |

患者の状態から検査値とバイタルサインを導く部分はコードにあります ([編集と確認](editing-and-checking.ja.md) を参照)。仕様は [`docs/design-guides/lab-orders-and-results-spec.ja.md`](../design-guides/lab-orders-and-results-spec.ja.md) です。

## 薬剤

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 薬剤カタログ | `clinosim/codes/data/drugs.yaml` | 薬剤の同一性の唯一の出所。英語・日本語の名称、薬効分類、投与経路、コードへの参照 |
| 疾患ごとの用量・レジメン | 疾患ファイルの `drugs:` ブロック ([診療科別](specialties.ja.md)) | 国別 (`japan`、`us`) の第一選択と代替、用量、経路、腎機能による調整、妊娠時の安全性、経口への切り替え |
| 慢性疾患の常用薬 | `clinosim/locale/shared/chronic_medications.yaml` | ICD コード別の常用薬 |
| 点滴の既定値、維持輸液 | `clinosim/locale/shared/iv_infusion_defaults.yaml`、`clinosim/modules/order/reference_data/maintenance_iv_fluid.yaml` | |
| 添付文書の用量上限 | `clinosim/modules/order/reference_data/label_dose_limits.yaml` | 製品添付文書にある最大用量 |
| 用量範囲の選び方、小児 | `clinosim/modules/order/reference_data/dose_range_resolution.yaml`、`pediatric_dosing.yaml` | 範囲の中から用量を選ぶ方法、体重あたりの用量 |
| 特別な用量設定 | `clinosim/modules/order/reference_data/insulin_initiation.yaml`、`calvert_dosing.yaml`、`prn_bronchodilator_trigger.yaml` | インスリン開始、AUC によるカルボプラチン、頓用の気管支拡張薬 |
| 中止、置き換え、保留 | `clinosim/modules/order/reference_data/stop_reasons.yaml`、`medication_supersede.yaml`、`permissive_hypertension_hold.yaml`、`anticoagulant_reversal.yaml`、`clinosim/locale/shared/medication_hold_reasons.yaml` | 理由とルール |
| 相互作用 (薬効分類どうし) | `clinosim/modules/drug_safety/reference_data/contraindications.yaml` | 各ルールに `source:` がある |
| 薬剤と活動性の疾患 | `clinosim/modules/drug_safety/reference_data/disease_contraindications.yaml` | 疾患ごとの薬効分類 |
| アレルギー | `clinosim/modules/drug_safety/reference_data/allergy_contraindications.yaml`、`clinosim/modules/allergy/reference_data/allergens.yaml` | 交差反応、年齢別の有病率つきアレルゲン一覧 |
| 年齢・性別・妊娠による制限 | `clinosim/modules/drug_safety/reference_data/demographic_gates.yaml`、`clinosim/locale/shared/pregnancy_substitutions.yaml` | |
| 腎機能のルール | `clinosim/modules/drug_safety/reference_data/renal_medication_rules.yaml`、`clinosim/modules/renal/reference_data/renal_antibiotic_dosing.yaml` | |
| 代替、高カリウム血症、血管作動薬の保留 | `clinosim/modules/drug_safety/reference_data/drug_substitution.yaml`、`hyperkalemia_response.yaml`、`vasoactive_hold.yaml` | |
| 抗菌薬 | `clinosim/modules/antibiotic/reference_data/hai_empirical.yaml`、`narrow_ladder.yaml`、`narrow_dose.yaml`、`clinosim/modules/order/reference_data/antibiotic_step_down.yaml` | 院内感染の経験的レジメン、培養による絞り込み、絞り込み後の抗菌薬の既定用量 (バンコマイシン、ピペラシリン・タゾバクタム、メロペネムなど)、静注から経口への切り替え |
| 予防投与 | `clinosim/modules/prophylaxis/reference_data/prophylaxis_rules.yaml` | 静脈血栓塞栓症の予防、クレアチニンクリアランス、除外条件 |
| 予防接種 | `clinosim/modules/immunization/reference_data/vaccination_precautions.yaml`、`clinosim/locale/us/immunization_schedule.yaml`、`clinosim/locale/jp/immunization_schedule.yaml` | |
| 薬剤コード | `clinosim/codes/data/rxnorm.yaml` (米国)、`yj.yaml`、`hot7.yaml` (日本) | 公式スナップショットは `clinosim/codes/authoritative/` |
| 日本語の指示文 | `clinosim/locale/jp/patient_instructions_ja.yaml`、`clinosim/locale/shared/med_terms.yaml` | 患者向けの用法の文 |

仕様は [`docs/design-guides/medication-lifecycle-spec.ja.md`](../design-guides/medication-lifecycle-spec.ja.md) です。

## 画像・処置・デバイス

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 放射線レポートを持つ疾患 | `clinosim/modules/imaging/reference_data/report_diseases.yaml` | 新しい疾患は、ここと `impression_templates.yaml` の両方に id を書く |
| モダリティと部位 | `clinosim/modules/imaging/reference_data/modalities.yaml`、`body_sites.yaml` | モダリティと部位、それぞれのコード |
| オーダー名から検査へ | `clinosim/modules/imaging/reference_data/exam_region_patterns.yaml`、`view_labels.yaml` | オーダーの表記をモダリティ、部位、撮影方向に対応づける |
| レポートの文面 | `clinosim/modules/imaging/reference_data/impression_templates.yaml`、`cardiac_reports.yaml` | 疾患別の正常・異常レポート。心電図と冠動脈造影 |
| フォローアップの整合性、ベッドサイド検査 | `clinosim/modules/imaging/reference_data/follow_up_consistency.yaml`、`bedside_examinations.yaml` | |
| 処置 | `clinosim/modules/procedure/reference_data/procedure_rules.yaml`、`procedure_details.yaml` | ベッドサイド・インターベンション処置の振り分け、左右と穿刺部位 |
| 手術 | 手術を伴う疾患ファイルの `procedure:` ブロック | 術式、到達法、インプラント、手術までの時間 |
| 処置コード | `clinosim/codes/data/clinosim-procedure-catalog.yaml`、`cpt.yaml`、`k-codes.yaml`、`clinosim/locale/us/code_mapping_procedure.yaml`、`clinosim/locale/jp/code_mapping_procedure.yaml` | CPT (米国)、K コード (日本) |
| デバイス | `clinosim/modules/device/reference_data/devices.yaml`、`device_removal.yaml` | カテーテル・ライン、留置日数 |
| AKI の透析 | `clinosim/modules/renal/reference_data/renal_replacement.yaml` | |

## 入院・退院・救急受診・外来受診

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 退院、再入院、院内死亡 | `clinosim/simulator/reference_data/discharge_gate.yaml` | 退院してよい限界、記録上の低灌流の所見、再入院率と 1 日あたりの死亡率、倍率と年齢区分。国別の限界は `care_practice.yaml`、疾患別の率は疾患ファイル |
| 入院と退院の時刻 | `clinosim/simulator/reference_data/stay.yaml` | 予定・準緊急・緊急の入院時刻と予定退院の時刻 |
| 入院中の 1 日の流れ | `clinosim/simulator/reference_data/daily_loop.yaml` | 朝の採血時刻、検査を出す頻度、食事の切り替え、気道確保の時刻 |
| 救急外来の受診 | `clinosim/simulator/reference_data/ed_workflow.yaml` | 標準の検査、オーダーと結果までの分数、処置の順序、再評価と帰宅の基準 |
| 外来の受診 | `clinosim/simulator/reference_data/outpatient_visit.yaml` | バイタル・オーダー・結果の時刻、継続処方の日数 |

## 集中治療・蘇生・コードステータス

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| ICU 滞在の終了 | `clinosim/modules/critical_care/reference_data/icu_step_down.yaml` | ICU 滞在が終わる時期 |
| 酸素の離脱 | `clinosim/modules/critical_care/reference_data/oxygen_course.yaml` | |
| 昇圧薬 | `clinosim/simulator/reference_data/vasopressor_initiation.yaml`、`vasoactive_weaning.yaml` | 開始の時期と離脱の方法 |
| 蘇生 | `clinosim/modules/resuscitation/reference_data/resuscitation_rules.yaml` | フルコードの患者が院内で死亡するときの蘇生の試み。ティア、処置、時間、エピネフリン |
| コードステータス | `clinosim/modules/code_status/reference_data/code_status.yaml`、`clinosim/locale/us/code_status_rates.yaml`、`clinosim/locale/jp/code_status_rates.yaml` | フルコード、DNR、DNR・DNI、緩和ケアの割合 (年齢・状況別、国別) |
| 死亡診断 | `clinosim/modules/document/reference_data/death_cause_chain.yaml`、`death_course.yaml`、`clinosim/locale/shared/discharge_outcomes.yaml` | 死因の連鎖と経過 |

気道、ショック、ICU への段階的対応の閾値はコードにあります ([編集と確認](editing-and-checking.ja.md) を参照)。

## 感染対策・院内感染

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 発生率 | `clinosim/modules/hai/reference_data/hai_rates.yaml` | デバイス関連感染の 1000 デバイス日あたりの発生率 (CDC NHSN) |
| 起因菌と耐性 | `clinosim/modules/hai/reference_data/hai_organisms.yaml`、`hai_antibiogram.yaml` | 起因菌、アンチバイオグラム |
| 検体、コード | `clinosim/modules/hai/reference_data/hai_specimens.yaml`、`hai_codes.yaml` | |
| デバイス日数 | `clinosim/modules/device/reference_data/devices.yaml` | 発生率を決める曝露 |
| 治療 | 上の「薬剤」を参照 | 経験的な抗菌薬 |

概要は `clinosim/modules/hai/README.md` にあります。

## 臨床文書と記録文

文書の種類 (米国 13 種、日本 18 種)、コード、テキストのプロンプトの編集方法は [`docs/clinical_documents.ja.md`](../clinical_documents.ja.md) にあります。文書の内容を持つファイルは次のとおりです。

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| 文書の種類とセクション | `clinosim/modules/document/reference_data/document_type_specs.yaml`、`section_catalog.yaml` | 文書がどのセクションを持つか |
| 病歴、診察 | `clinosim/modules/document/reference_data/hpi_pertinent_negatives.yaml`、`physical_exam_findings.yaml`、`disease_exam.yaml`、`progress_exam.yaml` | |
| 経過記録 | `clinosim/modules/document/reference_data/progress_course.yaml`、`progress_symptoms.yaml`、`progress_vitals.yaml`、`notable_labs.yaml`、`interval_events.yaml`、`drug_plan_priority.yaml` | |
| 退院・転院 | `clinosim/modules/document/reference_data/hospital_course.yaml`、`clinosim-discharge-instruction.yaml`、`ed_note_admitted.yaml`、`referral_recipients.yaml` | |
| 外来の記録 | `clinosim/modules/document/reference_data/visit_reason_soap.yaml`、`chronic_soap_templates.yaml`、`outpatient_results.yaml` | |
| ぼかし表現 | `clinosim/modules/document/reference_data/hedging_phrases.yaml` | |
| 文言の表 (英語・日本語) | `clinosim/locale/shared/narrative_phrases.yaml`、`narrative_labels.yaml`、`narrative_archetypes.yaml`、`narrative_complications.yaml`、`narrative_imaging.yaml`、`narrative_lab_flags.yaml`、`inpatient_subjective_pool.yaml`、`vocabulary.yaml` | 主要な文の木とそのラベル |
| 言語モデル用のプロンプト | `clinosim/modules/llm_service/prompts/en/narrative_seed.yaml`、`clinosim/modules/llm_service/prompts/ja/narrative_seed.yaml` | プロンプトの本文。日本語のプロンプトは日本語で、英語のものは英語で書く |
| 日本の国のプロファイル | [`docs/jp-clins.ja.md`](../jp-clins.ja.md) | JP-CLINS の対応範囲 |

記録の文言の基準になる BMI・HbA1c・栄養の数値は `clinosim/modules/document/reference_data/narrative_interpretation.yaml`、血圧と LDL の区分は `chronic_control_targets.yaml` にあります。一部のセクションの文の骨格はコードにあります (`clinosim/modules/document/narrative/renderers/section_builders/`)。仕様は [`docs/design-guides/narrative-and-document-generation-spec.ja.md`](../design-guides/narrative-and-document-generation-spec.ja.md) です。

## 診断コードと表示名

| 臨床項目 | ファイル | 内容 |
|---|---|---|
| ICD-10-CM (米国) | `clinosim/codes/data/icd-10-cm.yaml` | 請求可能なコード |
| ICD-10 (日本、厚生労働省 2013 年版) | `clinosim/codes/data/icd-10.yaml`、`icd10-medis-disease-keyno.yaml` | コードと MEDIS 標準病名のキー |
| SNOMED CT | `clinosim/codes/data/snomed-ct.yaml`、`snomed-maps.yaml` | |
| 短縮名、重症度 | `clinosim/codes/data/condition-short-name.yaml` | |
| 内部 ID から国のコードへ | `clinosim/locale/us/code_mapping_diagnosis.yaml`、`clinosim/locale/jp/code_mapping_diagnosis.yaml` | |
| コーディングのルール | `clinosim/simulator/reference_data/diagnosis_rules.yaml` | |
| 性別による制限 | `clinosim/modules/diagnosis/reference_data/icd10_sex_restrictions.yaml` | |
| 合併症のコード | `clinosim/modules/clinical_course/reference_data/complication_diagnosis_codes.yaml` | |
| 公式スナップショット | `clinosim/codes/authoritative/README.md` | 各コードの照合先となる公式マスタ |

表示の規則: 英語のコード体系では英語の表示名を保ち、現地語の文言は `text` に入れます。[`docs/design-guides/code-mapping-and-localization-spec.ja.md`](../design-guides/code-mapping-and-localization-spec.ja.md) と [`docs/reference/code-systems.ja.md`](../reference/code-systems.ja.md) を参照してください。

## 日本と米国の違い

| 場所 | 違い |
|---|---|
| `clinosim/locale/us/` と `clinosim/locale/jp/` | 国別の疫学、基準範囲、コード対応、診療の実態 (`care_practice.yaml`)、コードステータスの割合。英語・日本語共通の文言は `clinosim/locale/shared/` |
| 疾患ファイルの中 | `japan` と `us` の枠にある `drugs.first_line`、`target_los`、`outcome_benchmarks`。`en` と `ja` を持つ文のフィールド |
| 日本のみ | 要介護度、基準範囲、JLAC10、YJ・HOT の薬剤コード、K コード、健診の内容、MEDIS 病名キー |
| 米国のみ | ICD-10-CM、RxNorm、CPT、`clinosim/locale/us/ckd_under60_prevalence.yaml` |
| 病院と人員 | `clinosim/config/hospital_small.yaml`、`hospital_operations.yaml`、`hospital_large.yaml`。国別の診療は `clinosim/config/us.yaml`、`clinosim/config/japan.yaml` |
| コードにある国別ロジック | `clinosim/countries/jp/` (検査のコーディング、薬剤オーダーのコード、トリアージ) |
