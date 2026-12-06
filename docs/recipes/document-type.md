# Recipe: add a document type

Japanese: [`document-type.ja.md`](document-type.ja.md). Index: [`README.md`](README.md).

**What you add.** One clinical document type: its LOINC code, its place in the two enums, its `DocumentTypeSpec`, its section slugs, the LLM instruction for the sections the model writes, and the template builders of the sections. The step-by-step prose, with the format variants (`composition` and `free_text`) and the planners, is [`docs/clinical_documents.md`](../clinical_documents.md), "Adding a new document type"; this page is the table of files and what failed, measured.

**Scope first.** A document with high per-encounter multiplicity (a consult note per consultation, a note per shift) multiplies the document count of a stay and the size of the FHIR export; decide the frequency and the scope before writing files.

**Worked example.** `consult_note` (LOINC `11488-4`, "Consult note", read with `$lookup` on tx.fhir.org, LOINC 2.83), a `composition` with the sections `reason_for_consult`, `findings`, `recommendation`, once per inpatient admission, added on a throw-away copy of this branch that was not committed. The example did not get its prompt block or its builders; see the end of the table.

## Files you touch

| # | File | What goes in it | What failed without it |
|---|---|---|---|
| 1 | `clinosim/codes/data/loinc.yaml` and `clinosim/codes/authoritative/loinc_2_83_tx.json` | `11488-4` with `en` (a designation of the snapshot) and `ja`; the snapshot row, and `metadata.clinosim_codes_total` plus one | `tests/unit/codes/test_replaced_codes_3157.py::test_every_registered_code_is_in_the_authoritative_snapshot` (see [add a lab](lab.md) rows 1 and 2) |
| 2 | `clinosim/types/document.py` (`DocumentType`) and `clinosim/modules/llm_service/engine.py` (`LLMTaskType`), and a row `consult_note: narrative` in `clinosim/modules/llm_service/reference_data/task_categories.yaml` | The same value in both enums | Import fails with "DocumentType <-> LLMTaskType drift" (`tests/unit/modules/llm_service/test_llm_task_enum_sync.py`); a missing category row raises `ImportError` |
| 3 | `clinosim/modules/document/narrative/registry.py` (`SUPPORTED_DOCUMENT_TYPES`) and `clinosim/modules/document/reference_data/document_type_specs.yaml` | The type in the frozenset (Python) and its spec in the YAML: `loinc_code`, `format_type`, `countries_supported`, `encounter_types_supported`, `generation_frequency`, `composition_sections`, `stage2_strategy`, `llm_enabled_sections` | Either one alone: `document_type_specs.yaml <-> SUPPORTED_DOCUMENT_TYPES drift: missing=['consult_note']`. A frequency that does not exist is a core edit ([`docs/clinical_documents.md`](../clinical_documents.md) step 5) |
| 4 | `clinosim/modules/document/reference_data/section_catalog.yaml` | A row per new slug: `title.en`, `title.ja`, `loinc` (`""` when no LOINC section code has the section's meaning; verify a code on tx.fhir.org, issue #2391) | The catalog fails to load: `section_catalog.yaml: 3 slug(s) authored in document_type_specs.yaml are missing from the catalog`, in every test that loads documents |
| 5 | Section builders under `clinosim/modules/document/narrative/renderers/section_builders/` | One `@section("<slug>")` function per section, `(generator, ctx) -> (text, facts)` | `tests/unit/modules/document/narrative/test_section_registry_2531.py::test_every_spec_section_has_a_builder` fails for each slug without a builder (the document would otherwise print the generic fallback text) |
| 6 | `clinosim/modules/llm_service/prompts/en/narrative_seed_bundle.yaml` and `.../ja/...` | A `### consult_note` block describing each of `llm_enabled_sections`; bump the file's `version:` | Not exercised by the example: the type was not run through a narrate step |
| 7 | Pins that count the types and the documents | | See below |

The example failed 10 tests of the unit, module and simulator suites with rows 1 to 4 in place and no builders:

- `tests/unit/modules/document/narrative/test_section_registry_2531.py::test_every_spec_section_has_a_builder` (row 5);
- `tests/unit/modules/document/test_section_loinc_meaning_2391.py::test_catalog_matches_the_reviewed_table`: the table of the sections' LOINC codes is reviewed by hand; add the three sections to it with the reasoning for each code (or its absence);
- `tests/unit/modules/document/narrative/test_registry.py` (six tests: the type counts 18 and 14 for an inpatient stay, and the synthetic specs of the loader tests list every supported type, so each needs the new one);
- `tests/unit/modules/document/test_engine_alpha2.py` (two tests: the number of documents of a stay of 1 and of 3 days). A new type changes what a stay generates: that is a behavior change with its own evidence (the byte comparison against `master` and a cohort check), not a pin to bump quietly.

## Order

1. Scope and frequency (above).
2. Rows 1 to 4; load the specs (`python -c "from clinosim.modules.document.narrative.registry import load_document_type_specs; print(len(load_document_type_specs()))"`).
3. Builders (row 5) and the prompt block (row 6); generate a stay and read the document in both countries.
4. The pins (row 7).

## Check

```bash
pytest tests/unit/modules/document tests/unit/modules/llm_service/test_llm_task_enum_sync.py tests/unit/modules/document/test_section_loinc_meaning_2391.py tests/unit/codes tests/unit/modules/llm_service/test_clinical_documents.py
```

## Sources the entry must cite

The LOINC code cites the LOINC release it was read in (the snapshot row); a section LOINC cites its meaning in the reviewed table; the clinical content of the sections cites the standard it follows (HL7 C-CDA section, the Japanese document standard of the country).

## See also

[`docs/clinical_documents.md`](../clinical_documents.md) (formats, planners, free-text renderers, adding a language).
