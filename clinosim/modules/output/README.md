# `clinosim.modules.output` — output-adapter entry + CIF writer

## Purpose

The output layer that consumes generated CIF and emits every supported
downstream format. Owns the pluggable adapter registry (AD-58), the
CIF writer + reader, the built-in `csv` and `fhir-r4` adapters, and
the `hospital_course_extractor` discharge-summary fact helper (used by
the CSV adapter and the A/B prompt scripts; the runtime narrative
pipeline does not import it). FHIR R4 emission itself lives in the
[`fhir_r4/`](fhir_r4/README.md) subpackage.

## Scope

- **In scope**: `OutputAdapter` Protocol + `OutputContext` +
  `register_output_adapter` + `get_adapter` + `available_formats` +
  the two built-in adapters (`CsvAdapter`, `FhirR4Adapter`,
  registered lazily by `_ensure_builtins`); `write_cif` (JSON
  writer for structural CIF); `CIFReader` (merges structural CIF +
  a chosen narrative version, `resolve_current_narrative_dir`
  handles the `narratives/current_version.txt` pointer file);
  `HospitalCourseFact` + `extract_hospital_course` +
  the `summarize_*` helpers used by discharge-summary narratives;
  the FHIR-R4 subpackage entry re-exports (`register_bundle_builder`,
  `available_builders`).
- **Out of scope**: FHIR R4 emit logic itself
  ([`fhir_r4/`](fhir_r4/README.md) subpackage — resource builders,
  bundle assembly, post-processing); the CIF format itself
  ([`clinosim.types`](../../types/)); narrative content generation
  ([`document.narrative`](../document/narrative/README.md)).

### Longitudinal service-line emission surface (v0.5 → v0.6.0)

Two service lines drive additional resource shapes that reach FHIR
through the existing adapter (no new resource-type builder needed);
the FHIR R4 subpackage picks them up from the CIF via the same
`_BUNDLE_BUILDERS` registry:

- **Obstetric — mother-side delivery Encounter** with admission dx
  `O80` (also the discharge dx; secondary dx `Z37.0`), delivery Procedure US CPT `59400`
  (JP: no K-code, 正常分娩 is uninsured), and **newborn Encounter** with
  `admit_source = "born"` (`AdmitSource.BORN` enum value in
  [`clinosim/codes/hl7_encounter.py`](../../codes/hl7_encounter.py)) and
  `admit_source_encounter_id` → mother's delivery encounter,
  routed to FHIR `Encounter.partOf` on the newborn side. Discharge
  dx `Z38.0` on the newborn; `Z39` on postpartum outpatient
  encounters via `chronic_followup.yaml`. Newborn perinatal
  conditions P59.9 / P07.3 / P22.0 / L22 / L20.9 reach FHIR as
  ordinary Condition resources. Abortion outcome (O03.9 / O04.5)
  reaches FHIR as an outpatient day-surgery Encounter.
- **Oncology — chemotherapy visit Encounter** with per-cycle
  `MedicationRequest` + `MedicationAdministration` (same
  `order_id`, see [`order`](../order/README.md)), radiation
  therapy `Procedure`, and tumor-marker `Observation` labs
  (CEA / CA19-9 / AFP / PIVKA-II / CA15-3 / PSA).

All emit through the built-in FHIR R4 adapter and are subject to
JP-CLINS eCS profile URL attachment on `country=JP` cohorts (per
[`fhir_r4/labs/README.md`](fhir_r4/labs/README.md)).

## Public API

```python
# Adapter registry (AD-58)
from clinosim.modules.output import (
    register_output_adapter,     # (adapter) — plug-in registration
    register_bundle_builder,     # (fn) — FHIR R4 bundle builder registration
    available_builders,          # () -> list of registered builders
)
from clinosim.modules.output.adapter import (
    OutputContext,               # dataclass (country, narrative_version, options)
    OutputAdapter,               # runtime_checkable Protocol (format_id, description, subdir, convert)
    get_adapter,                 # (format_id) -> OutputAdapter (raises KeyError with available list)
    available_formats,           # () -> [(format_id, description), ...]
)

# Built-in adapter classes (registered via _ensure_builtins on demand)
from clinosim.modules.output.adapters_builtin import CsvAdapter, FhirR4Adapter

# CIF writer + reader
from clinosim.modules.output.cif_writer import write_cif                # (dataset, output_dir) -> None
from clinosim.modules.output.cif_reader import CIFReader, resolve_current_narrative_dir
from clinosim.modules.output.cohort_summary import (   # summary/cohort-summary.json (computed from the CIF)
    build_cohort_summary,        # (records, *, country, period_start, period_end, snapshot_date) -> dict
    write_cohort_summary,        # (cif_dir) -> path; also sets cif/metadata.json "cohort_summary"
)

# Narrative-facing extractor
from clinosim.modules.output.hospital_course_extractor import (
    HospitalCourseFact,
    extract_hospital_course,
    summarize_discharge_medications,
    summarize_procedures,
    summarize_admission_vitals,
    summarize_terminal_vitals,
)
```

Registered format identifiers: `"csv"`, `"fhir-r4"` (built-in). A
third-party adapter can register any new `format_id` at import time
without editing this facade.

## Determinism

Not applicable — the output layer is a pure serialiser over an
already-generated CIF. It uses no `rng` argument and no seed offset
in `ENRICHER_SEED_OFFSETS`. The `OutputContext.options` dict is
forward-compatible for format-specific settings but currently unused.

## Dependencies

