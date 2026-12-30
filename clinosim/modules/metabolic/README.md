# `clinosim.modules.metabolic` — BMI-derived and metabolic-cluster chronic conditions

Deterministic chronic-condition enrichment for metabolic syndrome components. Axis 1 is **E66 obesity ICD derivation** from `PersonRecord.bmi` (gated by a per-person coding-rate coin, Issue #1773); axis 2 is **E88.81 metabolic syndrome** from the 4-way AND over BMI + HTN + Dyslipidemia + DM; axis 3 is **K76.0 NAFLD** from a BMI + DM-weighted per-person Bernoulli (suppressed for F10 alcohol-use-disorder patients, Issue #1756); axis 4 is **G47.30 OSA** from a BMI + sex + age-weighted per-person Bernoulli calibrated to moderate-to-severe OSA (adults age ≥ 18 only, Issue #1779); axis 5 is **GLP-1 agonist pharmacotherapy** for the E66.9 / E66.01 cohort via new entries in `chronic_medications.yaml` (Semaglutide / Tirzepatide / Liraglutide, SC, exclusive-class). All five axes close out the META #1137 cluster 2 scope.

## Purpose

Fill a data-completeness gap identified in the 2026-09-05 cohort audit: `PersonRecord.bmi` was already set at generation and consumed by multiple acute-event risk multipliers, but the ICD-10 obesity classification derived from BMI (E66) was absent from `chronic_conditions` entirely (0% emission vs ~41% CDC NHANES 2017-20 US adult prevalence). The module splits BMI-driven condition derivation out of the shared `demographics.yaml:chronic_prevalence` sampler so a Bernoulli draw is never involved in a condition that is a deterministic function of a Layer-1 attribute, and it collects the four cluster-2 enrichers (plus the GLP-1 pharmacotherapy layer) in one place for a single contributor-facing seam.

Fields written: appends ICD-10 codes to `PersonRecord.chronic_conditions`. Does not touch `encounters`, labs, or `current_medications` directly — the medication layer (axis 5) is served by the shared `chronic_medications.yaml` pipeline through the activator.

## Scope

- **In scope**: E66 obesity ICD derivation (BMI → E66.3 / E66.9 / E66.01), E88.81 metabolic syndrome 4-way AND, K76.0 NAFLD BMI + DM Bernoulli, G47.30 OSA BMI + sex + age Bernoulli, GLP-1 pharmacotherapy yaml entries for E66.9 / E66.01, lipid monitoring with statin titration and the ezetimibe add-on at chronic follow-up visits (`statin_monitoring.py`), the end of the intravenous treatment of diabetic ketoacidosis (`ketoacidosis_resolution.py`, Issue #4001), and the subcutaneous basal-insulin order that replaces it (`ketoacidosis_transition.py`, Issue #4186).
- **Out of scope**: FHIR serialisation ([`output`](../output/README.md)); code-display lookups ([`codes`](../../codes/)); locale text ([`locale`](../../locale/README.md)); chronic-prevalence Bernoulli sampling at POP_GENERATION (`demographics.yaml`); BMI trajectory year-over-year drift (deferred); K76.0 → ALT/AST baseline tie-in (deferred, tracked as a follow-up); bariatric surgery referral encounter + weight-loss counseling procedure codes (deferred, tracked as a follow-up); when the daily loop switches a DKA stay and placing the order and ending the infusions (`_transition_ketoacidosis_to_subcutaneous` in `simulator/daily_loop.py` gates the day, calls `ketoacidosis_subcutaneous_orders`, places its orders and calls `stop_ketoacidosis_infusions`).

## Public API

```python
from clinosim.modules.metabolic import (
    e66_bmi_enricher,            # POST_POPULATION order=15; BMI → E66.*
    e88_81_syndrome_enricher,    # POST_POPULATION order=16; 4-way AND → E88.81
    k76_0_nafld_enricher,        # POST_POPULATION order=17; BMI + DM → K76.0
    g47_30_osa_enricher,         # POST_POPULATION order=18; BMI × sex → G47.30
)
```

The four enrichers are the module's only Python-facing public surface. Axis 5 ships as yaml entries (`locale/shared/chronic_medications.yaml` E66.9 / E66.01 blocks) and has no Python export. All four enrichers accept the standard `ctx` (with `.population.persons`) and mutate `PersonRecord.chronic_conditions` in place.

Statin monitoring and ketoacidosis resolution are imported from their submodules (no re-export in `__init__.py`):

```python
from clinosim.modules.metabolic.statin_monitoring import (
    load_statin_monitoring_rules,     # validated reference_data/statin_monitoring.yaml
    is_statin_monitoring_visit,  # chronic follow-up renewal visit of a dyslipidemia patient on a statin
    titrate_statin,              # step the statin up the country's ladder
    add_lipid_add_on,            # start ezetimibe on maximal statin therapy
    restore_titrated_statin,     # carry the titrated dose into a later profile
    restore_lipid_add_on,        # carry the add-on into a later profile
    is_lipid_panel_due,             # cadence of the full lipid panel
    lipid_panel_labs,            # the panel analytes a visit adds
    note_lipid_panel,            # record the visit's LDL on the ledger
    annotate_titration,          # mark the renewed statin item
    ldl_target,                  # LDL target of the note (target-based countries)
    ldl_risk_threshold,          # risk-based LDL threshold of the note (US)
    is_on_maximal_statin,           # whether the statin is at the country's maximal dose
)
from clinosim.modules.metabolic.ketoacidosis_resolution import (
    load_ketoacidosis_resolution_rules,   # validated reference_data/ketoacidosis_resolution.yaml
    is_ketoacidosis_resolved,           # the labs meet the resolution criteria
    is_ketoacidosis_transition_due,     # an insulin infusion runs and DKA resolved or hit the day cap
    ketoacidosis_transition_time,    # when that switch happens: the resolving lab's result time within the day (Issue #4913)
    ketoacidosis_resolution_time,    # the first lab result at which the resolution criteria are met
    basal_regimen_entry,             # the protocol's basal subcutaneous insulin entry
    stop_ketoacidosis_infusions,     # end the running insulin, saline and potassium orders
)
from clinosim.modules.metabolic.ketoacidosis_transition import (
    ketoacidosis_subcutaneous_orders,  # the basal subcutaneous insulin order: home dose, else weight-based start dose
)
```

These files are RNG-free and import no simulator code. Their thresholds, ladders and criteria are in `reference_data/` (validated at load by `StatinMonitoringRules` and `KetoacidosisResolutionRules`, `extra="forbid"`).

Internal derivation primitives (`_derive_e66_code`, `_is_e66_icd_coded`, `_derive_metabolic_syndrome`, `_nafld_probability`, `_sample_nafld`, `_derive_nafld_assignment`, `_bmi_tier`, `_osa_probability`, `_sample_osa`, `_derive_osa_assignment`) are leading-underscore and intended to stay testable but not stable — call sites outside `clinosim/modules/metabolic/` should go through the enrichers. The former `_has_code_with_prefix` module-local helper has been replaced by the shared `clinosim.codes.has_icd_prefix`.

## Determinism

- **Axis 1**: the E66 tier is a pure function of BMI (`_derive_e66_code`); whether an adult (age ≥ 20) of that BMI actually receives the code is a per-person Bernoulli (`_is_e66_icd_coded`, one uniform from the person's generator for the axis against `e66_coding_rate(bmi, country)`, so no other stream shifts). The rate is read from `reference_data/e66_coding_rates.yaml` (Issue #4776; sources in the file): 4 % for BMI 25-29.9 (Baer 2013, Mocarski 2018), 44 % / 59.8 % / 73.9 % for BMI 30-34.9 / 35-39.9 / ≥ 40 (Kuti 2026, ICD-10-CM claims). **This enricher is the only owner of the E66 coding rule**: the population engine codes no E66, BMI is measured for everyone, and every rule that depends on obesity (OSA, NAFLD, E88.81, the BMI-tier acute-event multipliers, the `obesity` severity modifiers, the community-mortality weight in `population/mortality.py`) reads the BMI, never the E66 Condition. JP uses the US rates because no Japanese source could be read (documented in the YAML); the JP mapping writes E66.3 as E66.9.
- **Axis 2**: pure deterministic function of BMI + chronic-condition set. Zero RNG consumption. Byte-identity preserved for cohorts whose chronic-condition set never satisfies the E88.81 4-way AND.
- **Axes 3-4**: per-person Bernoulli (`_sample_nafld`, `_sample_osa`): one uniform from the person's generator for the axis, compared against the BMI (+ DM / sex)-weighted probability. The generator of axes 1, 3 and 4 is `derive_sub_seed(ctx.master_seed, ENRICHER_SEED_OFFSETS["metabolic"], "<person_id>|<axis>")` (`_person_rng`), so the same options give the same codes, a person coded in a cached run is coded the same way again, and the axes of one person are independent (the axis is part of the key).
- **Axis 5**: served by the chronic-medications activator pipeline, which uses the shared per-patient sub-RNG. That draw is seeded per patient by `clinosim.seeding.chronic_medication_seed(patient_id)` (called from `patient/activator.py::derive_home_medications`), not by an `ENRICHER_SEED_OFFSETS` entry; the metabolic module does not register its own sub-seed.

`ENRICHER_SEED_OFFSETS["metabolic"]` (`0x4D45`, `"ME"`) is the module's one entry; axis 2 draws nothing.

## Dependencies

- `clinosim.types.population.PersonRecord` — reads `.bmi`, `.sex`, `.person_id`; mutates `.chronic_conditions`.
- `clinosim.seeding` — `ENRICHER_SEED_OFFSETS`, `derive_sub_seed`; `clinosim.determinism.default_rng` — the person's generator for the axis 1 coding coin and the axis 3 / 4 draws.
- `clinosim.codes.valuesets` — `has_icd_prefix` (ICD prefix matching on the chronic-condition list), `concept_group`, `iter_chronic_codes`.
- `clinosim.modules.population` — `LEGAL_ADULT_AGE` and the WHO BMI tier constants (`BMI_OVERWEIGHT_THRESHOLD`, `BMI_OBESE_THRESHOLD`, `BMI_MORBID_OBESITY_THRESHOLD`, defined in `population/_population_thresholds.py`).
- Downstream, axis 5 depends on `clinosim.modules.patient.activator` reading the yaml entries at patient activation.
- `statin_monitoring.py`: `clinosim.modules.longitudinal.med_lookup.resolve_med_name` (the add-on's `chronic_medications.yaml` entry), `clinosim.modules.drug_safety` (`allergy_skip_verdict`), `clinosim.codes.drugs` and `clinosim.codes.valuesets` (statin class, value sets), `clinosim.types.patient.HomeMedication`, `clinosim.datafiles.load_data_yaml`, `clinosim.fired_counters`.
- `ketoacidosis_resolution.py`: `clinosim.countries.country_slot` (the protocol's per-country block key), `clinosim.types.encounter` (`Order`, `OrderResult`, `OrderStatus`, `OrderType`), `clinosim.datafiles.load_data_yaml`, `clinosim.fired_counters`.
- `clinosim.modules.order` — `stop_marker.is_stop_marker`, `stop_marker.stop_order`, `STOP_REASON_KETOACIDOSIS_RESOLVED` and `STOP_REASON_SUBCUTANEOUS_INSULIN_TRANSITION` (`ketoacidosis_resolution.py`); `dose_text.StrengthVariant` and `dose_text.parse_strength` (`statin_monitoring.py`); `protocol_medication_orders` and `resolve_entry_dose` (`ketoacidosis_transition.py`).
- `ketoacidosis_transition.py`: `clinosim.countries.country_code`, `clinosim.locale.i18n.t` (the order's intent text), `clinosim.types.encounter.Order`.

Cross-module imports are those listed above: `population`, `longitudinal`, `drug_safety` and `order`. Register side (`clinosim/simulator/enrichers.py`) imports the four enrichers; the simulator reads the statin rules (`simulator/outpatient.py`, `simulator/_setup.py`) and the ketoacidosis rules (`simulator/daily_loop.py`), and the outpatient SOAP note reads the statin rules (`document/narrative/renderers/section_builders/outpatient_soap.py`).
- `ketoacidosis_transition.py` (Issue #4402): `clinosim.fired_counters` (`ketoacidosis.basal_first_dose.at_transition`).

## Constants and configuration

Thresholds live as module-level constants in `engine.py` rather than yaml so the deterministic-derivation invariant stays co-located with the derivation code:

- `_BMI_OVERWEIGHT_THRESHOLD` (25.0), `_BMI_OBESITY_THRESHOLD` (30.0), `_BMI_MORBID_THRESHOLD` (40.0) — WHO BMI tier bounds, imported as local aliases of the `clinosim.modules.population` constants `BMI_OVERWEIGHT_THRESHOLD` / `BMI_OBESE_THRESHOLD` / `BMI_MORBID_OBESITY_THRESHOLD` (single source of truth; also used by `_bmi_tier` across axes 1-4).
- `reference_data/e66_coding_rates.yaml` (read by `e66_coding.py`, schema `E66CodingRates`) — axis 1 per-country, per-BMI-band E66 coding rates (Issues #1773, #4776).
- `_SYNDROME_BMI_THRESHOLD = 30.0`, `_HTN_PREFIXES`, `_DYSLIPIDEMIA_PREFIXES`, `_has_diabetes` (shared `diabetes` value set via `concept_group`), `_SYNDROME_CODE = "E88.81"` — axis 2 AND criteria.
- `_NAFLD_CODE = "K76.0"`, `_NAFLD_OBESE_PREVALENCE = 0.60`, `_NAFLD_MORBID_PREVALENCE = 0.85`, `_NAFLD_DM_UPLIFT = 1.15`, `_NAFLD_SALT = "metabolic.nafld.v1"`, `_F10_PREFIXES = ("F10",)` — axis 3 anchors (Younossi 2016 obese sub-cohort) and the F10 exclusion gate (Issue #1756).
- `_OSA_CODE = "G47.30"`, `_OSA_PREVALENCE_MALE`, `_OSA_PREVALENCE_FEMALE`, `_OSA_AGE_SPLIT`, `_OSA_AGE_FACTOR_MALE` / `_FEMALE` — axis 4 anchors (BMI tier × sex table × age factor, calibrated to Peppard 2013 AHI ≥ 15).

Axis 5 constants live in `locale/shared/chronic_medications.yaml` under the `E66.9:` / `E66.01:` blocks (drug names, doses, routes, probabilities, `exclusive_classes: ["glp1_agonist"]`). A later refinement can externalise axis 2's AND criteria into `reference_data/metabolic_syndrome_criteria.yaml` if a 3-of-5 NCEP ATP III relaxation is ever added.

## Directory contents

```
clinosim/modules/metabolic/
├── __init__.py           # Public re-exports (4 enrichers)
├── engine.py             # Derivation primitives + 4 enricher wrappers
├── e66_coding.py         # Per-country, per-BMI-class rate at which an E66 diagnosis is recorded
├── statin_monitoring.py  # Lipid monitoring, statin titration, ezetimibe add-on (Issue #2877, #2942)
├── ketoacidosis_resolution.py  # End of the intravenous DKA treatment (Issue #3450)
├── ketoacidosis_transition.py  # The subcutaneous basal-insulin order of the transition (Issue #4186)
├── reference_data/
│   ├── e66_coding_rates.yaml         # E66 recording rate per country and BMI class
│   ├── statin_monitoring.yaml        # LDL thresholds, ladders, panel cadence
│   └── ketoacidosis_resolution.yaml  # DKA resolution criteria and the infusion stop
├── README.md             # (this file)
└── README.ja.md          # Japanese sibling
```

No sub-packages. The enrichers' constants are inline; the statin and ketoacidosis rules are in `reference_data/`; axis-5 pharmacotherapy ships via the shared chronic_medications yaml. No audit plug-in.

## Enricher wiring

Registered in `clinosim.simulator.enrichers.register_builtin_enrichers`:

| Enricher | Stage | Order | Prereqs |
|---|---|---|---|
| `e66_bmi_enricher` | `POST_POPULATION` | 15 | BMI finalised at POP_GENERATION |
| `e88_81_syndrome_enricher` | `POST_POPULATION` | 16 | chronic_prevalence sampler (HTN/DM/Dyslipidemia) + E66 enricher |
| `k76_0_nafld_enricher` | `POST_POPULATION` | 17 | BMI + DM finalised |
| `g47_30_osa_enricher` | `POST_POPULATION` | 18 | BMI + sex + age finalised (age < 18 skipped) |

All four run after allergy / identity (order 10). All are always-on (no locale or config gate) — the thresholds themselves gate emission.

Axis 5 is served by the standard medication activator reading `chronic_medications.yaml`; no new enricher registration.

## Output surfaces (consumers)

- `PersonRecord.chronic_conditions` — appended ICD-10 codes flow into every downstream consumer that reads chronic conditions, including:
  - FHIR Condition serialisation ([`output/fhir_r4/documents/composition.py`](../output/fhir_r4/documents/composition.py))
  - Narrative generation ([`document/narrative/`](../document/narrative/))
  - Community-mortality comorbidity SMR in `population/mortality.py` (drawn from `population/aging.py::advance_population`) and risk lookups in `simulator/outpatient.py`
  - DR + consistency validators ([`validator/`](../validator/))
- `locale/shared/chronic_medications.yaml` E66.9 / E66.01 blocks (axis 5) are consumed by `modules/patient/activator.py` → `HomeMedication.drug_name` → downstream prescription paths.

## Testing

`tests/unit/modules/metabolic/`:

- `test_e66_bmi_enricher.py` (13) — derivation boundary tests, enricher-behavior tests (incl. the #1773 coding-rate gate), mixed-cohort smoke, pre-existing-variant pass-through.
- `test_e88_81_syndrome_enricher.py` (14) — 8 derivation AND-criteria tests + 5 enricher-behavior tests + 1 mixed-cohort smoke.
- `test_k76_0_nafld_enricher.py` (14) — 4 probability anchor + DM-uplift + 4 SHA-draw + 2 derivation-wrapper + 4 enricher-behavior (incl. 500-person prevalence band + RNG-neutral cross-seed).
- `test_g47_30_osa_enricher.py` (16) — BMI-tier boundary, prevalence anchors (M / F / ratio / unknown-sex fallback), SHA-draw (incl. salt separation from K76.0), derivation-wrapper, enricher-behavior (incl. sex-gradient visibility + RNG-neutral cross-seed).
- `test_k76_f10_contradiction_gate_1756.py` (6) — K76.0 / F10 mutual-exclusion gate (Issue #1756).
- `test_osa_age_gate_1779.py` (8) — adult-only OSA gate (Issue #1779).
- `test_osa_prevalence_peppard.py` (4) — parametrised expected-prevalence check against Peppard 2013 bands.
- `test_statin_monitoring_2877.py`, `test_statin_escalation_measured_ldl_2927.py`, `test_ezetimibe_measured_ldl_2942.py` — statin titration, the LDL-driven step-up and the ezetimibe add-on.
- `test_ketoacidosis_resolution_3450.py` — DKA resolution criteria, the infusion stop and the basal regimen entry.
- `test_ketoacidosis_transition_4186.py` — the subcutaneous basal-insulin order (weight-based start dose, home dose resumed without reading the weight, no basal entry).
- `test_metabolic_reference_yaml_models_4001.py`, `test_metabolic_module_owned_4001.py` — the reference YAML models forbid unknown keys; the moved code imports without the simulator.

Total: 75 collected tests. All run in < 1 s; no fixtures beyond local `_person` + `_Ctx` dataclasses.

End-to-end byte-identity checks use `scripts/engine-fingerprint.sh`.
- `test_ketoacidosis_basal_first_dose_4402.py` — the first basal insulin dose of the transition is given at the order time, before the infusions end, and a stay discharged on the day of the switch has it charted (Issue #4402).

## Ownership

Primary audit touchpoint: the clinical anchors (Younossi 2016, Peppard 2013) in `engine.py`'s module docstring. Future axes should land as sibling axis files once the module exceeds ~600 LOC — the current single `engine.py` is review-friendly at ~420 LOC but will need a per-axis split if more axes are added (the E66 coding rate already lives in `e66_coding.py`).

Open future work:

- **K76.0 NAFLD → ALT/AST baseline tie-in** — downstream PR will steer liver-enzyme emission toward elevated range for K76.0-chronic patients so the "lab-conditional" half of the issue scope is also satisfied.
- **Bariatric surgery referral encounter + weight-loss counseling procedure** — the GLP-1 pharmacotherapy half of axis 5 ships here; the surgery referral encounter and counseling procedure code emission need new encounter yaml entries rather than a chronic-med addition.
- **BMI trajectory** — current `PersonRecord.bmi` is static over the sim window. A year-by-year BMI trajectory would let BMI drift year-over-year and reclassify a patient between E66 tiers mid-sim.

## See also

- `clinosim/modules/allergy/README.md` — POST_POPULATION enricher template reference.
- `.github/TEMPLATE_MODULE_README.md` — canonical 11-section skeleton.
