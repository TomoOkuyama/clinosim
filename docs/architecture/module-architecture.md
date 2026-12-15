<!-- Extracted from `README.md` (Issue #568 PR A). Update the pointer in README when this file's heading changes. -->

# Module Architecture

> **Note:** the folder map below sketches the conceptual layout; specific
> code counts and file lists are point-in-time snapshots. Refer to the
> canonical module list and count in
> [`../../MODULES.md`](../../MODULES.md) and current per-system code counts
> in [`../../clinosim/codes/README.md`](../../clinosim/codes/README.md).

```
clinosim/
├── codes/                    # ★ International code systems + multilingual display (locale-independent)
│   ├── data/                 # one YAML per code system (icd-10-cm / icd-10 / loinc / jlac10 /
│   │                         #          rxnorm / yj / cpt / k-codes / snomed-ct /
│   │                         #          hot7 / cvx / HL7 terminology / JP-CLINS eCS /
│   │                         #          A1-A15 migration cohort — see clinosim/codes/README.md)
│   └── loader.py             # lookup(system, code, lang) API
│
├── locale/                   # Country/culture-specific data
│   ├── jp/, us/
│   │   ├── names.yaml        # Person names (family + given + reading)
│   │   ├── addresses.yaml    # 47 prefectures / 50 states + ZIP
│   │   ├── demographics.yaml # Age dist, incidence rates
│   │   ├── formatting.yaml   # Date/unit formatting
│   │   ├── reference_range_lab.yaml  # reference ranges (cited sources, simulation settings)
│   │   └── code_mapping_*.yaml  # Internal test name → standard code
│   └── shared/
│       ├── chronic_followup.yaml      # Outpatient patterns by chronic dx
│       ├── chronic_medications.yaml   # Home meds + monitoring
│       └── naming_rules.yaml          # Name generation rules
│
├── config/                   # Hospital configuration YAMLs
│   ├── hospital_operations.yaml  # 50-bed community hospital (default)
│   ├── hospital_small.yaml       # 10-bed clinic
│   ├── hospital_large.yaml       # 200-bed regional hospital
│   ├── llm_service.yaml          # LLM (local Ollama default)
│   ├── llm_service.bedrock.yaml  # AWS Bedrock
│   └── llm_service.sakura.yaml   # Sakura Cloud Ollama
│
├── types/                    # Data type definitions (Pydantic / dataclass)
│   ├── config.py             # SimulatorConfig
│   ├── patient.py            # PatientProfile, ChronicCondition
│   ├── clinical.py           # PhysiologicalState, ClinicalDiagnosis
│   ├── encounter.py          # Encounter, Order, VitalSignRecord, MAR
│   ├── identity.py           # NationalIdentity, InsuranceEnrollment, IdentityTimeline
│   └── output.py             # CIFDataset, CIFPatientRecord, CIFMetadata
│
├── modules/                  # Functional modules (41 packages, each with README)
│   ├── disease/              # disease YAML protocols
│   ├── encounter/            # ED/outpatient condition YAMLs
│   ├── physiology/           # multi-variable state model + lab/vital derivation
│   ├── clinical_course/      # 6 archetypes + complications + diagnosis feedback
│   ├── diagnosis/            # Bayesian differential (LR table)
│   ├── observation/          # 3-layer lab noise + flagging
│   ├── order/                # Lab/medication/imaging orders + result delays
│   ├── procedure/            # Surgery + bedside procedures + rehabilitation
│   ├── population/           # Population/household generation + life events
│   ├── patient/              # Layer1 → Layer2 activator
│   ├── staff/                # Hospital staff roster + assignment
│   ├── facility/             # Hospital state + M/M/1 queueing
│   ├── healthcare_system/    # Country-specific parameters (JP / US)
│   ├── identity/             # Resident identifier & insurance numbering (on by default; JP opt-out)
│   ├── output/               # CIF / FHIR R4 / CSV + clinical documents
│   │   ├── cif_writer.py              # CIF structural writer
│   │   ├── fhir_r4/                   # FHIR R4 Bulk NDJSON (incl. DocumentReference)
│   │   ├── csv_adapter.py             # CSV tables
│   │   └── hospital_course_extractor.py  # ★ deterministic event extraction
│   ├── llm_service/          # All LLM access (AD-11)
│   │   ├── engine.py                  # LLMService, LLMTaskType, LLMResponse
│   │   ├── factory.py                 # YAML → LLMService
│   │   ├── prompt_registry.py         # ★ YAML-based prompt templates
│   │   ├── cache.py                   # ★ SHA256 disk cache
│   │   ├── providers/                 # ★ Pluggable provider subpackage
│   │   │   ├── base.py                # LLMProvider Protocol + ProviderResponse
│   │   │   ├── ollama.py              # Local Ollama
│   │   │   ├── bedrock.py             # AWS Bedrock (boto3 lazy import)
│   │   │   ├── vllm.py                # vLLM OpenAI-compatible server
│   │   │   └── mock.py                # Deterministic test provider
│   │   └── prompts/                   # ★ Prompt template YAML tree (ja/ + en/, same file names)
│   │       ├── ja/
│   │       └── en/
│   │           ├── narrative_seed.yaml          # per-section fallback prompt
│   │           └── narrative_seed_bundle.yaml   # primary: all sections of one document per call
│   └── validator/            # Comparison against published benchmarks
│
├── simulator/                # Top-level orchestration (dozens of files split by phase / pipeline / dispatch)
│   ├── engine.py             # run_beta, run_forced (thin façade post-C2 split)
│   ├── _setup.py             # pre-flight / cohort cache / time-range helpers (C2a)
│   ├── _dispatch.py          # hospital-event dispatcher + overlap handling (C2b)
│   ├── phases/               # _forward_loop.py (run_forward_loop: one month-by-month loop over every phase)
│   │                         #   + per-phase schedule/dispatch: healthcare_calendar, post_discharge, readmission, ed_slot,
│   │                         #   preoperative (pre-op visit before an elective admission), wound_followup (suture-removal visit)
│   ├── inpatient.py          # Inpatient simulation (_simulate_patient)
│   ├── emergency.py          # ED visit
│   ├── outpatient.py         # Outpatient visit
│   ├── perinatal.py          # Obstetric / newborn encounter shells
│   ├── enrichers.py          # Enricher registry (POST_POPULATION / POST_ENCOUNTER / POST_RECORDS)
│   ├── daily_loop.py         # Per-day inpatient tick
│   ├── discharge_gate.py     # Discharge readiness evaluation
│   ├── vitals_pipeline.py / medication_pipeline.py / lab_pipeline.py  # Per-day pipelines
│   ├── helpers.py            # Layer-2 → Layer-1 write-back, secondary disease, drug route, etc.
│   └── cli.py                # CLI entry point (simulate/generate, narrate, export-fhir, ...)
│
├── audit/                    # `clinosim audit` framework: per-module audit plug-ins (AD-60)
├── eval/                     # `clinosim eval`: structural / clinical / locale scores of a generated cohort
├── benchmarks/               # benchmark harness
├── dataset/                  # `clinosim dataset`: named-preset dataset builder
├── countries/                # country-code predicates and the per-country packages
├── api.py                    # pinned public plug-in API (enrichers, bundle builders, audit modules)
├── decision_log.py           # per-patient decision log (`simulate --decision-log`)
├── fired_counters.py         # how many times each named code path ran in one run
│
└── tests/
    ├── unit/                 # Module unit tests
    ├── integration/          # Cross-module integration tests
    └── e2e/                  # E2E + golden file tests
```

Each module has its own **README.md** documenting purpose, design principles, API, data structures, and extension procedures.

---
