# How to read the physiology files

The physiology module keeps a small set of numbers per patient that describe the body (the body state): inflammation, kidney function, anaemia, blood sodium and so on. These files tune how that state turns into lab results. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

## Shared conventions

| Item | Meaning |
|---|---|
| State variable / axis | One body-state number, for example `inflammation_level`, `renal_function`, `anemia_level`. One-sided axes run from 0 (healthy) to 1 (worst); two-sided axes (`volume_status`, `ph_status`, `glucose_status`, `sodium_status`) run from -1 to 1 with opposite problems at the two ends. The limits are in `state_variable_ranges.yaml`. |
| `half_life_days` | Days in which a value halves. |
| `mu`, `sigma` | Centre and spread of a log-normal (skewed) distribution on the log scale; they have no unit. |
| `[low, high]` pairs | A range of fractions; each patient takes one fixed position inside it. |

## Files

| File | What it sets |
|---|---|
| `state_variable_ranges.yaml` | Allowed range of every state variable. |
| `chronic_glycemic_thresholds.yaml` | HbA1c, fasting glucose and acid-base numbers. |
| `ckd_anemia.yaml` | Haemoglobin by kidney-disease stage and dialysis. |
| `chronic_heart_failure_bnp.yaml` | Stable BNP of chronic heart failure by NYHA class. |
| `discharge_carry.yaml` | How much of an acute illness is carried into the next visit. |
| `chemo_myelosuppression.yaml` | Blood-count fall during chemotherapy. |
| `neutrophil_fraction.yaml` | Share of neutrophils among white cells. |
| `statin_ldl_response.yaml` | LDL lowering by statins and ezetimibe. |

## Editing

Edit as text. A value that has a source in its file header must keep it; a value marked as needing a source is a modelling choice. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/physiology/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
