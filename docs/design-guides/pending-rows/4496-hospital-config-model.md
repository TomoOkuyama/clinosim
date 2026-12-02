---
target: docs/design-guides/configuration-and-reference-data-spec.md
section: "## 2. Loading and validating"
section_ja: "## 2. 読み込みと検証"
kind: row
---

## en

| A hospital configuration (`clinosim/config/hospital_*.yaml`, the shipped files and any file given with `--hospital-config`) is validated at load by one Pydantic model with `extra="forbid"` at every level and typed nested maps, through `load_validated_yaml`, so a misspelled or unknown key fails naming the file and the key. The ward, capacity, bed and rollup consistency rules are validators of the model. The loaders return the dict as loaded, so the readers are unchanged (Issue #4496). | `clinosim/modules/facility/hospital_config.py` (`HospitalConfig`), loaded by `facility/hospital_state.py::load_hospital_operations` and `simulator/_setup.py::_load_hospital_ops` | `tests/unit/test_configuration_spec_guards.py::test_hospital_config_yaml_has_a_model`, `::test_hospital_config_loaders_validate_through_the_model`, `tests/unit/modules/facility/test_hospital_config_model_4496.py` |

## ja

| 病院設定 (`clinosim/config/hospital_*.yaml`。同梱ファイルと `--hospital-config` で与えるファイル) は、すべての階層で `extra="forbid"` とし入れ子の map を型付けした 1 つの Pydantic モデルで、`load_validated_yaml` 経由で読み込み時に検証する。綴りの誤りや未知のキーはファイル名とキーを示して失敗する。病棟・定床・病床数・rollup の整合規則はモデルの validator である。ローダーは読み込んだ dict をそのまま返すので、読み手は変わらない (Issue #4496)。 | `clinosim/modules/facility/hospital_config.py` (`HospitalConfig`)。`facility/hospital_state.py::load_hospital_operations` と `simulator/_setup.py::_load_hospital_ops` が読み込む | `tests/unit/test_configuration_spec_guards.py::test_hospital_config_yaml_has_a_model`、`::test_hospital_config_loaders_validate_through_the_model`、`tests/unit/modules/facility/test_hospital_config_model_4496.py` |
