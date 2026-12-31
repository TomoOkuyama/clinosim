# output — 中間形式と形式アダプタ

## 目的
ナラティブ層を分離できる 3 段構成の出力。

1. **段階 1 (simulator から構造 CIF)**: シミュレーションが構造データ (検査・バイタル・オーダー・時刻・スタッフの割り当て・生理状態) をすべて CIF に書く (`cif_writer.write_cif`)。文書は本文なしのスタブとして書く。
2. **段階 2 (構造 CIF からナラティブ層)**: ナラティブの処理が構造 CIF を読み、臨床の文 (H&P・経過記録・退院サマリーなど) を `narratives/<version>/` の別の層として書く。`clinosim simulate` は段階 1 の後にテンプレート処理を実行する。`clinosim narrate` は、シミュレーションをやり直さずに、既存の CIF に対してそれを再度、または LLM の処理として実行する。
3. **段階 3 (CIF から対象の形式)**: 形式アダプタが CIF (構造層と 1 つのナラティブ版を統合したもの) を読み、対象の形式 (`csv`、`fhir-r4`) を書く。

主な性質:
- 構造データは一度だけ生成し、その後は変わらない。
- ナラティブは、別の生成器や LLM で何度でも再生成でき、共存する新しい版になる。
- 形式変換は CIF を読むだけで、シミュレーションは実行しない。

## 入力
- 段階 1: simulator が組み立てるメモリ上の `CIFDataset` (`clinosim/types/output.py`: `metadata`・`patients`・`hospital_roster`・`hospital_config`)
- 段階 2: ディスク上の構造 CIF と生成器の設定 (`clinosim narrate`。`document/narrative/passes.py` と `llm_service` を参照)
- 段階 3: ディスク上の CIF、国、ナラティブの版 (`OutputContext`)

## 出力
- 段階 1: `metadata.json`、`hospital.json` (名簿または運営設定があるときだけ)、レコードごとの `structural/patients/<最初の encounter_id>.json` (1 人の患者の 1 つの encounter エピソード)。`documents[].narrative` は `None`。`write_cohort_summary(cif_dir)` (`cohort_summary.py`) は simulate・enumerate・test-disease・test-encounter の各コマンドが `write_cif` の後に呼び、`cif/` の隣に `summary/cohort-summary.json` を書き、`metadata.json` の `cohort_summary` を設定する。
- 段階 2: `narratives/<version>/manifest.json` (`NarrativeVersionManifest`: 生成器・件数・言語・コスト報告・`--patient-filter` の正規表現・`partial` フラグ)、`narratives/<version>/documents/<encounter_id>/<document_id>.json`、`narratives/current_version.txt` のポインタ。
- 段階 3: CSV の表 (`csv/`) または FHIR R4 Bulk Data NDJSON (`fhir_r4/`)。FHIR アダプタは使用コードのカタログ `catalog/codes-used.ndjson` を `fhir_r4/` の隣 (中ではない) に書き、そのパスを `cif/metadata.json` の `used_codes_catalog` に記録する。

ファイルの構成とレコードのフィールドは [`docs/reference/output-formats.md`](../../../docs/reference/output-formats.md) にある。

## 依存
- 段階 1: `simulator` (`CIFDataset` を組み立てる)
- 段階 2: `document` (ナラティブの処理) と `llm_service` (LLM プロバイダ)
- 段階 3: コード参照のための `clinosim.codes` と `clinosim.locale`、および CIF のファイルだけ (アダプタは simulator を import しない)

---

## 実装

### モジュールの構成

パッケージの木ではなく平らな構成: `cif_writer.py`・`cif_reader.py`・`adapter.py` (レジストリ)・`adapters_builtin.py` (`CsvAdapter`、`FhirR4Adapter`)・`csv_adapter.py`・`cohort_summary.py`・`hospital_course_extractor.py`、および `fhir_r4/` サブパッケージ ([`README.ja.md`](README.ja.md) を参照)。

### 段階 1: CIF writer

