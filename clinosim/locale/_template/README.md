# Country scaffold template (`_template`)

This directory is a **schema-only scaffold**, not a runnable country. Each
YAML file contains placeholder values (`__TODO_...__` or empty lists) and
schema-shape comments. Copy the folder to your `<xx>/` locale directory
and replace the placeholders with data from authoritative sources.

See [`docs/add-your-country.md`](../../../docs/add-your-country.md) for the
full walk-through.

## Files

| File | Required? | Purpose |
|---|---|---|
| `country.yaml` | ✓ | The country profile: language, time zone, code systems, FHIR profile families, features, named implementations. Profiles and the terminology packages behind them are data only (`fhir_profile_families.yaml` and `clinosim/codes/sources.yaml`); see the placeholders in this file |
| `names.yaml` | ✓ | Given / family names + frequency weights |
| `addresses.yaml` | ✓ | Regions / postal codes |
| `demographics.yaml` | ✓ | Age / blood type / chronic-disease prevalence / disease incidence |
| `formatting.yaml` | ✓ | Date / time / number formatting |
| `code_mapping_diagnosis.yaml` | ✓ | Internal disease id → national diagnosis code |
| `code_mapping_lab.yaml` | ✓ | Internal lab name → national lab code |
| `code_mapping_drug.yaml` | ✓ | Internal drug name → national drug code |
| `code_mapping_procedure.yaml` | ✓ | Internal procedure name → national procedure code |
| `reference_range_lab.yaml` | ✓ | Sex / age lab reference ranges |

## Non-runnable warning

The scaffold intentionally is NOT a supported country (`_`-prefixed
directories are never countries, and `_country_dir` rejects them). Running `clinosim simulate --country _template` will
fail. This prevents accidental "runs with placeholder data" errors.

## How to read these files

Each template file starts with the same plain-language header as a real locale file (what it is, what it affects, who reads it, how to edit it, units, source, terms), written for a person adding a country. A value `__TODO__` (or `__TODO_<name>__`) is a placeholder that must be replaced with real data from an authoritative source before the file is used; the loaders reject or mis-handle a file that still contains one. The structure and key names are those of `locale/us/` and `locale/jp/`: read the matching file there for a complete worked example.
