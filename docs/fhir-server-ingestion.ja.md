# clinosim 出力を FHIR サーバに読み込む

clinosim は [HL7 FHIR R4 Bulk Data Access](https://hl7.org/fhir/uv/bulkdata/)
NDJSON — `resourceType` ごとに 1 ファイル — を emit します。この形式は
一括の `$import` オペレーションで FHIR サーバに投入できます (ガイド自体が定めるのはエクスポートだけで、HAPI FHIR は[自身の `$import`](https://hapifhir.io/hapi-fhir/docs/server_jpa/bulk_data_import.html) を文書化しています)。本
ページは `datasets/jp-100` を汎用 FHIR サーバ (HAPI FHIR を具体例に
使用; 他の FHIR-R4 準拠サーバも同様) に読み込む手順を示します。

!!! note "ベンダー中立"
    本ガイドは商用 FHIR サーバに依存 **しません**。HAPI FHIR は最も
    広く配備されている HAPI ベース JPA サーバとして具体的な OSS 例に
    使用しています。任意の FHIR R4 Bulk Data 準拠サーバが同じ入力を
    受け付けるはずです。

## 前提条件

- `clinosim simulate --format fhir` または
  `clinosim dataset build <preset>` で生成した clinosim 出力
  ディレクトリ (例: `./jp-100/`)。
- Docker (ローカル HAPI FHIR 例用) または Bulk Data `$import` オペ
  レーションが有効な既存 FHIR R4 サーバ。
- `curl` または HTTP クライアント。

## 出力形状の確認

```bash
$ ls jp-100/fhir_r4/
AllergyIntolerance.ndjson    DocumentReference.ndjson     Observation.ndjson
CareTeam.ndjson              Encounter.ndjson             Organization.ndjson
ClinicalImpression.ndjson    Endpoint.ndjson              Patient.ndjson
Composition.ndjson           FamilyMemberHistory.ndjson   Practitioner.ndjson
Condition.ndjson             ImagingStudy.ndjson          PractitionerRole.ndjson
Coverage.ndjson              Immunization.ndjson          Procedure.ndjson
Device.ndjson                Location.ndjson              RelatedPerson.ndjson
DeviceUseStatement.ndjson    MedicationAdministration.ndjson  ServiceRequest.ndjson
DiagnosticReport.ndjson      MedicationRequest.ndjson     Specimen.ndjson
manifest.json                _generator_metadata.json
```

実際のファイル集合はコホートで発火するモジュールに依存する —
`DeviceUseStatement.ndjson` (と患者ごとの `Device` 行) は ICU 転棟
した入院患者に CVC / 留置カテーテル / 人工呼吸器が使われた時のみ emit
(`Device.ndjson` には施設共用の輸液ポンプが常に含まれる)、
`Specimen.ndjson` は 微生物培養 encounter chain が発火した時のみ emit。
US コホートには `Goal.ndjson` と `CarePlan.ndjson` (治療目標と、慢性疾患の受診・退院ごとの評価と計画) と
`QuestionnaireResponse.ndjson` (健診・ウェルネス受診で記入する社会的ニーズ・PHQ-9・運動のスクリーニング票) も
あり、JP 出力にはいずれもない。

各 `.ndjson` は 1 行 1 FHIR リソース。`manifest.json` はそれら
ファイルを指す Bulk Data descriptor。

## 推奨: `clinosim load`

`clinosim load` は、標準の FHIR REST インターフェースだけを使って、任意の FHIR R4 サーバにコホートを送ります (サーバ固有のコードはありません)。`fhir_r4/*.ndjson` を 1 行ずつ読み (大きなコホートでもメモリに全体を載せません)、`PUT [type]/[id]` エントリの transaction Bundle を作り (id と reference は生成されたまま)、`clinosim/config/fhir_load.yaml` のロード順 (下の curl ループ と同じ順) でサーバのベース URL に POST します。コホートに含まれない型は飛ばします。

まず、何が送られるかを確認します。dry run は Bundle を番号付き JSON ファイルとして書き出し、何も送信しません。

```bash
clinosim load jp-100 --dry-run /tmp/jp-100-bundles
```

次に、ロードします。

```bash
clinosim load jp-100 --server http://localhost:8080/fhir
```

コマンドはリソース型ごとに 1 行 (送信数・成功数・失敗数と、先頭のエラーメッセージ) を表示し、全エントリが受理されたときだけ終了コード 0 で終わります。

| オプション | 既定値 | 説明 |
|---|---|---|
| `--server URL` | `--dry-run` 以外で必須 | FHIR ベース URL |
| `--batch-size N` | 200 | Bundle あたりのリソース数 |
| `--method transaction\|batch\|import` | `transaction` | `transaction` は Bundle 全体で受理・拒否され、`batch` は各エントリが個別に成否を持つ。`import` は Bulk Data `$import` オペレーション (下の **大規模コホート** 参照) |
| `--source-base-url URL` | `--method import` で必須 | サーバが `<type>.ndjson` を取得する URL |
| `--import-timeout SEC` | 3600 | import ジョブの完了を待つ秒数 |
| `--header "Name: value"` | なし | 追加の HTTP ヘッダ。繰り返し指定可 |
| `--bearer-token-env VAR` | なし | 環境変数 `VAR` から bearer トークンを読む (シェル履歴に残さないため) |
| `--types A,B` | 存在する全型 | 指定したリソース型だけをロード |
| `--dry-run DIR` | off | Bundle を `DIR` に書き出し、何も送信しない |
| `--timeout`, `--max-retries` | 120 秒, 5 | リクエストのタイムアウトと、Bundle ごとの再試行回数 |
| `--continue-on-error` | off | Bundle が失敗しても続行 (終了コードは非ゼロのまま) |
| `--delete-after-load` | off | すべてロードできた後に、ロードしたファイルを削除する (下記) |

429・502・503・504 または接続断で失敗したリクエストは、指数バックオフで再試行します。サーバが `Retry-After` を返したときはそれに従います。ヘッダの値とトークンは、エラーメッセージの中も含めて一切表示しません。

```bash
export FHIR_TOKEN=...   # トークン自体はコマンドラインに現れない
clinosim load jp-100 --server https://fhir.example.org/fhir --bearer-token-env FHIR_TOKEN
```

サーバが、まだロードされていないリソースへの reference を拒否した場合は、そのことと変更すべき設定名を表示します ([サーバ設定のメモ](#サーバ設定のメモ) 参照)。reference を書き換えることはしません。

### 削除されたリソース (再開した実行)

再開した実行 (`simulate --resume`) は変化分だけを書き出し、存在しなくなったリソースを `fhir_r4/_deleted.ndjson` に 1 行 1 件の `{"resourceType": ..., "id": ...}` で列挙します (削除が無ければこのファイルはありません)。すべての upsert が成功した後、`clinosim load` はこれらを `DELETE [type]/[id]` エントリとして transaction Bundle (`--method batch` では batch Bundle) で送ります。順序はロード順の逆なので、参照する側のリソースが参照される側より先に消えます。`--method import` では、import ジョブの完了後にクライアントが送ります。upsert が 1 件でも失敗した場合、削除は送りません。

サーバに (すでに) 無いリソースは削除済みとして数えるため、同じ差分をもう一度ロードできます。Bundle で削除できなかったものは、まとめて 1 つの Bundle でもう一度、次に 1 件ずつ試し、拒否されたものはリソースごとに表示します。削除の失敗はロードの失敗です (終了コード 1)。要約には型ごとに `<type> (delete)` の行が出ます。`--types` を指定すると、削除も指定した型だけになります。

他のリソースから参照されているリソースの削除を、サーバが拒否することがあります (HAPI FHIR の設定 `hapi.fhir.enforce_referential_integrity_on_delete`、HTTP 409)。通常は差分が参照する側のリソースも削除または更新します。

### データセットホームの差分

データセットホーム (`simulate --save-state` / `--resume`) の出力では、サーバごとにどの差分までロードしたかをホームに記録します (`HOME/loaded.json`)。`clinosim load` はサーバにまだ無い過去の差分を古い順に先にロードし、ロード済みより古い差分は拒否します。[増分生成](reference/incremental-generation.ja.md#差分を-fhir-サーバにロードする)を参照してください。

### ロード後に出力を削除する

```bash
clinosim load HOME/deltas/2026-01-02 --server http://localhost:8080/fhir --delete-after-load
```

`--delete-after-load` を指定すると、すべての upsert と削除が成功した場合に限り、ロードした出力を削除します。対象は `fhir_r4/` のうち実行が書き出したファイルと、隣の `cif/`・`csv/` のファイルです。引数には出力ディレクトリか、その `fhir_r4/` を指定します。実行の CIF も一緒に消えるので、後でナラティブ生成や再エクスポートをするなら先にコピーしてください。保存した状態 (`HOME/state/`) には触れません。

- 削除するのは実行のレイアウトに含まれるファイルだけです。`fhir_r4/manifest.json` に列挙されたファイル (と `manifest.json`・`_deleted.ndjson`・`_generator_metadata.json`)、CIF のファイル、CSV の表です。それ以外のファイルは残し、出力に名前を表示します。`cif/metadata.json` が clinosim の CIF のものでない場合、`cif/` と `csv/` は残します。`catalog/`、`summary/`、ログや notices ファイルは残ります。
- 成功の応答は、サーバが Bundle の全エントリを確認した場合にだけ成功と数えます。
- 次の場合は実行を拒否します (終了コード 2、何も送りません)。`--types` や `--dry-run` を併用した。ディレクトリが clinosim の出力でない、または manifest に列挙されたファイルが無い。`state/` ディレクトリの中にある、または `state/` を含む。シンボリックリンクを含む。指定したパスは最初に解決するので、出力ディレクトリを指すリンクを指定することはできます。出力内のリンクはたどりません。
- ロード中にファイルが変わった場合は何も削除しません。

## Option A — Local HAPI FHIR (Docker)

以下の手順 2 の curl ループは、`clinosim load` が行うことを手作業で行うものです。サーバの隣で clinosim を実行できない場合のフォールバックとして残してあります。

### 1. サーバ起動

```bash
docker run -d --name hapi-fhir \
    -p 8080:8080 \
    -e hapi.fhir.default_encoding=json \
    -e hapi.fhir.bulk_export_enabled=true \
    -e hapi.fhir.bulk_import_enabled=true \
    -e hapi.fhir.fhir_version=R4 \
    -e hapi.fhir.enforce_referential_integrity_on_write=false \
    hapiproject/hapi:latest
```

`enforce_referential_integrity_on_write=false` は、まだロードされて
いないリソースへの reference をサーバに受け付けさせる設定です。
clinosim の出力は、どの順序でロードしても前方参照が残るため、この
設定が必要です ([ロード順だけでは足りない理由](#ロード順だけでは足りない理由) 参照)。

health probe がサーバの起動を報告するまで待機:

```bash
until curl -sf http://localhost:8080/fhir/metadata > /dev/null; do sleep 2; done
echo "HAPI FHIR ready at http://localhost:8080/fhir"
```

### 2. NDJSON ファイルを push

clinosim のリソースは互いを clinosim 自身の id
(`Encounter/enc-…`、`Patient/pt-…`) で参照します。すべてのリソースを
`PUT [base]/[type]/[id]` でロードし、サーバに同じ id で保存させて
ください。`[base]/[type]` への `POST` は **使わない** でください:
create はサーバ側で新しい id を割り当てるため、元の id への reference
がすべて解決できなくなります。

まだ存在しない id への `PUT` はリソースを作成します ("update as
create")。サーバがクライアント指定 id を許可している必要があります。
HAPI FHIR は数字だけでない id ならデフォルトで許可しており、clinosim
の id はすべてこれに該当します。各 NDJSON 行の `id` は URL と一致して
おり、FHIR が `PUT` に求める条件を満たしています。

**小規模コホート — リソースごとに 1 回 `PUT` (update-as-create を
サポートする任意の FHIR R4 サーバで動作):**

```bash
BASE=http://localhost:8080/fhir
SRC=jp-100/fhir_r4

# clinosim が emit しうる全リソース型を、大半の reference が既にロード
# 済みのリソースを指す順序で並べたもの。コホートが生成しなかった型は
# skip される。
for rt in Organization Endpoint Practitioner Location PractitionerRole \
          Patient RelatedPerson Coverage Device Encounter Condition AllergyIntolerance \
          FamilyMemberHistory Immunization ServiceRequest Specimen QuestionnaireResponse Observation \
          ImagingStudy DiagnosticReport MedicationRequest MedicationAdministration MedicationDispense MedicationStatement \
          Procedure DeviceUseStatement ClinicalImpression CareTeam Goal CarePlan \
          DocumentReference Composition Provenance
do
    [ -f "${SRC}/${rt}.ndjson" ] || continue
    echo "== Loading ${rt} =="
    while IFS= read -r line; do
        [ -z "$line" ] && continue
        id=$(printf '%s' "$line" | jq -r '.id')
        printf '%s' "$line" | curl -sSf -X PUT \
            -H 'Content-Type: application/fhir+json' \
            --data-binary @- \
            "${BASE}/${rt}/${id}" > /dev/null
    done < "${SRC}/${rt}.ndjson"
done
```

上のリストは FHIR writer が emit しうる 33 リソース型すべてを含み
ます (`Provenance`・`Goal`・`CarePlan`・`MedicationDispense`・`QuestionnaireResponse` は US コホートのみ)。コホートに loop が skip する型が無いことは `manifest.json` と
突き合わせて確認できます:

```bash
jq -r '.output[].type' "${SRC}/manifest.json" | sort
```

**中規模コホート — `PUT` エントリの transaction Bundle:** リソース
ごとではなく chunk ごとに 1 回の HTTP 往復で済みます。各エントリは
`request.method = PUT` と `request.url = [type]/[id]` を持つため、
上の loop と同じく id はそのまま保たれます。

```bash
for rt in Organization Endpoint Practitioner Location PractitionerRole \
          Patient RelatedPerson Coverage Device Encounter Condition AllergyIntolerance \
          FamilyMemberHistory Immunization ServiceRequest Specimen QuestionnaireResponse Observation \
          ImagingStudy DiagnosticReport MedicationRequest MedicationAdministration MedicationDispense MedicationStatement \
          Procedure DeviceUseStatement ClinicalImpression CareTeam Goal CarePlan \
          DocumentReference Composition Provenance
do
    [ -f "${SRC}/${rt}.ndjson" ] || continue
    echo "== Loading ${rt} =="
    # 1 transaction あたり 500 リソース
    jq -c -n --arg rt "$rt" '
        def chunks(n): [inputs] | range(0; length; n) as $i | .[$i:$i+n];
        chunks(500)
        | {resourceType: "Bundle", type: "transaction",
           entry: [ .[] | {resource: .,
                           request: {method: "PUT", url: "\($rt)/\(.id)"}} ]}
    ' "${SRC}/${rt}.ndjson" |
    while IFS= read -r bundle; do
        printf '%s' "$bundle" | curl -sSf -X POST \
            -H 'Content-Type: application/fhir+json' \
            --data-binary @- \
            "${BASE}" > /dev/null
    done
done
```

transaction はサーバの base に送信します (`POST [base]`)。これは
Bundle を送る標準の方法であり、内部の `PUT` エントリに新しい id を
割り当てることはありません。

#### ロード順だけでは足りない理由

上の順序は大半の reference 先を先にロードしますが、clinosim の出力
には必ず前方を指す reference が含まれます:

- `Encounter.diagnosis.condition` と `Encounter.reasonReference` は
  `Condition` を指し、`Condition.encounter` は `Encounter` を指し
  返す — 両方を満たす順序は存在しません。
- 同一ファイル内でも、`Location.partOf`・`Organization.partOf`・
  `DocumentReference.relatesTo.target` が同じファイルの後方の行を
  指すことがあります。

したがってサーバは、まだ存在しないリソースへの reference を受け付け
る必要があります。HAPI FHIR では
`hapi.fhir.enforce_referential_integrity_on_write=false` (上の
`docker run` で設定済み)、他のサーバではロード中だけ同等の書き込み
時 reference チェックを無効にしてください。全ファイルのロードが終わ
れば、すべての reference が解決します。

**大規模コホート — `$import`:**

Bulk Data `$import` では、サーバ自身が NDJSON ファイルを取得し、各行の `id` を保持するため、`PUT` と同じく reference が解決します。`clinosim load --method import` は、リソース型ごとの URL (`--source-base-url` に `/<type>.ndjson` を付けたもの) を並べた kick-off を 1 回送り、サーバが返す status URL をポーリングして、型ごとの結果を表示します。送るのはこれだけで、リソースの内容はこのコマンドからは送られません。

1\. サーバがファイルを取得できるようにします。`fhir_r4/` フォルダを HTTP で serve するか、ファイル名を変えずにオブジェクトストレージへアップロードします。HAPI FHIR は `Content-Type` が NDJSON・JSON・プレーンテキストのいずれでもないファイルを拒否します。素の `python3 -m http.server` は `.ndjson` を `application/octet-stream` で返すため、型を指定してください (別のターミナルで実行します。全インターフェースで待ち受けるので、ロード後に停止してください)。

```bash
cd jp-100/fhir_r4
python3 -I -c "import http.server as h; h.SimpleHTTPRequestHandler.extensions_map['.ndjson'] = 'application/fhir+ndjson'; h.test(h.SimpleHTTPRequestHandler, port=9000)"
```

2\. bulk import を有効にしてサーバを起動し (`hapi.fhir.bulk_import_enabled=true`。上の `docker run` のとおり)、次を実行します。

```bash
clinosim load jp-100 --server http://localhost:8080/fhir \
    --method import --source-base-url http://host.docker.internal:9000
```

`host.docker.internal` は、コンテナ内のサーバがホストマシンに接続するための名前です。Linux では `docker run` に `--add-host=host.docker.internal:host-gateway` を追加してください。

ジョブが完了し、全ファイルの全リソースが保存されたとサーバが報告した場合にだけ、終了コード 0 で終わります。`Retry-After` が指定する時間は待ちます (HAPI FHIR は 120 秒を指定するため、小さなコホートでも数分かかります)。`--import-timeout` 秒 (既定 3600) を過ぎると待つのをやめます。この場合もジョブはサーバ上で続き、メッセージに status URL が表示されます。`--header`、`--bearer-token-env`、`--types`、`--timeout`、`--max-retries`、`--dry-run` (送信せず kick-off の `Parameters` を書き出します) は上と同じように使えます。`--batch-size` と `--continue-on-error` は効果がありません。ヘッダが別の宛先に送られないよう、status URL の scheme・host・port は `--server` と一致している必要があります。

`--source-base-url` の URL には、ユーザ名・パスワード・クエリ文字列を含められません。そのため、ファイル URL ごとに署名を必要とするストレージはこの方法では使えません。

kick-off のパラメータ (`inputFormat` と、ファイルごとの `type` と `url` を持つ `input`) と status の報告形式は HAPI FHIR のもので、8.12.0 のソースで確認しています。他のサーバは異なるパラメータを必要としたり、結果を別の形式で返したりする可能性があります。その場合、コマンドは推測せずに失敗として報告します。

### 3. 検証

```bash
BASE=http://localhost:8080/fhir

# Patient カウント — プリセット population と一致するはず。
curl -s "${BASE}/Patient?_summary=count" | jq '.total'

# 生理由来の PT-INR observation を取得 (JP コホートは JP-CLINS の JLAC10 コード、
# US コホートは LOINC 6301-6 で符号化している)。
curl -s "${BASE}/Observation?category=laboratory&code=http://jpfhir.jp/fhir/clins/CodeSystem/JLAC10/JP_CLINS_ObsLabResult_CoreLabo_CS%7C2B030000002299857&_count=1" \
    | jq '.entry[0].resource | {id, valueQuantity, interpretation}'

# JP Core プロファイル宣言が round trip を生き残ったことを確認。
curl -s "${BASE}/Patient?_count=1" \
    | jq '.entry[0].resource.meta.profile'
```

## Option B — 他の FHIR R4 サーバ

Bulk Data の NDJSON を一括で取り込む [`$import`](https://hapifhir.io/hapi-fhir/docs/server_jpa/bulk_data_import.html)
オペレーションを持つ任意のサーバが同じ NDJSON ペイロードを
受け付けます。例:

- **HAPI FHIR** (OSS リファレンス、上で walk-through 済み)。
- **Microsoft FHIR Server** (Azure API for FHIR)。
- **Google Cloud Healthcare API FHIR store**。
- **InterSystems IRIS for Health FHIR Server** — `$import` サポート;
  ベンダードキュメント参照。これは準拠サーバの例として挙げているの
  であり、必須依存ではありません。

サーバが `$import` を実装していない場合、Option A の `PUT` による
手法 (リソースごとの 1 リクエスト、または `PUT` エントリの
transaction Bundle) は update-as-create をサポートする任意のサーバ
で動作しますが、wire オーバーヘッドが高くなります。

## サーバ設定のメモ

`clinosim load` は標準の FHIR REST インターフェースだけを使うため、いくつかの点はサーバ側の設定で決まります。大きなロードの前に確認してください。

- **まだロードされていないリソースへの reference。** clinosim の reference には、ロード順に関わらず前方を指すものがあります ([ロード順だけでは足りない理由](#ロード順だけでは足りない理由) 参照)。書き込み時に reference を検査するサーバは、これを拒否します。**HAPI FHIR** では `hapi.fhir.enforce_referential_integrity_on_write=false` を設定します (Option A のとおり、Docker イメージの環境変数)。CI ジョブが、この設定で起動した固定バージョンの HAPI FHIR イメージに、小さな US と JP のコホートを `clinosim load` でロードし、リソース数が NDJSON の行数と一致することを確認します。このジョブは毎晩と、ロード処理のコードを変更する pull request で実行されます。
- **クライアントが付ける id。** ローダは `PUT [type]/[id]` を送るため、サーバは update-as-create を受け付ける必要があります。HAPI FHIR は、数字だけではない id なら受け付け、clinosim の id はすべてこれに当たります。
- **1 つのデータセットに 1 つのサーバ・データベース・パーティション。** id はデータセットの中では一意ですが、データセットの間では一意ではありません。ローダの `PUT [type]/[id]` は、同じ id のリソースがあれば上書きします。施設のリソース (Practitioner、PractitionerRole、Location、Organization) はどのデータセットでも同じ架空の病院を表すので、設計上 id が同じです。患者のリソースも id が重なることがあります。40 人の US のデータセットを seed 42 と 43 で作ると 840 件 (Provenance、Observation、FamilyMemberHistory、RelatedPerson など)、seed 42 の US と JP では Patient を含む 585 件の id が重なりました。そのため、2 つ目のデータセットを同じ場所に入れると、1 つ目の記録がエラーなしに置き換わり、混ざります。データセットごとに別のサーバ・データベース・パーティションを使ってください。
- **その他の製品** (例: InterSystems IRIS for Health)。id の方針、書き込み時の reference 検査、プロファイル検証、Bundle の最大サイズは製品の設定です。ベンダーの文書を参照してください。本ガイドは、確認していない製品の挙動を記述しません。サーバが Bundle のサイズを制限している場合は `--batch-size` を小さくします。

## トラブルシューティング

### Reference integrity エラー

症状: `Invalid reference: Patient/… — no such resource`、または
(HAPI FHIR) `Encounter` のロード中に `HAPI-1094: Resource
Condition/… not found, specified in path: Encounter.reasonReference`。

原因: サーバが書き込み時に reference をチェックしており、ロード中の
リソースがまだロードされていないリソースを指している。このような
前方参照の一部は避けられない
([ロード順だけでは足りない理由](#ロード順だけでは足りない理由) 参照)。

修正: ロード中は書き込み時の reference チェックを無効にし (HAPI FHIR
では `hapi.fhir.enforce_referential_integrity_on_write=false`)、上の
loop の順序でロードする。以後の書き込みでチェックが必要なら、ロード
後に再度有効にする。

### reference が存在しない id を指す

症状: ロードは成功するが、`Encounter?subject=Patient/pt-…` などの
検索が何も返さない、または reference が未解決として表示される。

原因: リソースが `POST [base]/[type]` で作成されたため、サーバが新し
い id を割り当て、reference 中の clinosim の id がどれとも一致しなく
なった。

修正: ロードしたデータを削除し、上に示した
`PUT [base]/[type]/[id]` (または `PUT` エントリの transaction
Bundle) でロードし直す。

### JP Core プロファイル検証失敗

症状:
`MalformedResourceException: does not conform to profile
http://jpfhir.jp/fhir/core/StructureDefinition/JP_Patient`。

原因: ターゲットサーバに JP Core StructureDefinition リソースが
ロードされていないので、`meta.profile` に JP Core プロファイルを
宣言するあらゆるリソースで検証が失敗する。

修正: いずれか

- ingest サーバで strict profile validation を無効化 (smoke test
  最速);
- または <https://jpfhir.jp/fhir/core/> から JP Core プロファイル
  パックをサーバの terminology store にプリロード。

### Import job が失敗する・終わらない

症状: `clinosim load --method import` がジョブのエラーで終わる、または時間内にジョブが終わらなかったと表示する。

原因と対処:

- `Received HTTP … from URL` や接続エラー: サーバがファイルを取得できていません。サーバが動く場所から `--source-base-url` を確認してください。Linux のコンテナで `host.docker.internal` を使うには `--add-host=host.docker.internal:host-gateway` が必要です。
- `Received content type … from URL`: ファイルサーバが未対応の `Content-Type` を返しています。**大規模コホート** の手順のように、`.ndjson` を `application/fhir+ndjson` で返してください。
- kick-off が拒否される: bulk import が有効でない (`hapi.fhir.bulk_import_enabled=true`) か、サーバが別のパラメータを要求しています。
- 時間内に終わらない: `--import-timeout` を増やし、2 つ目のジョブを始める前にサーバのログを確認してください。

### Ingestion 後の決定性チェック

ingest したコホートがソースの tarball とバイト単位で一致 (round
trip) することを検証したい場合、エクスポートして diff:

```bash
curl -sSf "${BASE}/Patient?_count=99999&_format=ndjson" > exported/Patient.ndjson
# (resourceType ごとに繰り返し、元と sha256sum を比較)
```

エクスポート後の NDJSON の行順序はサーバ依存なので、diff 前に sort:

```bash
sort exported/Patient.ndjson > exported/Patient.sorted.ndjson
sort jp-100/fhir_r4/Patient.ndjson > original/Patient.sorted.ndjson
diff original/Patient.sorted.ndjson exported/Patient.sorted.ndjson
```

## 関連

- [FHIR R4 Bulk Data Access spec](https://hl7.org/fhir/uv/bulkdata/)
- [HAPI FHIR docs](https://hapifhir.io/hapi-fhir/docs/)
- [jpfhir.jp — JP Core FHIR プロファイル](https://jpfhir.jp/fhir/core/)
- clinosim [Reproducibility](development/reproducibility.ja.md) — 何か
  を ingest する前にソースコホートのバイト同一性を検証。
- clinosim [Evaluation](eval.ja.md) — ingest 前に `clinosim eval` で
  ソースコホートを採点することで、決定性 / 臨床 / locale に関する
  発見を、サーバのせいにする前に up-front で調査する。
