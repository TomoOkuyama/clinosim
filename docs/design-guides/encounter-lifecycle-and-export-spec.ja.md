# 受診のライフサイクル・スナップショット・出力 — 仕様

位置づけ: **規範**。受診を作る/終える・死亡を記録する・スナップショット(`--end`)で何を見せるかを決める・FHIR リソースを仕上げる変更は、すべて本書に従う。従えない変更は、同じ PR で理由とともに本書を改訂する。

英語版: [`encounter-lifecycle-and-export-spec.md`](encounter-lifecycle-and-export-spec.md)。

関連仕様: 出力時の薬剤・検査の状態([`medication-lifecycle-spec.ja.md`](medication-lifecycle-spec.ja.md) §6、[`lab-orders-and-results-spec.ja.md`](lab-orders-and-results-spec.ja.md) §4)、フェーズの乱数ストリーム([`determinism-and-rng-spec.ja.md`](determinism-and-rng-spec.ja.md) §3)、AD-32 のスナップショット原則([`implementation-rules.ja.md`](implementation-rules.ja.md) §2)。

## 1. 原則

1. **受診の開き方・閉じ方は一つ。** どの受診種別も同じ補助関数でオーダーを結び付け、経路の項目を設定し、診断を作る。救急・外来・入院・分娩が同じ形になる。
2. **時間の流れは一つ。** シミュレーションは一つの月次前進ループで進み、各人の死亡は高々一つ(最も早いもの)。
3. **スナップショットは出力時に当てる。** CIF は起きたことを格納する。スナップショット日に何が見えるか(入院継続中、日付より後の記録の除外、まだ有効な保険・処方)は FHIR を書く時に計算するので、一つの CIF をどのスナップショットでも出力できる。
4. **リソースの仕上げは一つの経路。** 施設バンドルと各患者バンドルのあらゆる FHIR リソースは、同じ順序の仕上げ処理(プロファイル、表示の除去、識別子、付随する検体)を通る。あらゆる Condition は一つの骨組みから始まる。
5. **規則には必ずガードがある。** 各規則はそれを強制するテストを示す。テストの無い規則は §7 に挙げる。

## 2. 受診

