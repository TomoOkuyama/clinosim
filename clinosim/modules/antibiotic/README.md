# `clinosim.modules.antibiotic` — HAI empirical + narrow antibiotic regimens

## Purpose

Third module in the always-on HAI cascade
([`device`](../device/README.md) → [`hai`](../hai/README.md) → this
module → observation microbiology emitter). Consumes
`extensions["hai"]` and, for each HAI event whose onset is on / before
the snapshot, materialises the IDSA 2009 / 2016 empirical regimen
plus (PR3b-3 Pass 2) the S/I/R-driven narrow / de-escalation
regimen. Every regimen becomes one `Order(MEDICATION)` +
N `MedicationAdministration` records that the existing
`fhir_r4/medications/medications.py` builder emits without a new builder.

## Scope

- **In scope**: `ANTIBIOTIC_DRUGS` canonical drug-key dict (single
  source of truth for antibiotic names — YAML loaders validate
  drug_key strings against it at import); `load_hai_empirical` +
  `load_narrow_ladder` (both YAML-loader with per-validator
  6-layer defense); `build_regimens` + `generate_mar_doses`;
  `_drug_slug` + `_check_fhir_id_length` (FHIR id-length guard —
  Issue-tracked contract that FHIR ids stay under `id` cardinality
  limits); the POST_ENCOUNTER `enrich_antibiotic` enricher with
  same-enricher Pass 2 for S/I/R-driven narrowing (`NarrowOutcome`
  enum + `select_narrow_target` + `narrow_outcome` +
  `narrow_duration_days`); AD-32 future-onset skip
  (pre-skips HAI events that would be truncated post-POST_ENCOUNTER,
  preventing orphan Order/MAR).
- **In scope (audit)**: [`audit.py`](audit.py) — second per-module
  AD-60 audit plug-in. lift_firing_proof exercises
  `enrich_antibiotic` on a synthetic CAUTI HAIEvent (expects 1
  regimen with `drug_key="ceftriaxone"` + `duration_days=7`, one
  MEDICATION Order, seven MAR entries); PR3b-2 extension adds an
  `antibiogram_firing_proof` (synthetic CLABSI + S. aureus HAIEvent
  → 6 susceptibility rows with vancomycin always-S sentinel and a
  cefazolin non-degenerate probe); PR3b-3 adds a narrow proof
  (synthetic CLABSI MSSA → SWITCH to cefazolin). Import-time
  validators also check the narrow-rate and NHSN resistance bands.
- **Out of scope**: HAI event sampling
  ([`hai`](../hai/README.md)); microbiology culture emission
  ([`observation.microbiology`](../observation/microbiology.py));
  FHIR MedicationRequest / MedicationAdministration serialisation
  ([`output/fhir_r4/medications/`](../output/fhir_r4/medications/README.md));
  narrow-target dose / frequency defaults themselves — those live
  in [`_narrow_dose_defaults.py`](_narrow_dose_defaults.py).

## Public API

```python
from clinosim.modules.antibiotic import (
    ANTIBIOTIC_DRUGS,                    # canonical {drug_key: {"name": display}}
    ANTIBIOTIC_LOINC_LOOKUP,             # re-exported from observation.microbiology
)
from clinosim.modules.antibiotic.engine import (
    FREQ_PER_DAY,                        # dose-frequency → doses/day table
    load_hai_empirical,                  # () -> dict[hai_type, regimen] (@lru_cache)
    load_narrow_ladder,                  # () -> dict[hai_type, {organism_snomed: [drug_key, ...]}] (@lru_cache)
    build_regimens,                      # (hai_event, start_datetime) -> list[AntibioticRegimen]
    generate_mar_doses,                  # (regimen, snapshot_datetime, order_id, encounter_end_datetime=None, first_dose=None)
                                         #   -> list[MedicationAdministration]
    NarrowOutcome,                       # Enum {SWITCH, ELIMINATION, NO_CHANGE}
    select_narrow_target,                # (susceptibilities, ladder_for_organism) -> drug_key | None
    narrow_outcome,                      # (narrow_target, empirical_regimens) -> NarrowOutcome
    narrow_duration_days,                # (empirical_start, reported, total_course) -> int
)
from clinosim.modules.antibiotic.enricher import enrich_antibiotic  # POST_ENCOUNTER entry
```

## Determinism

- Sub-seed offset `0x4142` (`"AB"`, PR3b-1) is reserved in
  [`clinosim/seeding.py`](../../seeding.py) as
  `ENRICHER_SEED_OFFSETS["antibiotic"]`, but the enricher draws no
  random numbers: regimens, MAR schedules and narrowing are all
  deterministic functions of the HAI events, `hai_empirical.yaml` and
  the microbiology results.
- PR3b-3 narrowing has **no new RNG** — `select_narrow_target` is
  pure over already-determined susceptibilities from the microbiology
  layer.
- AD-32 future-onset skip: HAI events with onset after the snapshot
  are pre-skipped so the antibiotic emit does not create orphan
  orders when the HAI truncation runs post-POST_ENCOUNTER.
