# データを使うときの手引き (ML・データサイエンス向け)

このページは、clinosim の出力で学習・評価・テストをする方向けです。どのフィールドが生成器の「隠れた真値」で、どれが病院に記録される「観測側のデータ」か、ラベルがどこで漏れるか、どう分割するか、「同じデータ」とは何か、時刻と ID の扱い、ファイルの読み込み方を説明します。データセット全体の説明は[データシート](datasheet.ja.md)、何に較正され何が検証されていないかは[検証と限界](validation-and-limitations.ja.md)にあります。

このページの数字はすべて、コミット `8d1595bef` で作った `us-100`、`jp-100`、`us-1000`、`jp-1000` のビルドで数えたもの、または文中でリンクしているコードとドキュメントから取ったものです。別のコミットを示している文の内容は、そのコミットで数えた、または確認したものです。数字はリリースのたびにリリースのコミットで数え直して確かめるので、別のバージョンでは違うことがあります。小さなプリセットは揺れが大きいので、数字に頼る前に、自分の環境のビルドで同じコマンドを実行して確かめてください。

## 正解データ (ground truth) と観測データ

clinosim のレコードは 2 つの層でできています。**隠れた真値**は生成器がサンプリング・シミュレートしたもの、**観測側のレコード**は、シミュレートされた医療者がその真値に対して動いた結果として病院情報システムに残るものです。

| 層 | 場所 | フィールド |
|---|---|---|
| 隠れた真値 | CIF のみ | `condition_event` (`condition_type`、`ground_truth_diseases`、`symptom_pattern`、`state_impacts`、`presenting_symptoms`)、`physiological_states` (入院中の隠れた生理状態の時系列)、`clinical_diagnosis.diagnosis_correct` / `missed_diagnoses` / `overcalled_diagnoses`、患者の `physiological_profile`、各慢性疾患の `severity_score` |
| 観測側のレコード | CIF と FHIR | `lab_results`、`vital_signs`、`orders`、`procedures`、`documents`、`medication_administrations`、`clinical_diagnosis` の診断コード (`admission_diagnosis_code`、`discharge_diagnosis_code`、`working_diagnoses`)、およびすべての FHIR リソース |

隠れたフィールドは検証とデバッグのために CIF (`cif/structural/patients/*.json`) に書かれます。FHIR には出力されません。`us-1000` のビルドでは、`inflammation_level`、`ground_truth`、`diagnosis_correct`、`severity_score`、`immune_reactivity` のどれも `fhir_r4/*.ndjson` に現れませんでした。型の定義は `clinosim/types/clinical.py` (`ConditionEvent`、`ClinicalDiagnosis`) と `clinosim/types/output.py` (`CIFPatientRecord`。コメントが `physiological_states` を「臨床形式には出力されない」隠れた状態と明記) にあります。

真値をラベルに使う前に、次の 3 点を知っておいてください。

- `ground_truth_diseases` は、病気ではない受診では空です。`us-1000` のビルドでは 1,772 件中 74 件で、ほぼすべてが予防接種の受診 (`condition_type` は `vaccination_visit`)、ほかに原因不明の症状 (`unknown`) が 1 件あります。それ以外の中身は受診の種類で異なります。入院と救急では疾患プロトコル名 (`sepsis`、`urinary_tract_infection`、`viral_gastroenteritis`)、外来では ICD コード (経過観察している慢性疾患。例: `I10`、健診なら `Z00.00`) です。1 回の入院で複数入ることがあります (`condition_type` が `mixed`)。使う前に自分のラベル体系に対応づけ、`condition_type` も確認してください (`us-1000` のビルドでは `known_disease`、`mixed`、`ed_visit`、`chronic_followup`、`post_discharge_followup`、`vaccination_visit`、`pregnancy_termination`、`unknown`)。
- 病院が記録する診断は真値と食い違いうるものの、まれです。`clinical_diagnosis.diagnosis_correct` は、`us-1000` のビルドでは 1,772 件中 1,771 件、`jp-1000` のビルドでは 2,101 件すべてで `true` です。これらのプリセットには、学習に使える誤診はほぼありません。
- `physiological_states` は入院のシミュレーションだけが書きます (外来・救急・周産期のレコードを作る処理は空のままにします)。`us-1000` の入院 26 件すべてにあります。

