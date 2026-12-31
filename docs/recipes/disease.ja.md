# Recipe: 疾患の追加

英語版: [`disease.md`](disease.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** 疾患 protocol 1 つ (`clinosim/modules/disease/reference_data/<disease_id>.yaml`) と、疾患ごとに読まれる各表の、疾患 id をキーにした項目。必須の表に項目が無くても、生成時には失敗せず、文書・発生率・narrative が黙って貧しくなります。完全性 gate (下記) がその欠落をテスト失敗に変えます。

**実例。** `influenza_b`。`influenza.yaml` を新しい id でコピーし、疾患ごとの各表の項目も `influenza` の項目からコピーしました。コミットしない使い捨てコピーで実施。コピーは臨床的に新しい疾患ではありません。新しい id がどの表に現れるべきか、protocol を足すとどの固定値が動くかを示しました。

## 触るファイル

先頭の行は、id が protocol にあって表に無いとき、完全性 gate (`tests/unit/modules/disease/test_disease_entry_completeness.py::test_required_disease_table_has_every_disease`) が表ごとに 1 ケースで名指しするものです。

| # | ファイル | 入れるもの |
|---|---|---|
| 1 | `clinosim/modules/disease/reference_data/<disease_id>.yaml` | protocol。スキーマは `DiseaseProtocol` と [`clinosim/modules/disease/README.ja.md`](../../clinosim/modules/disease/README.ja.md)。同種の疾患をテンプレートにする。protocol の全 ICD-10 コードを登録する ([合併症の追加](complication.ja.md) の手順 4、`AGENTS.md` の「Diagnosis code coverage」の連鎖) |
| 2 | `clinosim/locale/us/demographics.yaml`、`clinosim/locale/jp/demographics.yaml` の `disease_incidence` | 国の年間率と出典。JP は現在 2 疾患で無い (理由付きで allow-list) |
| 3 | 同じ 2 ファイルの `seasonal_modifiers` と、その疾患の `disease_incidence` の項目の `risk_factors` ([判定点](../design-guides/decision-points-spec.ja.md) §3) | 実質任意だが gate は必須とする。allow-list が理由を述べない限り、一律の modifier と `risk_factors: []` を書く (省かない) |
| 4 | `clinosim/locale/shared/narrative_complications.yaml` | キーとしての疾患 id (マージ stay の合併症表示名、英語と日本語) |
| 5 | `clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml`、`clinosim/modules/document/reference_data/disease_exam.yaml`、`clinosim_nursing_content.yaml` (`acute_disease`)、`clinosim_discharge_instruction.yaml` (`disease_specific`)、`hpi_pertinent_negatives.yaml` | 入院時記録、看護計画、退院指導の narrative の入力 |
| 6 | `clinosim/modules/clinical_course/reference_data/course_time_scale.yaml` | protocol が両方を持つとき、重症度ごとの日本目標在院日数と米国のそれの比を上下限で丸めた値 (異なれば `tests/unit/modules/clinical_course/test_course_time_scale_3931.py` が失敗) |
| 7 | `clinosim/modules/imaging/reference_data/impression_templates.yaml` **と** `clinosim/modules/imaging/reference_data/report_diseases.yaml` | 2 つのファイルは同じ疾患を挙げる。一覧に無い疾患をテンプレートファイルは拒否する (`impression_templates.yaml: stale disease entries (no SUPPORTED_IMAGING_DISEASES match)`。ファイルだけ編集すると 97 テストが失敗した) ので、両方に id を追加する。画像検査の無い疾患は、その理由で gate の allow-list に入れる |
| 8 | protocol 数を数える固定値 (下記) | |

gate が要求しない任意の表 (各表は、疾患が持たなくてよい理由とともにテストファイルで宣言): 鑑別診断、診断の経過、疼痛部位、退院後フォローアップ、看護 focus、微生物検査、ベッドサイド・単独の手技 rule。

## 動いた固定値

手順 1 から 7 を入れた状態で、全 unit suite は 8 テストが失敗しました。すべて protocol にわたる件数を固定したテストです。

- `tests/unit/modules/disease/test_unread_day_step_keys_4485.py` (`test_the_pin_covers_every_disease`、`test_every_archetype_keeps_its_day_keys[<id>]`): `_DAY_KEYS` に id と archetype の日キーを足す。新しい疾患では常に必要。
- `tests/unit/modules/order/test_supportive_fluid_drug_identity_4398.py` (輸液行が 27 から 28)、`tests/unit/modules/clinical_course/test_complication_cascade_planned_4155.py`、`test_complication_detection_planned_4486.py`、`test_predicate_registry_4488.py`: 全 protocol の輸液行と計画中の合併症キーの件数。コピーはインフルエンザの分を倍にした。独自の疾患は、持つ分だけ動かす。
- `tests/unit/modules/clinical_course/test_complication_drift_report.py`: 複数 protocol が共有する合併症ブロックの、コミット済み drift snapshot (`acute_kidney_injury` のような共有ブロックを繰り返す新 protocol は「protocols」の一覧を変える)。テストのメッセージのとおり再生成する。

それぞれを読むこと。動いた固定値はレビューすべき主張であり、上げるだけの数字ではありません。

## 完全性 gate

`tests/unit/modules/disease/test_disease_entry_completeness.py` は疾患ごとの表を、必須 (各疾患 id が現れるべき) と任意 (疾患が持たなくてよい) に分けて列挙します。必須の表に疾患の項目が無いと、表、ファイル、id と、2 つの解消方法 (項目を足す、または同じファイルのその表の allow-list に id を理由付きで足す。「理由はレビューで読まれる」) を示して失敗します。gate は、誰も宣言していない疾患 id キーの mapping も見つけます。疾患 id をキーにする新しい表は、必須・任意・疾患ごとでないのいずれかを宣言する必要があります。例では、項目をコピーする前に gate が 14 ケース (必須の表ごとに 1) 失敗し、後は通りました。

## 手順

1. protocol (手順 1)。`clinosim test-disease <disease_id> -n 3 --country US` と `--country JP` を実行して記録を読む。
2. 手順 2 から 7。各手順の後に gate を実行する。
3. 固定値 (手順 8)。それぞれレビューする。
4. コホート確認: 疾患が期待した率で出力に現れること。

## 確認

```bash
pytest tests/unit/modules/disease tests/unit/codes/test_diagnosis_code_coverage.py tests/unit/modules/clinical_course/test_course_time_scale_3931.py tests/unit/modules/clinical_course tests/unit/locale
```

## 記載すべき出典

発生率、在院日数、合併症率、薬剤レジメンは、YAML 内で研究・registry・添付文書を引く。コードは権威表を引く。出典の無い定数を見つけたら変更せず pull request に列挙します。

## 関連

[合併症の追加](complication.ja.md)、[薬剤の追加](drug.ja.md)、[`docs/reference/extension-guide.ja.md`](../reference/extension-guide.ja.md)、[`clinosim/modules/disease/README.ja.md`](../../clinosim/modules/disease/README.ja.md)。