- MAR doses are capped at the earlier of the snapshot and the
  encounter's `discharge_datetime` (Issue #1312). Empirical orders are
  timed at 08:00 on the onset date; narrowed regimens start at the
  culture's `reported_datetime` (skipped when that is after the
  snapshot).
- A minor's empirical and narrowed regimens are dosed by the weight
  charted at admission with the inpatient pediatric dosing table
  (`clinosim.modules.order.pediatric_dose.pediatric_dose_text`,
  `clinosim.modules.order.pediatric_dose.child_dosing`; Issue #3082) —
  never more than the adult dose; order and MAR doses follow.
- An adult's empirical and narrowed orders are dosed for the creatinine
  clearance by the renal dose rule of the protocol antibiotics
  (`clinosim.modules.renal.renal_antibiotic_dose.apply_renal_dose`, from the
  latest creatinine resulted by the order time; Issue #4019); the regimen's
  MAR doses follow the adjusted dose and interval, the first at the written
  dose where the label fixes the initial dose (`keeps_first_dose`). RNG-free.

## Dependencies

- `clinosim.modules._shared` — `get_attr_or_key`, `set_attr_or_key`,
  `get_or_create_container`, `sanitize_id_token`.
- `clinosim.modules.hai` — `HAI_TYPES`, `load_hai_antibiogram`
  (narrow-ladder validation).
- `clinosim.modules.order.engine` — `parse_dose_string`.
- `clinosim.modules.order.pediatric_dose` — `pediatric_dose_text`,
  `child_dosing` (Issue #3082).
- `clinosim.modules.renal.renal_antibiotic_dose` — `RenalDoseContext`,
  `apply_renal_dose`, `keeps_first_dose` (renal dosing, Issue #4019).
- `clinosim.modules.observation.microbiology` —
  `antibiotic_loinc_lookup` (re-exported as
  `ANTIBIOTIC_LOINC_LOOKUP`).
- `clinosim.modules.antibiotic._narrow_dose_defaults` — per-drug
  narrow-target dose + frequency defaults.
- `clinosim.audit.registry` (via `audit.py`) — AD-60 audit
  registration.
- `clinosim.types.antibiotic` — `AntibioticRegimen`.
- `clinosim.types.encounter` — `MedicationAdministration`, `Order`,
  `OrderType`, `OrderStatus`.
- `clinosim.types.hai` — `HAIEvent`; `clinosim.types.microbiology` —
  `SusceptibilityResult`.
- `yaml`.
- `clinosim.modules.hai` — also `hai_icd10_code`; `load_hai_organisms` (lazy, in-function import).
- `clinosim.modules.order` — also `stable_nurse` (lazy, in-function import).

## Constants and configuration

- Reference YAML validated by model `_NarrowLadderFile`
  (`narrow_ladder.yaml`, in `load_narrow_ladder`) and
  `_HaiEmpiricalFile` (`hai_empirical.yaml`, in `load_hai_empirical`)
  in `engine.py`; a malformed file raises at load.
- **`ANTIBIOTIC_DRUGS`** (`__init__.py`) — canonical drug-key dict.
  Keys are lowercase snake_case (`vancomycin`, `piperacillin_tazobactam`,
  `ceftriaxone`, `ampicillin`, `cefazolin`, `gentamicin`,
  `meropenem`, `ciprofloxacin`, `trimethoprim_sulfamethoxazole`,
  `cefepime`, …) matching the microbiology antibiotics section +
  `ANTIBIOTIC_LOINC_LOOKUP`. The YAML loaders validate every
  `drug_key` string against this dict at import (PR-90 lesson).
- **`FREQ_PER_DAY`** (`engine.py`) — dose frequency string →
  doses/day (`"q24h" → 1`, `"q12h" → 2`, `"q8h" → 3`, `"q6h" → 4`,
  `"q4h" → 6`)
  consumed by `generate_mar_doses`.
- **Reference YAMLs**:
  - [`reference_data/hai_empirical.yaml`](reference_data/hai_empirical.yaml)
    — IDSA 2009/2016 empirical regimen per HAI type. `load_hai_empirical`
    validates the hai_type keys against `HAI_TYPES` in both directions
    and every drug_key against `ANTIBIOTIC_DRUGS`.
  - [`reference_data/narrow_ladder.yaml`](reference_data/narrow_ladder.yaml)
    — per (HAI type, organism SNOMED) narrow target ladder. Loader
    `_validate_narrow_ladder` cross-validates against `HAI_TYPES` +
    `hai_antibiogram.yaml` + `ANTIBIOTIC_DRUGS`, and requires a ladder
    entry for every (HAI type, organism) in the antibiogram
    (reverse coverage).
- **Narrow-target dose defaults** ([`_narrow_dose_defaults.py`](_narrow_dose_defaults.py),
  Issue #637) — per-drug (dose_string, frequency) pair returned by
  `_narrow_dose_frequency` in the enricher.
- **FHIR ID prefixes** (`engine.py`) — `ABX_REGIMEN_ID_PREFIX`,
  `ABX_ORDER_REQ_PREFIX`, `ABX_ORDER_ID_PREFIX` (the former
  `ABX_NARROW_SUFFIX` is removed, #2208 — narrowed regimens use
  `abx-{hai_id}-{slug}` and carry their intent in
  `medication_intent="narrowed"`).
  `_check_fhir_id_length` enforces the FHIR `id` cardinality limit
  at every emission site (Issue-tracked; `_DRUG_SLUG_OVERRIDES`
  handles the drug names that would otherwise blow the length
  budget).
- **`AntibioticRegimen.discontinuation_datetime`** — forward-compat
  slot populated by PR3b-3 narrowing (`intent="narrowed"` regimens
  set `discontinuation_datetime = reported_datetime` on displaced
  empirical entries, truncates their later MAR doses and sets the
  matching `Order.status = OrderStatus.STOPPED`, which the medications
  builder emits as `MedicationRequest.status="stopped"`).

## Directory contents

```
clinosim/modules/antibiotic/
  __init__.py                        ANTIBIOTIC_DRUGS + ANTIBIOTIC_LOINC_LOOKUP re-export
  engine.py                          build_regimens + generate_mar_doses + narrow_* helpers + loaders + validators
  enricher.py                        POST_ENCOUNTER enrich_antibiotic (Pass 1 empirical + Pass 2 narrowing)
  audit.py                           AD-60 audit plug-in (second per-Module) — lift_firing_proof (empirical + antibiogram + narrow)
  _narrow_dose_defaults.py           narrow-target dose + frequency defaults (Issue #637)
  reference_data/
    hai_empirical.yaml               IDSA empirical regimen per HAI type
    narrow_ladder.yaml               per (HAI type × organism) narrow ladder
```

## Enricher wiring

Registered in
[`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py):

- `name="antibiotic"`, `stage=POST_ENCOUNTER`, `order=85`,
  `enabled=lambda c: True`. Runs AFTER `hai` (order=80) so
  `extensions["hai"]` is populated.
- The `audit.py` module registers with the AD-60 audit framework at
  import time.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| Enricher registry | [`clinosim/simulator/enrichers.py`](../../simulator/enrichers.py) | POST_ENCOUNTER order=85 registration. |
| Audit registry | [`clinosim/modules/antibiotic/audit.py`](audit.py) | AD-60 audit plug-in. |
| HAI module | [`clinosim/modules/hai/enricher.py`](../hai/enricher.py), [`clinosim/modules/hai/__init__.py`](../hai/__init__.py) | Cross-import `ANTIBIOTIC_LOINC_LOOKUP`. |
| Clinical audit axis | [`clinosim/audit/axes/clinical.py`](../../audit/axes/clinical.py) | Imports `ANTIBIOTIC_LOINC_LOOKUP` and the `ABX_*` id prefixes for the narrow-rate gate. |
| FHIR medications builder | [`clinosim/modules/output/fhir_r4/medications/`](../output/fhir_r4/medications/README.md) | Emits `MedicationRequest` + `MedicationAdministration` from the appended `Order` + MAR records (`status="stopped"` on discontinued empirical). |

## Testing

```bash
pytest tests/unit -k antibiotic -q
pytest tests/integration -k "antibiotic" -q
clinosim audit run -d <cohort_dir> --module antibiotic
```

Individual files:

- [`tests/unit/codes/test_antibiotic_code_lookup.py`](../../../tests/unit/codes/test_antibiotic_code_lookup.py)
  — `ANTIBIOTIC_LOINC_LOOKUP` coverage.
- [`tests/unit/modules/antibiotic/test_antibiotic_engine.py`](../../../tests/unit/modules/antibiotic/test_antibiotic_engine.py)
  — `build_regimens` + narrow-selection helpers.
- [`tests/unit/modules/antibiotic/test_antibiotic_enricher_unit.py`](../../../tests/unit/modules/antibiotic/test_antibiotic_enricher_unit.py)
  — enricher Pass 1 + Pass 2 unit.
- [`tests/unit/types/test_antibiotic_types.py`](../../../tests/unit/types/test_antibiotic_types.py),
  [`tests/unit/types/test_antibiotic_discontinuation.py`](../../../tests/unit/types/test_antibiotic_discontinuation.py)
  — dataclass shape (incl. `discontinuation_datetime` slot).
- [`tests/unit/modules/antibiotic/test_antibiotic_id_length.py`](../../../tests/unit/modules/antibiotic/test_antibiotic_id_length.py)
  — `_check_fhir_id_length` guard.
- [`tests/unit/modules/antibiotic/test_antibiotic_yaml_loader.py`](../../../tests/unit/modules/antibiotic/test_antibiotic_yaml_loader.py)
  — 6-layer loader validators.
- [`tests/unit/modules/antibiotic/test_antibiotic_loinc_lookup.py`](../../../tests/unit/modules/antibiotic/test_antibiotic_loinc_lookup.py)
  — LOINC lookup single-sourcing.
- [`tests/integration/test_antibiotic_forced_e2e.py`](../../../tests/integration/test_antibiotic_forced_e2e.py),
  [`test_antibiotic_audit.py`](../../../tests/integration/test_antibiotic_audit.py)
  — end-to-end + AD-60 audit run.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
