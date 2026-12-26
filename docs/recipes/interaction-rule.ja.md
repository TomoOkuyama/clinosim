# Recipe: 相互作用 rule の追加

英語版: [`interaction-rule.md`](interaction-rule.md)。索引: [`README.ja.md`](README.ja.md)。

**追加するもの。** `clinosim/modules/drug_safety/reference_data/` のうち rule の種類に合う YAML ファイル (下表) に rule を 1 つ。引く出典と、rule が働くことを示すテストも付けます。各ファイルのスキーマは [`clinosim/modules/drug_safety/reference_data/README.ja.md`](../../clinosim/modules/drug_safety/reference_data/README.ja.md) にあり、このページでは複写しません。

**実例。** `fondaparinux-plus-heparin`。class × class rule (`lhs: anticoagulant.fxa`、`rhs: anticoagulant.heparin`、`severity: major`)。コミットしない使い捨てコピーに、新 class `anticoagulant.fxa` を持つ [薬剤の追加](drug.ja.md) の薬剤と共に追加しました。`source` は、fondaparinux sodium injection の米国添付文書 Section 7 (Drug Interactions、effective 2021-09-10) を openFDA で読んだ文: "Agents that may enhance the risk of hemorrhage should be discontinued prior to initiation of therapy with fondaparinux sodium unless these agents are essential."

## どのファイルか

| rule の内容 | ファイル | 読む側 | その種類のテスト |
|---|---|---|---|
| この class の 2 薬剤を併用しない | `contraindications.yaml` | `engine.check_pair`、`check_candidate_against_active` | `tests/unit/modules/drug_safety/test_engine_check_pair.py` |
| アレルギー記録のある患者に薬剤 class を投与しない | `allergy_contraindications.yaml` | `engine.check_candidate_against_allergies` | `tests/unit/modules/drug_safety/test_allergy_gate_2924.py` |
| 慢性疾患の状態 (ICD-10 prefix、任意で stage) で薬剤 class を投与しない | `disease_contraindications.yaml` | `engine.check_candidate_against_disease_state` | `tests/unit/modules/drug_safety/test_drug_safety_disease_state_1350.py`、`tests/unit/drug_safety/test_metformin_ckd_contraindication_1769.py` |
| ある年齢未満・ある性別には処方しない | `demographic_gates.yaml` | `demographic.check_demographic_gate` | `tests/unit/modules/drug_safety/test_demographic_gate.py` |
| 腎機能 (添付文書の eGFR またはクレアチニンクリアランスの上限) で持参薬・注文薬を保留する | `renal_medication_rules.yaml` | `admission_holds.py` (入院、退院、外来再評価) | `tests/unit/simulator/test_renal_hold_by_clearance_4394.py`、`tests/unit/modules/drug_safety/test_hold_sources_owned_4207.py` |
| 昇圧薬・強心薬の持続投与中は定時薬を保留する | `vasoactive_hold.yaml` | `vasoactive_hold.py` | `tests/unit/modules/drug_safety/test_vasoactive_hold_model_4209.py`、`tests/unit/simulator/test_vasoactive_hold_3233.py` |
| カリウム値で薬剤を保留しオーダーセットを出す | `hyperkalemia_response.yaml` | `hyperkalemia.py` | `tests/unit/drug_safety/test_hyperkalemia_response_2981.py` |

スキップされた薬剤の自然な代替は rule の `substitution_hint` です。新しい hint には `drug_substitution.yaml` の pool が要ります。rule は class で照合するので、既存 class を与えた薬剤はその class の全 rule を引き継ぎます。新しい薬剤には全 class を付与してください ([薬剤の追加](drug.ja.md))。

## 触るファイル (class × class rule、実例)

