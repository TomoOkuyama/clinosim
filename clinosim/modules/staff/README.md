# `clinosim.modules.staff` — hospital staff roster generation + event assignment

## Purpose

Generates the practitioner roster (physicians, nurses, lab technicians,
radiologists, pharmacists, and allied-health roles) for a simulated
hospital scaled to its department layout + bed count, and dispatches
per-encounter staff for clinical events (admission, rounds, discharge,
lab collection, lab result, imaging interpretation, medication
administration). The resulting `StaffRoster` is the single source of
staff identities the simulator hands to encounter builders + FHIR
`Practitioner` / `PractitionerRole` emission.

## Scope

- **In scope**: roster construction from `hospital_config`
  (`available_departments`, `wards`, `resource_capacity.inpatient_beds`),
  per-department physician count with bed-scaled formulae for internal
  medicine / general surgery / emergency medicine (see
  [`_staff_thresholds.py`](_staff_thresholds.py) for the exact
  divisor + minimum tables), per-ward nurse count, ED / OPD nurse
  pool, lab tech / radiologist / pharmacist fixed counts, extra
  allied-health roles (C5-25 Chain 3 for β-JP-1 CareTeam expansion),
  anesthesiology team (Issue #2068: added when any
  `SURGICAL_DEPARTMENTS` entry is configured, `max(MIN_ANESTHESIOLOGISTS,
  resource_capacity.operating_rooms)` physicians, generated last so
  earlier roster draws are unchanged), no physicians for the
  allied-health-only `nutrition` / `medical_social_work` departments
  (Issue #915), country-appropriate name (JP kanji + kana pair) and
  phone / email generation, event-type → staff-role dispatch in
  `assign_staff`, surgeon + anesthesiologist pick in
  `select_surgical_team`, ward- / department-scoped nurse pool in
  `scoped_nurses`.
- **In scope (fallback IDs)**: `FALLBACK_PHYSICIAN_ID = "DR-001"`,
  `FALLBACK_NURSE_ID = "NS-001"`, `FALLBACK_TECH_ID = "TECH-001"`
  (Issue #562) — grep-alignable sentinels used ONLY when the roster
  is empty (test fixtures, smoke runs). Production paths always have
  a real ID by the time the fallback `dict.get` fires.
- **Out of scope**: patient identifiers
  ([`clinosim.modules.identity`](../identity/README.md)), hospital /
  ward / bed inventory
  ([`clinosim.modules.facility`](../facility/README.md)), nursing
  assessment scaffolding
  ([`clinosim.modules.nursing`](../nursing/README.md)), primary-nurse
  assignment on inpatient encounters (that runs in
  [`clinosim.modules.nursing.engine.nursing_enricher`](../nursing/README.md)
  and picks from THIS roster), FHIR emission
  ([`clinosim.modules.output`](../output/README.md)).

## Public API

```python
from clinosim.modules.staff import (
    StaffMember,                       # dataclass (re-exported from types.staff)
    StaffRoster,                       # dataclass (re-exported from types.staff)
    generate_roster,                   # (hospital_scale, country, rng, hospital_config=None) -> StaffRoster
    assign_staff,                      # (event_type, department, roster, rng) -> {role_in_event: staff_id}
)
from clinosim.modules.staff.engine import (
    FALLBACK_PHYSICIAN_ID,             # "DR-001"
    FALLBACK_NURSE_ID,                 # "NS-001"
    FALLBACK_TECH_ID,                  # "TECH-001"
    select_surgical_team,              # (roster, department, rng) -> (surgeon_id, anesthesiologist_id)
    roster_departments,                # (hospital_config) -> list[str] (configured + anesthesiology)
    scoped_nurses,                     # (roster, *, ward="", department="") -> list[StaffMember]
)
```

`assign_staff` uses `match event_type`:

- `"admission" | "rounds" | "discharge"` → attending physician
  (department → specialty match → any non-anesthesiology physician)
  + primary nurse (department, else any nurse).
- `"lab_collection" | "lab_result"` → performing technician.
- `"imaging_interpretation"` → interpreting radiologist.
- `"medication_administration"` → administering nurse in the ordering
  department.

`StaffRoster.get_by_role(role, department=None)` is the primary
lookup shape the module uses internally.

`scoped_nurses` (Issue #2700) returns the nurses of `ward`, else of
`department`, else every nurse; it is the shared nurse pool for the
nursing primary-nurse enricher, `order.placed_order_mar.stable_nurse`
(giving nurse on orders placed outside the daily MAR loop) and the
immunization enricher. `__all__` re-exports only the four names in
the first block; the `engine` names are imported from the submodule.

## Determinism

- **No sub-seed offset in `ENRICHER_SEED_OFFSETS`.** This module does
  not register an enricher — it is called imperatively from the
  encounter simulators, which own the RNG they pass in.
- Caller responsibility: `generate_roster` and `assign_staff` are
  pure with respect to the `rng` argument. The encounter simulators
  (`inpatient.py`, `outpatient.py`, `lab_pipeline.py`) each derive
  their own sub-RNG (e.g. per-encounter seed for admission
  assignment) before calling `assign_staff`, so per-event dispatch
  is reproducible and does not disturb the main clinical stream.

## Dependencies

- `clinosim.modules._shared` — `is_jp` (country dispatch for phone
  format and JP kana names).
- `clinosim.modules.staff._staff_thresholds` — the entire threshold
  table (divisors, minima, counts, qualification-year ranges, phone
  digit ranges, extra staff roster).
- `clinosim.locale.loader` — `load_names(country)` for surname /
  given-name pools.
- `clinosim.types.staff` — `StaffMember`, `StaffRoster`.
- `numpy` — `np.random.Generator`.
- No dependency on any other `clinosim.modules.*`.

## Constants and configuration

- **Threshold table**: [`_staff_thresholds.py`](_staff_thresholds.py)
  — all magic numbers named + docstring-annotated (Issue #562 sweep).
  Includes:
  - Physician-per-bed divisors (`DOCTORS_PER_INTERNAL_MED_BED_DIVISOR`,
    `DOCTORS_PER_SURGERY_BED_DIVISOR`,
    `DOCTORS_PER_ED_BED_DIVISOR`) and minima
    (`MIN_INTERNAL_MED_PHYSICIANS`, `MIN_SURGERY_PHYSICIANS`,
    `MIN_ED_PHYSICIANS`); `DOCTORS_PER_DEPT_FIXED` for other departments,
    `DEFAULT_DOCTORS_PER_DEPT` for unlisted ones;
    `DEFAULT_INPATIENT_BEDS` when `inpatient_beds` is absent.
  - Anesthesiology: `SURGICAL_DEPARTMENTS`, `MIN_ANESTHESIOLOGISTS`.
  - Nursing scaling: `NURSES_PER_BED_DIVISOR`, `NURSES_PER_BED_BUFFER`,
    `NURSES_PER_WARD_MIN`, `MIN_BEDS_PER_WARD`, `FALLBACK_BEDS_PER_WARD`,
    `ED_OPD_NURSES_PER_AREA`.
  - Ancillary role counts: `LAB_TECH_COUNT`, `RADIOLOGIST_COUNT`,
    `PHARMACIST_COUNT`.
  - Qualification-year ranges per role
    (`{PHYSICIAN,NURSE,PHARMACIST,RADIOLOGIST,TECH,ALLIED_HEALTH}_QUALIFICATION_YEAR_{START,END_EXCLUSIVE}`).
  - Sex ratios: `PHYSICIAN_MALE_RATIO`, `NURSE_FEMALE_RATIO`.
  - Phone digit ranges (`JP_PHONE_*`, `US_PHONE_*`).
  - `STAFF_ID_FALLBACK_{MIN,MAX_EXCLUSIVE}` for the missing-name
    fallback path (`Staff-{n}` id when the locale name pool is
    empty).
  - `EXTRA_STAFF_ROLES` — tuple of
    `(role, id_prefix, dept, count, female_ratio)` for the C5-25
    Chain 3 allied-health expansion.
- **Department → staff-ID prefix map** (`_DEPT_PREFIX` in
  `engine.py`): `internal_medicine → "IM"`, `cardiology → "CA"`,
  `pulmonology → "PU"`, `gastroenterology → "GI"`, `nephrology → "NE"`,
  `endocrinology → "EN"`, `neurology → "NR"`,
  `general_surgery → "GS"`, `orthopedics → "OR"`,
  `neurosurgery → "NS"`, `trauma_surgery → "TS"`,
  `emergency_medicine → "EM"`, `primary_care → "PC"`,
  `obstetrics_gynecology → "OB"`, `pediatrics → "PD"`,
  `anesthesiology → "AN"`. Unknown
  departments fall back to `dept[:2].upper()`.
- **JP name pair** (`_generate_name_pair`): returns `(kanji, kana)`
  so `StaffMember.name_phonetic` can populate the JP Core Practitioner
  `HumanName` SYL entry (C2-19 continuation). Non-JP returns
  `(name, "")`.

## Directory contents

```
clinosim/modules/staff/
  __init__.py                     public API (StaffMember, StaffRoster, generate_roster, assign_staff)
  engine.py                       roster generation + assign_staff / select_surgical_team / scoped_nurses + name / phone / email helpers
  _staff_thresholds.py            named threshold constants (Issue #562)
  SPEC.md                         v1+ design reference (roles, lifecycle, credentials — not runtime data)
```

The module has **no `enricher.py`, no `audit.py`, no `reference_data/`**.

## Enricher wiring

Not applicable — this module is not registered with
`register_builtin_enrichers` and has no seed offset in
`ENRICHER_SEED_OFFSETS`. The roster is built once per run by the
CLI / encounter simulator, and `assign_staff` is called imperatively
from the encounter code paths listed below.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Simulator engine | [`clinosim/simulator/engine.py`](../../simulator/engine.py) | Builds the run's roster with `generate_roster(..., hospital_config=hospital_ops)`. |
| Encounter builder (inpatient) | [`clinosim/simulator/inpatient.py`](../../simulator/inpatient.py) | `assign_staff("admission", department, roster, rng)` for attending + primary nurse; `select_surgical_team` for surgeon + anesthesiologist. |
| Encounter builders (outpatient / ED / perinatal / unknown-condition) | [`outpatient.py`](../../simulator/outpatient.py), [`emergency.py`](../../simulator/emergency.py), [`perinatal.py`](../../simulator/perinatal.py), [`unknown_condition.py`](../../simulator/unknown_condition.py) | Rounds / admission / medication administration / lab collection assignment with `FALLBACK_*` defaults. |
| Daily loop + medication pipeline | [`daily_loop.py`](../../simulator/daily_loop.py), [`medication_pipeline.py`](../../simulator/medication_pipeline.py) | `assign_staff("medication_administration", …)`, falling back to `FALLBACK_NURSE_ID`. |
| Lab pipeline | [`clinosim/simulator/lab_pipeline.py`](../../simulator/lab_pipeline.py) | `assign_staff("lab_result", …)` for the performing technician, uses `FALLBACK_TECH_ID` when the roster is empty. |
| CLI single-encounter driver / enumerate | [`cli_test_encounter.py`](../../simulator/cli_test_encounter.py), [`enumerate.py`](../../simulator/enumerate.py) | Call `generate_roster("medium", country, rng)` for smoke runs. |
| FHIR facility builder | [`clinosim/modules/output/fhir_r4/encounters/facility.py`](../output/fhir_r4/encounters/facility.py) | `roster_departments(hospital_config)` so every PractitionerRole department has an Organization. |
| Nursing primary-nurse enricher | [`clinosim/modules/nursing/engine.py`](../nursing/engine.py) | Picks the primary nurse from `scoped_nurses(roster, ward=..., department=...)`. |
| FHIR `Practitioner` + `PractitionerRole` builders | [`clinosim/modules/output/fhir_r4/`](../output/fhir_r4/) | Emit `StaffMember` fields as `Practitioner` (name / kana / telecom / qualification) and `PractitionerRole` (department / specialty). |

## Testing

```bash
pytest tests/unit -k staff -q      # types + fallback constants
```

Individual files:

- [`tests/unit/types/test_staff_types.py`](../../../tests/unit/types/test_staff_types.py)
  — `StaffMember` / `StaffRoster` dataclass shape.
- [`tests/unit/modules/test_staff_fallback_constants.py`](../../../tests/unit/modules/test_staff_fallback_constants.py)
  — `FALLBACK_*` constants + module-level naming (Issue #562).
- [`tests/unit/modules/staff/test_surgical_team_assignment.py`](../../../tests/unit/modules/staff/test_surgical_team_assignment.py)
  — anesthesiology roster, `select_surgical_team`, attending fallback
  excluding anesthesiologists (Issue #2068; not matched by `-k staff`).

Coverage gap: beyond the anesthesiology cases above, roster generation
+ `assign_staff` dispatch have no dedicated unit tests today; they are
exercised transitively by integration + e2e tests. Adding a focused unit test file for
`generate_roster` (scale invariants, ID uniqueness, extra-role
inclusion) and `assign_staff` (per-event-type dispatch, empty-roster
fallback) is a low-cost follow-up.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
