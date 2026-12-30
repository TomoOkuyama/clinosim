# `clinosim/modules/drug_safety/reference_data/`

drug_safety モジュールの YAML スキーマ。5 ファイル
(`contraindications.yaml`, `disease_contraindications.yaml`,
`demographic_gates.yaml`, `allergy_contraindications.yaml`,
`drug_substitution.yaml`) は初回利用時に
(`functools.lru_cache` でキャッシュ)
`clinosim.datafiles.load_validated_yaml` 経由で load される。同関数は
`metadata` header を除き、[`../_models.py`](../_models.py) の
`extra="forbid"` Pydantic model (`ContraindicationsFile`,
`DiseaseContraindicationsFile`, `DemographicGatesFile`,
`AllergyContraindicationsFile`, `DrugSubstitutionFile`) で内容を検証する。typo、未知キー、薬剤
カタログに無い class / drug id、rule id の重複は load 時に
`pydantic.ValidationError` となる。

## 薬剤 class

薬剤の同定・alias・class は薬剤カタログ
(`clinosim/codes/data/drugs.yaml`、Issue #2298) にある。classifier は
自由記述の薬剤名を `clinosim.codes.drugs.identify_drug` で解決し
(id / 名称 / alias の完全一致 → 先頭語 → テキストに含まれる最長の
カタログ名または alias、ASCII は単語境界一致)、class を
`drug_classes` で解決する (ドット区切りの祖先も全て付与:
`anticoagulant.vka` → `anticoagulant`)。薬剤や class の追加は
カタログの編集で行う。

class 体系の規約:

- `anticoagulant.{vka, doac, heparin}`
- `antiplatelet.{cox_inhibitor, p2y12}`
- `nsaid.{non_selective, preferential_cox2, cox2_selective}` (Aspirin は
  `antiplatelet.cox_inhibitor` と `nsaid.non_selective` の両方に属する
  dual-class)
- `ccb.{dhp, non_dhp}`
- `beta_blocker.{cardioselective, non_selective}`
- `acei` / `arb` / `acei_arb` (両者に付く union tag)
- `potassium_supplement`, `electrolyte_supplement`
- `diuretic.{loop, thiazide, k_sparing}`
- `statin`, `cyp3a4_substrate`, `cyp3a4_inhibitor_strong`
- `xanthine_oxidase_inhibitor`, `thiopurine`, `immunosuppressant`
- `ssri`, `snri`, `maoi`, `antidepressant`, `atypical_antidepressant`,
  `antiparkinsonian`
- `benzodiazepine`, `anxiolytic`, `biguanide`, `lithium`
- `analgesic.non_opioid`, `macrolide`
- `antihypertensive`, `antiarrhythmic.class4`

**目安**: 薬剤が属する class は全て付与する。rule は class で照合
されるため、既存 class に追加した薬剤はその class を対象とする全 rule
を自動的に継承する。

## `contraindications.yaml`

class × class の禁忌 rule。rule の追加は YAML 編集のみ。

```yaml
rules:
  - id: <kebab-case の一意な識別子>
    lhs: <カタログ class tag>
    rhs: <カタログ class tag>
    severity: minor | moderate | major | contraindicated
    rationale:
      en: "<1 文の臨床的根拠>"
      ja: "<日本語訳>"
    substitution_hint: <任意の indication tag。代替薬が無ければ null>
    source: "<出典: ガイドライン / DDI データベース / 教科書>"
    exempt:                        # 任意 (Issue #3003): rule を適用しない組み合わせ
      - lhs: <lhs 側の薬剤の class>
        rhs: <rhs 側の薬剤の class>
        source: "<出典>"
    keeps: <lhs または rhs の class>   # 任意 (Issue #3923, #4249): どの経路でも残す側。他方の薬が外れる
    yield_stop:                    # 任意 (Issue #4249、keeps が必要): 入院中に外れる薬の中止
      intent: <order_intent の phrase key>   # 中止マーカーの intent ({day}、{drug} = 開始した薬)
      reason: <safety_text の phrase key>    # safety log の理由 ({drug})

discharge_reconciliation_rules: [<rule id>, ...]   # 退院処方で reconcile する rule (Issue #2713)
discharge_reconciliation_keeps_taken: [<rule id>, ...]   # 患者が服用している薬を残す reconcile rule (Issue #4284)

triple_therapy_after_acs:          # ACS 後に抗凝固薬 + DAPT で退院する場合の抗血栓療法 plan
  aspirin_days: <1 以上の int>
  p2y12_with_oac: <カタログ drug id>
  p2y12_dose: "<用量文字列>"               # 退院処方 item の用量
  p2y12_order_dose: "<用量文字列>"         # 入院中オーダー (Issue #3234)
  p2y12_order_frequency: "<頻度>"
  replaces_rules: [<rule id>, ...]         # plan が扱う抗凝固薬 + 抗血小板薬の rule
  rationale: {en: "...", ja: "..."}        # 注意 note / skip log の根拠
```

`discharge_reconciliation_rules` は `rules` で定義済みの rule id を
指す必要がある (`discharge_reconciliation_rules()` が読む)。
rule の `keeps` はその rule の (異なる) 二つの側のどちらかである必要がある
(`rule_keeps()` が読む。`discharge_reconciliation_keeps()` はそのうち
reconcile 対象の rule で、旧トップレベルの `discharge_reconciliation_keeps`
map に当たる)。`keeps` のない reconcile rule は先の item を残し、`keeps` の
ある rule はその class を残す (`anticoagulant-plus-nsaid` は抗凝固薬を残す)。
Issue #4249: 同じ `keeps` が入院中の開始も決める。開始を見送るのではなく、
他方の側の実施中の薬を中止する (`drugs_yielding_to`、`yield_stop` の phrase)。
Issue #4284: `discharge_reconciliation_keeps_taken` は
`discharge_reconciliation_rules` の rule を指す必要がある
(`discharge_reconciliation_keeps_taken()` が読む)。その rule
(`doac-plus-doac`) では、退院処方は先後に関わらず現在の常用薬である方を残し、
他方を外す (投与していなくても記録する)。どちらも服用していない、または両方
服用しているときは先の item を残す。
`triple_therapy_after_acs` は `triple_therapy_after_acs_plan()` が
読み、その `replaces_rules` も rule id を指す必要がある。Issue #3234:
`acs_antithrombotic_plan: true` のプロトコルでは、抗血小板薬オーダーを
止める判定がすべて `replaces_rules` のときに入院中も plan を適用する
(`acs_plan_action`)。

照合:
- **順序非依存**: `check_pair(A, B) == check_pair(B, A)`。
- **複数 rule hit**: 最も severity の高い rule を採用。
- **除外**: rule の `exempt` に一致する組み合わせ (`lhs` / `rhs` と同じ向き) は
  その rule に hit しない。例: `anticoagulant-plus-nsaid` でのヘパリンと
  抗血小板薬アスピリン。

`substitution_hint` は、`suggest_alternative` が
`drug_substitution.yaml` または疾患 YAML の `alternative_*` block
から代替薬を選ぶ際の prior となる indication tag を指す。

severity → default action (`allowed` はどの rule にも hit しない
場合の判定で、rule 側では指定できない):
| severity          | default_action    | narrative surface           |
|-------------------|-------------------|-----------------------------|
| `allowed`         | `emit`            | —                           |
| `minor`           | `emit`            | —                           |
| `moderate`        | `emit_with_note`  | MR.note に caution を付与   |
| `major`           | `skip`            | 代替薬 + skip log entry     |
| `contraindicated` | `skip`            | 代替薬 + skip log entry     |

## `disease_contraindications.yaml`

薬剤 class × 慢性疾患状態の rule。`check_candidate_against_disease_state`
が使用。

```yaml
rules:
  - id: <kebab-case の一意な識別子>
    drug_class: <カタログ class tag (codes/data/drugs.yaml)>
    disease_predicate:
      icd_prefix: [<ICD-10 prefix>]        # 必須、空不可
      stage_in: [<stage 文字列>]           # 任意 (Issue #1769)。entry が一致する stage を持つ必要あり
    severity: minor | moderate | major | contraindicated
    substitution_hint: <任意の indication tag>
    exclude_classes: [<カタログ class>]  # 任意 (Issue #3234): この class の薬剤には適用しない
    condition: {en: "...", ja: "..."}    # 必須 (Issue #3283): 疾患名。回避記録と記録文に書く
    rationale:
      en: "..."
      ja: "..."
    source: "..."
```

`active_conditions` の entry は ICD 文字列単体または `(code, stage)`
tuple。一致した rule は全て返され (rule ごとに `SafetyVerdict` 1 件)、
caller が最も高い severity を選ぶ。

## `demographic_gates.yaml`

年齢 / 性別による「そもそも処方してよいか」の rule。
`demographic.check_demographic_gate` が使用。

```yaml
rules:
  - id: <kebab-case の一意な識別子>
    drug_names: [<大小文字を区別しない部分一致 alias — EN / JA / 商品名>]
    min_age: <0 以上の int>        # 任意 — 患者はこの年齢以上である必要
    sex: male | female             # 任意
    exception_indications: [<ICD-10 prefix>]   # 任意の bypass
    severity: minor | moderate | major | contraindicated
    rationale:
      en: "..."
      ja: "..."
    references: "<出典>"
```

rule は `min_age` / `sex` の少なくとも一方で gate する必要がある。
上限年齢の gate は無い。

複数 rule が発火した場合は最も高い severity の判定を採用 (同順位は
先頭の rule)。

## `allergy_contraindications.yaml`

薬剤 class × 記録済みアレルギー rule (Issue #2924)。
`engine.check_candidate_against_allergies` が読む。

```yaml
rules:
  - id: <kebab-case の一意な識別子>
    allergen_code: "<modules/allergy/reference_data/allergens.yaml の医薬品アレルゲンの SNOMED code>"
    drug_classes: [<カタログ class tag>, ...]     # 候補薬がいずれかに属する
    exclude_classes: [<カタログ class tag>, ...]  # 任意: かつ、いずれにも属さない
    severity: minor | moderate | major | contraindicated
    rationale: {en: "...", ja: "..."}
    substitution_hint: <任意: suggest_alternative の indication tag>
    source: "<出典>"
```

患者に `allergen_code` の有効なアレルギー記録 (clinical status
`active`、refuted でない、「アレルギー歴なし」でない) があると rule が
発火する。`contraindicated` / `major` は薬剤を出さない
(`safety_skip_log` に記録し、`substitution_hint` の代替を
`suggest_alternative` が見つければ置換)。`moderate` / `minor` は注意
note 付きで出す。現行エビデンスで低リスクとされる交差反応 class
(ペニシリンアレルギーでのセフェム系、アスピリンアレルギーでの選択的
COX-2 阻害薬、サルファ剤系抗菌薬アレルギーでの非抗菌薬スルホンアミド)
は `moderate`。

## `drug_substitution.yaml`

汎用 indication → 代替薬 pool。疾患 YAML の `alternative_*` block
(`_indication_tag` 経由) の後、`None` を返す前に参照される。

```yaml
indications:
  <indication_tag>:
    description: "<1 行の説明>"
    not_for_classes: [<カタログ class>]  # 任意 (Issue #3234): この class の候補には代替薬を出さない
    alternatives:
      - drug_id: <clinosim/codes/data/drugs.yaml の id>   # 表示名 (en + ja) はカタログから解決
        default_dose: "<中立的な用量文字列>"
        default_route: "<PO | IV | SC | INH>"
        default_frequency: "<daily | bid | tid | qid | prn | q6h_prn>"
```

`suggest_alternative` は `alternatives` list を順に走査し、各候補を
`check_candidate_against_active` (ペアごとの `check_pair`) で caller の
active 薬と再照合する。最初に conflict の無い entry を採用する。

## `hyperkalemia_response.yaml`

入院中の K 高値への対応 (Issue #2981)。
`clinosim.modules.drug_safety.hyperkalemia` が読み、
`HyperkalemiaResponseFile` で検証する:

- `treat_threshold_mmol_l` — 休薬とオーダーセットを発動する K 値
  (mmol/L、6.0)。
- `hold_classes` — 結果時刻から退院まで休薬するカタログ class
  (`acei`、`arb`、`diuretic.k_sparing`)。
- `hold_while_high_classes` — 投与前の最新 K が閾値以上の間だけ休薬する
  カタログ class (`cardiac_glycoside`、Issue #3232)。休薬理由は投与前に
  結果が出た最新の K 値。`hold_classes` の投与の理由は休薬を始めた K 値
  (Issue #4764)。
- `potassium_raising_hold` — `classes` (K を上げる薬のカタログ class:
  `trimethoprim`、すなわちコトリモキサゾール) と `hold_at_or_above_mmol_l`
  (5.5、治療閾値より低い): 最後の K がこの値以上の間、その薬は退院処方と
  外来の処方更新から外す (Issue #5262)。
- `treatment.<US|JP>` — 単回オーダー: `drug_id` (カタログ)、`dose`
  (解析可能なオーダー用量、例 `1 g IV`)、`dose_text.{en,ja}`
  (各言語の用法指示)、`ongoing: true` (K 吸着薬) は閾値以上が続く日に
  繰り返す。インスリンとともに投与するブドウ糖は独立したエントリ
  (`dextrose_50`、50 mL 静注、Issue #3232)。

## `vasoactive_hold.yaml`

昇圧薬・強心薬の投与保留 (Issue #3233, #4209)。`clinosim.modules.drug_safety.vasoactive_hold` が読み、`VasoactiveHoldRules` で検証する:

- `trigger_classes` — 持続静注が保留の契機になるカタログ class (`inotrope`、`vasopressor`)。
- `held_classes` — 持続静注の間、予定投与を保留するカタログ class (`antihypertensive`、`beta_blocker`、`diuretic`、`nitrate`)。
- `reason` — `locale/shared/medication_hold_reasons.yaml` のキー。英語と日本語の表示はそこにある。

## `low_sodium_hold.yaml`

入院の投薬記録での、低ナトリウム時の保留 (Issue #5346)。

| キー | 意味 |
|---|---|
| `lab` | ナトリウムの検査名 (`Na`)。 |
| `hold_below_mmol_l` | 投与前に結果が出た直近のナトリウムがこの値 (mmol/L) を下回る間、投与を保留する。添付文書は値を示さないので、モデル上の選択である。 |
| `classes` | 保留する薬剤 class (`diuretic.thiazide`)。未知の class は読み込みで止まる。 |

## `renal_medication_rules.yaml`

入院時と退院時の腎機能による保留の薬剤一覧 (Issue #2296, #3641。Issue #4207 で `clinosim/simulator/reference_data/` から変更せずに移した)。`clinosim.modules.drug_safety.admission_holds` が読み、`RenalMedicationRules` で検証する:

- `renal_drugs` — 一覧が扱う薬剤 (カタログ id または名前)。どれも下のキーのいずれかに規則を持つ (Issue #4623: 以前の `hold` / `reduce` の区分は何も決めないため廃止した。添付文書が保留としない継続中の在宅薬は在宅での用量、または区分の用量でオーダーする。Issue #4307、#4432)。一覧の薬を入院時・退院時 (`simulator/discharge_rx.py::renal_hold_drugs`)・腎機能による保留を見直す外来受診で腎機能を理由に保留するかは、下の 3 つのキーで、判断時点の患者の eGFR またはクリアランスにより決める (`admission_holds.has_renal_list_hold`、Issue #4394、#4548)。どれにもない薬と国の組み合わせは腎機能を理由に保留せず、CKD の診断コードや単位のない腎機能状態は読まない。
- `admission_hold_reason` — 保留した薬に記録する理由。`locale/shared/medication_hold_reasons.yaml` のキー。
- `withhold_max_egfr` — 薬剤 → 国 (`US` / `JP`) → 添付文書が eGFR で示す上限 (mL/min/1.73 m2。メトホルミン)。判断時点のクレアチニンから国の推算式で求めた eGFR を四捨五入した値がそれ以下なら保留する (「30 未満」は 29)。値ごとに添付文書の記載をコメントで引用する (Issue #4548)。
- `withhold_max_crcl` — 薬剤 → 国 (`US` / `JP`) → 添付文書のクレアチニンクリアランスの上限 (mL/min)。判断時点の Cockcroft-Gault クリアランスを四捨五入した値がそれ以下なら保留する (「30 mL/min 未満」は 29)。値ごとに添付文書の記載をコメントで引用する (Issue #4394)。
- `severe_renal_impairment` — `drugs`: 国 → 添付文書が値を示さずに重度 (または進行した) 腎障害で禁忌または推奨しないとする薬。`max_crcl`: 国 → 重度の腎障害とみなすクリアランス (US: FDA の腎機能障害ガイダンス Table 1 の 30 mL/min 未満。JP: 同じ値で、ファイル内で needs-source と明記)。同じ薬と国は 3 つのキーのどれか 1 つにだけ置ける。値がないとき (クレアチニン・体重・適用できる推算式がない) は保留しない (Issue #4548)。

## rule の追加手順

種類ごとの触るファイル、手順を飛ばしたときに落ちるテストを実測した実例、確認方法は recipe [`docs/recipes/interaction-rule.ja.md`](../../../../docs/recipes/interaction-rule.ja.md) にある (新しい class が要る薬剤: [`docs/recipes/drug.ja.md`](../../../../docs/recipes/drug.ja.md))。各ファイルのスキーマは上の節。

英語版: [`README.md`](README.md)。
