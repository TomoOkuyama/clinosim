# output — Intermediate Format & Format Adapters

## Purpose
Three-stage output architecture with a separable narrative layer:

1. **Stage 1 (simulator -> structural CIF)**: the simulation writes all structural data (labs, vitals, orders, timestamps, staff assignments, physiological states) to the CIF (`cif_writer.write_cif`). Documents are written as stubs without text.
2. **Stage 2 (structural CIF -> narrative layer)**: a narrative pass reads the structural CIF and writes the clinical text (H&P, progress notes, discharge summaries and so on) as a separate layer under `narratives/<version>/`. `clinosim simulate` runs the template pass after Stage 1; `clinosim narrate` runs it again, or an LLM pass, on an existing CIF without re-running the simulation.
3. **Stage 3 (CIF -> target format)**: format adapters read the CIF (the structural layer merged with one narrative version) and write the target format (`csv`, `fhir-r4`).

Key properties:
- Structural data is generated once and does not change afterwards.
- Narratives can be regenerated any number of times, with a different generator or LLM, as new versions that coexist.
- A format conversion reads the CIF and never runs the simulation.

## Inputs
- Stage 1: the in-memory `CIFDataset` (`clinosim/types/output.py`: `metadata`, `patients`, `hospital_roster`, `hospital_config`) built by the simulator
- Stage 2: the structural CIF on disk and the generator configuration (`clinosim narrate`, see `document/narrative/passes.py` and `llm_service`)
- Stage 3: the CIF on disk, the country and the narrative version (`OutputContext`)

## Outputs
- Stage 1: `metadata.json`, `hospital.json` (only when a roster or an ops config exists) and one `structural/patients/<first encounter_id>.json` per record (one encounter episode of one patient), with `documents[].narrative` set to `None`. `write_cohort_summary(cif_dir)` (`cohort_summary.py`), called by the simulate, enumerate, test-disease and test-encounter commands after `write_cif`, writes `summary/cohort-summary.json` next to `cif/` and sets `metadata.json` `cohort_summary`.
- Stage 2: `narratives/<version>/manifest.json` (`NarrativeVersionManifest`: generator, counts, languages, cost report, the `--patient-filter` regex and a `partial` flag), `narratives/<version>/documents/<encounter_id>/<document_id>.json` and the `narratives/current_version.txt` pointer.
- Stage 3: the CSV tables (`csv/`) or the FHIR R4 Bulk Data NDJSON (`fhir_r4/`); the FHIR adapter also writes the used-codes catalog `catalog/codes-used.ndjson` next to `fhir_r4/` (never inside it) and records its path in `cif/metadata.json` as `used_codes_catalog`.

The file layout and the record fields are in [`docs/reference/output-formats.md`](../../../docs/reference/output-formats.md).

## Dependencies
- Stage 1: `simulator` (builds the `CIFDataset`)
- Stage 2: `document` (narrative passes) and `llm_service` (LLM providers)
- Stage 3: `clinosim.codes` and `clinosim.locale` for code lookup; the CIF files only (an adapter does not import the simulator)

---

## Implementation

### Layout of the module

Flat, not a tree of packages: `cif_writer.py`, `cif_reader.py`, `adapter.py` (registry), `adapters_builtin.py` (`CsvAdapter`, `FhirR4Adapter`), `csv_adapter.py`, `cohort_summary.py`, `hospital_course_extractor.py` and the `fhir_r4/` subpackage (see [`README.md`](README.md)).

### Stage 1: CIF writer

