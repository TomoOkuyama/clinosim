# How to read the nursing files

These files hold the building blocks of the simulated nursing documents: the rating levels of the admission assessment, the nursing focus and actions per disease (in Japanese), and who writes each shift note. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

| File | What it sets |
|---|---|
| `nursing_assessment.yaml` | Rating levels (daily-living ability, fall / pressure-ulcer / aspiration risk) and the nursing focus and actions of ten diseases, with a fallback. The keys must match the lists the code supports; a disease key must be a disease id. |
| `nursing_shift_rotation.yaml` | The share of day shifts written by the primary nurse; the other shifts go to another nurse of the ward. |

Edit as text; the files are checked when they are loaded. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/nursing/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
