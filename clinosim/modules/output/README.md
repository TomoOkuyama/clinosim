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

### Obstetric and oncology records

The obstetric (delivery, newborn, abortion) and oncology (chemotherapy visit, radiation therapy, tumor markers) records need no builder of their own: the FHIR R4 subpackage picks them up from the CIF through the same `_BUNDLE_BUILDERS` registry, and they carry the JP-CLINS eCS profile URLs on `country=JP` cohorts like every other record (see [`fhir_r4/labs/README.md`](fhir_r4/labs/README.md)). What is generated is described in [`docs/reference/oncology-obstetric-service-lines.md`](../../../docs/reference/oncology-obstetric-service-lines.md) and the resource shapes in [`docs/reference/output-formats.md`](../../../docs/reference/output-formats.md) ("Longitudinal service-line emit"); the newborn Encounter links to the mother's delivery Encounter through `admit_source = "born"` and `admit_source_encounter_id` (FHIR `Encounter.partOf`).

## Public API

```python
# Adapter registry (AD-58)
from clinosim.modules.output import (
    register_output_adapter,     # (adapter) — plug-in registration
    register_bundle_builder,     # (fn) — FHIR R4 bundle builder registration
    available_builders,          # () -> list of registered builders
)
from clinosim.modules.output.adapter import (
    OutputContext,               # dataclass (country, narrative_version, options, patients, on_resource, part)
    OutputAdapter,               # runtime_checkable Protocol (format_id, description, subdir, convert)
    get_adapter,                 # (format_id) -> OutputAdapter (raises KeyError with available list)
    available_formats,           # () -> [(format_id, description), ...]
)

# Built-in adapter classes (registered via _ensure_builtins on demand)
from clinosim.modules.output.adapters_builtin import CsvAdapter, FhirR4Adapter

# CIF writer + reader
from clinosim.modules.output.cif_writer import write_cif                # (dataset, output_dir, patients=None) -> None
from clinosim.modules.output.cif_reader import CIFReader, resolve_current_narrative_dir
from clinosim.modules.output.cohort_summary import (   # summary/cohort-summary.json (computed from the CIF)
    build_cohort_summary,        # (records, *, country, period_start, period_end, snapshot_date) -> dict
    write_cohort_summary,        # (cif_dir, contributions=None) -> path; also sets cif/metadata.json "cohort_summary"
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

Every row of every CSV table has a `record_id` column (right after `patient_id`, or first when the table has none): the key of the CIF record the row came from. A resume's delta names the records whose rows are replaced by it.

## Determinism

Not applicable — the output layer is a pure serialiser over an
already-generated CIF. It uses no `rng` argument and no seed offset
in `ENRICHER_SEED_OFFSETS`. The `OutputContext.options` dict is
forward-compatible for format-specific settings but currently unused.

## Dependencies

- `clinosim.modules.output.fhir_r4` (subpackage) — the FHIR R4
  emission surface; re-exported through this package's `__init__`.
- `clinosim.types.output` — `CIFDataset` (written by `write_cif`).
- `clinosim.modules.population.pediatric_anthropometry` +
  `clinosim.log` — used by `cif_writer.py` (baby-snapshot
  anthropometry, progress logging); `clinosim.modules.patient.medication_timeline`
  (`medications_of_record`, the home medications a record's encounter began with) —
  also `cif_writer.py`.
- `clinosim.codes`, `clinosim.modules.clinical_course.complications` — used by
  `csv_adapter.py` and `hospital_course_extractor.py`.
- Standard library only for `adapter.py` / `adapters_builtin.py` /
  `cif_reader.py` (`CIFReader` works on raw JSON dicts).
- The `fhir_r4/` subpackage reads from the domain modules that own
  the facts it serialises: `allergy`, `clinical_course`, `code_status`,
  `diagnosis`, `disease`, `document`, `encounter`, `family_history`, `identity`,
  `imaging`, `immunization`, `newborn`, `observation`, `order`, `patient`,
  `pediatric`, `population`, `sdoh`, `staff` and `triage` (many imports
  are lazy, inside functions), and from `clinosim.codes` and
  `clinosim.locale`. The list is not maintained name by name: run
  `grep -rn "clinosim.modules" clinosim/modules/output/` for the exact
  symbols.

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
  per-format dict), `patients` (export only these patients; the CIF
  writer, the CSV and FHIR converters and the narrative pass take the
  same argument, and give those patients the output of a full export)
  `on_resource` (called with `(type, id, patient id, record key)` for each
  resource written, `""` for a resource of no patient, and again for each
  later record that builds the same resource) and `part` (a `PartialExport`:
  write some records only, as a resume does).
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
  SPEC.md                            specification of the three-stage output (as implemented)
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
| Discharge-summary helper | `tests/unit/modules/llm_service/test_clinical_documents.py` | Use `extract_hospital_course` + `summarize_*`; the runtime narrative pipeline does not import this module. |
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