## ラベル漏れと循環

観測側のレコードは診断を複数の場所に書いており、観測される検査値は診断と同じ隠れた状態から作られます。どちらもシミュレータの性質であり、どちらもデータ上で計算したスコアを押し上げます。

- **診断コードがデータの中にある。** `Condition.code` と `Encounter.reasonCode` はその受診の ICD コードを持ち、`Encounter.diagnosis` は `Condition` を指します。テンプレート生成の narrative も診断名を書きます。`us-100` のビルドの救急ノートの assessment は `ED diagnosis: Acute upper respiratory infection.` で、入院の経過記録の assessment と退院サマリの退院時診断にも診断名が入ります。ラベルが診断なら、これらのフィールド (とノート) を特徴量から外すか、診断が記録される前の時点で特徴量を打ち切ってください。
- **検査値は構造上ラベルに従う。** 検査値は隠れた生理状態から導かれ、その状態は疾患が決めます。検査値から疾患を当てる分類器は、生成器の「状態から検査値への規則」を復元しているだけです。高いスコアは規則が学習可能であることを示すだけで、実際の病院のデータで動くことは意味しません。
- **同梱のベンチマークは循環している。** [予測ベンチマーク](../benchmarks.ja.md) の `sepsis` と `aki` のラベルは診断から定義され (規則は、`condition_event.ground_truth_diseases` に `"sepsis"` があること、またはその疾患のプロトコルの ICD 一覧に入る入院時診断コード)、同じ疾患が作った乳酸やクレアチニンで規則をスコアリングします。`us-1000` のビルドで `clinosim benchmark sepsis` を実行すると `n=1772`、`prevalence=0.0034` (陽性 6 件) です。`lactate > 2` ルールの AUROC は 0.9998 です。臨床的な根拠ではなく、配線が動くことの確認として読んでください。つまりラベルは生成器自身の真値で、診断コードやノートを特徴量に含めると、ラベルの出どころを見ることになります (ベンチマークのラベルが読む `condition_event.ground_truth_diseases` は、FHIR エクスポートにはありません)。
- **同じ情報が複数のファイルにある。** `Composition`、`DocumentReference`、CIF の narrative は、構造化リソースと同じ事実を持ちます。テキストとコードの両方を見るマルチモーダルモデルは、ラベルを 2 回見ることになります。

## データの分割

行・リソース・受診ではなく、**患者**で分割してください。1 人の患者には受診エピソードごとに 1 つの CIF レコードがあります (`us-100` のビルドは 50 人で 84 レコード)。慢性疾患リスト、家族歴、予防接種、人口統計はレコード間で繰り返される、または引き継がれるため、行単位で分割すると患者が漏れます。

