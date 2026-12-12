# `fhir_r4/provenance/` — US Core Provenance

## 目的

US の出力に FHIR `Provenance` リソースを追加し、USCDI v6 の *Provenance*
データクラス (記録の**作成者**、作成者の**役割**、作成**時刻**、作成者の**組織**)
を満たす。形式は US Core 9.0.0 の `us-core-provenance` に従う
(`Provenance.target`・`recorded`・`agent` の `type` / `who` / `onBehalfOf` /
`role`)。書き出すのは `Provenance.ndjson` 1 ファイルだけで、出力のほかの部分は
変わらない (CIF は不変、JP 出力はバイト単位で同一)。

## 範囲

- **範囲内**: `build_provenance_resources` (`builder.py`) と、リソース型ごとに
  作成者を示す項目と作成時刻を示す項目を定める
  `../reference_data/provenance-authorship.yaml`。
- **範囲外**: 臨床リソース本体 (この処理が読む `requester` / `recorder` /
  `performer` などは各 builder が設定する)、Practitioner / PractitionerRole /
  Organization (別の場所で作る。この処理は参照するだけ)、JP 出力 (JP Core に
  同等の要件はない。国プロファイルが `us_core` を使う場合にだけ動く)。

## 公開 API

```python
from clinosim.modules.output.fhir_r4.provenance import build_provenance_resources
# (entries, *, country, roster_map, snapshot_date, first_contact) -> list[dict]
```

`builder._build_bundle` が患者 1 件ごとに、死亡後・snapshot 後のゲートの後で
1 回呼び、結果を bundle に追加する。CIF ではなく他の builder が作り終えた
結果を読むので、`_bb_*` registry の builder ではない。

## 設計判断 (5 軸)

- **データ品質。** Provenance は出力に存在するものだけを指す。すべての
  `target` は出力済みのリソース、すべての agent は roster の Practitioner か
  施設 Organization (US コホートで宙に浮いた参照は 0 件を確認)。作成者は
  リソース自身の項目 (`requester`・`recorder`・`performer` など) から読み、
  作らない。Practitioner の作成者がないリソース (測定者のないバイタル、過去の
  予防接種) には Provenance を付けない。空欄は不明を表し、でっち上げた作成者は
  虚偽になるため。対象型は AllergyIntolerance・CareTeam・Condition・
  DiagnosticReport・DocumentReference・Encounter・Immunization・
  MedicationRequest・Observation・Procedure・ServiceRequest (作成者は
  Practitioner) と、Patient・Coverage・RelatedPerson (登録する施設
  `Organization/hospital-main` が作成者)。Device・Goal・CarePlan・
  MedicationDispense・QuestionnaireResponse はまだ出力しておらず、追加する子
  Issue が YAML に 1 行足す。
- **臨床整合。** `agent[author].who` は、オーダと処方では指示した医師、問題
  リストとアレルギーでは記録者、処置と検査結果では実施者、診断レポートでは
  読影・判読した医師、受診では担当医、ケアチームでは先頭の参加者。
  `agent.role` は作成者の PractitionerRole の code (doctor、nurse など)、
  `onBehalfOf` はその PractitionerRole の Organization (診療科) で、US Core の
  制約 `provenance-1` が Practitioner の作成者に要求する。2 つ目の agent
  `transmitter` は出力を作った施設を指す (US Core: コピーを提供した主体)。
- **時間整合。** `recorded` はリソースがすでに持つ時刻で、新たな乱数は引かない。
  オーダの `authoredOn`、結果の `issued` (なければ実施時刻)、受診の
  `period.start`、Condition の `recordedDate` など。snapshot 日の終わりより後の
  候補は次の候補に回す (snapshot より後に報告された結果は実施時刻に戻る) ので、
  `recorded` がデータの終わりより後になることはない。時刻のない日付は、その日に
  始まる Encounter の開始時刻に引き上げる (10 時に始まる受診の Provenance が
  0 時だと受診より前になるため)。登録される記録 (Patient・Coverage・
  RelatedPerson) は患者の初回接触時刻に記録する。
- **モジュール責務。** 他の FHIR builder の隣に専用サブパッケージとして置き、
  出来上がった bundle を読み、臨床の定数は持たない。項目パスは YAML のデータで、
  読み込み時に Pydantic モデルで検証する。profile URL は
  `codes/data/fhir-profiles-us-core.yaml`、コード体系
  `provenance-participant-type` は `codes/data/hl7-provenance-participant-type.yaml`。
- **統計整合。** 乱数なし、共有 RNG なし、CIF 変更なし。Provenance は出来上がった
  bundle の純関数なので、同じオプションなら同じファイルになり、ほかのリソースは
  動かない。

## まとめ方と id

実際の EHR の監査証跡は保存 1 回につき 1 件記録する。そこで、同じ受診で同じ作成者が
同じ時刻に書いた同じ型の記録は、1 件の Provenance の `target` 一覧にまとめる
(bundle が受診ごとに 1 回だけ出す型: Observation・DiagnosticReport・
ServiceRequest・MedicationRequest・Procedure。YAML の `batch_by_encounter: true`)。
患者のすべての受診 bundle で再出力されるが出力は 1 回だけの記録 (問題リストの
Condition・アレルギー・予防接種) と受診単位のリソースは、記録ごとに 1 件の
Provenance とし、記録をキーにして記録と一緒に 1 回だけ書き出す。id は
`prov-` + そのキー (受診・型・作成者・作成時刻、または記録自身の型と id) の
SHA-256 の先頭 12 桁。安定した事実から作り、並び順は使わないので、ほかの記録を
足したり消したりしても id は変わらない
([受診ライフサイクルと出力の仕様](../../../../../docs/design-guides/encounter-lifecycle-and-export-spec.ja.md))。

## 決定性

乱数なし、seed offset なし。出力はほかのファイルと同じく NDJSON writer が id 順に
並べる。

## 依存

`demographics.practitioner._build_practitioner_role` (作成者の役割 code と組織)、
`lib.common.system_coding`、`lib.ids.derive_opaque_id`、`lib.fhir_time`、
`lib.profile_meta`、`clinosim.timeutil.parse_iso_datetime`。

## 定数と設定

`../reference_data/provenance-authorship.yaml` (型ごとの `author` パス・
`recorded` パス・`batch_by_encounter`、`organization_authored`、
`facility_organization`)。

## ディレクトリ構成

```
provenance/
  __init__.py   build_provenance_resources を再 export
  builder.py    本処理: 作成者・時刻・まとめ方・id・agent
  README.md / README.ja.md
```

## テスト

`tests/unit/output/test_us_core_provenance_4828.py` (形、作成者、時刻、上限、
まとめ方、安定 id、参照の解決、JP に出ないこと)。適合性: US コホートの標本に
HL7 validator (`-ig hl7.fhir.us.core#9.0.0 -locale en-US`) をかけてエラー 0 件。
警告は `dom-6` (narrative なし) のみで、出力のすべてのリソースに共通。
