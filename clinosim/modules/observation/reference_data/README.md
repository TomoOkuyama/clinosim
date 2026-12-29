# `clinosim/modules/observation/reference_data/` — how to read these files

These YAML files hold the data of the observation module: lab test constants and panels, vital-sign findings, nursing scores, fluid balance, microbiology and the way a drug changes lab values over time. Every file starts with a header of seven labelled comments (What it is, Affects, Read by, How to edit, Units, Source, Terms); read that first. General terms are in [`docs/reference/glossary.md`](../../../../docs/reference/glossary.md).

All files are edited as text only (loading and re-dumping YAML loses the comments). The `metadata:` block at the top (`kind`, `name`, `source`) is dropped at load; `source: clinosim` means the content was written for this simulator. Lab tests are keyed by their canonical name (`K` potassium, `Hb` haemoglobin, `T_Bil` total bilirubin, ...); other spellings are mapped to it by `lab_aliases.yaml`.

## The files

| File | What it holds |
|---|---|
| `lab_constants.yaml` | Per-test constants in sections: `biological_cv`, `serial_biological_cv`, `analytical_cv` (variation as a fraction), `log_scale_variation` (tests whose variation is drawn on the log scale), `precision` (decimals), `units` (UCUM), `physiologic_limits` ([low, high] clamp), `baseline_normals`, `panic_thresholds` ([low, high] critical cut-offs, `null` = none). |
| `lab_panels.yaml` | Panel definitions: code, display names, components, minimum components. |
| `lab_aliases.yaml` | Alternative order names -> canonical test name. |
| `order_routing.yaml` | Protocol lab-list items that are not a single lab test (vital signs, history, imaging, groups). |
| `pediatric_reference_ranges.yaml` | Child vital-sign bands (age in months) and lab intervals (age in years). |
| `clinical_findings.yaml` | Cut-offs that make a vital-sign reading a named finding (fever, tachycardia, low SpO2, ...). |
| `nursing_scores.yaml` | Scoring tables of NEWS2, GCS, Braden, Morse and the Barthel Index. |
| `fluid_balance.yaml` | The daily fluid intake and output model. |
| `iv_intake.yaml` | The volume a charted IV dose adds to the day's IV intake when it states none. |
| `hemolysis_redraw.yaml` | Repeat draw after a hemolysed sample. |
| `microbiology.yaml` | Specimens, organisms, antibiograms and culture behaviour per disease. |
| `anticoagulation_indications.yaml` | The reasons for anticoagulation that choose the INR target range. |
| `medication_effect_onset.yaml`, `medication_effect_washout.yaml`, `medication_effect_reversal.yaml` | The three files that shape a drug's effect on lab values over time (see below). |

## The three `medication_effect_*` files

They describe, for a drug such as warfarin, how its effect on a lab value (the clotting time INR) moves over the days of a stay. Keys are drug ids of the drug catalog (`clinosim/codes/data/drugs.yaml`); the unit is days.

- Onset: the effect rises in a straight line from the order day to the full effect after `onset_days` days.
- Washout: after a stop the effect falls in a straight line to none after `washout_days` days.
- Reversal: an order of a reversing drug (vitamin K, a clotting-factor concentrate) ends the effect from the day after its order day.

A home medicine taken before admission is at full effect on the admission day. A drug not listed in washout keeps its effect after a stop for the rest of the stay.

## Pairs of numbers

`[low, high]` is a range with low first. `[low, high]` of `panic_thresholds` uses `null` for no limit on a side. A band written `[null, 8, 3]` in `nursing_scores.yaml` is `[low_inclusive, high_inclusive, points]` with an open lower end.

## Tests

`pytest -q -n 4 tests/unit/modules/observation`