| # | ファイル | 入れるもの | 欠けた・誤ったときに落ちるテスト |
|---|---|---|---|
| 1 | `clinosim/codes/data/drugs.yaml` | rule が対象とする全薬剤に class (fondaparinux は `classes: ["anticoagulant.fxa", "anticoagulant"]`) | どの薬剤にも無い class を名指しする rule は、表を読み込む全テスト (`tests/unit/modules/drug_safety/test_engine_check_pair.py` など) で読み込み時に `ContraindicationsFile ... drug class 'anticoagulant.fxa' is not a class of any catalog drug` で失敗する |
| 2 | `clinosim/modules/drug_safety/reference_data/contraindications.yaml` | `id` (kebab-case、一意)、`lhs`、`rhs`、`severity`、`rationale` (`en`、`ja`)、`substitution_hint`、`source`。`exempt`、`keeps`、`yield_stop` はスキーマが述べる場合のみ | 綴り誤り・未知のキー・重複 id は同じエラー型で読み込み時に失敗する。その後 `check_pair("Fondaparinux", "Heparin")` は rule `fondaparinux-plus-heparin` で `major` を返した (`check_pair("Fondaparinux", "Enoxaparin")` も `major`。enoxaparin はヘパリンのため) |
| 3 | `clinosim/modules/drug_safety/reference_data/drug_substitution.yaml` | `substitution_hint` が新しい適応タグのときだけ | `substitution_hint` が `null` なら不要 |
| 4 | `tests/unit/drug_safety/` の新しいテスト | `check_pair(a, b).severity == "major"` と rule id、および許可されたままであるべき組 | なし: 自前のテストが無い rule に対して落ちる既存テストは無い (例の全 unit suite は [薬剤の追加](drug.ja.md) の YJ 固定値でだけ落ちた)。テストを書く責任は作成者にある |
| 5 | `tests/refactor_corpus/scenarios/<NNN>_<id>.yaml` (新規ファイル。番号はメンテナが割り当てる) | rule が働くべき強制 stay と、経路の fired counter を並べた `expect:` (gate は `drug_safety_gate.*`。`910_vte_doac_stops_home_aspirin.yaml` は `drug_safety_gate.yield.stopped.doac_plus_aspirin` を期待する)。[`docs/development/testing.md`](../development/testing.md) の「Refactoring proof」参照 | `python tests/refactor_corpus/run_corpus.py check <counters file>` が失敗し、fired しなかった counter を示す |

## 手順

1. rule の根拠の添付文書またはガイドラインを読み、`source` かコメントに該当文を引用する。
2. 薬剤に class (手順 1)、次に rule (手順 2)、次に hint (手順 3)。
3. unit test (手順 4) を実行して rule が働くのを見る。働いてはならない組も確認する。
4. stay で経路が働くべきなら corpus scenario (手順 5)。
5. コホート確認。

## 確認

```bash
pytest tests/unit/drug_safety tests/unit/modules/drug_safety tests/unit/modules/test_drug_safety_yaml_models.py tests/unit/codes/test_drug_classes_catalog_2298.py
python scripts/verify_medical_stats.py <cohort_dir> US   # JP も。自分の branch の p=1000 コホートで
```

`verify_medical_stats.py` は `contraindicated_pair_count (major + contraindicated)` を表示します。数えるのは期間が重なる別々の 2 薬剤の組で (同じ薬の 2 件目の依頼は組にしません)、0 のままでなければなりません (gate はその組を skip するので、0 でなければ処方が gate を通り抜けたことになります)。「この患者で rule が働かなかった理由」を見るには、`clinosim simulate --decision-log drug_safety.gate` で実行して `decisions.log` を読みます ([テスト](../development/testing.ja.md) の「ルールが発火しないのはなぜか」)。corpus の fired counter は経路が走った確認になります。

## rule が引くべき出典

作成者が読んだ添付文書 (US: FDA、openFDA または DailyMed 経由。JP: PMDA 添付文書) またはガイドライン、その節、引用した文。出典が支持しない severity が最も多いレビュー指摘です。`contraindicated`、`major`、`moderate`、`minor` のどれかを `rationale` に述べてください。
