# How to read the procedure files

These files decide which procedures happen during a stay and what their details are. Medical terms are explained in the [glossary](../../../../docs/reference/glossary.md). Each file's own header says what is specific to that file.

| File | What it sets |
|---|---|
| `procedure_rules.yaml` | For each disease or emergency condition, the procedures that may happen and their probabilities. Rules are read in order and the order is significant: reordering changes which procedures happen. When several rules list one procedure, the highest probability wins. |
| `procedure_parameters.yaml` | Default operation time and blood loss, chance of spinal anesthesia, ASA class ladder, chance of complications during an operation, when bedside procedures happen and how long they take, and the rehabilitation schedule. |
| `procedure_details.yaml` | Body side, access site, target vessel and insertion vein of a procedure, as relative weights. |

Disease and condition ids must exist in the disease and encounter files. None of the probabilities is an epidemiological claim unless a comment names a source.

Edit as text. After editing, run `python scripts/check_comments.py --ratchet` and the unit tests under `tests/unit/modules/procedure/`.

Japanese counterpart: [`README.ja.md`](README.ja.md).
