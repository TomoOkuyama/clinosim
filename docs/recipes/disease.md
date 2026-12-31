# Recipe: add a disease

Japanese: [`disease.ja.md`](disease.ja.md). Index: [`README.md`](README.md).

**What you add.** One disease protocol (`clinosim/modules/disease/reference_data/<disease_id>.yaml`) and one entry, keyed by the disease id, in each table that is read per disease. A disease with an entry missing in a required table does not fail at generation: the document, the incidence or the narrative is silently poorer. The completeness gate (below) is what turns that omission into a test failure.

**Worked example.** `influenza_b`, a copy of `influenza.yaml` under a new id, with each per-disease table entry copied from the `influenza` entry, on a throw-away copy of this branch that was not committed. A copy is not a clinically new disease: it showed which tables a new id must appear in, and which pins move when a protocol is added.

## Files you touch

The first rows are the ones the completeness gate (`tests/unit/modules/disease/test_disease_entry_completeness.py::test_required_disease_table_has_every_disease`) names, one failing case per table, when the id is in the protocol and not in the table.

| # | File | What goes in it |
|---|---|---|
| 1 | `clinosim/modules/disease/reference_data/<disease_id>.yaml` | The protocol; its schema is the `DiseaseProtocol` model and [`clinosim/modules/disease/README.md`](../../clinosim/modules/disease/README.md). Use a disease of the same kind as the template. Every ICD-10 code of the protocol is registered per [add a complication](complication.md) row 4 (the chain of "Diagnosis code coverage" in `AGENTS.md`) |
| 2 | `clinosim/locale/us/demographics.yaml`, `clinosim/locale/jp/demographics.yaml`: `disease_incidence` | The annual rate of the country, with its source. JP has none for two diseases today (allow-listed with the reason) |
| 3 | The same two files: `seasonal_modifiers`, and `risk_factors` in the disease's `disease_incidence` entry ([decision points](../design-guides/decision-points-spec.md) §3) | Optional in effect, required by the gate: a flat modifier and `risk_factors: []` are written, not left out, unless the allow-list says why |
| 4 | `clinosim/locale/shared/narrative_complications.yaml` | The disease id as a key (the merged-stay complication display name, English and Japanese) |
| 5 | `clinosim/modules/document/narrative/reference_data/chief_complaint_variants.yaml`, `clinosim/modules/document/reference_data/disease_exam.yaml`, `clinosim_nursing_content.yaml` (`acute_disease`), `clinosim_discharge_instruction.yaml` (`disease_specific`), `hpi_pertinent_negatives.yaml` | The narrative inputs of the admission note, the nursing plan and the discharge instruction |
| 6 | `clinosim/modules/clinical_course/reference_data/course_time_scale.yaml` | The bounded ratio of the Japan target length of stay to the US one per severity, when the protocol has both (`tests/unit/modules/clinical_course/test_course_time_scale_3931.py` fails when it differs) |
| 7 | `clinosim/modules/imaging/reference_data/impression_templates.yaml` **and** `clinosim/modules/imaging/reference_data/report_diseases.yaml` | The two files name the same diseases: the template file refuses a disease the list does not have (`impression_templates.yaml: stale disease entries (no SUPPORTED_IMAGING_DISEASES match)`, which failed 97 tests when the file was edited alone), so add the id to both; a disease with no imaging goes in the allow-list of the gate with that reason |
| 8 | Pins that count protocols (below) | |

Optional tables, which the gate does not require (each is declared in the test file with the reason a disease may have none): differentials, diagnosis progression, pain sites, post-discharge follow-up, nursing focus, microbiology, bedside and isolated procedure rules.

## The pins that moved

With rows 1 to 7 in place the full unit suite failed on 8 tests, all of them tests that pin a count over the protocols:

- `tests/unit/modules/disease/test_unread_day_step_keys_4485.py` (`test_the_pin_covers_every_disease`, `test_every_archetype_keeps_its_day_keys[<id>]`): add the id and its archetype day keys to `_DAY_KEYS`. Needed for every new disease.
- `tests/unit/modules/order/test_supportive_fluid_drug_identity_4398.py` (27 fluid lines became 28), `tests/unit/modules/clinical_course/test_complication_cascade_planned_4155.py`, `test_complication_detection_planned_4486.py`, `test_predicate_registry_4488.py`: the counts of the fluid lines and of the planned complication keys of all protocols. The copy doubled the influenza ones; a disease of your own moves them by what it has.
- `tests/unit/modules/clinical_course/test_complication_drift_report.py`: the committed drift snapshot of complication blocks several protocols share (a new protocol that repeats a shared block, such as `acute_kidney_injury`, changes the "protocols" list); regenerate it as the test's message says.

Read each: a pin that moves is a statement to review, not a number to bump.

## The completeness gate

`tests/unit/modules/disease/test_disease_entry_completeness.py` lists the per-disease tables: required ones (each disease id must appear) and optional ones (a disease may have none). A table that is required and that has no entry for the disease fails with the table, the file and the id, and the two ways out: add the entry, or add the id to that table's allow-list in the same file with the reason ("the reason is read in review"). The gate also finds a disease-keyed mapping nobody declared: a new table keyed by disease id has to be declared required, optional or not per disease. On the example the gate failed in 14 cases (one per required table) before the entries were copied, and passed after.

## Order

1. The protocol (row 1), then `clinosim test-disease <disease_id> -n 3 --country US` and `--country JP`, and read the notes.
2. Rows 2 to 7, running the gate after each.
3. The pins (row 8), each reviewed.
4. A cohort check: the disease should show in `clinosim` outputs at the expected rate.

## Check

```bash
pytest tests/unit/modules/disease tests/unit/codes/test_diagnosis_code_coverage.py tests/unit/modules/clinical_course/test_course_time_scale_3931.py tests/unit/modules/clinical_course tests/unit/locale
```

## Sources the entry must cite

Incidence, length of stay, complication rates and drug regimens cite their study, registry or label in the YAML; a code cites the authoritative table. A constant found without a source is listed in the pull request, not changed.

## See also

[add a complication](complication.md), [add a drug](drug.md), [`docs/reference/extension-guide.md`](../reference/extension-guide.md), [`clinosim/modules/disease/README.md`](../../clinosim/modules/disease/README.md).
