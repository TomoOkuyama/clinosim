<!-- README.md から抽出 (Issue #568 PR A2)。本ファイルの見出しが変更されたら README のポインタを更新。 -->

# テスト

```bash
source .venv/bin/activate

# マーカーではなくディレクトリで選ぶ: マーカーは網羅的でない
# (`-m unit` は tests/unit の約 2 割を取りこぼす)。CI が実行するのはディレクトリ単位。
pytest tests/unit -n 4                      # 約 17,000 テスト。直列合計で約 32 分なので xdist を使う
pytest tests/integration -n 4               # cross-module (reproduce.sh gate 含む)。直列合計で約 2.7 時間
pytest tests/e2e                            # E2E + golden テスト (CI は test_alpha_golden.py と test_identity_jp.py を実行)
pytest tests/regression -m regression       # narrative golden (後述)
pytest tests/invariants                     # record invariants (後述)

# カバレッジ
pytest tests/unit -n 4 --cov=clinosim
```

上記の合計時間は `.test_durations` に基づきます。これは CI が夜間にランナー上で計測したもので、実時間はこれをワーカー数とシャード数で割った値になります。

### CI のシャード分割

CI は `tests/unit` と `tests/integration` を一括では実行しません。`scripts/ci_split_by_file.py` が各ディレクトリを (unit は 2、integration は 4 の) シャードに、テストファイル単位で分割します。ファイルの重みは `.test_durations` にあるそのファイルのテストの合計で、重いファイルから順に最も負荷の低いシャードへ詰めます。このためファイルのセットアップは 1 つのシャードでしか走りません。unit のシャードは `-n 4 --dist=worksteal`、integration のシャードは `-n 4 --dist=loadfile` で実行します。

1 つのシャードをローカルで再現するには次のようにします (ここでは unit の 2 分割のうち 1 番目。integration のシャードなら `--splits 4` と `tests/integration` にします)。

```bash
pytest $(python scripts/ci_split_by_file.py --splits 2 --group 1 tests/unit) -n 4 --dist=worksteal
```

`--durations PATH` で別の durations ファイルを指定できます (既定はリポジトリ直下の `.test_durations`)。夜間ジョブが CI の実行結果から `.test_durations` を再生成し、変化があればプルリクエストを開きます。手で編集しないでください。ファイルに載っていない新しいテストファイルも実行され、重みは平均的なファイルとして扱われます。

### 再現性

clinosim は所与の `(seed, config, country, start, end, population)`
タプルに対して **byte-identical 出力** を MINOR release line 内で
保証します — 壁時計 / git 依存メタデータ (`fhir_r4/manifest.json` /
`fhir_r4/_generator_metadata.json` / `cif/metadata.json` /
narrative-pass `manifest.json`) は差分あり想定、
それ以外は完全一致でなければなりません。

いつでも検証:

```bash
bash scripts/reproduce.sh
```

スクリプトは locale ごと (デフォルト US + JP。JP には `--allow-legacy` を渡すが、これは JP-CLINS
パッケージが見つからない場合にだけ効く。nightly はパッケージを取得して
`CLINOSIM_JP_CLINS_PKG_DIR` を設定するので、JP もリリースと同じコードパスで走る) に
`clinosim simulate --format fhir` を 2 つの分離した temp ディレクト
リへ 2 回実行、各 NDJSON + CIF JSON を sha256 化し、hash リストを
diff します。exit 0 = byte-identical、exit 1 = 決定性回帰 (該当
ファイル名が diff に出力)。環境変数 `CLINOSIM_REPRO_COUNTRIES` /
`CLINOSIM_REPRO_POPULATION` / `CLINOSIM_REPRO_SEED` /
`CLINOSIM_REPRO_START` / `CLINOSIM_REPRO_END` でデフォルトを上書き
可能。

CI は全 push + PR で `tests/integration/test_full_reproducibility.py`
(integration ジョブ) 経由で実行し、`nightly.yml` の `reproducibility`
job も毎日実行するので、回帰がコードのランド前に merge gate を trip
します。

### narrative golden (`tests/regression`)

`tests/fixtures/patient_profiles/` の canonical patient profile には narrative
golden があり、CI が全 PR で比較します (AD-66、Issue #3982)。golden は 1 document
1 ファイル、`<profile>/<variant>/<document_id>.json` です。`<variant>` は `template`
または `llm-<tag>` (現状 `llm-mock`)。

```bash
export CLINOSIM_JP_CLINS_PKG_DIR=<package>            # JP profile に必要
pytest -m regression tests/regression -q              # 比較
clinosim regenerate-goldens --all                     # template golden を再生成
clinosim regenerate-goldens --all --provider mock     # llm-mock golden を再生成
clinosim regenerate-goldens --profile <p> --provider mock   # 1 profile・1 variant だけ
```

再生成は決定論的 (ファイル名は document id、キーはソート済み、末尾改行あり) で、
実行した profile と variant のディレクトリだけを書き換え、生成されなくなった
document のファイルを削除し、変更が無ければ no-op (`git status` がクリーン) です。
比較は document の欠落・余剰・変更のいずれでも失敗し、ファイル名を示します。PR
が変えるのは動かした document のファイルだけで、衝突するのは同じ document を
動かした 2 つの PR だけです。衝突は base 側のファイルを採り、rebase して該当
profile と variant を再生成して解消します。JSON を手で merge しないこと。

### レコード不変条件 (`tests/invariants`)

レコード不変条件 (時刻付き項目と encounter 期間・スナップショット・死亡との整合、重複 draw、重複する実行中成分) は、forced-scenario corpus と US・JP コホート (人口 200、seed 42) に対して、縮小のみ可能な baseline `tests/invariants/baseline.json` と比較して実行されます。合計が baseline を超えると失敗し、減る場合は通ります。baseline は 0 でない合計だけを保持し、載っていない規則は 0 として読みます。規則は `tests/invariants/rules/` の 1 モジュールとして registry が見つけるので、規則の追加で共有ファイルは編集しません (`tests/README.ja.md` を参照)。

```bash
pytest tests/invariants -q --tb=short       # 約 3 分
python -m tests.invariants --examples 3     # 合計が増えたときに件数と例を表示
```

CI は `ci.yml` の `invariants` ジョブで、全 pull request と push に対して `pytest tests/invariants` を実行します。unit / integration の shard と並列で動き (runner 1 台で約 3 分)、`CI result` ジョブの `needs` に含まれるため、合計を増やす pull request は merge できません。`nightly.yml` の `invariants` ジョブは同じコマンドを毎日実行しており、merge 後のツリーでの結果を比較できるよう残しています。

### ルールが発火しないのはなぜか (`clinosim simulate --decision-log`)

fired counter は経路が実行全体で何回動いたかを示し、構造化ログは実行が今何をしているかを示します。ある患者で 1 つのルールが働かなかった理由は、どちらにも出ません。患者単位の判断ログがそれに答えます (Issue #4594): 判断に至ったルールが、患者・受診・入院日・発火したか・その理由を記録します。既定は無効で、生成物を一切変えません。乱数を消費せず、シミュレーションのコードは読まず、ファイル名は `decisions.log` なので `run_corpus.py compare` も `scripts/reproduce.sh` のハッシュ (`*.json` と `*.ndjson` すべて) も対象にしません。

```bash
clinosim simulate -p 200 -s 42 --country US -o out --decision-log                       # すべてのルール
clinosim simulate -p 200 -s 42 --country US -o out --decision-log discharge.criterion   # 絞り込み
python -m tests.refactor_corpus.run_corpus corpus --country US --out out --counters c.json --decision-log  # シナリオごとに decisions.log
```

1 行 1 JSON オブジェクト: `rule`、`patient_id`、`encounter_id`、`day`、`fired`、`reason` とルール固有のフィールド。ルール名は fired counter と同じ名前空間です (`complication.hold.hold_anticoagulation` は counter `complication.stop_markers.hold_anticoagulation` と対応)。最初のルール群: `drug_safety.gate` (オーダーの薬剤安全性判定)、`complication.hold.<stop action>` (合併症の停止マーカー)、`discharge.criterion.<name>` (早期退院を止める、または在院上限で留める最初の退院基準)、`discharge.hold.aki` / `discharge.hold.protocol` / `discharge.hold.renal` (退院処方の保留)。ルールを足すには、判定がすでに計算されている箇所で、手元の値だけを渡して `clinosim.decision_log.decision(...)` を呼びます。

実例、シナリオ `bleed_stops_warfarin` (3 日目の消化管出血が抗凝固薬を保留する): 出血は何かを保留したか、ヘパリンのオーダーが薬剤安全性ゲートを通ったのはなぜか。

```bash
jq -c 'select(.rule | startswith("complication.hold"))' out/bleed_stops_warfarin/decisions.log
jq -c 'select(.rule == "drug_safety.gate" and .fired == false) | {candidate, encounter_id}' out/bleed_stops_warfarin/decisions.log
```

`reason` を持つ `fired: false` の行が「なぜ発火しないか」の答えです。`complication.hold.<action>` では `no_running_order_of_the_action_classes` です。

### リファクタリングの検証 (`scripts/refactor-diff.sh`)

リファクタリングは出力を一切変えてはならず、その証明は移したコードが実際に
実行された実行結果でしか成り立ちません。数百人のコホートは、1000 入院に 1 回
しか通らない経路に一度も到達しないまま byte-identical になり得ます。次の 3 つで
検証します (Issue #3976)。

- **強制シナリオのコーパス** — `tests/refactor_corpus/scenarios/`: シナリオごとに
  1 ファイル (`<NNN>_<id>.yaml`。`NNN` は出力順、全シナリオ共通のキーは
  `_defaults.yaml`)。シナリオを足す PR はファイルを 1 つ足すだけで他を編集しません。
  id の重複、id で終わらないファイル名、未知のキーはローダが失敗させ、ファイル名を
  示します。リファクタ
  リングで移しうる経路ごとに 1 つの強制入院 (合併症アクションの各種別、昇圧薬の
  開始、DKA の皮下注への移行、高カリウム血症 / AKI / 腎代替療法 / 乳酸への対応、
  各退院基準、院内感染、分娩様式、救急外来経由の入院) を US と JP で生成します。
  `run_forced` の上に作られ、合併症はテスト専用の
  `ForcedScenario.force_complications` で指定日に発症させます (これを読むのは
  `run_forced` だけです)。テスト専用の `force_death_day` は指定した入院日に死亡で
  終わる stay にし、`force_alive_through_day` は指定日まで入院・生存させます
  (Issue #4591。どちらも読むのは `run_forced` だけです)。
  `tests/refactor_corpus/run_corpus.py` が生成します
  (CIF、テンプレート narrative、FHIR R4。シナリオごとに 1 ディレクトリ)。
  `kind: stay_followup` のシナリオ (Issue #4351) は、強制入院を退院の後まで、
  前進ループ自身の手順で追います。患者キャッシュからの人物のプロファイル、入院、
  人物への書き戻し (`helpers._deactivate_to_layer1`)、`post_discharge_days` 日後の
  退院後外来、その後 `until` まで `followup_every_days` 日ごとの
  `followup_condition` の慢性疾患外来で、各外来はその年のプロファイルを同じ
  キャッシュから取ります。入院だけでは通らない、在宅薬の保留 (記録、翌年の
  プロファイルから除く、外来での再開) の経路に届きます。コーパスの実行時間は
  1 国あたり約 20 秒増えます。
- **発火カウンタ** — `clinosim/fired_counters.py`: 各経路が作用する箇所に
  `count("<path>")` を 1 つ置きます。カウンタは乱数を消費せず、CIF にも FHIR に
  も書かれず、実行の開始ごとにリセットされます。ランナーが出力ツリーの外の JSON
  サイドカーに書き出します。各シナリオは発火すべき経路を `expect` に列挙し、
  1 つでも発火しなければ `run_corpus.py check` が失敗します。未解決のバグで
  発火しない経路はシナリオに `expect: {xfail: {<path>: "#<issue>"}}` で印を付け
  ます (経路は `all` か国別リストに残します)。`check` はそれを `KNOWN DEFECT`
  と表示して失敗にはせず、発火した場合は修正と一緒に印を外すよう失敗にします。
  この検査は全 pull request でも実行されます。`tests/invariants/test_cohort_invariants.py`
  が、`invariants` ジョブがすでに生成しているコーパスのカウンタを検査する
  ため (Issue #4588)、期待経路を黙らせる挙動変更は `refactoring` ラベルの有無に
  関わらずここで失敗します。
- **比較** — `scripts/refactor-diff.sh <base> <head>` は 2 つのコミットを
  detached worktree に展開し、それぞれでコーパスと US / JP コホート (seed 42、
  人口は既定 200・上限 300、2025-07-01..2026-06-30、CIF と FHIR) を生成し、全
  ファイルを比較し (ログ、`_generator_metadata.json`、メタデータファイルの壁時計
  キーを除く)、差分と両コミットの発火カウンタを表示します。差分があるか、
  `<head>` で期待された経路が発火しなければ非ゼロで終了します。

```bash
scripts/refactor-diff.sh origin/master HEAD   # ノート PC で約 3 分
```

コーパス定義とランナーは `<head>` のものを両方のコミットに対して実行するので、
両者は同じシナリオを生成します。`<base>` はコーパスを含んでいる必要があります
(発火カウンタの無い base はカウンタ列に `-` を表示します)。CI ワークフロー
`refactor-diff.yml` は `refactoring` ラベルの付いたプルリクエストごとに、merge
base に対してこのスクリプトを実行します。リファクタリング PR は移す経路を挙げ、
その回数を引用します (「経路 X はコーパスで N 回、US コホートで M 回、JP コホート
で K 回発火し、両コミットで同一」)。0 回の経路は証明されていないので、先にそれ
を発火させるシナリオを追加します。

---
