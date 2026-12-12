# `clinosim/modules/document/reference_data/`: how to read these files

These YAML files hold the wording, rules and small tables that the document writer uses to turn a simulated patient record into clinical notes (admission note, progress note, discharge summary, nursing note, death summary, care plans). Nothing here changes a simulated measurement, diagnosis or prescription; it changes how the generated documents are worded and which items they mention. Every file starts with a header of seven labelled comment lines (What it is / Affects / Read by / How to edit / Units / Source / Terms); this page explains the layout they share. Medical and data-format terms are explained in [`docs/reference/glossary.md`](../../../../docs/reference/glossary.md).

## Common layout

- **`metadata:` block.** Every file has a `metadata:` block (`kind`, often `name` and `source`). It is dropped when the file is loaded and only describes the file. `source: clinosim` means the content is the simulator authors' own choice.
- **Language maps.** A text that differs by language is written as `{en: "...", ja: "..."}` (or as two nested keys `en:` / `ja:`). English is the required language and the fallback; a Japanese text may be missing for English-only content. Some files are Japanese only (for example the cross-check keywords of `cc-pe-consistency-keywords.yaml`) and say so in their header.
- **Placeholders.** A text may contain `{value}`, `{drugs}`, `{weeks}` and similar names in curly braces. The note writer replaces them when it renders the note. Do not rename or remove a placeholder that the loader expects; an unknown placeholder is left in the text.
- **Severity.** Many tables are keyed `mild` / `moderate` / `severe` (the severity of the disease episode); `all` means the text applies to every severity.
- **Keys that name other data.** A disease key is a disease id from `clinosim/modules/disease/reference_data/`; a finding name (`fever`, `tachycardia`, ...) is defined in `clinosim/modules/observation/reference_data/clinical_findings.yaml`; a phrase key such as `chronic_monitoring.act_control_review` is defined in `clinosim/locale/shared/narrative_phrases.yaml`. A misspelt key is reported when the file is loaded.
- **Choosing among variants.** When a list offers several equivalent texts, the writer picks one from a hash of the patient and encounter identifiers, not from a random draw, so the same encounter always reads the same and other output is not disturbed.
- **Order.** Where the order of a list matters (priority tiers, age bands tried from the top, the order extremes are printed) the file's comment says so; keep the order when editing.

## Editing rules

- Edit as text only. Never load a file and write it back with a YAML library: that drops the comments and reorders the keys.
- A documentation-only change can be proved harmless with `python scripts/check_yaml_comment_only.py --base origin/master`, which compares the parsed data before and after.
- Every file needs the seven-label header; `python scripts/check_yaml_headers.py <file>` checks it.
- Texts record what was found or done; they never instruct the reader and never assert a finding the patient record does not hold.

## Terms used in several files

- **SOAP**: Subjective / Objective / Assessment / Plan, the four parts of an outpatient or progress note.
- **H&P**: history and physical, the admission note.
- **HPI**: history of the present illness. **ROS**: review of systems (a list of symptoms asked about and denied).
- **AVPU**: alertness scale: Alert, responds to Voice, responds to Pain, Unresponsive. **JCS** / **GCS**: Japan Coma Scale / Glasgow Coma Scale, consciousness scores.
- **LOINC**: standard code system for observations and document sections. **ICD-10**: the disease classification.

## Reading the larger files

- **`document_type_specs.yaml`** is the register of document types. The key comments before `specs:` explain each enumerated value (`generation_frequency`, `stage2_strategy`, `authored_at`). LOINC display text is not stored there; it comes from `clinosim/codes/data/loinc.yaml`.
- **`clinosim-nursing-content.yaml`** has four lookup families (`acute_disease`, `neonatal`, `diagnosis_category`, `chronic_icd10`); the header Notes give the lookup and merge order. Every text is a `ja` / `en` pair.
- **`visit_reason_soap.yaml`** lists the SOAP lines per kind of visit; a line whose `{placeholder}` has no value for the visit is left out, and a few placeholders (`{no_rx}`, `{all_normal}`, `{no_labs}`, `{labs_pending}`) are empty on purpose so that the line is written only in that case.
- **`nursing_shift_items.yaml`** is an ordered list: the order of `items` is the order of the lines in the shift note, and each `id` is also the name of a function that reads the record.
- **Small settings files** (`interval_events.yaml`, `outpatient_results.yaml`, `progress_course.yaml`, `progress_symptoms.yaml`, `hospital_course.yaml`, `death_course.yaml`, `referral_recipients.yaml`, `chronic_control_targets.yaml`): each key carries an inline comment with its unit; counts such as `max_listed` limit how many items a sentence names before it says "and N others".
