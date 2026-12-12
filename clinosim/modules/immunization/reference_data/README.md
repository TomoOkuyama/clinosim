# How to read the immunization files

These files tune how vaccine doses are placed on visits: which vaccines the emergency department gives, when an acute illness defers a routine dose, and the extra visit the simulator invents when no visit holds a scheduled dose. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

## Files

| File | What it sets | Unit |
|---|---|---|
| `ed_vaccine_doses.yaml` | Emergency-department vaccines with their CVX codes, and the gap before the next tetanus dose. | days |
| `vaccination_precautions.yaml` | The fever temperature above which a visit is an acute-illness visit and the dose is deferred. | degrees Celsius |
| `vaccination_visit.yaml` | Length and clock times of the invented vaccination visit. | minutes; hours of a 24-hour day |

CVX is the CDC code list of vaccines (listed in the glossary). Codes are strings in quotes. None of the numbers comes from a published source: each header says so.

## Editing

Edit as text. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/immunization/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
