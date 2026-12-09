# For clinicians: updating the clinical content of your area

Japanese: [`README.ja.md`](README.ja.md).

clinosim generates synthetic hospital records. Most of the clinical knowledge behind them (which diseases exist, what is ordered, which drugs and doses, how long a stay lasts, what the notes say) is kept in plain-text data files that a physician or a nurse can read and edit without programming. This guide tells you which files hold the content of your specialty, what each one means clinically, how to change it safely, how to check the result, and how to cite your source.

## Where clinical knowledge lives

| Kind of content | Where | Who changes it |
|---|---|---|
| Disease protocols, ED and outpatient conditions, drugs, nursing content, document wording, reference ranges, country-specific rates | Data files (`.yaml`) under `clinosim/modules/*/reference_data/`, `clinosim/locale/` and `clinosim/codes/data/` | You, directly (see [editing and checking](editing-and-checking.md)) |
| Formulas that turn a patient's physiological state into lab values and vital signs, cut-offs inside the program, some score formulas | Python files (`.py`) | A developer; you open an issue that states the clinical change and the source |

Four terms used in this guide, each explained once:

- **YAML**: a plain-text format of `name: value` lines and indented lists. You edit it in any text editor (or in the GitHub web editor). Indentation matters.
- **PR (pull request)**: your proposed change on GitHub. Maintainers and automatic tests review it before it is merged.
- **CIF**: the internal clinical record that clinosim writes first, before it is converted to other formats.
- **FHIR**: the international standard format for health records in which clinosim exports its data. Japanese output follows the Japanese profiles (JP Core, JP-CLINS).

## Three ways to contribute

1. **Report a problem.** Open an issue with the [clinical-data correction form](../../.github/ISSUE_TEMPLATE/clinical_data_correction.yml). Say what is wrong, what it should be, and give a source you have read. Severity levels are defined in [`docs/development/issue-severity.md`](../development/issue-severity.md). This is the right route when you are not sure which file holds the value.
2. **Edit the data file yourself and open a PR.** For anything in a data file. Follow the five steps below.
3. **Request a change to content that lives in code.** Some clinical rules are coded in Python (for example how a lab value follows a patient's state). Open the same correction form and name the rule; the list in [editing and checking](editing-and-checking.md#what-lives-in-code-and-how-to-request-a-change) shows where each one is.

Adding something new (a disease, a lab test, a drug, a complication, an interaction rule, a document type, a country) touches several files at once. Do not assemble that by hand: follow the matching page in [`docs/recipes/`](../recipes/README.md), which lists every file and the test that fails when one is missed. This guide covers finding and changing what already exists.

## Find your area

| Your area | Go to |
|---|---|
| Cardiology, pulmonology, nephrology, infectious disease, gastroenterology, endocrinology, neurology, surgery, orthopedics, trauma, psychiatry; the specialties with no inpatient disease yet (obstetrics, oncology, pediatrics, others) | [Specialties](specialties.md) |
| Nursing assessments, scores, care level, nursing records, vital-sign charting | [Nursing](nursing.md) |
| Laboratory, medications and drug safety, imaging and procedures, critical care, infection control, documents and narrative, diagnosis codes, Japan versus the United States | [Cross-cutting content](cross-cutting.md) |
| How a disease file is organized, how to cite sources, how to check a change, what needs a developer, how to submit | [Editing and checking](editing-and-checking.md) |

## The five steps

1. **Find.** Open the section of your specialty (or the nursing or cross-cutting page) and locate the file in the table. A disease is never one file: the same disease name also appears in a few supporting tables (incidence, examination findings, nursing and discharge text, stay-length scaling); the specialty page lists them.
2. **Understand.** Read the "what it holds" column, then open the file. Comments at the top and in each block say what the numbers mean and where they came from. A disease file's layout is explained in [editing and checking](editing-and-checking.md#how-a-disease-file-is-organized).
3. **Change.** Edit the value. Keep the structure (indentation, key names) and keep Japanese and English texts in step (`ja:` and `en:`). Add the source you read to the file's header (one convention: [citing sources](editing-and-checking.md#citing-sources)).
4. **Check.** Run the file's own check without writing code: generate a few patients with one command and read the result ([checking a change](editing-and-checking.md#checking-a-change-without-writing-code)). A misspelled key is rejected when the file is loaded; a few kinds of file are not checked at all, so read the generated record for those.
5. **Submit.** Open a PR (or an issue) as described in [submitting](editing-and-checking.md#submitting). Every commit carries a sign-off line, and the PR text states the source and what changed in the output.

If you get stuck at any step, open a correction issue with what you tried; a maintainer will route it.
