<!-- Extracted from `README.md` (Issue #568 PR A2). Update the pointer in README when this file's heading changes. -->

# Module Dependency Graph

Conceptual data-flow view of the main modules. It is not the literal import graph: the diagram shows the order in which `clinosim/simulator/` calls the modules. The literal graph, which does have many module-to-module imports, is in [Import graph](#import-graph) below.

```mermaid
flowchart TD
    codes["codes<br/>(international code systems)"]
    locale["locale<br/>(country)"]
    output["output<br/>(FHIR / CIF / CSV)"]
    patient["patient activator"]
    encounter["encounter"]
    disease["disease (YAML)"]
    facility["facility (queue)"]
    population["population"]
    staff["staff"]
    healthcare["healthcare_system"]
    identity["identity<br/>(insurance numbering)"]

    subgraph loop["daily simulation loop"]
        cc["clinical_course"] --> phys["physiology"]
        phys --> obs["observation"]
        phys --> dx["diagnosis"]
        dx --> cc
        obs --> proc["procedure + MAR"]
        dx --> order["order"]
        order --> proc
    end

    codes -->|lookup| output
    locale --> output
    locale --> patient
    patient --> encounter
    encounter --> loop
    disease --> loop
    facility --> loop
    loop --> output
    population --> disease
    population --> facility
    population --> staff
    healthcare --> staff
    population --> identity
    identity --> output
```

`llm_service` and `validator` are cross-cutting (used in dedicated phases).
`identity` is an enricher (AD-54) that is on by default (JP can opt out with
`--no-jp-insurance`; US always runs it): it runs as a post-population pass via the
enricher registry (AD-56) and its data is emitted as FHIR `Coverage` by `output`.

See each module's `clinosim/modules/<module>/README.md` for details.

## Import graph

A module may import the foundation packages and the public names of the modules that its README `## Dependencies` section names (design rule: layer 1 imports layer 0 and the declared modules). The table lists, per module, the other modules it imports: at module level, and inside a function (lazy imports, used to avoid import cycles and to defer a YAML load). It is generated from the import statements of `clinosim/modules/` with `python -m tests.unit.module_edges --markdown` (the walk of the boundary ratchet, `modules/_shared` and the foundation packages left out; `python -m tests.unit.module_edges --tree` adds the foundation packages and the other `clinosim` packages). `tests/unit/docs/test_module_dependencies_declared.py` fails when a module imports a module that its README (English or Japanese) does not name, so the `## Dependencies` sections stay equal to this table.

<!-- BEGIN GENERATED: python -m tests.unit.module_edges --markdown -->

| Module | Imports (module level) | Imports (in a function) |
|---|---|---|
| `allergy` | — | `population` |
| `antibiotic` | `hai`, `observation`, `order`, `renal` | — |
| `care_level` | — | — |
| `clinical_course` | `critical_care`, `disease`, `drug_safety`, `observation`, `order`, `physiology`, `renal` | `prophylaxis` |
| `code_status` | — | — |
| `critical_care` | `disease`, `observation`, `physiology` | — |
| `device` | `clinical_course`, `physiology` | `critical_care` |
| `diagnosis` | — | `observation` |
| `disease` | `clinical_course`, `order` | `physiology`, `renal` |
| `document` | `clinical_course`, `disease`, `drug_safety`, `encounter`, `llm_service`, `metabolic`, `observation`, `order`, `output`, `population`, `triage` | `health_checkup`, `imaging`, `immunization`, `longitudinal`, `newborn`, `nursing`, `pediatric`, `renal` |
| `drug_safety` | `observation`, `order` | `allergy`, `disease`, `renal` |
| `encounter` | — | `observation`, `population` |
| `facility` | — | — |
| `family_history` | — | — |
| `hai` | `antibiotic`, `observation`, `physiology` | `clinical_course`, `device` |
| `health_checkup` | `document`, `observation`, `physiology` | `order`, `patient`, `population` |
| `healthcare_system` | — | — |
| `identity` | — | — |
| `imaging` | `output` | `clinical_course`, `disease`, `document` |
| `immunization` | `pediatric` | `document`, `encounter`, `observation`, `physiology`, `population`, `staff` |
| `llm_service` | — | `document` |
| `longitudinal` | — | `drug_safety`, `observation`, `patient`, `physiology`, `population`, `renal` |
| `metabolic` | `longitudinal`, `order`, `population` | `drug_safety` |
| `monitoring` | `observation`, `patient` | `physiology` |
| `newborn` | — | `order`, `output` |
| `nursing` | — | `staff` |
| `observation` | `disease`, `order`, `physiology` | `clinical_course` |
| `order` | `drug_safety`, `facility`, `imaging`, `observation`, `output`, `renal`, `staff` | `disease`, `population` |
| `output` | `allergy`, `clinical_course`, `code_status`, `diagnosis`, `disease`, `document`, `identity`, `imaging`, `immunization`, `newborn`, `observation`, `order`, `patient`, `pediatric`, `population`, `sdoh`, `staff`, `triage` | `encounter` |
| `patient` | `population` | `disease`, `drug_safety`, `longitudinal`, `observation` |
| `pediatric` | — | `immunization`, `physiology`, `population` |
| `physiology` | `observation`, `order` | `longitudinal` |
| `population` | `allergy`, `disease`, `encounter`, `immunization` | `identity`, `longitudinal`, `pediatric` |
| `procedure` | `disease`, `encounter` | `document`, `imaging` |
| `prophylaxis` | `order` | `drug_safety`, `population`, `renal` |
| `renal` | `observation`, `order`, `procedure` | `drug_safety`, `physiology`, `population` |
| `resuscitation` | — | `code_status`, `order` |
| `sdoh` | — | — |
| `staff` | — | — |
| `triage` | `observation`, `physiology` | `disease`, `encounter`, `staff` |
| `validator` | `clinical_course`, `observation` | `disease`, `encounter`, `pediatric` |

<!-- END GENERATED: python -m tests.unit.module_edges --markdown -->

## Enforced import boundaries

The literal import graph is held by six rules, stated with their exceptions in
[implementation-rules §2.1](../design-guides/implementation-rules.md#21-module-boundaries)
and counted by `tests/unit/repo/test_module_boundaries.py`:

1. foundation packages (`datafiles`, `determinism`, `seeding`, `age_bands`,
   `timeutil`, `reference_data`, `log`, `countries/__init__`, `country_profile`,
   `codes`, `locale`, `types`, `modules/_shared`) do not import modules,
   the simulator, eval or audit;
2. a domain module (`clinosim/modules/<m>/`, except `output`) does not import
   `clinosim.simulator`;
3. no package imports a `_`-prefixed module or name of another package
   (exceptions: `_<topic>_thresholds` / `_<topic>_defaults` constant modules,
   `_bb_*` bundle builders imported by `output/fhir_r4/builder.py` or an
   `audit.py`, and `modules/_shared`);
4. `clinosim/modules/output/` does not import `clinosim.simulator`;
5. `clinosim/eval/` and `clinosim/audit/` do not import `clinosim.simulator`;
6. no package builds a path into another package's `reference_data` directory.

Every rule's total is 0 and the test asserts it.
`python -m tests.unit.module_boundaries --clusters 10` prints today's totals
and the largest `<importing package> -> <target>` clusters per rule.

---
