<!-- README.md から抽出 (Issue #568 PR A)。本ファイルの見出しが変更されたら README のポインタを更新。 -->

# モジュールアーキテクチャ

> **注:** 以下のフォルダマップは概念構造を示すもので、コード数や
> 詳細ファイルリストの一部は執筆時点のスナップショットです。canonical
> なモジュール一覧・数は [`../../MODULES.md`](../../MODULES.ja.md)、
> 各コード数の現在値は
> [`../../clinosim/codes/README.md`](../../clinosim/codes/README.ja.md)
> 参照。

```
clinosim/
├── codes/                    # ★ 国際コードシステム + 多言語 display (locale 非依存)
│   ├── data/                 # コード体系ごとに 1 つの YAML (icd-10-cm / icd-10 / loinc / jlac10 /
│   │                         #          rxnorm / yj / cpt / k-codes / snomed-ct /
│   │                         #          hot7 / cvx / HL7 terminology / JP-CLINS eCS /
│   │                         #          A1-A15 migration cohort — clinosim/codes/README.md 参照)
│   └── loader.py             # lookup(system, code, lang) API
│
├── locale/                   # 国/文化固有データ
│   ├── jp/, us/
│   │   ├── names.yaml        # 氏名 (姓 + 名 + 読み)
│   │   ├── addresses.yaml    # 47 都道府県 / 50 州 + ZIP
│   │   ├── demographics.yaml # 年齢分布、incidence
│   │   ├── formatting.yaml   # 日付/単位フォーマット
│   │   ├── reference_range_lab.yaml  # JCCLS / Tietz 基準範囲
│   │   └── code_mapping_*.yaml  # 内部検査名 → 標準コード
│   └── shared/
│       ├── chronic_followup.yaml      # 慢性疾患別外来パターン
│       ├── chronic_medications.yaml   # 家庭薬 + monitoring
│       └── naming_rules.yaml          # 氏名生成規則
│
├── config/                   # 病院設定 YAML
│   ├── hospital_operations.yaml  # 50 床コミュニティ病院 (デフォルト)
│   ├── hospital_small.yaml       # 10 床クリニック
│   ├── hospital_large.yaml       # 200 床地域病院
│   ├── llm_service.yaml          # LLM (ローカル Ollama デフォルト)
│   ├── llm_service.bedrock.yaml  # AWS Bedrock
│   └── llm_service.sakura.yaml   # Sakura Cloud Ollama
│
├── types/                    # データ型定義 (Pydantic / dataclass)
│   ├── config.py             # SimulatorConfig
│   ├── patient.py            # PatientProfile, ChronicCondition
│   ├── clinical.py           # PhysiologicalState (19 変数), ClinicalDiagnosis
│   ├── encounter.py          # Encounter, Order, VitalSignRecord, MAR
│   ├── identity.py           # NationalIdentity, InsuranceEnrollment, IdentityTimeline
│   └── output.py             # CIFDataset, CIFPatientRecord, CIFMetadata
│
├── modules/                  # 機能モジュール (41 パッケージ、各 README 有)
│   ├── disease/              # 疾患 YAML プロトコル
│   ├── encounter/            # ED/外来症例 YAML
│   ├── physiology/           # 19 変数の状態モデル + lab/vital 導出
│   ├── clinical_course/      # 6 archetype + 合併症 + 診断フィードバック
│   ├── diagnosis/            # ベイジアン鑑別 (LR table)
│   ├── observation/          # 3 層 lab noise + フラグ
│   ├── order/                # Lab/薬剤/画像オーダー + 結果遅延
│   ├── procedure/            # 手術 + ベッドサイド + リハビリ
│   ├── population/           # 集団/世帯生成 + ライフイベント
│   ├── patient/              # Layer1 → Layer2 activator
│   ├── staff/                # 病院スタッフ roster + 割り当て
│   ├── facility/             # 病院 state + M/M/1 queueing
│   ├── healthcare_system/    # 国別パラメータ (JP / US)
│   ├── identity/             # 住民識別子 & 保険番号 (既定で有効; JP は opt-out 可)
│   ├── output/               # CIF / FHIR R4 / CSV + 臨床文書
│   │   ├── cif_writer.py              # CIF structural writer
│   │   ├── fhir_r4/                   # FHIR R4 Bulk NDJSON (DocumentReference 含む)
│   │   ├── csv_adapter.py             # CSV テーブル
│   │   └── hospital_course_extractor.py  # ★ 決定的イベント抽出
│   ├── llm_service/          # LLM アクセス全部 (AD-11)
│   │   ├── engine.py                  # LLMService, LLMTaskType, LLMResponse
│   │   ├── factory.py                 # YAML → LLMService
│   │   ├── prompt_registry.py         # ★ YAML ベースプロンプトテンプレート
│   │   ├── cache.py                   # ★ SHA256 disk cache
│   │   ├── providers/                 # ★ プラグ可能 provider サブパッケージ
│   │   │   ├── base.py                # LLMProvider Protocol + ProviderResponse
│   │   │   ├── ollama.py              # ローカル Ollama
│   │   │   ├── bedrock.py             # AWS Bedrock (boto3 遅延 import)
│   │   │   ├── vllm.py                # vLLM (OpenAI 互換サーバ)
│   │   │   └── mock.py                # 決定的テスト provider
│   │   └── prompts/                   # ★ プロンプトテンプレート YAML tree (ja/ + en/、同名ファイル)
│   │       ├── ja/
│   │       └── en/
│   │           ├── narrative_seed.yaml          # section 単位の fallback プロンプト
│   │           └── narrative_seed_bundle.yaml   # 主経路: 1 文書の全 section を 1 呼び出しで生成
│   └── validator/            # 公開ベンチマークとの比較
│
├── simulator/                # トップレベルオーケストレーション (数十ファイルを phase / pipeline / dispatch 別に分割)
│   ├── engine.py             # run_beta, run_forced (C2 分割後の thin façade)
│   ├── _setup.py             # pre-flight / cohort cache / time-range helpers (C2a)
│   ├── _dispatch.py          # 病院イベント dispatcher + overlap 処理 (C2b)
│   ├── phases/               # _forward_loop.py (run_forward_loop: 全 phase を 1 本の月次ループで前進)
│   │                         #   + phase 別 schedule/dispatch: healthcare_calendar, post_discharge, readmission, ed_slot,
│   │                         #   preoperative (待機入院前の術前外来), wound_followup (縫合後の抜糸来院)
│   ├── inpatient.py          # 入院シミュレーション (_simulate_patient)
│   ├── emergency.py          # ED 訪問
│   ├── outpatient.py         # 外来訪問
│   ├── perinatal.py          # 産科 / 新生児 encounter shell
│   ├── enrichers.py          # Enricher registry (POST_POPULATION / POST_ENCOUNTER / POST_RECORDS)
│   ├── daily_loop.py         # 入院日次 tick
│   ├── discharge_gate.py     # 退院可否評価
│   ├── vitals_pipeline.py / medication_pipeline.py / lab_pipeline.py  # 日次 pipeline
│   ├── helpers.py            # Layer-2 → Layer-1 書き戻し、副疾患選択、投与経路 等
│   └── cli.py                # CLI エントリ (simulate/generate、narrate、export-fhir、…)
│
├── audit/                    # `clinosim audit` フレームワーク: モジュールごとの audit plug-in (AD-60)
├── eval/                     # `clinosim eval`: 生成コホートの structural / clinical / locale スコア
├── benchmarks/               # ベンチマーク harness
├── dataset/                  # `clinosim dataset`: 名前付きプリセットのデータセット builder
├── countries/                # 国コード判定と国別パッケージ
├── api.py                    # 固定された公開 plug-in API (enricher、bundle builder、audit module)
├── decision_log.py           # 患者ごとの決定ログ (`simulate --decision-log`)
├── fired_counters.py         # 1 回の実行で名前付きコードパスが何回動いたか
│
└── tests/
    ├── unit/                 # モジュール単体テスト
    ├── integration/          # cross-module 統合テスト
    └── e2e/                  # E2E + golden ファイルテスト
```

各モジュールは **README.md** を持ち、目的・設計原則・API・データ
構造・拡張手順を文書化。

---
