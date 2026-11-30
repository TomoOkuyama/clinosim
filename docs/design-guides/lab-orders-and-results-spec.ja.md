# 検査オーダーと結果 — 仕様

位置づけ: **規範**。検査をオーダーする・検査値を導く/生成する・結果にフラグを付ける・結果をオーダーに結び付ける・評価のために検査結果を読む変更は、すべて本書に従う。従えない変更は、同じ PR で理由とともに本書を改訂する。

英語版: [`lab-orders-and-results-spec.md`](lab-orders-and-results-spec.md)。

関連仕様(本書では繰り返さずリンクする):
- 検査コード(LOINC / JLAC10)、検査名と別名、表示名: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md) §3.9 / §4.1。
- オーダーごとの乱数ストリーム(検体・ノイズ): [`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md) §3。
- 検査項目とその定数(単位・CV・限界・基準値): [`configuration-and-reference-data-spec.ja.md`](configuration-and-reference-data-spec.ja.md)。

## 1. 原則

1. **患者と時点ごとに真値は一つ。** 各項目の真値(ノイズ前の値)は一つの関数が決める。入力は患者の生理状態・病態・薬剤・経年履歴である。あらゆる受診種別がこの関数を呼ぶので、同じ患者は救急でも外来でも病棟でも同じように測られる。
2. **一つの検査に一つの同一性。** あらゆる境界で、判断の前に検査名を正準の検査名に直す。別名や綴りの違いで一つの検査が二つに割れない。
3. **オーダーには結果が、結果にはオーダーがある。** 結果の出た検査オーダーはその結果で完了し、結果の無いものは退院時に取り消される。培養の結果は、それを生んだ培養オーダーを報告する。
4. **生成側と評価側は限界を共有する。** 評価は、生成側が値をクランプするのと同じ生理的限界でコホートを検査する。
5. **規則には必ずガードがある。** 各規則はそれを強制するテストを示す。テストの無い規則は §6 に挙げる。

## 2. 真値

| 規則 | 正準コード | ガード |
|---|---|---|
| あらゆる受診種別(入院の日次ループ・救急・外来・不明疾患・薬剤モニタリング)は、一つの関数から検査の真値を得る。関数には性別・年齢・糖尿病と脂質異常症(値集合)・その年の経年 HbA1c・シナリオと薬剤のフラグを渡す。 | `observation/true_labs.py::patient_true_labs`(内部で `physiology/engine.py::derive_lab_values`) | `tests/unit/test_lab_spec_guards.py::test_true_lab_values_only_through_patient_true_labs`, `tests/unit/modules/monitoring/test_monitoring_true_labs_2735.py` |
| 生理モデルが扱わない項目は基準値(`baseline_normals`)にフォールバックする。 | `observation/engine.py::BASELINE_LAB_NORMALS` | `tests/unit/test_phosphate_magnesium_co2_2687.py` |
| ワルファリン服用中かどうかは一度だけ判断し、それが INR の値・フラグ・治療域を決める。 | `observation/engine.py`(`medications_in_effect`, `therapeutic_range`)、`physiology/engine.py::medication_flags_from_context` | `tests/unit/test_warfarin_status_2293.py` |
| スタチンは強度に応じて未治療 LDL を下げる(2018 ACC/AHA Table 3: 低強度 < 30 %、中強度 30-49 %、高強度 ≥ 50 %)。範囲内の位置は患者ごとに固定(患者 id の SHA-256 分位、RNG を引かない)、TC は同じ mg/dL だけ下がる。強度はスタチンとその用量から決まり、両国で同じ表。服用中のエゼチミブ(薬効分類で検出)は残る LDL をさらに下げる: スタチン併用で 20-26 %(IMPROVE-IT)、単剤で 16-21 %(Pandor 2009 メタ解析)、範囲内の位置はスタチンと同じ患者ごとの位置。健診の LDL も同じ患者・同じ薬剤に同じ低下率を使う。 | `physiology/statin_response.py`(`statin_ldl_reduction`, `ldl_reduction`, `statin_treated_ldl`)を `physiology/engine.py::medication_flags_from_context`(`ldl_reduction`)と `lipid_panel`、および `health_checkup/engine.py::_derive_checkup_values` で使う。データ `physiology/reference_data/statin_ldl_response.yaml`(`ldl_reduction`, `add_on`) | `tests/unit/modules/test_statin_ldl_response_2917.py`, `tests/unit/modules/test_ezetimibe_ldl_response_2947.py`, `tests/unit/test_checkup_statin_response_2928.py` |
| 健診の LDL 真値は、入院・外来の検査値と同じ脂質パネルで患者の脂質状態(性別・糖尿病・脂質異常症・スタチンとエゼチミブの低下率)から得る。同じ患者の健診と外来の LDL は測定ノイズだけ異なる。健診は自身の測定ノイズと上下限を加える。 | `physiology/engine.py`(`lipid_panel`, `patient_lipid_panel`)、`health_checkup/engine.py::_derive_checkup_values` | `tests/unit/test_checkup_ldl_lipid_state_2941.py` |
| 急性冠症候群でない患者のトロポニン I は、健常成人では正常に留まる(加齢による予備能低下だけでは上昇しない)。慢性的な上昇は心不全・CKD ステージ 4-5・超高齢から生じ、MI レベルの値は ACS フラグのときだけになる。 | `physiology/engine.py::_add_cardiac_labs`、`physiology/_lab_derivation_thresholds.py`(`TROPONIN_*`) | `tests/unit/test_troponin_chronic_calibration_2903.py`、`tests/unit/test_blood_markers.py` |
| 小児(18 歳未満)は年齢帯の基準範囲で判定し、表は 1 つ: CIF フラグ、FHIR referenceRange とその text、真値(クレアチニン・Hb / Hct・WBC・ALP は年齢の基準範囲の中央に置く)。小児のバイタルサインも同じ表の年齢帯範囲を referenceRange・interpretation・text に使い、ベースラインバイタルは年齢帯の中央値に置く。小児の生成呼吸数の上限は成人の 45 ではなく同じ表の年齢帯上限(`physiological_max`: 1 歳未満 80 /分、5 歳まで 60、11 歳まで 50)。NEWS2 は 16 歳未満では算出しない。 | `observation/pediatric_ranges.py`、`observation/reference_data/pediatric_reference_ranges.yaml`、`physiology/engine.py::pediatric_lab_scale`、`physiology/engine.py::rr_clamp_max` | `tests/unit/test_pediatric_reference_ranges_2872.py`、`tests/unit/test_rr_clamp_by_age_2926.py` |
| 薬のコースを終わらせる中止マーカー(コースの見方、`order/medication_course.py::medication_courses_in_time_order`)は、中止の時点ではなくその薬の washout の後に検査値への作用を終わらせる: 薬は中止日から `washout_days` 日後まで作用中の薬の一覧に残り、その後は一覧から外れる(新しいコースが始まるまでは常用薬の記載も同様)。作用は中止日の全量から washout の終わりのゼロまで直線的に減り、INR は washout の間に患者の基線へ戻っていく。ワルファリンは 5 日(FDA 添付文書「the anticoagulant effects of warfarin sodium may persist for about 2 to 5 days」。国内添付文書には中止後の作用持続期間の記載なし)。washout のない薬は中止後も作用を保つ。シミュレータと FHIR の基準範囲は同じ判断を読む。 | `observation/engine.py`(`medications_in_effect`, `remaining_effect_after_stop`, `medication_effect_washout_days`)、`physiology/engine.py::medication_flags_from_context`(`warfarin_effect`)と `_add_pt_inr`。データ `observation/reference_data/medication_effect_washout.yaml` | `tests/unit/observation/test_in_effect_honours_stops_4178.py` |
| 疾患プロトコルが入院時に保留した常用薬は、入院日から上の washout の規則に従う (Issue #4270): その中止マーカー (理由 `admission_hold`、入院時刻) は入院中のどのコースも終わらせず、入院中のその薬の最初のコース以前 (またはコースがない) に置かれた薬のマーカーは、患者が入院前に服用していたコースを終わらせる。中止日は入院日とする: 最後の常用量は入院前に服用しているので入院時の INR は全量の作用を持ち、その後 washout の終わりのゼロまで直線的に減る (ワルファリンは 5 日)。入院中に後から始まったその薬のコースは再び作用中となる。シミュレータと FHIR の基準範囲は同じ判断を読む。 | `observation/engine.py` (`_stop_day`、`remaining_effect_after_stop`、`medications_in_effect`) | `tests/unit/observation/test_admission_hold_in_effect_4270.py` |
| PT-INR をワルファリンの治療域で判定するのは、ワルファリンを投与している間だけである (Issue #4280)。薬が値に及ぼす作用と、値を判定する基準範囲は別の判断である: 中止または入院時保留の後の washout の間、薬は作用中の一覧に残る (INR は徐々に下がる) が、中止日の翌日からはwashout 中の薬として記録され (`MedicationsInEffect.in_washout`) 治療域を決めなくなるため、下がっていく INR は一般の基準範囲で判定される (治療域に対する L ではなく H)。中止日そのものは治療域のままとする (その日の INR は全量の作用を持ち、シミュレータが朝の検査を結果化する時点ではその日の中止をまだ持たないことがある)。継続中のコース、中止のないワルファリン服用患者、中止後に再開したコースは治療域のままである。CIF の flag と FHIR の基準範囲・interpretation は `therapeutic_range` を通して同じ判断を読む。 | `observation/engine.py` (`medications_being_given`、`therapeutic_range`、型 `types/medication_course.py::MedicationsInEffect`) | `tests/unit/observation/test_judged_range_after_stop_4280.py` |

## 3. 同一性とパネル

| 規則 | 正準コード | ガード |
|---|---|---|
| あらゆる境界(シミュレータ、FHIR ServiceRequest / Observation、入院経過の抽出、健診、ベンチマーク)は、検査名を正準の検査名と別名表で解決する。 | `observation/engine.py::canonical_lab_name`, `observation/reference_data/lab_aliases.yaml` | `tests/unit/test_lab_identity_2299.py`, `tests/unit/test_checkup_canonical_labs_2300.py` |
| スタチン服用中の脂質異常症の患者は、処方更新の受診で脂質パネル全体(TC, LDL, HDL, TG)を測る(単独項目にしない)。最初のモニタリング受診、スタチン変更から 4 週以上後、それ以外は約 6 か月ごと(2018 ACC/AHA: 変更後 4〜12 週、以後 3〜12 か月ごと)。 | `modules/metabolic/statin_monitoring.py`(`lipid_panel_due`, `lipid_panel_labs`)。データ `modules/metabolic/reference_data/statin_monitoring.yaml` | `tests/unit/modules/metabolic/test_statin_monitoring_2877.py` |
| パネルは一度だけ定義し、オーダー時は一つの分類関数で検査をパネルと単独検査に分ける。 | `observation/reference_data/lab_panels.yaml`, `order/panel_grouping.py::classify_lab_specs` | `tests/unit/test_lab_bounds_panels_2332.py`, `tests/unit/test_lab_panel_registry.py` |

## 4. 結果とオーダー

| 規則 | 正準コード | ガード |
|---|---|---|
| 培養の結果は培養オーダーから生む。入院中の培養オーダーの採取 1 回ごとに結果が一つ出る。どのプロトコルのオーダーも置いていないプロファイル上の培養は、入院時にオーダーする。FHIR は一つの照合関数で各培養結果をそのオーダーに結び付ける。 | `observation/microbiology.py`(`culture_draws`, `culture_results`)、`fhir_r4/labs/microbiology.py::culture_orders_for` | `tests/unit/test_cultures_from_orders_2640.py` |
| 検査の ServiceRequest は結果(DiagnosticReport または培養)で完了し、結果の無いまま入院が終われば取り消す。 | `fhir_r4/labs/service_request.py` | `tests/unit/test_lab_orders_resulted_or_cancelled_2661.py::test_an_unresulted_order_of_a_discharged_stay_is_revoked`, `tests/unit/output/test_fhir_microbiology_links_2585.py::test_the_orders_a_culture_reports_are_completed_and_the_others_are_not`, `tests/integration/test_servicerequest_snapshot.py` |
| 輸血前検査(type and screen)のオーダーは、それが報告する血液型と不規則抗体スクリーニングで結果とし、その DiagnosticReport の performer は病院 Organization、採血(オーダー)時刻を effective、院内検査の所要時間モデルで決まる結果時刻を issued とする。 | `simulator/lab_pipeline.py::TYPE_AND_SCREEN`, `fhir_r4/labs/blood_type.py` | `tests/unit/output/test_type_and_screen_2587.py`, `tests/unit/output/test_screen_report_performer_3357.py` |
| 溶血した検体 (flag `H*` / `L*`) のうち再採血の対象の項目 (カリウム) は、その `delay_minutes` 後に置く stat の検査オーダーで、上限 `max_redraws` まで繰り返す。再採血は真値からオーダーごとの独立した乱数ストリームで結果を作り、溶血した値を臨床上の契機に使うことはない (Issue #3452)。 | `modules/observation/hemolysis_redraw.py` (`is_hemolyzed`, `hemolysis_redraw_rules`)、`simulator/daily_loop.py::_redraw_hemolyzed`。データは `modules/observation/reference_data/hemolysis_redraw.yaml` | `tests/unit/drug_safety/test_hemolyzed_potassium_redraw_3452.py` |
| 入院中の連続採血の生物学的ノイズは、その項目に `serial_biological_cv` の項目があればそれを使う(CRP は 0.11。一般の被検者の個体内 CV 0.423 を毎回の独立ノイズにすると、真値が一定の CRP が連続する採血の間で 3 倍を超えて振れる組が 13% あった)。入院経過は生理状態が与える。どちらの場合も 2 回の正規乱数を引くので乱数ストリームは変わらず、他の項目は変わらない (Issue #3870)。 | `observation/engine.py::apply_realistic_variability` (`serial=`), `observation/reference_data/lab_constants.yaml` (`serial_biological_cv`), `simulator/lab_pipeline.py` | `tests/unit/test_crp_serial_variability_3870.py` |
| 一つの検査項目は一回の採血につき一度だけオーダーする。プロトコルの一覧がパネルとその構成項目(BMP と K)の両方を挙げていれば、項目は一度だけオーダーする。1 日 1 回の慢性疾患モニタリング検査と合併症モニタリング検査は、朝の採血にすでにその項目が含まれていれば置かない(パネルのオーダーはその構成項目として数える)。別のパネルと重なるパネル(ABG と BMP はどちらも HCO3 を含む)は別の検体なので残す。複数の疾患が挙げる同じモニタリング検査は同じ時刻に一度だけオーダーし、定時(qid / tid)の枠がすでにその項目を含む採血と同じ時刻なら置かない (Issue #4040)。それ以外の時刻の定時の繰り返し(qid / tid のモニタリング)、溶血による再採血、stat の追加検査は別の採血であり、まとめない。置いた各オーダーはそれぞれ独自のノイズで結果が出るため、同じ採血に二つ目のオーダーを置くと一つの検体に食い違う値が付いてしまう。乱数の引きは増減しない (Issue #3869)。 | `order/engine.py::drop_redundant_scalar_labs`, `observation/order_routing.py::placed_lab_analytes`, `simulator/medication_pipeline.py::_place_chronic_monitoring_orders`(`_claim_draw`), `simulator/daily_loop.py::_place_complication_monitoring_orders` | `tests/unit/simulator/test_daily_lab_dedup_3869.py`, `tests/unit/simulator/test_analyte_once_per_draw_4040.py`、`tests/invariants/` (コホート、夜間) |
| 患者の死亡時刻より後には、検査オーダーを置かず、検査結果の時刻も置かない。死亡後に置いたオーダーは除き、死亡後の時刻の結果は除いてそのオーダーを取り消す。乱数は引かない (Issue #3280)。 | `modules/clinical_course/terminal_course.py::drop_results_after_death`。呼び出し元は `simulator/daily_loop.py` | `tests/unit/simulator/test_no_labs_after_death_3280.py` |
| 入院の検査所要時間は、病院状態の遅延モデルを病院 YAML の検査の `delay_limits` (stat と routine の `max_load_factor`・`max_delay_min`) で抑えたもので、routine の結果を汎用の上限まで押し上げない。`delay_limits` のない資源 (画像) は汎用の上限のままとする (Issue #3287)。 | `modules/facility/hospital_state.py` (`calculate_delay`)。データは `config/hospital_small.yaml`, `config/hospital_large.yaml`, `config/hospital_operations.yaml` | `tests/unit/test_lab_turnaround_3287.py` |
| 検査パネルの DiagnosticReport は一つの Encounter の結果を報告する: パネルの構成検査は、パネル・日・オーダーの Encounter (経由 ED 入院でオーダー時刻が ED 窓にあれば ED bridge、そうでなければ入院) で束ね、リソースを振り分けるのと同じ ED 窓の判定を使うので、報告の `result`・`basedOn`・`encounter`・`effective[x]` は一致する (Issue #3958)。 | `fhir_r4/labs/diagnostic_report.py::group_lab_orders` (`ed_window`)、`fhir_r4/lib/ed_reattribution.py` (`ed_window_of_record`, `time_in_ed_window`) | `tests/unit/output/test_fhir_panel_report_one_encounter_3958.py` |
| 検査オーダーの結果時刻は、病院状態の有無 (強制シナリオと原因不明入院の単独モデル、および病院状態モデル) によらず一つの規則で決める: 分析の所要時間 (週末・夕方・混雑の項を含む遅延、または乗法ジッター後の病院状態の遅延) を病院設定の上限 `delay_limits.lab.max_delay_min.<stat\|routine>` で抑える。設定が渡されないときは病院設定のローダーで読む。上限より前に掛けたものが結果を上限の先へ運ぶことはない。夜間 (22:00〜06:00) に採取した routine の検体は 06:30 の朝の測定開始を待ち、開始時刻にその検体の所要時間を足した時刻より前には結果が出ない。この所要時間は測定開始から上限で抑える (単独モデルでは日中と同じ 15 分の下限を置く)。このため採取から上限より後に結果が出ることがある。ED 経由入院の ED の間に採取した検体は朝まで待たせない (次の行)。ED 受診の検査は独自の時刻 (`simulator/emergency.py::ed_lab_result_time`) を持ち、朝まで待たせない。上限は値を抑えるだけで、どの経路も同じ乱数を同じ順に引く (Issue #4082)。 | `order/engine.py` (`lab_result_time`, `lab_turnaround_cap_min`, `morning_run_start`, `calculate_lab_result_time`, `calculate_result_time_from_state`)、`facility/hospital_state.py::delay_cap_min`。データは `config/hospital_*.yaml` (`delay_limits.lab.max_delay_min`) | `tests/unit/modules/order/test_lab_turnaround_cap_4082.py` |
| ED 経由入院の ED の間に夜間採取した routine の検体は朝の測定まで待たせない: ED を受け持つ検査室は終日稼働しているので、採取から所要時間の上限の範囲で結果を出す。滞在の ED 窓は入院シミュレータが持つ。窓は `[ED 到着, 入院)` で、ED 到着は `admission - admitted_ed_stay()` (FHIR で結果を ED ブリッジ Encounter に帰属させる窓と同じく右端を含まない)。シミュレータはこの窓を検査結果パイプラインに渡し、パイプラインは窓の中のオーダーが ED で採取されたこと (`ed_collected`) を結果時刻の規則に伝える。病棟で夜間採取した検体と、ED 経由でない入院のすべての検体は従来どおり朝まで待つ。このフラグは乱数を変えない: 単独モデルは朝まで待つオーダーと同じく測定開始後の乱数を引き、混雑の乱数は引かないので、どの結果の値・検査技師・フラグも変わらない (Issue #4099)。 | `order/engine.py::lab_result_time` (`ed_collected`)、`simulator/lab_pipeline.py::_run_lab_result_pipeline` (`ed_window`)、`simulator/daily_loop.py::_Stay` (`ed_window`) | `tests/unit/modules/order/test_ed_collected_lab_turnaround_4099.py`、`tests/unit/simulator/test_ed_labs_not_deferred_4099.py` |
| 合併症のモニタリング検査 (プロトコルの項目の `monitoring_labs`。播種性血管内凝固 (DIC) の DIC パネル) は、発症の翌日から合併症が活動している間、朝の採血と一緒にオーダーする。活動中かどうかは入院の合併症の記録から読む: 記録された `resolution_day` の朝まで (その採血が回復を示すので、経過は記録された結果で終わる)、消退の記録がなければ退院まで。日次ループが消退を記録するのは経過を宣言した合併症 (`sustained_state`) だけで、宣言した状態変数がどれも hold されていない最初の朝に記録し、`duration_days` = 消退日 - 発症日 とする。合併症が上乗せする炎症はその発熱であり、何も消退させない。一回限りの `state_impact` だけの合併症は退院までモニタリングする。採血ごとに一項目一結果の規則が適用される。臨床的根拠: Levi ら、英国血液学標準委員会 (BCSH) の DIC ガイドライン、Br J Haematol 2009 (PMID 19222477): 「It is important to repeat the tests to monitor the dynamically changing scenario based on laboratory results and clinical observations.」(検査結果と臨床所見に基づき、刻々と変わる病態を検査の反復で追うことが重要)。乱数は引かない (Issue #4175)。 | `clinical_course/complication_monitoring.py` (`complications_monitored_on`, `record_complication_resolutions`)、`simulator/daily_loop.py::_place_complication_monitoring_orders` | `tests/unit/modules/clinical_course/test_complication_monitoring_4175.py`、`tests/unit/simulator/test_complication_monitoring_while_active_4175.py`、corpus シナリオ `520_dic_monitoring_through_resolution` |

## 5. 評価の範囲

| 規則 | 正準コード | ガード |
|---|---|---|
| clinosim が出す単位についての評価の生理範囲は、生成側の `physiologic_limits` を US の検査コード対応で LOINC に写したもの。`lab-plausibility-bounds.yaml` はそれ以外の単位表記(他社コホート用)だけを足す。 | `eval/axes/clinical.py::_lab_bounds_from_yaml`, `observation/reference_data/lab_constants.yaml` | `tests/unit/test_lab_bounds_panels_2332.py` |

## 6. 未対応

| 未対応 | 場所 |
|---|---|
| スタチンとエゼチミブの LDL 効果は初日から全量で効く。完全な効果までの 4〜6 週は模していない(変更後のパネルは 4 週以上後に採る)。 | `physiology/statin_response.py` |