`write_cif(dataset: CIFDataset, output_dir, patients=None)` writes JSON only; with `patients`, only the record files of those patients are written (a resumed run). `metadata.json` carries `total_patients` (distinct patients) and `total_records` (record files). The record is `asdict` of the `CIFPatientRecord` without the simulator's internal bookkeeping (`cif_record_dict`), and the patient's `current_medications` are the medications the record's encounter began with; `longitudinal_history` ends at the year of the record's visit (Issue #5171). There is no `population_summary.json` and no `validation_report.json`; `clinosim validate` runs the data-quality checks on a freshly simulated cohort.

MessagePack and Parquet serialization were designed and are not implemented.

### Stage 2: narrative layer

`NarrativePass` subclasses in `document/narrative/passes.py` write the layer: `TemplateNarrativePass` (deterministic) and `LLMNarrativePass`. The version id defaults to the provider name (`template`, `bedrock`, ...; `--version-id` overrides it). `current_version.txt` names the active version; `clinosim narrate` updates it by default for the template provider and not for an LLM provider, and never for a run with `--patient-filter` (explicit `--set-current` / `--no-set-current` wins). A filtered run into a non-empty version is refused unless `--merge-into-version` is given. Which data is structural and which is narrative: the numeric record (labs, vitals, orders and their times, staff assignments, diagnosis codes and probabilities, physiological states, the encounter structure) is structural and never changes; the text of the documents (H&P, progress notes, discharge summaries, nursing notes, consultation and operative notes) is narrative and is regenerated per version. The generation itself is specified in `document/narrative/` and `llm_service`.

### CIFReader

`CIFReader(cif_dir, narrative_version="current", patients=None).iter_patients()` yields the structural records as raw dicts with the narrative of each document merged into its stub (a narrative file with no matching stub is dropped with a warning). `"current"` resolves the pointer file and falls back to `template`. An explicitly named version, or the version the pointer names, that is missing raises `FileNotFoundError`; with no pointer and no `template` directory the reader warns and runs structural-only (the stubs keep `narrative=None`). `resolve_current_narrative_dir(cif_dir)` is the shared pointer resolver (it does not raise).

### Stage 3: format adapters

An adapter is an `OutputAdapter` Protocol object (`format_id`, `description`, `subdir` attributes and `convert(cif_dir, out_dir, ctx: OutputContext)`) registered with `register_output_adapter`; `get_adapter(format_id)` and `available_formats()` read the registry, and the two built-in adapters register on first use. `OutputContext` carries `country` (`"US"` default), `narrative_version` (`"current"` default) and `options` (unused by the built-in adapters). Built-in format ids are `csv` (output subdirectory `csv/`) and `fhir-r4` (`fhir_r4/`, Bulk Data NDJSON, one file per resource type); `clinosim simulate --format` and `clinosim export-fhir` call `convert`. The CSV adapter writes `patients`, `encounters`, `diagnoses`, `lab_results`, `vital_signs`, `orders`, `medication_administrations`, `procedures`, `rehab_sessions`, `intake_output`, `adl_assessments`, `nursing_risk`, `prescriptions`, `microbiology`, `immunizations`, `family_history`, `code_status` and `care_level` as `.csv` files; it does not export the narrative text. Every row carries a `record_id` column, the key of the CIF record the row came from (the file name of `cif/structural/patients/<record_id>.json`), placed right after `patient_id` (first when the table has no `patient_id`); a delta of a resume uses it to name the records whose rows are replaced.

HL7 v2, SQL and other adapters were designed and are not implemented; a third party registers one with `register_output_adapter`.

### Code mapping

There is no output-side code mapper. The adapters look codes up through `clinosim.codes` and the per-locale `clinosim/locale/<cc>/code_mapping_*.yaml` files; the rules are in [`docs/design-guides/code-mapping-and-localization-spec.md`](../../../docs/design-guides/code-mapping-and-localization-spec.md). The same CIF can be exported with either country's coding by passing the other `--country` to `export-fhir`.

### Used-codes catalog

`fhir_r4/lib/used_codes.py` (`UsedCodesCatalog`) builds `catalog/codes-used.ndjson` from each resource as the writer emits it; `clinosim catalog-codes --country US|JP` (`simulator/cli_catalog_codes.py`, `fhir_r4/release_catalog.py`) writes the per-release counterpart of every code a version can emit. The line format is specified in `fhir_r4/README.md` ("Used-codes catalog") and `docs/reference/output-formats.md`.

#### CIF schema version

`cif/metadata.json` carries `cif_schema_version`, an integer (currently `4`; constant `clinosim.types.output.CIF_SCHEMA_VERSION`, the default of `CIFMetadata.cif_schema_version`). It says which shape of record the CIF files hold, so that a reader can tell a dataset it understands from one it does not.

- It is independent of `clinosim_version` and of the narrative `manifest.json`: a release does not change it unless the shape changes, and the shape can change between two releases.
- Bump it (by one) in the pull request that makes a reader written for the previous version misread a file: a field removed, a field renamed, or a field whose meaning changes. Do not bump it for an additive optional field that readers ignore. A change of the key set is still CIF drift (MINOR-class, see the `CHANGELOG.md` versioning policy); the version number is the machine-readable part of that statement.
- A dataset without the key (written before it existed) is read as before: every reader of `cif/metadata.json` uses `dict.get` and treats an absent file or key as unknown.
- The top-level field sets of `CIFMetadata` and `CIFPatientRecord` are recorded per version in `tests/unit/output/cif_shape_table_4596.yaml`; the guard `test_cif_schema_shape_4596.py` fails a pull request that adds, removes or renames a field until it updates the table (and bumps the version when the rule above requires it).


Version history:

- `1`: the first recorded shape.
- `2`: time fields follow the naming specification (a date ends in `_date`, a date and time in `_datetime`, the bounds of a period in `_start` / `_end`). `CIFMetadata.generation_timestamp` → `generation_datetime`; `Encounter.last_known_well` → `last_known_well_datetime`; `PrescriptionRecord.issue_date` → `issue_datetime`; `RehabSession.session_date` → `session_datetime`; `TriageData.triage_time` → `triage_datetime`; `Order.administer_from` / `administer_until` → `administration_start` / `administration_end`; `InsuranceEnrollment.valid_from` / `valid_to` → `validity_start` / `validity_end`; `IdentityTimeline.card_acquired_on` / `insurance_linked_on` → `card_acquisition_date` / `insurance_link_date`; `HeldMedication.held_on` / `ended_on` / `admitted_on` → `hold_date` / `hold_end_date` / `admission_date`; `DischargeState.discharge_on` → `discharge_date`; `OutpatientVisitLedger.lipid_panel_on` / `statin_changed_on` / `lipid_add_on_on` → `lipid_panel_date` / `statin_change_date` / `lipid_add_on_date`; `PersonRecord.enrolled_from` → `enrollment_start`. The CSV column `session_date` of the rehabilitation sessions is `session_datetime`.
- `3`: the time of a vital-sign set and of a physiological state. `vital_signs[].timestamp` → `recorded_datetime` (also the column of `vital_signs.csv`); `physiological_states[].timestamp` → `state_datetime`. Unchanged: `timestamp` of a safety-skip log entry and of the newborn series (Apgar, bilirubin, pulse oximetry screening).
- `4`: the last unit names, and the sex of a family member. `hospital.json` `delay_limits.<resource>.max_delay_min` → `max_delay_minutes`; `orders[].renal_crcl_ml_min` → `renal_crcl_ml_per_minute`; `physiological_states[].respiratory_fraction` → `respiratory_share`. The value of `family_history[].sex` is `M` / `F`, the code a patient's `sex` holds, where it was `male` / `female` (also the `sex` column of `family_history.csv`).

## Design Notes
- The CIF is the product of the simulation; the format files are the product of conversion. The separation is fundamental: adapters never import simulation modules.
- Hidden state (`physiological_states`, the condition event's ground truth) is kept in the CIF for validation and debugging; the clinical formats do not export it.
- Not implemented: CIF compression, streaming CIF write for very large cohorts, a Parquet schema, and CIF-to-CIF transformation (anonymization, subsetting) as an adapter.
