# `clinosim/locale/shared/` — data shared by every country

Files here hold data that does not depend on the country: display-name tables, wording catalogues, chronic-disease follow-up and medication tables, chemotherapy regimens and similar. Country-specific data lives in `../us/` and `../jp/`; the longitudinal disease-state files are in `longitudinal/` (see its README).

## How to read these files

Every YAML starts with a plain-language header (what it is, what it affects, who reads it, how to edit it, units, source, terms). The structures below repeat in many files, so they are explained here once.

- `metadata:` block. Most files begin with `metadata:` (`kind`, `name`, `source`). `kind` says what sort of table it is (`display-table`, `translation-table`, `reference`, `phrase-catalog`); the loader checks it. `source: clinosim` means the content is a modelling choice of this simulator.
- Display and translation tables. An entry has the form `<key>: {en: <English>, ja: <Japanese>}` (or only `ja:` where English output keeps the key as written). A missing language falls back to English, never to the key or a code. To add a language, add a `<lang>:` slot to each entry. These files only change wording; they do not change the clinical content.
- Placeholders. In the phrase catalogue (`narrative_phrases.yaml`) a word in braces such as `{age}` is filled in when the text is written; keep the same placeholders in every language of an entry.
- Rule tables (`specialty_routing.yaml`, `discharge_outcomes.yaml`, `comorbidity_progression_multipliers.yaml`). Rules are checked from the top and, unless the header says otherwise, the first match wins, so order matters. A rule applies only when all of its conditions hold.
- Tables keyed by an ICD-10 code (`chronic_followup.yaml`, `chronic_medications.yaml`, `chronic_onset_min_age.yaml`, `single_gene_diseases.yaml`). The key is a diagnosis code; a short code such as `I50` also covers its sub-codes (`I50.9`).
- Numbers. Probabilities and shares are fractions from 0.0 to 1.0; ages are in years; durations are in minutes, hours or days as the key name says. The header `Units:` line states the unit of each file.

Edit these files as text only. Do not load and re-dump them with a YAML library: that loses the comments and reorders the keys. After a change, run the loader tests of the module that reads the file.
