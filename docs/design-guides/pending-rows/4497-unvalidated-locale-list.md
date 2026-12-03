---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| Every locale YAML (`clinosim/locale/**`) that no Pydantic model validates is named in the committed list `tests/unit/unvalidated_locale_yamls.txt`. The guard decides per file with the reference-YAML rule (a code unit that names the file also validates through `load_validated_yaml`, `Model.model_validate` or `Model(**data)`); a new unvalidated file fails it, and a listed file that now has a model must be removed from the list in the same pull request. The list only shrinks (Issue #4497). | `tests/unit/test_configuration_spec_guards.py::_unvalidated_locale_yamls` | `tests/unit/test_configuration_spec_guards.py::test_unvalidated_locale_yamls_list_only_shrinks` |

## ja

| Pydantic モデルが検証していないロケール YAML (`clinosim/locale/**`) はすべて、コミット済みの一覧 `tests/unit/unvalidated_locale_yamls.txt` に載せる。ガードはファイルごとに reference YAML と同じ規則 (そのファイルを名指しするコード単位が `load_validated_yaml`・`Model.model_validate`・`Model(**data)` でも検証している) で判定する。検証されていない新しいファイルはガードを落とし、一覧にあるファイルがモデルを得たら、同じ pull request で一覧から外す。一覧は縮む一方である (Issue #4497)。 | `tests/unit/test_configuration_spec_guards.py::_unvalidated_locale_yamls` | `tests/unit/test_configuration_spec_guards.py::test_unvalidated_locale_yamls_list_only_shrinks` |
