<!-- README.md から抽出 (Issue #568 PR A2)。本ファイルの見出しが変更されたら README のポインタを更新。 -->

# Hospital 設定

`clinosim/config/hospital_*.yaml` は病院物理レイアウトと運用パラメー
タを定義。default の `hospital_operations.yaml` からの抜粋:

```yaml
# 国別 catchment (CLI が --country で resolve、`default` は fallback)
recommended_population:
  US: 40000     # 50 床 ÷ 130 床/100K ≈ 38K、80% 稼働で 40K に丸め
  JP: 10000     # 50 床 × 365 × 0.80 / 14d LOS ≈ 1,043 入院/年; JP 100/1000/年 → 10K catchment
  default: 40000

imaging:                        # 画像インフラ
  wado_base_url: "https://wado.clinosim.example/dicomweb"

available_departments:           # 利用可能な診療科 (50 床コミュニティ病院)
  - internal_medicine
  - cardiology
  - gastroenterology
  - general_surgery
  - orthopedics
  - emergency_medicine
  - primary_care
  - rehabilitation              # リハビリ (PT/OT/ST、整形病棟と同室)
  - nutrition                   # 栄養管理 (RD)
  - medical_social_work         # 医療社会事業 (MSW)
  - oncology                    # 化学療法 + 癌 follow-up のルーティング先 (Issue #1280 Sub-A)
  - obstetrics_gynecology       # 妊婦健診 / 分娩 / 産褥
  - radiology
  - health_checkup              # 健診センター。専属の医師なし (内科医が担当)

department_rollup:              # サブ専門科 → 利用可能な診療科
  pulmonology: internal_medicine
  neurology: internal_medicine
  neurosurgery: general_surgery
  # ... ほか 14 行 (nephrology、pediatrics、psychiatry、腫瘍系サブ専門科 など)

wards:                          # 診療科ごとの病棟
  internal_medicine: ["4E", "4W"]
  cardiology: ["5E"]
  gastroenterology: ["5W"]
  general_surgery: ["3E"]
  orthopedics: ["3W"]
  emergency_medicine: ["ER"]
  primary_care: ["OPD"]
  obstetrics_gynecology: ["2E", "NBN"]
  oncology: ["OPD-ONC"]

ward_capacity:                  # 病棟ごとのベッド数
  "4E": 10
  "4W": 10
  "5E": 8
  "5W": 8
  "3E": 8
  "3W": 6
  "2E": 6
  "NBN": 6

resource_capacity:              # 検査/画像 capacity
  lab_analyzers: 2
  ct_scanners: 1
  mri_scanners: 0
  xray_rooms: 2
  ultrasound_rooms: 1
  operating_rooms: 2
  ed_beds: 8
  inpatient_beds: 50
  perinatal_beds: 12

staffing:                       # シフトごとのスタッフ比率
  day:    {hours: [8, 16],  lab_staff: 1.0, nursing_staff: 1.0}
  evening:{hours: [16, 0],  lab_staff: 0.5, nursing_staff: 0.7}
  night:  {hours: [0, 8],   lab_staff: 0.2, nursing_staff: 0.5}
  # 各シフトは radiology_staff / pharmacy_staff / or_staff も設定;
  # weekend_modifier: 0.6
```

これにより:
- 自動的な 疾患 → 診療科 → 病棟 → ベッド ルーティング
- 動的検査結果遅延を持つ M/M/1 待ち行列モデル
- 病棟ごとの看護師割り当て (PractitionerRole.location)
- 切り替え可能な病院テンプレート: `hospital_large.yaml` (200 床)、`hospital_operations.yaml` (50 床、デフォルト)、`hospital_small.yaml` (~10 床のクリニック)。`--hospital-config` で選択

`clinosim/modules/facility/README.md` 参照。

---