| 規則 | 正準コード | ガード |
|---|---|---|
| どの受診シミュレータ(救急・入院・外来・周産期・不明疾患)も、`ClinicalDiagnosis` を `encounter_diagnosis` で作り、受診の無いオーダーを `attach_orders` で結び付ける。種別で経路が決まる受診(救急・外来・周産期)は、入院経路・転帰・優先度・入退院担当医を `finalize_encounter` で設定する。入院(入院・不明疾患)は、入院経路と退院判断からそれらを導く。 | `simulator/encounter_setup.py`(`attach_orders`, `finalize_encounter`, `encounter_diagnosis`) | `tests/unit/test_encounter_setup.py`, `tests/unit/test_encounter_export_spec_guards.py`(`…builds_its_diagnosis_through_encounter_setup`, `…links_its_orders_through_encounter_setup`, `…clinical_diagnosis_is_constructed_only_in_encounter_setup`) |
| 受診中に行う処置は、その受診の期間内に収める。外来受診は最後の処置が終わるまで続く(`extend_visit_to_procedures`)。入院は処置を入院から退院までの間に収め、救急受診は処置を受診自体の流れに沿って置いたうえで(到着時の処置はトリアージのバイタルと同時、静脈路は最初の静注薬オーダーより前、骨折の処置は画像の読影後)滞在内に収める(`fit_procedures_in_stay`)。 | `simulator/encounter_setup.py`(`extend_visit_to_procedures`, `fit_procedures_in_stay`), `simulator/ed_procedures.py::time_ed_procedures` | `tests/unit/simulator/test_procedures_in_encounter_2863.py` |
| オーダーは、その受診の開始より前の日時にしない(救急経由の入院では救急の到着時刻)。基準時刻に正規乱数のオフセットを足して決める配置時刻は、抽選の後で期間の始点に留めるので、乱数列は変わらない。`encounter.timing.place_in_window` が生成時にこれを守り、救急の検査・画像・治療オーダーと入院時のワークアップオーダーで使う (Issue #3957)。 | `modules/encounter/timing.py::place_in_window` | `tests/unit/test_orders_not_before_encounter_start_3957.py` |
| シミュレーションは一つのループで月ごとに進む: 年の境目(人口の前進、医療カレンダー)、月次のライフイベント、救急枠 (入院中に当たる枠は、後ろに回さず捨てる)、その月に積まれた事象の日付順の実行。 | `simulator/phases/_forward_loop.py`、`simulator/phases/_ed_slot.py::dispatch_ed_slot` | `tests/unit/simulator/test_forward_loop_2169.py`, `tests/unit/simulator/test_ed_slot_inpatient_gate_3393.py` |
| 死亡時刻より後の日時のオーダーは作らない。死亡時刻は最後の入院日の翌日の真夜中で、入院日は入室時刻から 24 時間進むため、夕方入院では死亡日の治療エスカレーション・アーキタイプ追加検査・薬剤変更のオーダーが死亡より後になる。検査・結果・投与は従来から切り、それ以外の全オーダーを `drop_orders_after_death` がその日の抽選の後に切る(Issue #4039)。 | `modules/clinical_course/terminal_course.py::drop_orders_after_death`, `simulator/daily_loop.py::_drop_orders_after_death` | `tests/unit/simulator/test_no_order_after_death_4039.py` |
| 死亡は一つのメソッドで一度だけ記録し、最も早いものを採る(後日の事前抽選の地域死亡は、それより早い院内死亡で置き換える)。 死亡した入院・救急の記録で code status がフルコードの階層のものには、死亡時刻に終わる CPR の処置を 1 件と、その間に投与したエピネフリンを加える (POST_RECORDS の enricher、順序 55、`code_status` の後)。蘇生を行わない記録には加えない (Issue #3483)。 | `types/population.py::PersonRecord.record_death`、`modules/resuscitation/enricher.py::enrich_resuscitation` | `tests/unit/test_death_record_2166.py`, `tests/unit/modules/resuscitation/test_resuscitation_3483.py` |
| 入院日の終わりに退院判定を一度だけ行う。早期退院(初回退院可能日以降、状態に基づく退院を行うプロトコルのみ)には、退院を妨げる名前付きの退院基準が一つもなく、状態に基づく判定を満たすことが必要である。入院期間の上限では、判定自身の状態チェック(自律神経症状が帰宅に安全でない間、最大入院日数まで)またはいずれかの基準が引き留める間、1 日延長する。基準は `DISCHARGE_CRITERIA` で、理由ごとに 1 項目、各関数は担当モジュールにある: 人工呼吸または NIV(退院を妨げ、上限なく引き留める)、昇圧薬・強心薬(退院を妨げ、最大入院日数 + `max_extension_days` まで引き留める)、コントロール不良の心室レート(退院を妨げ、最大入院日数まで引き留める)、回復しない AKI・発熱・代謝異常・直近の透析(退院を妨げ、抽選した入院日数 + 発熱または腎の上限まで引き留める)。基準はループが渡す値(`DischargeInputs`)だけを読み、状態を変えず、乱数を引かない。リストは順に評価し、上限の読み取りで fired counter を数える所見の基準を最後に置く。新しい理由はループの分岐ではなく新しい項目として加える (Issue #4142)。 | `clinical_course/discharge_criteria.py`(`DISCHARGE_CRITERIA`、`DischargeCriterion`、`DischargeInputs`)、`critical_care/discharge_holds.py`、`observation/ventricular_rate.py`、`renal/aki_response.py`。適用は `simulator/daily_loop.py::_run_daily_loop`、判定は `simulator/discharge_gate.py`(`_check_discharge_ready`、`extend_stay_for_symptoms`) | `tests/unit/simulator/test_discharge_decision_characterization.py`、`tests/unit/simulator/test_discharge_criteria_list_4142.py`、`tests/unit/modules/clinical_course/test_discharge_criteria_4142.py` |

## 3. 出力時のスナップショット

| 規則 | 正準コード | ガード |
|---|---|---|
| スナップショットをまたぐ入院は入院継続中として出す(`period.end` なし、転帰なし)。スナップショットより後の日付の記録は暦日で除外し、スナップショット当日は残す。 | `fhir_r4/builder.py`(`_reconcile_encounters_at_snapshot` の後に `_drop_entries_after_snapshot`) | `tests/unit/output/test_fhir_after_snapshot_filter.py`, `tests/unit/output/test_fhir_encounter_hospitalization_941.py` |
| スナップショット時点で入院継続中の滞在は、CIF にスナップショット日より後の日付の記録を持たない。滞在は予定された終わりまで生成し、スナップショットの区間で検査・バイタル・オーダー・投与・評価を切り、`cut_open_stay_at_snapshot` が処置(スナップショット時点で実施中のものはそこで終える)・リハビリセッション・水分出納記録を切り、文書エンリッチャーはスナップショット日より後に作成される文書・臨床印象を書かない(その日より後に終わる勤務帯の記録はまだ書かれていない)。生理状態は潜在的な正解であり切らない(Issue #4038)。 | `simulator/encounter_setup.py::cut_open_stay_at_snapshot`, `modules/document/engine.py::_through_snapshot` | `tests/unit/simulator/test_open_stay_nothing_after_snapshot_4038.py`, `tests/unit/modules/document/test_engine_open_stay_snapshot_4038.py` |
| 保険の状態は期間とスナップショットから導く。 | `fhir_r4/demographics/patient.py::_derive_coverage_status` | `tests/unit/test_fhir_coverage.py`, `tests/unit/output/test_fhir_coverage_after_death_1278.py` |
| 退院処方の状態は、バンドル作成の前にその患者の全記録にわたって計算する。 | `order/prescription_supersede.py::prescription_closures` | 薬剤の仕様を参照 |

## 4. FHIR の仕上げ

| 規則 | 正準コード | ガード |
|---|---|---|
| 施設バンドルと各患者バンドルのあらゆるリソースは、一つの関数が決まった順序で仕上げる: JP Core / JP-CLINS または US Core のプロファイル、JP の Observation カテゴリ、英語のみの体系での表示の除去、eCS の用法項目、Observation の識別子、参照範囲の拡張の除去、付随する Specimen …。これらの処理を builder の他の場所から呼ばない。 | `fhir_r4/builder.py::_finalize_resource` | `tests/unit/test_encounter_export_spec_guards.py::test_finishing_passes_run_only_in_finalize_resource` |
| あらゆる Condition リソースは一つの骨組みから始まる: 識別子、JP 出力では JP Core プロファイルと JP eCS の診断種別、状態、カテゴリ、コード、対象者。 | `fhir_r4/conditions/conditions.py::_condition_skeleton` | `tests/unit/test_encounter_export_spec_guards.py::test_condition_resources_start_from_the_skeleton` |
| バイタルサインの Observation は参照する Encounter の内側にある: セットの項目別の時刻オフセット(体温 +30 秒、呼吸数 +60 秒、SpO2 +5 秒)は、Observation をその Encounter の終了(ED bridge では ED 期間の終了、それ以外では退院時刻)より後へ動かさず、セット自身の時刻より前にも動かさない (Issue #3959)。 | `fhir_r4/labs/observations.py::_shifted_vital_time`, `fhir_r4/lib/ed_reattribution.py::vital_sign_encounter_end` | `tests/unit/output/test_fhir_vitals_inside_short_visit_3959.py` |

## 5. コホートの読み取り

| 規則 | 正準コード | ガード |
|---|---|---|
| 評価と監査は、出力済みコホートを一つの NDJSON リーダーで読む。 | `audit/types.py::Cohort` | `tests/unit/test_audit_cohort_reader_2518.py` |

## 6. レコード不変条件

生成したコホートのすべてのレコードで成り立つべき規則は、`tests/invariants/` のレコード不変条件が検査する (Issue #3983)。構造 CIF の JSON に対する純粋関数で (シミュレータのオブジェクトは使わない)、系統ごとに 1 モジュール、規則 id で `tests/invariants/registry.py` に登録する。`python -m tests.invariants` は `tests/refactor_corpus/` の強制シナリオコーパスと US・JP のコホート (seed 42、人口 200、2025-07-01〜2026-06-30) を生成し、ソースと規則ごとの違反数を縮小専用のベースライン `tests/invariants/baseline.json` と比べる (`tests/unit/ratchet_baseline.py` のラチェット形式: 増えれば失敗、減れば通過、`--write` で保存値を下げる)。夜間ジョブで実行し、手組みレコードでの検査関数の単体テストは単体テストスイートで実行する。すべての患者で成り立つべき規則を追加する領域は、`tests/invariants/` の自分のモジュールに検査を書き、`register_invariant` で登録して `tests/invariants/__init__.py` で import する。新しい規則は現在の件数でベースラインに入る。

| 規則 | 正準コード | ガード |
|---|---|---|
| 受診の時刻付き項目はすべて受診の窓 `[開始, 終了]` の内側にある: オーダー、検査結果、投与、バイタルサイン、文書、処置、培養の検体と報告、画像検査と読影報告、リハビリテーション。ED 経由の入院の窓は ED 期間 (`入院 - admitted_ed_stay()`) から始まる。死亡で終わる受診は死亡時刻で終わる。スナップショット時点で継続中の受診はスナップショット日の終わりで終わる (AD-32。それより後の CIF 項目は `window.after_snapshot` として数え、FHIR 出力では落とす)。受診を持たない項目は、その時刻を含むレコード内の受診に、無ければ最初の受診に属する。開始より前には何も無い。終了の後には許容表の種別だけが、その上限までの範囲で続いてよい。 | `tests/invariants/cif.py::RecordView`、`tests/invariants/temporal.py`。表 `modules/encounter/reference_data/rules/temporal_allowances.yaml` (`modules/encounter/temporal_allowances.py::load_temporal_allowances`) | `tests/unit/invariants/test_record_invariants_3983.py`、`tests/invariants/test_cohort_invariants.py` |
| 検査結果はオーダーより前の時刻にならない (オーダー時刻が採取時刻)。培養は検体採取より前に報告されない。画像検査はオーダーより前に始まらず、開始より前に読影されない。 | `tests/invariants/temporal.py::sequence_violations` | 同上 |
| 患者の死亡より後の時刻付き項目は無い。許容は適用しない。 | `tests/invariants/temporal.py::death_violations` | 同上 |
| 1 レコード内の薬剤と検査の規則 (オーダー前・オーダー終了後・同じ薬の中止マーカー後の投与が無い。1 つの薬で走るオーダーは 1 つ。1 回の採血で 1 項目は 1 回) も同じ方法で検査する。規則は薬剤ライフサイクル仕様 §4-§5 と検査仕様 §4 に書かれている。 | `tests/invariants/medication.py`、`tests/invariants/labs.py` | 同上 |
| この節の規則はすべて、同じ出力の FHIR エクスポートにも適用する (ソース `fhir_<source>`、Issue #4043)。`tests/invariants/fhir.py` が FHIR NDJSON から Patient ごとに 1 件のレコードの形を、FHIR が記述している内容だけから組み立てる。Encounter はそれぞれ自身の `period` が窓になる (ED 経由の入院の ED ブリッジ Encounter と入院 Encounter は 2 つの窓で、ED 期間は足さない)。リソースは参照する Encounter に属する (MedicationAdministration は `context`、検査結果と読影報告はそれ自身の参照)。依頼 (ServiceRequest と MedicationRequest) の時刻は `authoredOn`、記述された終了は用法の `boundsPeriod.end`、無ければ `dispenseRequest.validityPeriod.end`。id は `urn:clinosim:identifier:*-key` の識別子が持つ構造キーなので、FHIR の違反は対応する CIF の項目を名指す。CIF に無く FHIR にだけある違反は出力層の欠陥である。パネルの所属と 1 回限りの投与は FHIR が記述する内容から読む (結果のコードが 2 種類以上のレポートがパネル、`timing.repeat.count` が 1 なら 1 回限りの投与)。 | `tests/invariants/fhir.py::records_from_resources`、`tests/invariants/run.py` (`FHIR_SOURCES`) | `tests/unit/invariants/test_fhir_record_invariants_4043.py`、`tests/invariants/test_cohort_invariants.py` |
| 検査と培養のレポートは、基づく依頼より前に採取されない (DiagnosticReport より先に ServiceRequest。画像の報告は検査の開始で時刻を決め、上の規則で検査する)。結果のいずれかより前に発行されない。検体採取より前に効力を持つ結果を含まない。自身の Encounter の結果と依頼だけを含む。レポートは FHIR では DiagnosticReport、CIF では検査結果がそれぞれ 1 件のレポートで、画像検査と培養もそれぞれ 1 件 (`RecordView.reports`) なので、規則は両方の層に適用する (Issue #4043)。 | `tests/invariants/reports.py`、`tests/invariants/cif.py::RecordView.reports` | 同上 |
| 画像の読影報告の時刻は、両方の層で、画像エンリッチャが検査の報告に格納する時刻 (`extensions.imaging[].report.issued_datetime`。検査開始 + モダリティの読影時間、Issue #2999) である。CIF のビューはこのフィールドを読み、FHIR アダプタは検査を名指す DiagnosticReport の `issued` を同じフィールドに書く。画像検査報告書の Composition (LOINC `18748-4`、同じ時刻の日付) は文書種別 `imaging_report` の文書とする (Issue #4068)。 | `tests/invariants/cif.py::imaging_report_time`、`tests/invariants/fhir.py::records_from_resources` | `tests/unit/invariants/test_imaging_report_time_4068.py` |
| 検査結果は検体を採取した Encounter に記録する: ED 経由の入院で ED 期間に採取した検体は、検査室が患者の病棟移動後に報告した場合も、オーダー、検体、Observation、DiagnosticReport を ED ブリッジ Encounter に置く。救急の Encounter (ED ブリッジを含む) の終了後に発行された検査結果は 2 時間まで許容する。上限は病院設定の通常検査のターンアラウンド上限 (`delay_limits.lab.max_delay_min.routine`、120 分) で、それより後は違反である。受診種別が重ならなければ、1 つの項目種別に複数の許容項目を置ける (Issue #4067)。 | `fhir_r4/lib/ed_reattribution.py::attributed_encounter_id` (採取時刻)。表 `modules/encounter/reference_data/rules/temporal_allowances.yaml` (`modules/encounter/temporal_allowances.py::ItemClassAllowances`) | `tests/unit/invariants/test_ed_lab_result_allowance_4067.py`、`tests/unit/modules/encounter/test_temporal_allowances_3983.py` |
| ED 経由の入院の ED 期間は 1 か所で導出する: `triage.engine.ed_phase_window(admission)` が `(admission - admitted_ed_stay(), admission)` を、`ed_arrival(admission)` がその開始を返す。ED 到着や ED 期間が要る箇所はこれを呼び、比較の向きは各箇所のまま残す (ED ブリッジ Encounter への振り分けは右端を含まない `[start, end)`、他の箇所は 2 つの時刻を期間の端として使う)。モジュラーフックの設計の受診窓の作業で 1 つの規約に決める。`admitted_ed_stay()` を呼ぶのは `triage/engine.py` と後続 Issue の対象ファイルだけ (Issue #4137)。 | `modules/triage/engine.py::ed_phase_window` / `ed_arrival` | `tests/unit/modules/triage/test_ed_phase_window_4137.py` |
| 手計算で ED 期間を導出していた残り 3 箇所は上の行のヘルパを呼ぶ (Issue #4144): `simulator/inpatient.py` の ED 経由の脳卒中入院の最終健常確認時刻の起点と ED ワークアップオーダー期間 (`ed_period`、2 つの時刻は閉じたまま、後段で丸め込むだけ)、および `ed_note.py` の ED 記録の期間の開始 (`_ed_window`、終わりは記載時刻)。したがって `admitted_ed_stay()` を呼ぶのは `triage/engine.py` だけになる。 | `modules/triage/engine.py::ed_phase_window` / `ed_arrival` | `tests/unit/modules/triage/test_ed_phase_window_4137.py` |
| ED 経由の入院の合成 ED Encounter の id `{入院の encounter id}-ED` は 1 か所で作る: `triage.engine.ed_bridge_encounter_id(inpatient_encounter_id)`。FHIR ブリッジの付け替え (`ed_reattribution.py`) と document engine がこれを呼び、`clinosim/` 配下のほかのファイルはこの id の `-ED` 接尾辞を書かない (`COND-...-ED` の Condition id は別の id。Issue #4196)。 | `modules/triage/engine.py::ed_bridge_encounter_id` | `tests/unit/modules/triage/test_ed_bridge_encounter_id_4196.py` |
| ED の振り分けが判断に使うレコードの FHIR encounter 情報 (ED 経由入院の入院 encounter、その bridge encounter、ED 窓) は、どの builder よりも前にレコードごとに 1 回 `BundleContext.encounter_attribution` 上の `EncounterAttribution` に計算する。`encounter_for(resource_type, clinical_time, doc_type)` は、主 encounter に付けられたリソースに付け替え walker が最終的に残す encounter id を返す。walker はこれを読み (context にキャッシュ属性を持たない)、付け替えるたびに数える (`fhir.ed_reattribution.by_doc_type`、`fhir.ed_reattribution.by_time`)。これにより builder が `encounter_for` を使うようにする後続の変更で、walker を削除する前に発火 0 回を示せる (Issue #4192)。 | `fhir_r4/lib/ed_reattribution.py` (`EncounterAttribution`, `encounter_attribution`)、`fhir_r4/builder.py::_build_bundle` | `tests/unit/output/test_encounter_attribution_4192.py` |
| 検査の Observation と DiagnosticReport、微生物の Observation とレポート、血液型の Observation とレポート、ImagingStudy、画像の DiagnosticReport と画像検査報告書 Composition、MedicationAdministration、Procedure (CIF の処置と処置オーダー)、ED 記録 / トリアージ記録の Composition と DocumentReference の builder は、自身が出力する臨床時刻 (walker と同じ優先順: 採取 / effective 時刻、検査の開始、投与時刻、処置の開始) を渡して `attributed_encounter_id(attribution, encounter_id, resource_type, clinical_time, doc_type)` で encounter を自ら設定する。付け替え walker はこれらを書き換えず、文書の walker (`reattribute_encounter_to_ed_bridge`。document engine が両方の ED 記録を CIF で bridge に書くため発火しなかった) は削除した。MedicationRequest と ServiceRequest は次の行による (Issue #4193)。 | `fhir_r4/lib/ed_reattribution.py::attributed_encounter_id` と上記の builder | `tests/unit/output/test_builder_encounter_attribution_4193.py` |
| 受診の時刻を持つ項目は 1 つのヘルパで期間の中に置く: `encounter.timing.place_in_window(when, window, policy="clamp")` と `EncounterWindow(start, end=None)` (`end` が None なら上限なし)。`clamp` は抽選の後で、始点より前の時刻を始点に、閉じた終点より後の時刻を終点に留め、動かした回数を fired counter `encounter.window.clamped` として数える。`simulator/encounter_setup.py` の `clamp_to_window` を同じ結果で置き換え、救急の検査・画像・治療オーダー、入院時のワークアップオーダー、併存疾患のオーダーで使う。実装する方針は `clamp` だけで、ほかの配置方針は最初の呼び出し元と一緒に加える。入院は `admit_source_encounter_id` を `triage.engine.ed_bridge_encounter_id` (上の行) で書くので、上の行のガードテストに例外は残らない (Issue #4202)。 | `modules/encounter/timing.py::place_in_window` | `tests/unit/modules/encounter/test_encounter_window_4202.py`、`tests/unit/modules/triage/test_ed_bridge_encounter_id_4196.py` |
| ED 経由入院の ED 期間のオーダー (`authoredOn` が ED 窓に入る MedicationRequest (オーダーと退院処方) と ServiceRequest (検査と画像)) は ED ブリッジ Encounter に置き、その入院の ED 医師 (`ed_physician_id`) を requester とする。requester を写す MedicationRequest の `recorder` と ServiceRequest の `performer` も ED 医師とする。requester の無いオーダーと、ED 医師の無い入院のオーダーは requester を変えない。オーダーの builder は `_finalize_resource` の前に `attributed_order(attribution, encounter_id, resource_type, clinical_time, requester_id)` で両方を設定するため、requester には他の Practitioner 参照と同じく Practitioner の `display` が付く (display 補完の後に付け替えていた時刻の walker では display が無かった)。バイタル・看護スコア・リハビリ実施の builder も `attributed_encounter_id` で振り分ける。出力後に encounter 参照を書き換える walker は無い: `reattribute_ed_phase_by_time` とそのカウンタ `fhir.ed_reattribution.by_time` は削除し、ED 経由入院のすべてのリソースは `EncounterAttribution.encounter_for` の返す encounter に置く (Issue #4234)。 | `fhir_r4/lib/ed_reattribution.py::attributed_order`、`fhir_r4/medications/medications.py::_build_medication_request`、`fhir_r4/labs/service_request.py::_build_sr_skeleton` | `tests/unit/output/test_ed_order_requester_4234.py`、`tests/unit/output/test_ed_phase_builders_4234.py`、`tests/unit/output/test_builder_encounter_attribution_4193.py` |

許容表 (`rules/temporal_allowances.yaml`) は `encounter/reference_data/` のサブディレクトリに置く。そのディレクトリ直下の `*.yaml` はすべて受診条件として読まれるため (`protocol.py::load_all_encounter_conditions`、`simulator/enumerate.py`、`modules/procedure/engine.py`)。各項目は、項目種別、終了後に続いてよい時間、任意で適用する受診種別、理由を持つ。`basis: modelling` は上限がシミュレータ自身の挙動であること (臨床の出典は読んでいない)、`basis: source` は出典が必須であることを示す。現在の項目 (いずれもモデル化上の許容):

| 項目種別 | 受診種別 | 上限 | 理由 |
|---|---|---|---|
| `lab_result` | 外来 | 2 時間 | 外来の検査は到着の 2 時間後に固定で結果が出る (`simulator/_outpatient_thresholds.py::OUTPATIENT_LAB_RESULT_OFFSET_HOURS`)。受診はそれより短いことが多い |
| `microbiology_report` | すべて | 72 時間 | 培養は採取の 2 日または 3 日後に報告される (`observation/microbiology.py`。HAI の培養は発症の 2 日後、`hai/enricher.py`) |
| `newborn_screening_result` (新生児マススクリーニング依頼の結果。record invariant は専用の項目種別として扱い、FHIR では依頼の `newborn-metabolic-screen-sr-key` identifier から判定する。`tests/invariants/fhir.py::_is_newborn_screen_request`) | すべて | 353 時間 | 濾紙血は出生入院中に採取され、検査機関が数日後に報告する。結果は出生 Encounter に紐づいたままである (検体はそこで採取され、結果を受ける診察はモデル化していない)。上限はモデル化した最長の所要日数、すなわち 14 日 (JP) + 報告時刻 17 時 (`newborn/reference_data/newborn_screening.yaml` の `metabolic_screen.result_turnaround`)。ガード: `tests/unit/invariants/test_newborn_screening_allowance_4069.py` |
| `imaging_report` | 外来、救急 | 48 時間 | 検査は開始から読影時間の後に報告される。読影時間はモダリティの `report_read_minutes` の一様分布で、最長はマンモグラフィの 2880 分 (`imaging/reference_data/modalities.yaml`、`imaging/engine.py::report_issued_datetime`)。短い受診の報告は受診の終了の後になる (Issue #4068) |
| `document.imaging_report` | 外来、救急 | 48 時間 | 画像検査報告書の Composition は検査の報告時刻の日付を持つ (`fhir_r4/documents/imaging_report.py`)。上限は `imaging_report` と同じ (Issue #4068) |
| `lab_result` | 救急 | 2 時間 | ED で採取した検体が、患者の病棟移動後に報告される。上限は `config/hospital_*.yaml` の通常検査のターンアラウンド上限 `delay_limits.lab.max_delay_min.routine` (120 分) (Issue #4067) |

## 7. 未対応

| 未対応 | 場所 |
|---|---|
| 入院・不明疾患の入院は経路の項目を自前のコードで設定し、共通の補助関数は無い。 | `simulator/inpatient.py`, `simulator/unknown_condition.py` |
