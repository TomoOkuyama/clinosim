# How to read the renal files

These files describe what the simulated hospital does when kidney function is poor: how acute kidney injury (AKI) is recognised and which drugs are held, when dialysis is started, and how drug doses are cut for a low kidney clearance. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

## Shared conventions

| Item | Meaning |
|---|---|
| Creatinine | A blood waste marker that rises when the kidneys fail (mg/dL). |
| Creatinine clearance (`crcl`) | How many mL of blood per minute the kidneys clear, estimated by the Cockcroft-Gault formula from age, weight, sex and creatinine (mL/min). |
| eGFR | Estimated glomerular filtration rate (mL/min/1.73 m2), by the equation of the country. |
| `US` / `JP` | A drug is listed for a country only where that country's label was read. |
| Band | A range of clearance up to `max_crcl` (inclusive, on the rounded clearance) with one dose rule. A label that says "below 30" is written as 29. |
| Lab names (`Creatinine`, `K`, `CO2`, `Lactate`) | Must match the lab names the simulator produces. |

## Files

| File | What it sets |
|---|---|
| `aki_response.yaml` | AKI definition, held drugs, the discharge gate. |
| `renal_replacement.yaml` | When dialysis is done and what it changes. |
| `renal_antibiotic_dosing.yaml` | Dose and interval by clearance band, for antibiotics and some tablets. |

## Editing

Edit as text. Quote the label or guideline for every number. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/renal/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
