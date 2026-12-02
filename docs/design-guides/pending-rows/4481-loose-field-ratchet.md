---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| A model field is typed, not left open: a field of a Pydantic model (a class deriving transitively from `BaseModel`) whose annotation contains `Any`, `object` or a bare `dict` / `list` is a loose field, and the number of them may not rise (Issue #4481, design section 6.5). A new open block is typed as a nested model, `dict[str, X]` or `list[X]` first. | policy | `tests/unit/test_loose_fields.py` (rename-aware ratchet over `clinosim/`, counted with the AST by `tests/unit/loose_fields.py` against `tests/unit/loose_fields_baseline.json`, which stores the total and an informational list of content-keyed entries (key = `loose_field` + qualified class name + field name, so a moved model keeps its key). The test fails only when the total exceeds the stored total; a decrease passes without editing the baseline; the stored total is lowered by `python -m tests.unit.loose_fields --write`, which refuses to raise it and is not required inside a feature change; new content keys are reported in the test output) |

## ja

| モデルのフィールドは型を付け、開いたままにしない。Pydantic モデル (`BaseModel` から推移的に派生するクラス) のフィールドで、注釈に `Any`、`object`、または型引数のない `dict` / `list` を含むものは緩いフィールドであり、その数は増やしてはならない (Issue #4481、設計 6.5 節)。新しい自由形式のブロックは、まずネストしたモデル、`dict[str, X]`、`list[X]` で型を付ける。 | 方針 | `tests/unit/test_loose_fields.py` (`clinosim/` に対する名前変更に強いラチェット。`tests/unit/loose_fields.py` が AST で数え、`tests/unit/loose_fields_baseline.json` と比較する。ベースラインは合計と、内容キー付きの参考エントリ (キー = `loose_field` + 修飾クラス名 + フィールド名。モデルを移動してもキーは変わらない) を保持する。テストは合計が保存値を超えたときだけ失敗し、減少はベースラインを編集せず通る。保存値は `python -m tests.unit.loose_fields --write` で下げ、増やす方向は拒否され、機能変更の中では不要。新しい内容キーはテスト出力に報告される) |
