---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| A data YAML may cite where its values were read in `metadata.sources`, an optional list of `{id, kind, title, version?, read_on?, url?}` with `kind` one of guideline, label, statistic, paper, terminology, other. It is file-level provenance: no value-level dotted path points into a file, because such a path breaks silently when the file is restructured. A file that has `sources` is validated when it is read (an unknown key, a kind outside the list, a missing id or title, or a repeated id fails and names the file). The free-text `metadata.source` stays accepted. A file is migrated to `sources` when a pull request changes its values (the pull-request template asks for the source of every changed number, code or dose). | `clinosim/datafiles.py::DataSource`, `data_metadata`, `load_data_yaml` | `tests/unit/test_data_yaml_conventions_2465.py::test_invalid_sources_fail_naming_the_file`, `::test_every_data_yaml_under_clinosim_has_valid_sources` |

## ja

| データ YAML は、値を読み取った出典を `metadata.sources` に書いてよい。これは `{id, kind, title, version?, read_on?, url?}` の省略可能なリストで、`kind` は guideline、label、statistic、paper、terminology、other のいずれか。これはファイル単位の出典であり、値単位のドット区切りパスでファイル内を指すことはしない(ファイルを再構成するとそのパスは黙って壊れるため)。`sources` を持つファイルは読み込み時に検証される(未知のキー、一覧にない kind、id または title の欠落、id の重複はファイル名を示して失敗する)。自由記述の `metadata.source` も引き続き受け付ける。ファイルが `sources` に移るのは、プルリクエストがその値を変更するときである(プルリクエストのテンプレートが、変更したすべての数値・コード・用量の出典を尋ねる)。 | `clinosim/datafiles.py::DataSource`、`data_metadata`、`load_data_yaml` | `tests/unit/test_data_yaml_conventions_2465.py::test_invalid_sources_fail_naming_the_file`、`::test_every_data_yaml_under_clinosim_has_valid_sources` |
