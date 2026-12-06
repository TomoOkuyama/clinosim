# Recipe: add a complication

Japanese: [`complication.ja.md`](complication.ja.md). Index: [`README.md`](README.md).

**What you add.** One block under `complications:` of a disease protocol, and the two table rows that every complication token needs: its display name (English and Japanese) and its diagnosis classification (coded, a non-diagnosis event, or pending). A complication is a token (the block's `name`, lower-cased, words joined by `_`) that the daily loop may trigger on an inpatient day; what it does to the stay is the block's `state_impact`, `actions` and `monitoring_labs`.

**Worked example.** `influenza_respiratory_failure`, a block added to `clinosim/modules/disease/reference_data/influenza.yaml` on a throw-away copy of this branch that was not committed. The example coded it with `J96.00`, which the code files and the diagnosis mappings already register; a code that is new needs the chain of "Diagnosis code coverage" in [`AGENTS.md`](../../AGENTS.md) and was not exercised by the example.

## Files you touch

| # | File | What goes in it | The test that fails if it is missing or wrong |
|---|---|---|---|
| 1 | `clinosim/modules/disease/reference_data/<disease_id>.yaml`, `complications:` | The block: `name`, `description`, `probability_per_day` and `onset_day_range` (or `probability_given_parent` with `parent_complication`), `risk_factors`, `state_impact`, `actions`, `monitoring_labs`. The key list and types are the entry model of `clinosim/modules/clinical_course/complication_entry.py` | A misspelt key (`monitoring_lab`) fails at load with `influenza.yaml: invalid complication blocks: ... Extra inputs are not permitted` (`tests/unit/modules/clinical_course/test_complication_entry_model_4138.py`, `tests/unit/modules/disease/test_disease_yaml_key_coverage.py`) |
| 2 | `clinosim/locale/shared/narrative_complications.yaml` | `influenza_respiratory_failure: {en: ..., ja: ...}`; a Japanese name is never the English slug | With only row 1: `tests/unit/locale/test_complication_labels_3300.py::test_every_emitted_complication_has_en_and_ja[influenza_respiratory_failure]` and the completeness gate (below) |
| 3 | `clinosim/modules/clinical_course/reference_data/complication_diagnosis_codes.yaml` | One of: `codes:` (token to internal diagnosis code), `non_diagnosis:` (an event or treatment effect that names no disease), `pending:` (a disease-like token whose code is not chosen yet). A token a protocol codes differently goes in `protocol_codes:` | With only row 1: `tests/unit/modules/clinical_course/test_complication_conditions_remaining_3872.py::test_every_declared_token_is_coded_or_explicitly_classified` and the gate; `tests/unit/modules/clinical_course/test_protocol_complication_codes_3907.py` guards `protocol_codes` |
| 4 | Code files for a code that is new: `clinosim/codes/data/icd-10-cm.yaml`, `icd-10.yaml`, `clinosim/locale/{us,jp}/code_mapping_diagnosis.yaml` | See "Diagnosis code coverage" of `AGENTS.md` | `tests/unit/codes/test_diagnosis_code_coverage.py` (not exercised by the example) |
| 5 | `clinosim/modules/clinical_course/reference_data/complication_actions.yaml` | Only for a new executed action. An `actions` string that the file does not list is a clinical note the loop does not act on (the header of the file says which kinds are executed) | A new executed kind is code: [`clinosim/modules/clinical_course/README.md`](../../clinosim/modules/clinical_course/README.md), "Adding a complication action kind", and `clinosim/modules/clinical_course/complication_handlers/` |
| 6 | `tests/refactor_corpus/scenarios/<NNN>_<id>.yaml` (a new file; the maintainer assigns the number) | A forced stay: `force_complications: [{name: influenza_respiratory_failure, day: 3}]` with `expect:` the fired counters of the path | `python tests/refactor_corpus/run_corpus.py check <counters file>` |

With rows 2 and 3 added, the four tests that failed on row 1 alone (the two existing ones and the two cases of the completeness gate) passed again; the example was not run through the full suite after that.

## The completeness gate

`tests/unit/modules/disease/test_disease_entry_completeness.py` declares the per-complication tables, required (a complication name or parent, plus every disease id for the merged-stay key, needs a display name; every declared token needs a classification) or optional (`monitoring_labs`, `actions`: a complication may have none). A required entry that is absent fails the gate naming the table and the token; the ways out are to add the entry, or to add the token to that table's allow-list in the same file with the reason. The allow-lists are empty for the complication tables today.

## Order

1. The block (row 1), with its sources in comments: the rate and the onset window cite the study they are taken from.
2. Rows 2 and 3 (and 4 for a new code).
3. Run the check; read a generated stay (`clinosim test-disease <disease_id> -n 3 --country US` and `--country JP`) for the complication in the notes.

## Check

```bash
pytest tests/unit/locale tests/unit/modules/clinical_course tests/unit/modules/disease tests/unit/modules/disease/test_disease_yaml_key_coverage.py tests/unit/codes/test_diagnosis_code_coverage.py
```

## Sources the entry must cite

The incidence per day, the onset window and each risk-factor multiplier cite the paper or registry they come from; a diagnosis code cites the authoritative table (CMS, WHO, MHLW) as [`docs/CONTRIBUTING-modules.md`](../CONTRIBUTING-modules.md) says. A constant found without a source is listed in the pull request, not changed.

## See also

[`clinosim/modules/clinical_course/README.md`](../../clinosim/modules/clinical_course/README.md) (the in-stay extension points: discharge criteria and complication action kinds), [add a disease](disease.md).
