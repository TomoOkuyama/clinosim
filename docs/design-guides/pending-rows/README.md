# Pending specification rows

[日本語](README.ja.md)

Many pull requests add a row to the same tables: the rule tables of the specifications in `docs/design-guides/` (`*-spec.md`), the [shared-helpers catalog](../shared-helpers-catalog.md), and the append-only sections of module READMEs (for example `## Dependencies`). When each of them edits the end of the same table, every merge makes the others conflict although their code does not. A pull request therefore adds its row as a **fragment file** in this directory and leaves the shared table alone; a periodic consolidation pull request moves the fragments into their tables.

The rule that the specification changes in the same pull request as the code still holds: the fragment is that change. The guard tests read every document with its pending fragments applied, so a row counts whether it is already in the table or still a fragment here. The rendered documentation shows the row after the next consolidation.

## Adding a row

Add one file per row: `<issue number>-<short-slug>.md` (lowercase letters, digits and hyphens; for example `4357-renal-dose-at-placement.md`). It has a YAML front matter and two texts, English then Japanese, written exactly as they will appear in the documents:

```markdown
---
target: docs/design-guides/medication-lifecycle-spec.md
section: "## 3. Placing orders: safety gate and holds"
section_ja: "## 3. オーダー: 安全ゲートと保留"
kind: row
---

## en

| Every placed order states its renal dose decision. | `order/renal_placement.py::decide_renal_dose_at_placement` | `tests/unit/modules/order/test_renal_dose_placement_4179.py` |

## ja

| 配置されるすべてのオーダーは腎用量の判断を記録する。 | `order/renal_placement.py::decide_renal_dose_at_placement` | `tests/unit/modules/order/test_renal_dose_placement_4179.py` |
```

| Key | Meaning |
|---|---|
| `target` | The English document, relative to the repository root. Its Japanese counterpart (`.ja.md` next to it) receives the `## ja` text. |
| `section` / `section_ja` | The full heading line of the section in the English and the Japanese document, copied exactly (quote it: headings contain `#` and `:`). The section ends at the next heading of any level, so name the subsection when the table is in one. |
| `kind` | `row`: one table row, appended after the last row of the section's table. `item`: one list line (`- ...`), appended after the last line of the section. `paragraph`: one or more paragraphs, each one physical line, separated by a blank line, appended after the last line of the section with a blank line before. |
| `table` | Only for `row`, and only when the section holds more than one table: the table's number in the section, counted from 1. |

Each text is one physical line per row, item or paragraph (no hard wraps). A row has the same number of cells as the table's header. A relative link in a text is relative to the target document, not to this directory.

Several fragments for the same table are appended in the order of their file names. Do not edit an existing row through a fragment: a change of an existing row's text is an edit of the document itself.

## Checks

`tests/unit/docs/test_pending_spec_rows.py` checks every fragment: the file name, the front matter, both languages, one physical line per paragraph, that the target and its Japanese counterpart exist and that the text fits the section (the heading occurs once, the table exists, the cell count matches). The guards that require a row read documents through `read_document` in `tests/unit/docs/spec_documents.py`, which applies the pending fragments.

## Consolidation

When no open pull request edits the tables, a maintainer runs:

```bash
python scripts/consolidate_spec_rows.py --check   # print what would be appended and deleted
python scripts/consolidate_spec_rows.py           # append every fragment, delete the fragment files
```

The script writes each document exactly as the guards read it (fragments in file-name order, English and Japanese) and deletes the fragment files; this README pair stays. If one fragment does not fit, it changes nothing and exits with status 1.

## Documentation site

This directory is excluded from the documentation site (`exclude_docs` in `mkdocs.yml`): a fragment is not a page, and its row appears on the site once it has been consolidated into its document.
