# `clinosim.modules.drug_safety`

クラスベースの禁忌併用ゲート + 代替薬 substitution。

## 1. 目的

実 EHR の CPOE (Computerized Physician Order Entry) が処方時点で禁忌
併用を防ぐのと同様に、生成される CIF/FHIR 記録に禁忌併用が現れないよう
にする。 修正前は US p=10,000 コホートで ~150 件の禁忌ペア
(warfarin+aspirin、warfarin+NSAID、β遮断薬+非DHP CCB、ACEi/ARB+K 補充)
が発生していたが、simulator の処方経路 (入院時 / daily loop / ED /
退院処方 / 予防投与) と `patient` activator から呼び出される class ベースの
rule engine によって 0 件に低減する。薬剤 × 疾患状態
(`check_candidate_against_disease_state`)、薬剤 × 年齢/性別
(`check_demographic_gate`)、薬剤 × 記録済みアレルギー
(`check_candidate_against_allergies`、Issue #2924) の禁忌 gate も併せて提供する。

## 2. スコープ

**含まれる**:
- Rule engine: class × class 禁忌 lookup と severity 判定
  (allowed / minor / moderate / major / contraindicated)。
- 薬剤 class × 慢性疾患状態 rule (`disease_contraindications.yaml`、
  Issue #1392 / #1350、stage 条件 `stage_in` は Issue #1769)。
- 年齢 / 性別 gate (`demographic_gates.yaml`、Issue #1316 / #1328)、
  ICD prefix の `exception_indications` で bypass。
- 薬剤 class × 記録済みアレルギー rule (`allergy_contraindications.yaml`、
  Issue #2924): `modules/allergy/reference_data/allergens.yaml` の各医薬品
  アレルゲンを、回避 (block) または注意 (caution) とする class に対応付け、
  交差反応は現行エビデンスに従う。
- 薬剤 class × 妊娠 rule (`pregnancy_contraindications.yaml`、Issue #5083、
  `check_candidate_against_pregnancy`・`pregnancy_skip_verdict`): NSAIDs は
  妊娠 20 週 (満週数) 以降 (米国 FDA 医薬品安全性情報、2020 年 10 月 15 日。
  抗血小板薬としてのアスピリンは例外)、ACE 阻害薬・ARB・ワルファリンは全期間。
  週数は患者の妊娠期間の最終月経日から発注時点まで数える
  (`gestational_weeks`)。ED の発注・持ち帰り処方の gate、入院・退院の発注 gate、
  退院処方、外来の処方更新、休薬した薬の再開に適用する。NSAID は持ち帰り処方・
  院内オーダー・退院処方でアセトアミノフェン (`pain_management`) に置き換える。
- 入院中の高カリウム血症対応 (`hyperkalemia.py`、
  `hyperkalemia_response.yaml`、Issue #2981): 血清 K >= 6.0 mmol/L の
  結果 (溶血 `H*` / `L*` の検体は根拠にせず再採血する、Issue #3452) が出たら、その時刻以降退院までの ACE 阻害薬・ARB・K 保持性利尿薬の
  投与をすべて休薬し、ジゴキシンは最新の K が 6.0 mmol/L 以上の間だけ休薬
  する (MAR の status `held`、理由は `K <値> mmol/L`、経過記録の計画に `休薬: ...` /
  `Held: ...` と記載。ACE 阻害薬・ARB・K 保持性利尿薬は休薬を始めた K 値 (Issue #4764)、
  ジゴキシンは投与前の最新 K 値 (Issue #3232))。閾値に
  達した日ごとに国別の治療オーダーセット (グルコン酸カルシウム、
  レギュラーインスリン、50% ブドウ糖液 50 mL、K 吸着薬) を単回投与で出す (翌日以降も閾値以上が続く間は
  K 吸着薬のみ再オーダー)。入院 daily loop から呼ばれ、
  RNG は消費しない。
  外来 (Issue #4759, #4873): 受診時の処方更新は、読んだ K が同じ 6.0 mmol/L 以上の間、
  `hold_classes` の薬剤を外す (`holds_outpatient_renewal`)。この受診では K の
  再検も出し (`is_potassium_recheck_due`)、結果が閾値を下回れば処方更新に再び
  含める。薬剤は現在の服用薬のまま残る。独自の乱数は使わない。
  各経路が読む K (規則は共通: オーダー・処方を書く時点までに結果が出ている溶血でない最新の K):
  - 入院 MAR: 各投与予定は、それより前に結果が出たその入院の最新の K を読む
    (`PotassiumHold.history`)。`hold_classes` の休薬は閾値以上の最初の結果から入院中続く。
  - 退院処方: 退院時のその入院の最後の K を読み (`note_discharge_potassium`)、閾値以上なら
    `hold_classes` の薬剤を処方から外す (カウンタ `discharge.hold.potassium`、理由
    `K <値> mmol/L` の休薬を記録)。同じ呼び出しでその K を患者の外来受診台帳に記録する。
  - コトリモキサゾール (Issue #5262): `potassium_raising_hold.classes` の薬剤
    (class `trimethoprim`。トリメトプリムが上皮型ナトリウムチャネルを阻害して K を上げる)
    は、同じ K が下位の `potassium_raising_hold.hold_at_or_above_mmol_l`
    (5.5 mmol/L。米国の添付文書は数値を示さないため clinosim の設定値) 以上の間、
    退院処方と外来の処方更新から外す。退院の休薬はカウンタ
    `discharge.hold.potassium` を共用し、`holds_outpatient_renewal` が両方の規則を持つ。
    入院中の MAR では休薬しない。
  - 外来の処方更新: その受診自身の K を最初に読む (`potassium_at`)。処方は到着時ではなく
    その結果が出た時刻に書く。受診自身の結果が無ければ受診台帳
    (`OutpatientVisitLedger.last_potassium`、前回の外来、または直近の入院の退院時に記録した K) を読む。
  カリウム補充薬 (`potassium_chloride`、class `potassium_supplement`) は、より低い
  独自の規則 (`potassium_supplement_hold`、Issue #4758) で休薬する。投与前に
  結果が出ている溶血でない最新の K が 5.0 mmol/L 以上の間 (ADA / EASD / JBDS /
  AACE / DTS の合意報告 2024: 補充は「血清 K が 5.0 mmol/l を下回ってから開始」)
  と、最初の K 結果が出るまでは投与を保留し (理由は `K <値> mmol/L`、または
  `awaiting_result_reason`)、K が基準を下回れば再開する。この規則がすべての K
  結果を見られるよう、入院の保留状態 (`PotassiumHold`、K が 6.0 に達するまで
  `since` は `None`) は最初の応答から存在する。
  その日の遅い時刻に採血した K は翌日の結果と一緒に結果が出るため、その日の投与は
  すでに記録されている。結果が保留状態の履歴に入った時点で
  `hold_supplement_doses_after_late_results` がその後に予定された補充薬の投与を
  判定し直し、同じ理由で保留する (Issue #4783、カウンタ
  `mar_hold.potassium.late_result`)。
- 添付文書の 1 日最大用量 (`daily_maximum.py`、Issue #4907): `limit_to_daily_maximum(mars, until)` は、薬の投与を連続した窓(アセトアミノフェンは 24 時間で 4000 mg。全てのオーダー・経路・製品を合わせ、配合剤はアセトアミノフェン含量で数える。`reference_data/label_daily_maximum.yaml`)で添付文書の最大量以内にする。最大量を超える投与は、窓の最も早い投与が窓から出るまで遅らせ(`max_delay_minutes` 以内、退院後にはしない)、それ以上なら「添付文書の1日最大用量に達するため」の理由で保留にする。入院の記録をまとめるとき(`simulator/inpatient.py`)に呼ぶ。乱数は使わない。
- MAR の投与保留 (`mar_holds.py`、Issue #4135): `mar_hold_reason(drug,
  scheduled, holds, flags=None)` が予定投与を保留するかを、固定順の 5 つの
  チェック (昇圧薬・強心薬の持続静注、ナトリウム、カリウム、AKI、乳酸) で判定する。
  当てはまったチェックはそれぞれ `mar_hold.<kind>` を数え、最後に当てはまった
  チェックが理由になる。`MarHolds` (持続静注、昇圧薬の規則、カリウムによる
  休薬、AKI の経過、乳酸の経過、ナトリウムの経過) は `generate_mar` の呼び出しごとに 1 回作り、
  `mar_hold_flags(drug, holds)` (その薬を保留しうるチェック) はオーダーごとに
  1 回評価する。昇圧薬の規則はここが持ち (`vasoactive_hold.py`、Issue #4209:
  `vasoactive_infusions`、`vasoactive_hold_reason`、`is_vasoactive_infusion`、
  `load_vasoactive_hold_rules`。YAML は `reference_data/vasoactive_hold.yaml`、
  model は `VasoactiveHoldRules`)、呼び出し側が引数で渡す
  (`MarHolds.vasoactive_rule`)。RNG は消費しない。
- 代替薬 substitution: Issue #437 の dead-data `alternative_*` block
  を revive + 新規 `modules/drug_safety/reference_data/drug_substitution.yaml`。
- CIF trace (`PatientProfile.safety_skip_log`)。
- Narrative 統合 (4 layer 全て)。
- MedicationRequest.note[] passthrough (moderate DDI caution)。
- AD-60 スタイルの audit 関数 (stand-alone、audit registry には未登録)。

**含まれない (未実装)**:
- `DetectedIssue` FHIR リソースの emit (実 CPOE は skip した order の
  痕跡を残さない; DetectedIssue は薬剤師 review workflow の産物)。
- `allow_if_indication` whitelist (post-PCI+AF、機械弁例外)。
- `antibiotic` モジュール統合。
- 慢性薬の substitution (activator は skip-only)。
- LLM production 評価 (H100 clinician-eye review)。

## 3. 公開 API

```python
from clinosim.modules import drug_safety

# ペア判定 — 順序非依存、RNG 非消費
verdict = drug_safety.check_pair("Warfarin", "Aspirin")
# → SafetyVerdict(severity="contraindicated", rule_id="vka-plus-antiplatelet", ...)

# 複数 active 薬との判定 — caller の loop から使用
verdicts = drug_safety.check_candidate_against_active(
    "Ibuprofen", ["Warfarin", "Amlodipine"],
)  # → [SafetyVerdict(...)] (allowed 以外のペアごとに 1 件)

# 代替薬選択 — disease_ctx 優先、次に共有 pool
alt = drug_safety.suggest_alternative(
    "Ibuprofen", "pain_management",
    active_meds=["Warfarin"], disease_ctx=protocol, country="us",
    allergen_codes=codes,  # アレルギーのある代替薬は選ばない
)  # → AlternativeDrug(drug="Acetaminophen", ...)

# 候補薬の照合相手の名前: 持参薬(空の名前と `exclude` が除く名前を除く)に実行中の名前を続ける (Issue #4191)
active = drug_safety.active_medications(patient, ["Heparin"])

# P2Y12 阻害薬なしで DOAC と重なる aspirin (退院処方と年次の持参薬)
drug_safety.aspirin_beside_doac("Aspirin", ["Apixaban"])  # → SafetyVerdict(rule_id="doac-plus-aspirin", ...)

# 薬剤 × 慢性疾患状態 — entry は ICD 文字列または (code, stage) tuple
verdicts = drug_safety.check_candidate_against_disease_state(
    "Ibuprofen", ["I50.9"],
)  # → [SafetyVerdict(rule_id="nsaid-in-heart-failure", ...)]

# 薬剤 × 記録済みアレルギー — entry は有効なアレルギー記録の allergen code
# (NKA、resolved、refuted は除く)
codes = drug_safety.allergy_entries(patient.allergies)   # → ["764146007"]
verdicts = drug_safety.check_candidate_against_allergies("Amoxicillin", codes)
# → [SafetyVerdict(rule_id="penicillin-allergy-penicillins", severity="contraindicated", ...)]
drug_safety.allergy_skip_verdict("Ibuprofen", patient.allergies)  # 回避 verdict か None
drug_safety.conflict_display(verdict)  # → ("Penicillin allergy", "ペニシリンアレルギー")
# 薬剤-疾患の判定は rule の疾患名を返す (Issue #3283)
drug_safety.conflict_display(hf_verdict)  # → ("heart failure", "心不全")
# 入院中の gate: 投与中の薬剤の新規オーダーはその用量・速度の変更であり、
# その薬剤自身とは照合しない (Issue #3283)。既定は off。
# ED の治療 gate も使う (Issue #3310): ACS 疑いの aspirin 負荷量と常用 aspirin は再投与。退院処方は off のまま
drug_safety.check_candidate_against_active("Heparin increase_rate_by_20%", ["Heparin"], same_drug_reorder=True)  # → []

# 年齢 / 性別 gate
dv = drug_safety.check_demographic_gate(
    "Aspirin 325mg", patient_age=8, patient_sex="M", indication_codes=None,
)  # → DemographicVerdict(severity="contraindicated", rule_id="aspirin-pediatric-reyes", ...)

# 退院処方で reconcile する rule id (contraindications.yaml)
drug_safety.discharge_reconciliation_rules()  # → frozenset[str]
# 両辺が異なる reconcile rule は残す class を持つ (Issue #3923): {"anticoagulant-plus-nsaid": "anticoagulant"}
drug_safety.discharge_reconciliation_keeps()  # → dict[str, str]
# 候補が reconcile の verdict に負ける / 残る (同 class の重複、または残す class でない側)
drug_safety.reconciliation_drops_candidate(verdict, "Celecoxib")  # → True
drug_safety.reconciliation_keeps_candidate(verdict, "Enoxaparin")  # → True
# 患者が服用している薬を残す reconcile rule (Issue #4284): {"doac-plus-doac"}
drug_safety.discharge_reconciliation_keeps_taken()  # → frozenset[str]
drug_safety.reconciliation_keeps_taken(verdict)  # → doac-plus-doac の verdict で True
# どの経路でも残す側 (rule の `keeps`、Issue #4249) と、その側の薬を入院中に
# 開始したときに外れる実施中の薬 (day loop が中止する)
drug_safety.rule_keeps()  # → {"anticoagulant-plus-nsaid": "anticoagulant", "doac-plus-aspirin": "anticoagulant.doac"}
drug_safety.drugs_yielding_to("Heparin 80U/kg IV bolus", ["Loxoprofen", "Acetaminophen"])  # → [("Loxoprofen", verdict)]
drug_safety.yield_stop_intent("anticoagulant-plus-nsaid")  # → 中止マーカーの order_intent phrase key
drug_safety.yield_stop_entry(verdict, encounter_id=..., stopped="Loxoprofen", kept="Heparin", at=..., hospital_day=3)  # → SafetySkipEntry (switch)

# Utility
drug_safety.resolve_classes("warfarin")   # → ["anticoagulant.vka", "anticoagulant"]
drug_safety.canonical_name("ワルファリン")  # → "Warfarin"
drug_safety.japanese_display("Aspirin")   # → "アスピリン"
```

`__all__` の全体: 関数 `check_pair`,
`check_candidate_against_active`,
`check_candidate_against_disease_state`, `check_demographic_gate`,
`check_candidate_against_allergies`, `allergy_entries`,
`allergy_skip_verdict`, `conflict_display`, `condition_entries`,
`suggest_alternative` (`active_meds` の薬は返さない、Issue #4249),
`discharge_reconciliation_rules`, `discharge_reconciliation_keeps`,
`reconciliation_drops_candidate`, `reconciliation_keeps_candidate`,
`discharge_reconciliation_keeps_taken`, `reconciliation_keeps_taken` (Issue #4284),
`rule_keeps`, `drugs_yielding_to`, `yield_stop_intent`,
`yield_stop_entry` (Issue #4249),
`resolve_classes`, `canonical_name`, `japanese_display`,
`rule_kind` (verdict の `rule_id` が allergy / disease / interaction の
どの種別か)、ACS 抗血栓計画の helper `acs_plan_action`,
`acs_plan_verdict`, `acs_plan_p2y12_alternative`,
`acs_plan_p2y12_names`、抗血栓 3 剤併用の退院時制限
`limit_triple_antithrombotic` (`engine.py`、Issue #4004。退院時処方と
常用薬の有効化から呼ばれる)、型
`SafetyVerdict`, `SafetySkipEntry`, `Severity`, `SEVERITY_RANK`
(`clinosim.types.drug_safety` を `verdict.py` 経由で再 export)、
`AlternativeDrug` (`engine.py`)、`DemographicVerdict`
(`demographic.py`)。

MAR の保留チェックは再 export せず、サブモジュールから import する
(`from clinosim.modules.drug_safety.mar_holds import MarHolds,
mar_hold_flags, mar_hold_reason`。ほかに `MarHoldFlags`)。
`from clinosim.modules.drug_safety.vasoactive_hold import
is_vasoactive_infusion, vasoactive_hold_reason, vasoactive_infusions` も同様。
入院時の腎機能による保留とバイタルによる投与保留 (Issue #4207) も同じく
サブモジュールから import する: `from clinosim.modules.drug_safety.admission_holds
import load_renal_medication_rules, renal_admission_hold_reason, has_renal_list_hold,
renal_hold_limit` (ほかに `RenalMedicationRules`、`RenalMeasure`)、`from
clinosim.modules.drug_safety.vital_holds import apply_vital_holds,
apply_arrival_vital_holds, doses_to_judge, latest_vitals_at, mar_vital_hold_reason,
load_low_pressure_hold_rules` (ほかに `LowPressureHoldRules`)、`from
clinosim.modules.drug_safety.hold_conditions import hold_conditions`
(`locale/shared/chronic_medications.yaml` の `hold_conditions`)。
シミュレータは入院時に在宅薬へ腎機能による保留を適用し
(`medication_pipeline._generate_home_medication_orders`。同じ薬剤一覧が退院時
処方の腎機能による保留一覧 `discharge_rx.renal_hold_drugs` になる)、2 つの
入院ループはその日のバイタルを記録した後に、`doses_to_judge` が返す投与 (前日以降の
投与。0 時の測定は 0 時より前の時刻で記録されることがある) に対して
`apply_vital_holds` を呼ぶ。
トリアージの enricher は、ループが持たない ED 来院時のバイタルを追加した時に
`apply_arrival_vital_holds` を呼び、病棟での最初の測定より前の投与をその値で
判定し直す (Issue #5323)。
この判定の外でバイタルや投与を書く場所が 2 つあり、そこでも判定する (Issue #5334):
入院ループは、死亡前の数時間のバイタルを終末期の経過が書き換えた後にもう一度
`apply_vital_holds` を呼び、入院にならない救急外来の受診
(`simulator/emergency.py::_simulate_ed_visit`) は自分の単回投与に対して呼ぶ。
一覧の薬を入院時・退院時・腎機能による保留を見直す外来受診で腎機能を理由に
保留するかは `has_renal_list_hold(drug, country, value_of) -> bool` が決める
(Issue #4394、#4548)。呼び出し側は `value_of(measure)` として、その判断時点の
クレアチニン (入院時は普段のクレアチニン、退院時は最後に結果が出たもの、受診時
は受診のもの) による患者の eGFR (`"egfr"`、
`renal.renal_antibiotic_dose.estimated_gfr_of_creatinine` /
`estimated_gfr_at`) または Cockcroft-Gault クリアランス (`"crcl"`、
`clearance_of_creatinine` / `creatinine_clearance`) を渡す。添付文書が示す指標
での上限 (`withhold_max_egfr`、`withhold_max_crcl`、値を示さない添付文書は
`severe_renal_impairment`) 以下に四捨五入した値がなれば保留し、値がないとき
(`drug_safety.renal_hold.no_value`) や上限がないときは保留しない。
`renal_hold_limit(drug, country)` がその指標と上限を返す。CKD の診断コードと
単位のない腎機能状態は入力にしない。
サブモジュール `hyperkalemia.py` は直接 import する。入院日ごとの対応
(Issue #4140) は
`respond_to_hyperkalemia(results, day_results, *, hold, last_day, day,
patient_id, encounter_id, country, ordered_by, parse_dose=None) ->
HyperkalemiaResponse` (`hold`, `last_day`, `orders`)。`_run_daily_loop`
がその日の結果の後に最初に呼び (AKI の経過・腎代替療法・乳酸の経過の前)、
返された保留・最終日・オーダーを入院に反映する。

## 4. Determinism

- **判定は pure YAML lookup** — RNG 非消費、超越関数・libm 呼び出し
  なし。
- **Substitution は YAML 順で最初の conflict-free 候補を選ぶ** —
  seed に依らず決定論的。選択を変えるには YAML の順序を入れ替える。
- **RNG shape shift**: skip された候補は通常の MR emit が消費した
  はずの RNG を消費せず、代替薬は別の site で emit される。影響患者の
  RNG stream がずれるコホート規模の変化として文書化済み。Version
  bump = MINOR。
- **Cross-platform bit-reproducibility**: `_DeterministicRngProxy`
  regime 下で安全 — dict lookup と文字列比較のみ。

## 5. 依存

- `clinosim.codes.drugs` — 薬剤カタログ (`drug_classes`,
  `drug_display`, `identify_drug`, `resolve_drug`。`_models.py` は
  class / drug id を `all_drug_ids` / `get_drug` でも検証)。
- `clinosim.modules._shared` — `sanitize_id_token` (`hyperkalemia.py`)。
- `clinosim.modules.order` — `dose_text.StrengthVariant` / `dose_text.parse_strength` (`daily_maximum.py`)、`absolute_dose.is_continuous_infusion` (`vasoactive_hold.py`、関数内遅延 import)。
- `clinosim.datafiles` — `load_validated_yaml` (全 reference YAML を
  `_models.py` の Pydantic model 経由で load)。
- `clinosim.locale.localized` — `language_slot`。
- `clinosim.fired_counters` — `count` (高カリウム血症オーダーセットの
  リファクタリング証明用カウンタ)。
- `clinosim.types.drug_safety` — `SafetyVerdict`, `SafetySkipEntry`,
  `Severity`, `SEVERITY_RANK`, `EventType` (`verdict.py` が再 export)。
- `clinosim.modules.disease.protocol` (`alternatives_by_indication`
  の lazy import — disease_ctx を渡した場合のみ)。
- サードパーティ: `pydantic` (YAML スキーマ検証)。
- `clinosim.modules.allergy` — `load_allergens`（関数内の遅延 import）。
- `clinosim.modules.observation` — `is_hemolyzed`。
- `clinosim.modules.order` — `is_stop_marker`。
- `clinosim.modules.renal.aki_response` — `AkiCourse`, `LactateCourse`,
  `load_aki_response_rules`, `holds_for_aki`, `holds_for_lactate` (`mar_holds.py`
  の関数内の遅延 import と `TYPE_CHECKING` import。`renal` も
  `load_hyperkalemia_rules` を遅延 import するので、どちらも import 時には相手を
  import しない)。
- `clinosim.fired_counters` — `count` (`mar_hold.<kind>` カウンタ)。
- `clinosim.modules.order.permissive_hypertension` — `permissive_hold_reason`、
  `permissive_windows` (`vital_holds.apply_vital_holds` の許容高血圧による
  投与保留)。
- `clinosim.locale.loader` — `load_chronic_medications` (`hold_conditions.py`
  が読む `hold_conditions`)。`clinosim.codes.drugs` — `is_same_drug`、
  `drug_key`。`clinosim.types.encounter` — `MedicationAdministration`、
  `Order`、`VitalSignRecord`。`clinosim.fired_counters` —
  `drug_safety.vital_hold.applied` (Issue #4207)。
- 他の `clinosim.modules.*` は import しない。

## 6. 定数と設定

YAML 10 ファイル + 薬剤カタログ:

- 薬剤 class と alias: 薬剤カタログ
  (`clinosim/codes/data/drugs.yaml`、`clinosim.codes.drugs` 経由で読む)。
- `reference_data/contraindications.yaml` — class × class rule
  (22 rule: VKA+抗血小板薬、DOAC+P2Y12、抗凝固薬+NSAID (ヘパリンと
  抗血小板薬アスピリンは除外、Issue #3003。抗凝固薬全般とアスピリンも
  除外、Issue #3234)、DOAC+アスピリン、ヘパリン+ヘパリン、
  β遮断薬+非DHP CCB、β遮断薬+β遮断薬、P2Y12+P2Y12、statin+statin、DOAC+VKA、
  ACEi+ARB、ACEi/ARB+K、ACEi/ARB+K 保持性利尿薬、statin+強力
  CYP3A4 阻害薬、allopurinol+thiopurine、SSRI+MAOI、SSRI+SNRI、
  NSAID 重複、lithium+利尿薬、lithium+ACEi/ARB、lithium+NSAID)、
  加えて `discharge_reconciliation_rules` list と
  `triple_therapy_after_acs` 抗血栓療法 plan。抗血小板薬 + 経口抗凝固薬の
  rule には代替薬を設けない (Issue #3234)。plan は退院処方
  (`limit_triple_antithrombotic`) と、`acs_antithrombotic_plan` を宣言する
  プロトコル (急性心筋梗塞) の入院中オーダー (`acs_plan_action`: アスピリン・
  クロピドグレルは plan の注意付きで継続、他の P2Y12 阻害薬はクロピドグレルに
  切替) に適用する。
  Issue #4284 で DOAC+DOAC を追加。退院処方で照合し、
  `discharge_reconciliation_keeps_taken` に載る (患者が服用している薬を残す)。
- `reference_data/disease_contraindications.yaml` — 薬剤 class ×
  慢性疾患 rule (8 rule: 心不全での NSAID と非DHP CCB、肝硬変 / CKD stage 4-5 (ICD prefix) /
  CKD stage 4-5 (stage 指定) での NSAID、CKD stage 3b-5 での
  metformin、G6PD 欠乏症でのスルホンアミドとニトロフラントイン)。
  心不全・CKD stage 4-5 の NSAID rule は抗血小板薬アスピリンを除外する
  (`exclude_classes`、Issue #3234)。各 rule は疾患名 (`condition`、
  Issue #3283) を持ち、回避記録と記録文はそれを理由として書く。
  慢性薬の抽選時に加え、Issue #2855 以降はすべての新規オーダー
  (`apply_drug_safety_gate_to_orders`) と ED のオーダー・持ち帰り処方にも適用。
- `reference_data/pregnancy_contraindications.yaml` — 薬剤 class ×
  妊娠 rule (3 rule: 妊娠 20 週以降の NSAID、全週の ACEi / ARB と
  ワルファリン。Issue #5083)。
- `reference_data/label_daily_maximum.yaml` — 任意の 24 時間における
  成分の添付文書上の最大用量 (アセトアミノフェン 4000 mg。
  `daily_maximum.py`、Issue #4907)。
- `reference_data/demographic_gates.yaml` — 年齢 / 性別 rule (3 rule:
  aspirin 小児 (Reye 症候群)、nitroglycerin 成人のみ、tamsulosin
  成人男性)。
- `reference_data/allergy_contraindications.yaml` — 薬剤 class ×
  記録済みアレルギー rule (7 rule、Issue #2924)。ペニシリンアレルギーは
  全ペニシリン系 (アミノペニシリン含む) を回避、セフェム系は注意のみ、
  カルバペネムは rule なし (AAAAI/ACAAI 薬物アレルギー practice
  parameter 2022)。アスピリンアレルギーは非選択的・COX-2 優先的 NSAID
  (代替: `pain_management`) とアスピリン自体 (鎮痛薬の代替なし) を回避し、
  選択的 COX-2 阻害薬は注意 (EAACI/ENDA NSAID 過敏症分類)。サルファ剤
  アレルギーはサルファ剤系抗菌薬を回避し、サイアザイド系・ループ利尿薬と
  セレコキシブは注意のみ (Strom, NEJM 2003)。
- `modules/drug_safety/reference_data/drug_substitution.yaml` — 汎用
  indication → 代替薬 pool (カタログ `drug_id` で key 付け。
  pain_management → acetaminophen (抗血小板薬には出さない、
  `not_for_classes`、Issue #3234)、hypertension_or_rate_control →
  amlodipine / candesartan)。
- `reference_data/hyperkalemia_response.yaml` — K の治療閾値
  (6.0 mmol/L。KDIGO 2024 CKD、2022 AHA/ACC/HFSA 心不全、UK Kidney
  Association 2020 急性高カリウム血症ガイドライン)、休薬する class
  (`acei`、`arb`、`diuretic.k_sparing`)、カリウム補充薬の休薬基準 (5.0 mmol/L、
  Issue #4758)、US / JP の治療オーダーセット (Issue #2981)。オーダー時刻のオフセットは `_hyperkalemia_thresholds.py`。
- `reference_data/vasoactive_hold.yaml` — 持続静注が投与保留の契機になる
  `trigger_classes` (昇圧薬・強心薬)、持続静注の間保留する `held_classes`、
  `reason` (`locale/shared/medication_hold_reasons.yaml` のキー)。
  `vasoactive_hold.py` の `VasoactiveHoldRules` で検証する (Issue #3233, #4209)。
- `reference_data/low_sodium_hold.yaml` — ナトリウムの検査名、閾値
  `hold_below_mmol_l`、対象の薬剤 `classes` (サイアザイド)。投与前に結果が出た
  直近のナトリウムが閾値を下回る間、その投与を保留し、理由にナトリウムの値を
  書く (「Na 127 mmol/L」)。`sodium_hold.py` の `LowSodiumHoldFile` で検証する
  (Issue #5346)。添付文書は値を示さないので、閾値はこのファイルに記録した
  モデル上の選択である。`sodium_hold.py` は、遅れて結果が出たナトリウムの後の
  投与済みの投与も判定し直す (`hold_doses_after_late_sodium`、カウンタ
  `mar_hold.sodium.late_result`)。退院処方と外来の継続処方はナトリウムを読まない。
- `reference_data/low_pressure_hold.yaml` — 直近の収縮期血圧が
  `systolic_below` を下回る間、投与を保留する薬の分類 `held_classes`。
  `vital_holds.py` の `LowPressureHoldRules` で検証する (Issue #5323)。1 剤だけの
  基準は `hold_conditions` に置き、そちらを先に読む。
- `reference_data/renal_medication_rules.yaml` — 腎機能に関わる薬剤の一覧
  (`renal_drugs`: NSAID、メトホルミン、アレンドロン酸、ペリンドプリル、
  エノキサパリン。下の添付文書の規則を持つ薬で、区分は持たない。Issue #4623)。保留した薬に記録する
  `admission_hold_reason` (`locale/shared/medication_hold_reasons.yaml` のキー)
  も持つ。国ごとに、添付文書の eGFR の上限 (`withhold_max_egfr`、Issue #4548)、
  クリアランスの上限 (`withhold_max_crcl`) と、値を示さず重度の腎障害で使用
  しないとする薬と重度とみなすクリアランス (`severe_renal_impairment`、
  Issue #4548) を、出典の記載を引用して持つ (Issue #4394)。
  `admission_holds.py` の `RenalMedicationRules` で検証する (Issue #2296,
  #2956, #3641。Issue #4207 でシミュレータから移した)。
- 本モジュールのファイルではないもの: `locale/shared/chronic_medications.yaml`
  の `hold_conditions` (バイタルの保留条件 SBP < 90・HR < 50 と、メトホルミンの
  腎機能閾値)。`hold_conditions.py` が読む。この表は慢性薬の処方表で保留だけの
  表ではないので、ロケールに置いたままにする。

各ファイルは load 時に `_models.py` の `extra="forbid"` Pydantic
model (`ContraindicationsFile`, `DiseaseContraindicationsFile`,
`DemographicGatesFile`, `DrugSubstitutionFile`,
`AllergyContraindicationsFile`, `HyperkalemiaResponseFile`) で検証される。薬剤 class / drug id は
カタログと照合、rule id は一意、reconciliation list は既存 rule を指し、
アレルギー rule の `allergen_code` は `allergens.yaml` の医薬品
アレルゲンである必要がある。

また Issue #437 の dead-data `alternative_*` block を 15 疾患 YAML
で `_indication_tag` marker 経由で活用する。

## 7. ディレクトリ構造

```
clinosim/modules/drug_safety/
├── __init__.py            # 公開 API 再 export
├── verdict.py             # SafetyVerdict + SafetySkipEntry + Severity + SEVERITY_RANK
├── classifier.py          # 薬剤名 → class[] resolver
├── active_medications.py  # active_medications: ゲートの active 名一覧 (Issue #4191)
├── engine.py              # check_pair / check_candidate_against_active / check_candidate_against_disease_state / check_candidate_against_allergies / suggest_alternative / discharge_reconciliation_rules
├── demographic.py         # check_demographic_gate + DemographicVerdict
├── hyperkalemia.py        # K による休薬 + 高カリウム血症オーダーセット (Issue #2981)
├── mar_holds.py           # MAR の投与保留: MarHolds + mar_hold_reason (Issue #4135)
├── sodium_hold.py         # 低ナトリウム時のサイアザイド保留: SodiumCourse、sodium_course、holds_for_low_sodium (Issue #5346)
├── daily_maximum.py       # 連続 24 時間の添付文書上の 1 日最大用量: limit_to_daily_maximum (Issue #4907)
├── vasoactive_hold.py     # 昇圧薬・強心薬の投与保留: 規則 model、持続静注、理由 (Issue #4209)
├── hold_conditions.py     # chronic_medications.yaml の hold_conditions の読み込み (Issue #4207)
├── admission_holds.py     # 入院時の腎機能による保留: RenalMedicationRules、load_renal_medication_rules、メトホルミン閾値 (Issue #4207)
├── vital_holds.py         # バイタルによる投与保留: apply_vital_holds、apply_arrival_vital_holds、latest_vitals_at、mar_vital_hold_reason、LowPressureHoldRules (Issue #4207, #5323)
├── _hyperkalemia_thresholds.py  # オーダー時刻のオフセット
├── _models.py             # reference YAML 6 種の Pydantic model
├── audit.py               # audit_drug_safety(patients) → list[AuditFinding]
├── reference_data/
│   ├── contraindications.yaml
│   ├── disease_contraindications.yaml
│   ├── demographic_gates.yaml
│   ├── allergy_contraindications.yaml
│   ├── drug_substitution.yaml
│   ├── hyperkalemia_response.yaml
│   ├── vasoactive_hold.yaml
│   ├── low_pressure_hold.yaml
│   ├── low_sodium_hold.yaml
│   ├── renal_medication_rules.yaml
│   ├── README.md          # YAML スキーマ
│   └── README.ja.md
├── README.md
└── README.ja.md           # 本ファイル
```

## 8. Enricher 配線

**なし** — enricher ではなく library。以下から同期的に呼ばれる:

- `clinosim.simulator.medication_pipeline.apply_drug_safety_gate_to_orders`
  — DDI + 疾患状態 + アレルギー gate + substitution。`simulator/inpatient.py` から
  (`apply_drug_safety_gate_to_admission_orders` wrapper 経由で) 統合
  済み入院時 order に、`simulator/daily_loop.py` から新規 daily-loop
  order に適用。同モジュールの `is_allergy_blocked` / `log_allergy_skip`
  は代替を出さない処方 (外来 renewal、`simulator/perinatal.py` の産後
  持ち帰り処方と帝王切開の鎮痛薬) をアレルギーで gate する。
- `clinosim.modules.patient.activator.derive_home_medications`
  — 慢性薬選択 loop (DDI + 疾患状態 + アレルギー gate)。skip-only、
  substitution なし。activator は、持ち越した常用薬のうち現在
  アレルギーのあるものも中止する。ペア規則の残す側 (`drugs_yielding_to`)
  は、先に導出された他方の側の薬をリストから外す (Issue #4258)。
- `clinosim.simulator.emergency` — ED order dispatch と持ち帰り処方
  (`check_demographic_gate` + `check_candidate_against_active` +
  疾患状態 + アレルギー rule)。
- `clinosim.simulator.discharge_rx` — active 薬に対する `check_pair`、
  プロトコル薬・継続薬へのアレルギー check (substitution あり)。
- `clinosim.modules.prophylaxis.engine` — VTE 予防投与候補 vs active 薬。
- `clinosim.modules.longitudinal.engine` — 持ち越した常用薬の
  reconcile (`discharge_reconciliation_rules` +
  `check_candidate_against_active`)、記録済みアレルギーで禁忌となる
  追加薬は追加しない。
- `clinosim.simulator.outpatient` と
  `clinosim.modules.order.discontinue_flip` — safety-skip entry 記録
  のため verdict 型を import。

## 9. Output surface

- **FHIR MedicationRequest.note[]**: moderate DDI caution を
  `authorReference.display` = 言語別の `order_intent.interaction_check_author` (「処方チェックシステム」、Issue #3025) で付与。
  それ以外は空。DetectedIssue リソースは emit しない。
- **CIF `PatientProfile.safety_skip_log`**: 内部 / audit trace。
  FHIR 構造化リソースには emit しない — 却下された CPOE order が
  カルテに痕跡を残さない実 EHR に合わせる。
- **Narrative (Layer 2)**:
  `clinosim/modules/document/narrative/_template_helpers.py::_render_safety_skips_line`
  が A&P / Plan section に決定論的な bullet 文を追記。
- **Narrative (Layer 3)**: `narrative_seed_bundle.yaml` (v14 以降) が
  `considered_but_not_prescribed` context key
  (`document/narrative/_extra_context_builder.py::_build_extra_context`
  が構築) と REQUIRED INCLUSION rule を持つ。
- **Narrative (Layer 4)**: 予約済み個別 prompt 6 本に将来昇格用の
  sync note を記載。

## 10. テスト

- `tests/unit/modules/drug_safety/test_verdict.py` — SafetyVerdict +
  severity ranking + default_action mapping (8 tests)。
- `tests/unit/modules/drug_safety/test_classifier.py` — alias / 大小文字 /
  JA / 用量 suffix / class 体系 (13 tests)。
- `tests/unit/modules/drug_safety/test_ssri_snri_serotonin_gate.py` —
  SSRI+SNRI / SSRI+MAOI セロトニン gate (28 tests)。
- `tests/unit/modules/drug_safety/test_engine_check_pair.py` — rule hit +
  順序非依存 + RNG 非消費 gate (13 tests)。
- `tests/unit/modules/drug_safety/test_engine_suggest_alternative.py` —
  共有 pool + disease_ctx 分岐 + JP country (10 tests)。
- `tests/unit/modules/drug_safety/test_cif_field_flow.py` — dataclass
  field + narrative context filter (5 tests)。
- `tests/unit/modules/drug_safety/test_audit.py` — AD-60 audit plug-in
  (5 tests)。
- `tests/unit/modules/drug_safety/test_active_medications_4191.py` —
  `active_medications` がゲートの各箇所の組み立てた一覧と同じ一覧を返す。
- `tests/integration/test_drug_safety_order_hook.py` — order module
  gate + substitution (6 tests)。
- `tests/integration/test_drug_safety_patient_hook.py` — activator
  gate skip-only (3 tests)。
- `tests/integration/test_drug_safety_gate_post_admission.py` —
  daily-loop order gate (5 tests)。
- `tests/integration/test_drug_safety_fhir_emit.py` — MR.note
  passthrough (3 tests)。
- `tests/integration/test_narrative_avoidance_template.py` — Layer 2
  renderer (5 tests)。
- `tests/integration/test_narrative_avoidance_consistency.py` —
  CIF↔narrative 名称追跡 (2 tests)。
- `tests/integration/test_llm_prompt_seed_bundle.py` — Layer 3 prompt
  version + rule + `_build_extra_context` (13 tests)。
- 疾患状態 / 年齢性別 gate と caller 配線:
  `tests/unit/modules/drug_safety/test_drug_safety_disease_state_1350.py`,
  `tests/unit/drug_safety/test_metformin_ckd_contraindication_1769.py`,
  `tests/unit/modules/drug_safety/test_demographic_gate.py`,
  `tests/unit/modules/drug_safety/test_ed_order_drug_safety_1347.py`,
  `tests/unit/simulator/test_discharge_rx_drug_safety_1334.py`。
- アレルギー gate: `tests/unit/modules/drug_safety/test_allergy_gate_2924.py`
  (rule、NKA / 無関係アレルギー、order / ED / 退院処方 / activator 配線、
  YAML model)。
- MAR の投与保留: `tests/unit/modules/drug_safety/test_mar_hold_reason_4135.py`
  (4 つの保留要因のすべての組み合わせを `generate_mar` 経由と直接で確認) と
  `tests/unit/simulator/test_mar_hold_both_loops_4135.py` (2 つの入院ループが
  どちらも `generate_mar` と `apply_vital_holds` で MAR を作る)。
- 低ナトリウム時のサイアザイド保留: `tests/unit/modules/drug_safety/test_low_sodium_thiazide_hold_5346.py`
  (閾値未満ではナトリウムの値を理由に保留、閾値以上と回復後は投与、他の薬は対象外、遅れて出た結果)。
- 入院時の腎機能による保留とバイタルによる保留:
  `tests/unit/modules/drug_safety/test_hold_sources_owned_4207.py` (腎の YAML と
  読み込み関数が本モジュールのもので、シミュレータは定義しない)、
  `tests/unit/modules/drug_safety/test_hold_rules_one_source_2296.py`、
  `tests/unit/modules/drug_safety/test_has_drug_logic_2377.py`。2 ループの guard は、両ループが
  `apply_vital_holds` を `vital_holds` から import することも確認する。
- コアのゲート箇所の active 薬一覧:
  `tests/unit/simulator/test_core_active_medications_4181.py` (日ループ、入院時
  ゲート、退院処方、合併症の退院時効果、合併症の治療が持参薬の名前一覧をその場で
  組み立てず、helper が各箇所の組み立てていた一覧を返す)。

コホート検証は `scripts/verify_medical_stats.py` で行い、
`contraindicated_pair_count` (目標: 0) を報告する。

## 11. Ownership

- 2026-09-03 — 初期実装。
