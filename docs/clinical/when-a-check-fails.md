# When your change fails a check

Japanese: [`when-a-check-fails.ja.md`](when-a-check-fails.ja.md). Index: [`README.md`](README.md).

You edited a data file and opened a pull request (PR), and a check on the PR is red. This page explains the three kinds of failure you are likely to meet, what each means, and who fixes it. None of them means that your clinical edit is wrong.

## Two failures that are yours to read

### The file does not load

A data file is checked when the program reads it. A mistake in the structure stops the run at once. Two examples, produced by deliberately breaking `clinosim/modules/disease/reference_data/sepsis.yaml` and running `clinosim test-disease sepsis -n 1 --seed 42`:

- **An unknown or misspelled key** (here `target_los:` written as `target_losx:`). The run ends with a long Python traceback. Read its last lines:

  ```
  pydantic_core._pydantic_core.ValidationError: 1 validation error for DiseaseProtocol
  target_losx
    Extra inputs are not permitted [type=extra_forbidden, ...
  ```

  The line under the model name is the key that is not allowed. This message does not print the file name; the disease you ran (`sepsis`) tells you which file, and the key name tells you which line to look for. Fix the spelling, or remove the key if you meant to add something new (a new key needs a developer, see [what lives in code](editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change)).

- **An unknown condition name** (here `ckd` written as `CKD`). The message names the file, the place inside it and the name, and, for a name that was replaced, the name to write:

  ```
  ValueError: sepsis.yaml: severity.modifiers[0].condition: unknown severity modifier condition 'CKD'; write 'ckd' (docs/design-guides/naming-spec.md section 4) (register it in clinical_course/modifier_conditions.py, ...)
  ```

  Condition names come from a closed list ([`docs/design-guides/condition-vocabulary-spec.md`](../design-guides/condition-vocabulary-spec.md)). Use a name from the list. If the condition you need is not on it, open a correction issue: adding a name is a developer task.

On GitHub the same failure appears as a red unit-test job. Open the job log and search for `validation error` or `unknown`. You can also reproduce it locally with the command above (installation is in the [README](../../README.md)).

### A value is outside what a test allows

A few tests guard clinical consistency (for example that a drug named in a disease file exists in the drug table, or that a code exists in the code tables). Their message names the missing item. The matching page in [`docs/recipes/`](../recipes/README.md) lists every file a new item must appear in.

## One failure that a maintainer handles: regression goldens

### What a golden is

Some tests generate a fixed set of example patients (the profiles in `tests/fixtures/patient_profiles/`, each a disease, severity, country and seed) and compare the generated notes, document by document, with a saved copy: the **golden**. A golden is simply the expected output saved in the repository under `tests/fixtures/patient_profiles/<profile id>/template/` (one JSON file per document). If your edit changes the output of such a patient, which is the whole point of a clinical correction to a disease that a profile uses, the comparison fails. That is expected. The failure is a notice that the saved copy is out of date, not a report that something broke.

A failing run looks like this (from changing the English chief complaint of `acute_mi`):

```
Failed: Narrative regression for us_inpatient_acute_mi (template): 0 changed, 38 missing, 38 extra document(s).
If intentional, run `clinosim regenerate-goldens --profile us_inpatient_acute_mi` + commit.
  MISSING  us_inpatient_acute_mi/template/doc-ENC-FORCED-0001-426420671490-01.json (golden file exists, the run did not produce this document)
```

Many documents appear as "missing" and "extra" because a document's file name includes a short hash of its content; a changed note therefore has a new name. Read the line "If intentional, run ..." first: it names the profile and the command.

### Who regenerates them

The project's practice: when an outside contributor's change is intended (you changed a value on purpose and the output moved accordingly), a maintainer regenerates the goldens and commits them to your PR branch, or asks you to allow maintainer edits on the PR. You do not need to run anything. Say in the PR text that you expect the output of the affected disease to change, and a maintainer will help. The maintainer also reads the golden diff to confirm that only what you meant to change has changed.

### If you want to regenerate them yourself

You need a source checkout and a Python environment (see [CONTRIBUTING](../../CONTRIBUTING.md)).

| Goldens | Command |
|---|---|
| The template notes of one profile | `clinosim regenerate-goldens --profile us_inpatient_acute_mi` |
| The template notes of every profile | `clinosim regenerate-goldens --all` |
| The notes of the mock language-model provider (the `llm-mock` folder) | `clinosim regenerate-goldens --profile us_inpatient_acute_mi --provider mock` |

Run it once per profile that failed and per variant that failed (`template` is the default; the failure message names the variant). The command prints how many goldens it regenerated, and it does not touch other variants. Then read `git diff`: each changed file is one document, and the diff should contain only the wording you meant to change. Commit the golden files with your data edit. Profile ids are the folder names under `tests/fixtures/patient_profiles/`. For Japanese profiles the full regression run needs the JP-CLINS package described in [`tests/regression/README.md`](../../tests/regression/README.md); a maintainer can run that part. Why goldens exist and how they are compared: [`tests/regression/README.md`](../../tests/regression/README.md).

## See the effect of your edit before you submit

Use a fixed seed so that the only difference between two runs is your edit. The example changes the Japanese length of stay of severe sepsis, then compares.

1. Generate **before** your edit. Choose a new output folder each time:

   ```
   clinosim test-disease sepsis -n 5 --seed 42 --country JP --severity severe --format fhir-r4 -o out/sepsis_before
   ```

   The summary at the end includes `sepsis  5  (LOS avg 35.8d)` (LOS is length of stay).

2. Edit the file (for example `target_los:` > `japan:` > `severe:` > `mean: 35` to `mean: 28`) and generate **after** with the same command and a new folder:

   ```
   clinosim test-disease sepsis -n 5 --seed 42 --country JP --severity severe --format fhir-r4 -o out/sepsis_after
   ```

   The summary now reads `LOS avg 22.4d`.

3. Compare the two folders:

   ```
   diff -rq out/sepsis_before out/sepsis_after
   diff out/sepsis_before/fhir_r4/Encounter.ndjson out/sepsis_after/fhir_r4/Encounter.ndjson
   ```

   The first command lists the files that differ (expect many: notes, metadata with timestamps, orders). The second shows the encounter periods; the first patient's stay changed from 2024-06-15 to 2024-07-16 into 2024-06-15 to 2024-07-06. Open the resource files that matter for your edit (`MedicationRequest.ndjson` for a dose, `Observation.ndjson` for a lab) in the same way.

What to look for: the metric you changed moved in the direction you intended, and nothing unrelated moved. `--severity` and `--archetype` force a scenario; `-n` is the number of patients and `-s`/`--seed` the seed (default 42). A change that moves the stay length also moves the notes, the orders and the number of documents, so a large `diff` is normal. Put the before and after numbers in the PR text.

The generated folders are yours to delete when you are done.

## Who to ask

If a check fails and you cannot tell why, write the failing job name and the last lines of its log in the PR. A maintainer will read it. See [editing and checking](editing-and-checking.md#submitting) for the whole submission path.
