# Scenario & Medication Flag

clinosim の `physiology.derive_lab_values()` は特定 lab 値を導出時に
持ち上げる boolean flag を受け付ける。本 doc は **全 flag の単一
情報源**、それらを配線する **helper アーキテクチャ**、および新規
flag 追加の **5-step process** を定義する。

## What are these?

Disease YAML が **scenario flag** (`causes_X`) を宣言し、患者
context が **medication flag** (`on_X`) を提供する。全 flag は
BNP-pattern surgical 原則 (AD-57) に従う: **`PhysiologicalState` を
mutate せず、formula-only の override**。state を immutable に保ち、
spec
`docs/history/specs-archive/2026-06-22-aki-dka-surgical-calibration-design.md`
に記載された master-RNG cascade defect を防ぐ。

## 現在の flag 一覧

| Flag | Type | Set in | Read in | Effect on lab values |
| --- | --- | --- | --- | --- |
| `myocardial_injury` (alias: disease YAML 上の `causes_myocardial_injury`) | scenario | `acute_mi.yaml` | `physiology.engine.derive_lab_values` | Troponin_I → ACS-grade (~10-100 ng/mL); CK_MB も上昇 |
| `causes_vte` | scenario | `pulmonary_embolism.yaml`, `deep_vein_thrombosis.yaml`, `cerebral_infarction.yaml` (embolic) | `derive_lab_values` | D_dimer → VTE-positive (clamp 0.15-20 μg/mL FEU; PE/DVT/CI admit p50 ≥ 4) |
| `on_warfarin` | medication | `PatientProfile.current_medications` (慢性 AF / post-VTE) **または** 入院中 warfarin order のオーダー日の翌日から、作用の割合が 0 を超える間 (`observation.engine.medication_effect_share`、Issue #4274) | `derive_lab_values` | PT_INR → 治療域 2.5 + half-gain 併存疾患摂動。`warfarin_effect` に応じて非服用時の値から按分 (開始後 4 日の作用発現で直線的に上昇、中止後 5 日の washout で直線的に低下、Issue #4178、#4274)、PT も同時 (PT = 12 × PT_INR) |
| `warfarin_effect` | medication (float、0.0-1.0) | `medication_flags_from_context`: `observation.engine.medication_effect_share("warfarin", ...)`、その日の warfarin の作用の割合 (開始後の作用発現で上昇、定常状態で 1.0、中止後の washout で低下、非服用で 0.0、Issue #4178、#4274) | `derive_lab_values` (`_add_pt_inr`) | `on_warfarin` の PT_INR 上昇を按分する (その行を参照) |
| `ldl_reduction` | medication (float、0.0-1.0) | `medication_flags_from_context`: 患者のスタチンがその強度で取り除く未治療 LDL の割合に、有効な ezetimibe がさらに取り除く割合を足したもの (`statin_response.ldl_reduction`、どちらもなければ 0.0、Issue #2917、#2947) | `derive_lab_values` (`lipid_panel`) | LDL をその割合だけ下げ、総コレステロールを同じ量だけ下げる |
| `marrow_suppression` | call site からの入力 (`MarrowSuppression` または `None`。helper の flag ではない、下の「call site の入力」参照) | `simulator/outpatient.py::_visit_true_labs`。外来化学療法のサイクル受診で `simulator/outpatient_oncology.py::visit_marrow_suppression` が求める (Issue #4687) | `derive_lab_values` (`_add_differential_counts`) | サイクル日の血球への作用に応じて、好中球・その他の白血球・血小板を下げる |
| `hai_inflammation_lift` | post-encounter (日次 loop flag ではない) | `hai` POST_ENCOUNTER enricher が populate する `extensions["hai"]` (Phase 3a) — `modules/hai/reference_data/hai_lab_lift.yaml` の CDC 重症度 proxy (現在 clabsi/vap 0.40、cauti 0.20) × ramp factor (`min(1.0, days_since_onset / ramp_peak_days)`、同 yaml で `ramp_peak_days` = 1) | `derive_lab_values` (kwarg) | `effective_infl = min(1.0, infl + lift)` を CRP + WBC 公式にのみ流す。**Phase 3a は日次 loop の merge 経由で本 kwarg 付きで `derive_lab_values` を呼ばない**。代わりに `modules/hai/lab_lift.apply_hai_lab_lift` が日次 loop 後に closed-form 順方向 delta を直接 obs.value に適用する (noise + circadian を保存)。本 kwarg は `_hai_lift_delta` が公式を正確に mirror できるように存在する。 |

## Helper アーキテクチャ

`clinosim/modules/physiology/engine.py` に 2 兄弟 helper:

```python
def scenario_flags_from_protocol(protocol) -> dict[str, bool]:
    """disease YAML protocol から全 scenario flag を read。

    現在 {"myocardial_injury": bool, "causes_vte": bool} を返す。
    新 scenario flag 追加時は本 dict を拡張。"""
    ...

def medication_flags_from_context(patient, medication_orders=None,
                                  admission_date=None, current_day=None) -> dict[str, bool | float]:
    """患者 + encounter context から全 medication flag を read。

    現在 {"on_warfarin": bool, "warfarin_effect": float,
    "ldl_reduction": float} を返す。DOAC (apixaban / rivaroxaban
    / edoxaban / dabigatran) は意図的に **検出しない** — 臨床実務は
    DOAC の INR モニタリングをせず、DOAC の INR lift モデルは
    臨床的に誤解を招くため。新 medication coupling 追加時は本 dict
    を拡張。"""
    ...
```

以前存在した `hai_flags_from_record` helper は post-PR-90 xhigh
review pass (commit `4dd36a55`) で削除された: dead code (本番 caller
なし、自 unit test のみ) で、重複した event-walk logic + module
境界違反は投資に見合わなかった。順方向 delta path (下記) が正規の
Phase 3a 統合点。

**Call site での dict merge** (Phase 2b 4-site pattern、Phase 3a
以降も不変):

```python
flags = {
    **scenario_flags_from_protocol(protocol),
    **medication_flags_from_context(patient, all_med_orders, admission_date, day),
}
# modules/observation/true_labs.py::patient_true_labs → derive_lab_values(state, ..., **flags)
true_labs = patient_true_labs(state, patient, at, flags)
```

`patient_true_labs` は flag でない入力も供給する: `hba1c_latent` と `ldl_latent` (サンプリング時点の患者の潜在値、`physiology.engine` の `hba1c_latent_at` / `ldl_latent_at`)、および caller が持つ場合の `sao2_pct`。call site はこれらを渡さない。

**Phase 3a 順方向 delta path** (call-site merge とは別):

```python
# simulator/inpatient.py の日次 loop 後:
record = CIFPatientRecord(...)
run_stage(POST_ENCOUNTER, EnricherContext(config, master_seed, records=[record]))
apply_hai_lab_lift(record=record, encounter=encounter,
                   state_history=state_history, admission_time=admission_time,
                   country=config.country)
```

`apply_hai_lab_lift` は内部で closed-form `_hai_lift_delta` を呼び
(`derive_lab_values` は呼ばない)、(HAI event × obs) ペアごとに
30+ analyte pipeline を再実行しないようにする。Phase 3b/c は同じ
順方向 delta pattern を再利用する — `antibiotic_flags_from_record`
等は Phase 3b coupling が日次 loop 可視性を本当に必要とする場合のみ
作り、先回りしない。

**5 つの lab call site** (すべて本 pattern を使用。
Phase 2b 時点は 4 site、monitoring enricher が後に追加)。各 site は
merge した `flags` を `modules/observation/true_labs.py::patient_true_labs` に
渡し、`derive_lab_values` の呼び出しはそこ 1 箇所のみ (Issue #2521):

| Site | File | Purpose | medication context |
| --- | --- | --- | --- |
| 日次入院 lab loop | `simulator/daily_loop.py::_run_daily_loop` (1 日遅れ CRP 用 state で 2 回目の呼び出しあり) | 日次入院 labs | full (orders + day) |
| unknown-condition site | `simulator/unknown_condition.py` | unknown-condition encounter labs | chronic-only (`scenario_flags_from_protocol(None)`) |
| ED visit | `simulator/emergency.py` | ED visit labs | chronic-only |
| Outpatient followup | `simulator/outpatient.py` | 慢性疾患 follow-up labs | chronic-only (`scenario_flags_from_protocol(None)`) |
| Medication monitoring | `modules/monitoring/enricher.py` | 慢性薬 → monitoring labs (POST_RECORDS 65) | chronic-only (`scenario_flags_from_protocol(None)`) |

## 新 flag 追加 (5-step)

1. **種別を判別**:
   - Disease 駆動 (例: `causes_dehydration`) → **scenario flag** →
     `scenario_flags_from_protocol` を拡張。
   - 薬剤駆動 (例: `on_steroid`) → **medication flag** →
     `medication_flags_from_context` を拡張。
2. **flag を source で set**:
   - Scenario: 該当 disease YAML に `causes_X: true` を追加。
   - Medication: helper に検出 rule を追加 (`current_medications`
     や `medication_orders` に対する文字列 match)。
3. **helper の返却 dict** に新 key を追加。
4. **`derive_lab_values` に `<flag_name>: bool = False` kwarg** を追加。
5. **公式の変更を `derive_lab_values` に実装** (BNP-pattern surgical:
   state を mutate せず、公式のみ)。

**call site で `flag=value` を直接指定してはならない** — J5 防止 (
[AGENTS.md](AGENTS.md) 「Module independence and extension points (AD-55 / AD-56 / AD-58)」参照)。helper が
単一 edit point であり、新 flag は `**flags` splat 経由で自動的に
5 site すべてに届く。

**call site の入力。** 上の規則は、複数の call site が必要とする flag についてのもので、すべての site が同じ値を得るように helper から取る。1 種類の受診に属し、1 つの生成元が 1 つの call site のために計算する値は flag ではなく call site の入力である。その site で 2 つの helper のあとに flag の dict に加え、上の表に生成元と site を書いた行を置く。該当するのは `marrow_suppression` (Issue #4687) だけである: `simulator/outpatient.py::_visit_true_labs` が、外来化学療法のサイクル受診の作用を加える。値は `simulator/outpatient_oncology.py::visit_marrow_suppression` が受診の spec から計算する。ほかの 4 site には化学療法のサイクルがなく、渡さない。2 つ目の call site が必要とする値は flag であり、helper を通す。

## DOAC 除外 (Phase 2b 臨床判断)

PT_INR について、DOAC 薬剤 (apixaban / rivaroxaban / edoxaban /
dabigatran) は `medication_flags_from_context` が意図的に **検出しない**。
臨床実務は DOAC の INR モニタリングをせず、DOAC INR lift のモデル化
は臨床的に誤解を招き、プロジェクトの「the true goal is FHIR / JP
Core compliance + 臨床整合」原則に反する。詳細は PR #82 (Phase 2b)。

## 関連

- [docs/architecture/architecture-notes.md](docs/architecture/architecture-notes.ja.md) (ADR 一覧) AD-57 (BNP-pattern surgical) / AD-59
  (per-order sub-rng。AD-74 が置き換えた) / AD-56 (enricher registry)
- [AGENTS.md](AGENTS.md) 「Module independence and extension points (AD-55 / AD-56 / AD-58)」
- [docs/CONTRIBUTING-modules.md](docs/CONTRIBUTING-modules.ja.md)
  「PR 検証ガイド」+ 「sub-seed 導出ルール」
- [clinosim/modules/physiology/README.ja.md](clinosim/modules/physiology/README.ja.md)
  — helper API リファレンス
- spec / plan: `docs/history/specs-archive/2026-06-24-phase2a-vte-d-dimer-design.md`
  (causes_vte) + `docs/history/specs-archive/2026-06-24-phase2b-on-anticoagulation-design.md`
  (on_warfarin)

英語版: [`SCENARIO_FLAGS.md`](SCENARIO_FLAGS.md)。
