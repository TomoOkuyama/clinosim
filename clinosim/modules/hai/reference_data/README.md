# How to read the hospital-acquired infection files

These files describe the hospital-acquired infections (HAI) the simulator can create: how often they start, which organism causes them, how that organism responds to antibiotics, and what the blood tests and culture look like. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header (the seven `What it is` ... `Terms` lines) says what is specific to that file.

## Shared structure

| Item | Meaning |
|---|---|
| `metadata` | File kind, name and source. `source: clinosim` means a modelling choice of this simulator unless the header names a published source. |
| `clabsi`, `cauti`, `vap` | The three infection types: central-line bloodstream infection, urinary-catheter infection and ventilator-associated pneumonia. They are the keys of every file here and must be spelt in lower case. |
| SNOMED CT code (a string such as `"3092008"`) | Identifies an organism (3092008 is *Staphylococcus aureus*). An organism used in one file must exist in the others (checked at load). |
| `[S, I, R]` | Share of isolates susceptible, intermediate and resistant to an antibiotic; adds up to 1. |

## Files

| File | What it sets |
|---|---|
| `hai_rates.yaml` | Chance of an infection per device-day. |
| `hai_organisms.yaml` | Share of each organism per infection type. |
| `hai_antibiogram.yaml` | Antibiotic susceptibility of each organism. |
| `hai_specimens.yaml` | Culture specimen and test codes. |
| `hai_codes.yaml` | Diagnosis codes. |
| `hai_lab_lift.yaml` | Rise of white cells and CRP after onset. |

## Editing

Edit as text. Every code must be checked on a terminology server before use. Do not re-sort the antibiotic order inside `hai_antibiogram.yaml` (the order fixes the sequence of random choices). After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/hai/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