- `clinosim.modules.output.fhir_r4` (subpackage) — the FHIR R4
  emission surface; re-exported through this package's `__init__`.
- `clinosim.types.output` — `CIFDataset` (written by `write_cif`).
- `clinosim.modules.population._pediatric_anthropometry` +
  `clinosim.simulator.log` — used by `cif_writer.py` (baby-snapshot
  anthropometry, progress logging).
- `clinosim.codes`, `clinosim.modules.clinical_course.complications` — used by
  `csv_adapter.py` and `hospital_course_extractor.py`.
- Standard library only for `adapter.py` / `adapters_builtin.py` /
  `cif_reader.py` (`CIFReader` works on raw JSON dicts).

## Constants and configuration

- **Adapter registry** (`_ADAPTERS` in `adapter.py`) — dict keyed by
  `format_id`. `_ensure_builtins` imports
  `clinosim.modules.output.adapters_builtin` once so the two
  built-in adapters self-register on first `get_adapter` /
  `available_formats` call.
- **Adapter shape**: `format_id` (registry key + CLI value),
  `description` (shown in CLI help + `available_formats()`),
  `subdir` (output subdirectory name), and a
  `convert(cif_dir, out_dir, ctx: OutputContext) -> None` method.
- **`OutputContext`**: `country` (`"US"` / `"JP"` default `"US"`),
  `narrative_version` (`"current"` resolves
  `cif/narratives/current_version.txt` with fallback to
  `"template"`; the CLI wires this from
  `export-fhir --narrative-version`), `options` (open-ended
  per-format dict).
- **FHIR builder registry**
  (`register_bundle_builder` / `available_builders`) — the AD-56
  plug-in surface for adding a new FHIR resource. Builders are
  callables of shape `(ctx: BundleContext) -> list[resource]`; the
  registry itself lives in
  [`fhir_r4/`](fhir_r4/README.md).
- **Import path**: `clinosim.modules.output.fhir_r4` (the former
  `fhir_r4_adapter.py` shim was removed in Issue #2517).

## Directory contents

```
clinosim/modules/output/
  __init__.py                        register_output_adapter + register_bundle_builder + available_builders
  adapter.py                         OutputAdapter Protocol + OutputContext + registry
  adapters_builtin.py                CsvAdapter + FhirR4Adapter (lazy-registered)
  cif_writer.py                      write_cif (JSON writer for structural CIF)
  cif_reader.py                      CIFReader (merges structural + narrative) + resolve_current_narrative_dir
  cohort_summary.py                  cohort statistics of the CIF -> summary/cohort-summary.json (schema: docs/reference/output-formats.md)
  csv_adapter.py                     per-domain CSV emission (`convert_cif_to_csv`)
  hospital_course_extractor.py       HospitalCourseFact + extract_hospital_course + summarize_* (narrative helper)
  fhir_r4/                           FHIR R4 emission subpackage (see fhir_r4/README.md)
  SPEC.md                            extended design reference (not runtime)
```

The module has **no `audit.py`, no `enricher.py`, no
`reference_data/`** at this level; per-family FHIR data lives inside
the `fhir_r4/` subpackage.

## Enricher wiring

Not applicable — the adapters are invoked at CLI export time
(`clinosim simulate --format fhir-r4 ...` or the standalone
`clinosim export-fhir`), not through `register_builtin_enrichers`.
There is no seed offset in `ENRICHER_SEED_OFFSETS`.

## Output surfaces (consumers)

| Consumer | Where | Role |
|---|---|---|
| CLI `simulate --format` / `export-fhir` | [`clinosim/simulator/cli_common.py`](../../simulator/cli_common.py) (`_validate_formats` / `_run_exports`), [`clinosim/simulator/cli_export_fhir.py`](../../simulator/cli_export_fhir.py) | Calls `get_adapter(format_id).convert(cif_dir, out_dir, ctx)`. |
| FHIR R4 builder / CSV adapter | [`fhir_r4/builder.py`](fhir_r4/builder.py), [`csv_adapter.py`](csv_adapter.py) | Use `CIFReader` to load structural + narrative-version-merged CIF. |
| Memoize / document audit | [`clinosim/simulator/memoize.py`](../../simulator/memoize.py), [`clinosim/modules/document/audit.py`](../document/audit.py) | `CIFReader` (memoize); `resolve_current_narrative_dir` + `write_cif` (audit). |
| Discharge-summary helpers | `scripts/prepare_ab_test_prompts.py`, `scripts/validate_5types_bedrock.py`, `tests/unit/test_clinical_documents.py` | Use `extract_hospital_course` + `summarize_*`; the runtime narrative pipeline does not import this module. |
| Third-party plug-ins | (user code) | Register custom adapters via `register_output_adapter(adapter)`; register custom FHIR bundle builders via `register_bundle_builder(fn)`. |

## Testing

```bash
pytest tests/unit -k "output or cif_reader or hospital_course" -q
pytest tests/integration -k "output or export" -q
```

Cohort summary: `tests/unit/output/test_cohort_summary.py` (counts, age bands, length of stay, sorting, determinism, display language) and `tests/integration/test_cohort_summary_files.py` (US and JP: file written, metadata points at it, `total_patients` vs `total_records`).

Coverage: broad — search `tests/unit -k output` for the per-adapter
tests, CIF-reader tests, and hospital-course extractor tests.

## Ownership

`maintainers@` — see [`CONTRIBUTING.md`](../../../CONTRIBUTING.md).

Japanese counterpart: [`README.ja.md`](README.ja.md).