`write_cif(dataset: CIFDataset, output_dir, patients=None)` は JSON だけを書く。`patients` を指定すると、その患者のレコードファイルだけを書く (再開した実行)。`metadata.json` は `total_patients` (重複のない患者数) と `total_records` (レコードファイル数) を持つ。レコードは `CIFPatientRecord` を、simulator の内部の管理情報を除いて (`cif_record_dict`) `asdict` したもので、患者の `current_medications` はレコードの encounter が始まったときの薬剤である。`longitudinal_history` はレコードの受診の年で終わる (Issue #5171)。`population_summary.json` も `validation_report.json` もない。`clinosim validate` は、生成し直した cohort に対してデータ品質の検査を実行する。

MessagePack と Parquet のシリアライズは設計されたが実装されていない。

### 段階 2: ナラティブ層

`document/narrative/passes.py` の `NarrativePass` のサブクラスが層を書く。`TemplateNarrativePass` (決定的) と `LLMNarrativePass`。版 ID の既定はプロバイダ名 (`template`・`bedrock` など。`--version-id` で上書き)。`current_version.txt` は有効な版を指し、`clinosim narrate` は既定でテンプレートのプロバイダのときは更新し、LLM のプロバイダでは更新せず、`--patient-filter` つきの実行では更新しない (明示した `--set-current` / `--no-set-current` が優先)。フィルターつきの実行を空でない版へ書くのは、`--merge-into-version` を付けない限り拒否する。構造とナラティブの区別: 数値のレコード (検査・バイタル・オーダーとその時刻・スタッフの割り当て・診断コードと確率・生理状態・encounter の構造) は構造で、変わらない。文書の文 (H&P・経過記録・退院サマリー・看護記録・コンサルト記録・手術記録) はナラティブで、版ごとに再生成する。生成そのものは `document/narrative/` と `llm_service` で定める。

### CIFReader

`CIFReader(cif_dir, narrative_version="current", patients=None).iter_patients()` は構造レコードを生の dict で返し、各文書のナラティブをそのスタブに統合する (対応するスタブのないナラティブのファイルは警告して捨てる)。`"current"` はポインタのファイルを解決し、`template` に戻る。明示した版、またはポインタが指す版が存在しなければ `FileNotFoundError`。ポインタも `template` ディレクトリもないときは、警告して構造のみで動く (スタブは `narrative=None` のまま)。`resolve_current_narrative_dir(cif_dir)` は共有のポインタ解決関数 (例外は出さない)。

### 段階 3: 形式アダプタ

アダプタは `OutputAdapter` Protocol のオブジェクト (`format_id`・`description`・`subdir` の属性と `convert(cif_dir, out_dir, ctx: OutputContext)`) で、`register_output_adapter` で登録する。`get_adapter(format_id)` と `available_formats()` がレジストリを読み、組み込みの 2 つのアダプタは初回の使用時に登録される。`OutputContext` は `country` (既定 `"US"`)、`narrative_version` (既定 `"current"`)、`options` (組み込みのアダプタは使わない) を持つ。組み込みの形式 ID は `csv` (出力サブディレクトリ `csv/`) と `fhir-r4` (`fhir_r4/`、Bulk Data NDJSON、リソース種別ごとに 1 ファイル)。`clinosim simulate --format` と `clinosim export-fhir` が `convert` を呼ぶ。CSV アダプタは `patients`・`encounters`・`diagnoses`・`lab_results`・`vital_signs`・`orders`・`medication_administrations`・`procedures`・`rehab_sessions`・`intake_output`・`adl_assessments`・`nursing_risk`・`prescriptions`・`microbiology`・`immunizations`・`family_history`・`code_status`・`care_level` を `.csv` として書き、ナラティブの文は書き出さない。どの行にも `record_id` 列があり、その行の元になった CIF レコードのキー (`cif/structural/patients/<record_id>.json` のファイル名) が入る。位置は `patient_id` の直後 (表に `patient_id` がなければ先頭)。再開の差分は、この列で行を置き換えるレコードを指定する。

HL7 v2・SQL などのアダプタは設計されたが実装されていない。第三者は `register_output_adapter` で登録できる。

### コードの対応づけ

出力側のコード対応づけ機構はない。アダプタは `clinosim.codes` とロケールごとの `clinosim/locale/<cc>/code_mapping_*.yaml` を通してコードを引く。規則は [`docs/design-guides/code-mapping-and-localization-spec.md`](../../../docs/design-guides/code-mapping-and-localization-spec.md) にある。同じ CIF は、`export-fhir` に別の `--country` を渡せば、どちらの国のコード体系でも出力できる。

### 使用コードのカタログ

`fhir_r4/lib/used_codes.py` (`UsedCodesCatalog`) は、writer が出力する各リソースから `catalog/codes-used.ndjson` を作る。`clinosim catalog-codes --country US|JP` (`simulator/cli_catalog_codes.py`、`fhir_r4/release_catalog.py`) は、ある版が出力しうるすべてのコードの、版ごとの対応物を書く。行の形式は `fhir_r4/README.md` (「Used-codes catalog」) と `docs/reference/output-formats.md` で定める。

#### CIF スキーマの版

`cif/metadata.json` は整数の `cif_schema_version` を持つ (現在 `4`。定数 `clinosim.types.output.CIF_SCHEMA_VERSION`、`CIFMetadata.cif_schema_version` の既定値)。CIF ファイルがどの形のレコードを持つかを示し、読み手が理解できるデータセットとそうでないものを見分けられるようにする。

- `clinosim_version` や、ナラティブの `manifest.json` とは独立している。形が変わらない限りリリースでは変えず、形は 2 つのリリースの間で変わりうる。
- 前の版向けに書かれた読み手がファイルを読み違えるようになる変更 (フィールドの削除・改名・意味の変更) を入れるプルリクエストで、1 上げる。読み手が無視する、任意の追加フィールドでは上げない。キー集合の変更は CIF のドリフト (MINOR 級。`CHANGELOG.md` のバージョン方針を参照) であり、版の番号はその機械可読な部分である。
- キーのないデータセット (キーができる前に書かれたもの) は従来どおり読む。`cif/metadata.json` を読むものはすべて `dict.get` を使い、ファイルやキーがなければ不明として扱う。
- `CIFMetadata` と `CIFPatientRecord` のトップレベルのフィールド集合は、版ごとに `tests/unit/output/cif_shape_table_4596.yaml` に記録している。ガード `test_cif_schema_shape_4596.py` は、フィールドを追加・削除・改名するプルリクエストを、その表を更新する (上の規則が求めるなら版も上げる) まで失敗させる。


版の履歴:

- `1`: 最初に記録した形。
- `2`: 時間のフィールドを命名仕様に合わせた (日付は `_date`、日時は `_datetime`、期間の両端は `_start` / `_end`)。`CIFMetadata.generation_timestamp` → `generation_datetime`、`Encounter.last_known_well` → `last_known_well_datetime`、`PrescriptionRecord.issue_date` → `issue_datetime`、`RehabSession.session_date` → `session_datetime`、`TriageData.triage_time` → `triage_datetime`、`Order.administer_from` / `administer_until` → `administration_start` / `administration_end`、`InsuranceEnrollment.valid_from` / `valid_to` → `validity_start` / `validity_end`、`IdentityTimeline.card_acquired_on` / `insurance_linked_on` → `card_acquisition_date` / `insurance_link_date`、`HeldMedication.held_on` / `ended_on` / `admitted_on` → `hold_date` / `hold_end_date` / `admission_date`、`DischargeState.discharge_on` → `discharge_date`、`OutpatientVisitLedger.lipid_panel_on` / `statin_changed_on` / `lipid_add_on_on` → `lipid_panel_date` / `statin_change_date` / `lipid_add_on_date`、`PersonRecord.enrolled_from` → `enrollment_start`。リハビリテーション実施の CSV 列 `session_date` は `session_datetime` になる。
- `3`: バイタルサインの組と生理状態の時刻。`vital_signs[].timestamp` → `recorded_datetime` (`vital_signs.csv` の列も同じ)、`physiological_states[].timestamp` → `state_datetime`。変更なし: 安全確認の記録 (safety-skip log) と新生児の系列 (Apgar・ビリルビン・パルスオキシメータ検査) の `timestamp`。
- `4`: 残っていた単位の名前と、家族の性別。`hospital.json` の `delay_limits.<resource>.max_delay_min` → `max_delay_minutes`、`orders[].renal_crcl_ml_min` → `renal_crcl_ml_per_minute`、`physiological_states[].respiratory_fraction` → `respiratory_share`。`family_history[].sex` の値は `male` / `female` から、患者の `sex` と同じコードの `M` / `F` になった (`family_history.csv` の `sex` 列も同じ)。

## 設計メモ
- CIF はシミュレーションの成果物で、形式のファイルは変換の成果物である。この分離は根本的なもので、アダプタはシミュレーションのモジュールを import しない。
- 隠れた状態 (`physiological_states`、condition event の ground truth) は検証とデバッグのために CIF に保持し、臨床の形式には出力しない。
- 未実装: CIF の圧縮、非常に大きな cohort のための CIF のストリーミング書き込み、Parquet スキーマ、アダプタとしての CIF から CIF への変換 (匿名化・部分抽出)。
