<!-- Extracted from `README.md` (Issue #568 PR A2). Update the pointer in README when this file's heading changes. -->

# Hospital Configuration

`clinosim/config/hospital_*.yaml` defines hospital physical layout and operational parameters. Excerpt of the default `hospital_operations.yaml`:

```yaml
# Per-country catchment (the CLI resolves by --country; `default` is the fallback)
recommended_population:
  US: 40000     # 50 beds ÷ 130 beds/100K ≈ 38K, rounded to 40K for ~80% occupancy
  JP: 10000     # 50 beds × 365 × 0.80 / 14d LOS ≈ 1,043 admits/yr; JP 100/1000/yr → 10K catchment
  default: 40000

imaging:                        # Imaging infrastructure
  wado_base_url: "https://wado.clinosim.example/dicomweb"

available_departments:           # Available specialties (50-bed community hospital)
  - internal_medicine
  - cardiology
  - gastroenterology
  - general_surgery
  - orthopedics
  - emergency_medicine
  - primary_care
  - rehabilitation              # PT/OT/ST (allied-health, co-located w/ ortho ward)
  - nutrition                   # RD (allied-health)
  - medical_social_work         # MSW (allied-health)
  - oncology                    # Chemo + cancer follow-up routes here (Issue #1280 Sub-A)
  - obstetrics_gynecology       # Prenatal / delivery / postpartum
  - radiology
  - health_checkup              # health-checkup unit; no physicians of its own

department_rollup:              # Sub-specialty → available department
  pulmonology: internal_medicine
  neurology: internal_medicine
  neurosurgery: general_surgery
  # ... 14 more rows (nephrology, pediatrics, psychiatry, oncology sub-specialties, ...)

wards:                          # Wards per department
  internal_medicine: ["4E", "4W"]
  cardiology: ["5E"]
  gastroenterology: ["5W"]
  general_surgery: ["3E"]
  orthopedics: ["3W"]
  emergency_medicine: ["ER"]
  primary_care: ["OPD"]
  obstetrics_gynecology: ["2E", "NBN"]
  oncology: ["OPD-ONC"]

ward_capacity:                  # Bed count per ward
  "4E": 10
  "4W": 10
  "5E": 8
  "5W": 8
  "3E": 8
  "3W": 6
  "2E": 6
  "NBN": 6

resource_capacity:              # Lab/imaging capacity
  lab_analyzers: 2
  ct_scanners: 1
  mri_scanners: 0
  xray_rooms: 2
  ultrasound_rooms: 1
  operating_rooms: 2
  ed_beds: 8
  inpatient_beds: 50
  perinatal_beds: 12

staffing:                       # Staffing ratio per shift
  day:    {hours: [8, 16],  lab_staff: 1.0, nursing_staff: 1.0}
  evening:{hours: [16, 0],  lab_staff: 0.5, nursing_staff: 0.7}
  night:  {hours: [0, 8],   lab_staff: 0.2, nursing_staff: 0.5}
  # each shift also sets radiology_staff / pharmacy_staff / or_staff;
  # weekend_modifier: 0.6
```

This enables:
- Automatic disease → department → ward → bed routing
- M/M/1 queueing model with dynamic test result delays
- Nurses assigned per ward (PractitionerRole.location)
- Switchable hospital templates: `hospital_large.yaml` (200 beds), `hospital_operations.yaml` (50 beds, default), `hospital_small.yaml` (~10-bed clinic); pick one with `--hospital-config`

See `clinosim/modules/facility/README.md`.

---