- キーは `Patient.id` (FHIR) と `patient.patient_id` (CIF) です。同じ世帯の患者は CIF で `patient.household_id` を共有します (`us-1000` のビルドでは 360 世帯のうち 215 世帯に複数の患者がいます)。親族を分割の片側にまとめたいときは、これをグループに使います。
- 時間で分割するなら、生成期間内の受診開始時刻で区切り、1 人の患者のレコードはすべて片側に置いてください。期間はスナップショットで打ち切られるため ([時刻の扱い](#時刻の扱い)参照)、最も新しい区間では完了した入院が少なくなります。
- 再入院のレコードは `is_readmission: true` で、前回入院の受診キーが `prior_encounter_id` に入ります。このペアは一緒に置いてください。

## 決定性: 「同じデータ」とは何か

clinosim が保証するのは、**同じ clinosim バージョンと同じオプション (seed、人口、国、開始日・終了日、各種設定) なら、どのマシンでも同じデータが出る**ことです。契約と確認方法は[再現性](../development/reproducibility.ja.md)と[決定性と乱数の仕様](../design-guides/determinism-and-rng-spec.ja.md)にあります。

- バージョンが違えば、同じオプションでもデータが変わりえます。MINOR リリースは CIF を変えることがあり、修正はどの患者のレコードも動かしえます。実験記録にはバージョンを固定してください。どのビルドでも `cif/metadata.json` の `clinosim_version` と、`fhir_r4/_generator_metadata.json` の `clinosim_version` と git コミットに記録されています。
- 人口を変えると患者が変わります。`--population 100` の患者は `--population 101` の患者とは別人です。大きい実行が小さい実行を含むとは限りません。
- 期間は明示してください。`clinosim simulate` は `--end` の既定が**昨日**、`--start` の既定がその 1 年前なので、`--start` と `--end` を省くと明日には違うデータになります。プリセットは `datasets/<name>/spec.yaml` で両方の日付を固定しています。
- 実行ごとに変わるのは時刻まわりのメタデータです: `fhir_r4/manifest.json`、`fhir_r4/_generator_metadata.json`、`cif/metadata.json`、narrative の `manifest.json`。
- LLM プロバイダが書いた narrative は、この契約の対象外です。契約が覆うのは構造化データとテンプレート narrative です。[テンプレート文と LLM 文の見分け方](#narrative-の出どころ)を参照してください。
- JP プリセットは日本の用語体系 (JP-CLINS・JP Core・JP-eCheckup・jpfhir-terminology の各パッケージ、厚生労働省の ICD-10 日本語名、医科診療行為マスター) を使ってビルドされ、17 桁の JLAC10 検査コードを持ちます。これらは `clinosim terminology fetch --country jp` で一度取得してください ([用語体系の取得と更新](../getting-started/terminologies.ja.md))。同じ clinosim バージョンで同じ版なら同じバイト列になります。取得していないと `clinosim dataset build jp-100` は、このコマンドを示すエラーで止まります。

## 時刻の扱い

- **スナップショット。** `--end` がスナップショット日で、`cif/metadata.json` の `snapshot_date` に記録されます。それより後は生成されません。スナップショットより後に報告される結果は、出力されず保留になります ([受診ライフサイクル仕様](../design-guides/encounter-lifecycle-and-export-spec.ja.md)参照)。
- **未退院の入院。** スナップショット日にまだ入院中の患者に退院はありません。FHIR の `Encounter` は `status: in-progress` で `period.end` がありません。`jp-1000` のビルドでは入院 27 件のうち 3 件が未退院です (`cohort-summary.json`: `stays: 27`、`finished_stays: 24`)。`length_of_stay_days` の集計は退院済みの入院だけを数えます。`period.end` の欠損は明示的に扱ってください。黙って捨てたり、断りなくスナップショット日で埋めたりしないでください。
- **期間より前の履歴。** 患者は「過去を持つ人」としてシミュレートされます。慢性疾患の発症日は期間より前にあり (`us-100` の `Condition` の発症日は 2012-01-08 から)、`Immunization` と `FamilyMemberHistory` はさらに遡ります (`us-100` のビルドで最も古い接種は 1971-01-01)。「記録の中のイベント数」を数える特徴量は、期間とシミュレートされた過去を混ぜてしまうので、日付から計算してください。
- **タイムゾーン。** JP の FHIR の時刻は `+09:00` です。US の FHIR の時刻は `Z` で終わり、時計の数字は CIF と同じです (CIF にはゾーンがありません。`us-100` の受診 1 件で、CIF は `2026-03-04T10:12:00`、FHIR は `2026-03-04T10:12:00Z`)。US ロケールにはタイムゾーンの定義がないため、US の時刻は UTC の瞬間ではなく、シミュレートされた病院の現地時計として読んでください。
- **出力に入る人。** `--population N` は、サンプルされる診療圏人口の大きさです。期間内に 1 件でもレコードがある人だけが書き出されるため、出力の患者数は `N` より少なくなり (`us-100` は 100 人中 50 人、`jp-100` は 38 人)、受診する人に偏ります。人数は `summary/cohort-summary.json` にあります。

## 識別子 (ID)

FHIR の `Resource.id` は不透明で、決定的で、データセット内で一意です (4 つのビルドのどれにも重複はありません)。多くは `<prefix>-<12 桁の 16 進>` で、構造キーの SHA-256 の先頭 12 桁です (`clinosim/modules/output/fhir_r4/lib/ids.py::derive_opaque_id`)。接頭辞がリソースの種類を表します。例:

| リソース | `id` の形 |
|---|---|
| Patient | `pt-<12hex>` |
| Encounter | `enc-<12hex>` |
| Condition | `cond-<12hex>` |
| Observation | `lab-<12hex>` (検査)、`vs-<12hex>` (バイタル)、`anthro-<12hex>` (身長・体重・BMI)、その他の観察は種類ごとの接頭辞 (例: `sa-<12hex>`、`gcs-<12hex>`、`news2-<12hex>`、JP のビルドでは `alcohol-<12hex>`) |
| MedicationRequest | `mr-<12hex>`、`rxopd-<12hex>` (外来処方)、`rxdc-<12hex>` (退院処方) |
| その他のリソース | `dr-`、`imgrpt-`、`doc-`、`comp-`、`mar-`、`mdsp-`、`proc-`、`sr-`、`spec-`、`imm-`、`fmh-`、`cov-`、`rp-`、`careteam-`、`allergy-`、`ci-`、`goal-`、`imgst-`、`prov-` の後に 12 桁の 16 進 |
| Practitioner、PractitionerRole、Location、Organization | `DR-IM-001`、`role-NS-IM-001`、`loc-bed-...`、`dept-cardiology` のような名簿 ID (同じ病院設定なら実行しても同じ) |

ID から読み取れる意味はありません。読める形のキーは `Identifier` としてリソースに残り、CIF との結合キーになります。

| FHIR | `Identifier.system` | 値 | CIF 側 |
|---|---|---|---|
| Patient | `urn:clinosim:identifier:population-slug` | `POP-000013` | `patient.patient_id` |
| Encounter | `urn:clinosim:identifier:encounter-key` | `ENC-POP-000013-024018205846` | `encounters[0].encounter_id`、およびファイル名 `cif/structural/patients/<key>.json` |

そのほかのリソースにも、構造キーを持つ `urn:clinosim:identifier:<kind>-key` の識別子があります。識別子の値 (`POP-...`、`ENC-...`) は実行ごとに同じ番号から振り直されるため、一意なのは 1 つのデータセットの中だけです。データセットや seed をまたぐキーには使わないでください。

Patient には本物らしい形の識別子もあります。診療録番号と、US では患者キーから生成した SSN 形式の値 (地域番号 900〜999。`clinosim/modules/output/fhir_r4/demographics/patient.py` が「発行されることのない地域番号」と記載) です。氏名・住所・電話番号はロケールのデータファイルから引いています。すべて合成値として扱い、特徴量には使わないでください。

## データを読み込む

次のレシピは、ビルド済みのプリセットを pandas で読み、`Observation` を `Encounter` と `Patient` に結合して、LOINC コードを持つ数値を残します。`us-100` のビルドで実行しました (結果: 患者 50、受診 84、観測 1,056、結合後 603 行。`period.end` の無い受診は 0 件)。

```python
from pathlib import Path

import pandas as pd

root = Path("./us-100/fhir_r4")  # `clinosim dataset build us-100 --output ./us-100` で作ったディレクトリ


def load(resource_type: str) -> pd.DataFrame:
    # 1 行に FHIR リソース 1 件。
    return pd.read_json(root / f"{resource_type}.ndjson", lines=True, dtype=False)


def ref_id(series: pd.Series) -> pd.Series:
    # {"reference": "Patient/pt-0123456789ab"} -> "pt-0123456789ab"
    return series.map(lambda r: r["reference"].split("/", 1)[1] if isinstance(r, dict) else None)


patients = load("Patient").assign(patient_id=lambda d: d["id"])
encounters = load("Encounter")
encounters = encounters.assign(
    encounter_id=encounters["id"],
    patient_id=ref_id(encounters["subject"]),
    encounter_class=encounters["class"].map(lambda c: c["code"]),
    start=pd.to_datetime(encounters["period"].map(lambda p: p.get("start")), utc=True),
    end=pd.to_datetime(encounters["period"].map(lambda p: p.get("end")), utc=True),  # 未退院なら NaT
)
observations = load("Observation")
observations = observations.assign(
    patient_id=ref_id(observations["subject"]),
    encounter_id=ref_id(observations["encounter"]),
    loinc=observations["code"].map(
        lambda c: next((x["code"] for x in c.get("coding", []) if x.get("system") == "http://loinc.org"), None)
    ),
    value=observations["valueQuantity"].map(lambda q: q.get("value") if isinstance(q, dict) else None),
    unit=observations["valueQuantity"].map(lambda q: q.get("unit") if isinstance(q, dict) else None),
)

table = (
    observations.dropna(subset=["loinc", "value", "encounter_id"])
    .merge(encounters[["encounter_id", "encounter_class", "start", "end"]], on="encounter_id")
    .merge(patients[["patient_id", "gender", "birthDate"]], on="patient_id")
)
print(table[["patient_id", "encounter_class", "loinc", "value", "unit", "gender"]].head())
print(encounters["end"].isna().sum(), "encounters without period.end")
```

隠れた真値を FHIR の行に付けるには、その受診の CIF レコード (`cif/structural/patients/<受診キー>.json`。受診キーは `Encounter` の `encounter-key` 識別子) を読み、`condition_event.ground_truth_diseases` を取ります。JP の検査結果は JP-CLINS と JLAC10 のコード体系で表すため、JP のビルドで `loinc` 列が埋まるのは、LOINC コードを使う項目 (身体計測、スコア、水分出納、血液型) だけです。検査は `system` と `code` を直接読んでください。

## narrative の出どころ

データセットの narrative は、テンプレート文か LLM 文のどちらかで、FHIR リソースの多くからは見分けられません。リリースのプリセットはテンプレート文だけです。`cif/narratives/current_version.txt` は `template`、narrative マニフェスト `cif/narratives/template/manifest.json` は `"generator": "template"` で `languages_used` は `["en"]` (US) または `["ja"]` (JP) です。(`cif/metadata.json` の `llm_mode` は LLM 判断機能のモードで、プリセットでは `none` です。narrative 文の出どころは表さないので、narrative マニフェストを読んでください。)

LLM プロバイダが書いたバージョンの詳しい証拠は CIF にあります。

- そのバージョンの narrative `manifest.json`: `generator` (`template`、または `llm-<provider>`。例: `llm-mock`)、`generator_config` (`provider`、`mode`)、`llm_cost_report` の `generator_llm_docs` と `generator_fallback_docs` (テンプレート文に戻った文書の数)。
- 各文書ファイル: `narrative.generator` と `narrative.generator_metadata`。

FHIR 出力では、言語モデルが本文を書いた `DocumentReference` に、system が `urn:clinosim:narrative-generator`、code が `llm-<provider>` の `meta.tag` が付きます。テンプレート文の文書 (テンプレートに戻ったものを含む) と `Composition` リソースにはタグが付きません。`_generator_metadata.json` は、出力した narrative バージョンを `narrative` オブジェクト (`version`、`generator`、`provider`、`mode`、`models`) に記録します。`cif_metadata.llm_mode` は narrative 文の出どころを表しません ([臨床文書](../clinical_documents.ja.md#provenance)を参照)。FHIR ファイルと一緒に CIF の `narratives/` ディレクトリを保管し、narrative のバージョン ID を実験メモに残してください。[LLM 統合](llm-integration.ja.md)も参照してください。

## CIF スキーマバージョンとリリース間の互換性

`cif/metadata.json` の `cif_schema_version` (整数。現行ツリーでは `1`) は、前の形を想定した読み手がファイルを読み違える場合にだけ変わります。このキーが導入される前に書かれたデータセットにはこのキーがありません。キーが無いときは「不明」として読んでください。レコードのフィールドは[出力形式](output-formats.ja.md#cif-レコードのフィールド)に一覧があります。

リリース番号がデータに意味することは、[バージョニングとリリース](../getting-started/versioning.ja.md#リリース番号がデータに意味すること)にあります。

## 関連ページ

- [データシート](datasheet.ja.md): プリセットの動機、構成、用途、保守
- [検証と限界](validation-and-limitations.ja.md): データが何に対して確認され、何が確認されていないか
- [出力形式](output-formats.ja.md)、[データセット](datasets.ja.md)、[評価](../eval.ja.md)
