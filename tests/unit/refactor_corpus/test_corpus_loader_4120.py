"""The forced-scenario corpus is one file per scenario (Issue #4120).

``tests/refactor_corpus/scenarios/<NNN>_<id>.yaml`` holds one scenario each and
``_defaults.yaml`` the keys they share. The loader reads the files in file-name
order, fails when two files define one scenario id, when a file's name does not
end in its scenario id, or when a file has a key its kind does not know, and
names the file in every message.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_RUNNER = Path(__file__).resolve().parents[2] / "refactor_corpus" / "run_corpus.py"
_spec = importlib.util.spec_from_file_location("refactor_corpus_runner_4120", _RUNNER)
assert _spec is not None and _spec.loader is not None
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)

_FORCED = "id: {id}\ndisease: bacterial_pneumonia\nexpect:\n  all: [admission.via_ed]\n"


def _corpus(tmp_path: Path, files: dict[str, str]) -> Path:
    directory = tmp_path / "scenarios"
    directory.mkdir()
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8")
    return directory


@pytest.mark.unit
def test_scenarios_load_in_file_name_order_with_the_shared_defaults(tmp_path):
    directory = _corpus(
        tmp_path,
        {
            "_defaults.yaml": "countries: [US, JP]\n",
            "020_beta.yaml": _FORCED.format(id="beta"),
            "010_alpha.yaml": _FORCED.format(id="alpha") + "countries: [US]\n",
            "100_gamma.yaml": _FORCED.format(id="gamma"),
        },
    )
    scenarios = runner.load_scenarios(directory)
    assert [s["id"] for s in scenarios] == ["alpha", "beta", "gamma"]
    assert [s["countries"] for s in scenarios] == [["US"], ["US", "JP"], ["US", "JP"]]


@pytest.mark.unit
def test_a_scenario_id_defined_in_two_files_fails_naming_both(tmp_path):
    directory = _corpus(
        tmp_path,
        {"010_alpha.yaml": _FORCED.format(id="alpha"), "020_alpha.yaml": _FORCED.format(id="alpha")},
    )
    with pytest.raises(
        ValueError, match=r"alpha.*010_alpha\.yaml.*020_alpha\.yaml|alpha.*020_alpha\.yaml.*010_alpha\.yaml"
    ):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_an_unknown_key_fails_naming_the_file(tmp_path):
    directory = _corpus(tmp_path, {"010_alpha.yaml": _FORCED.format(id="alpha") + "sevrity: mild\n"})
    with pytest.raises(ValueError, match=r"010_alpha\.yaml.*sevrity"):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_an_unknown_key_is_judged_by_the_kind_of_the_scenario(tmp_path):
    directory = _corpus(
        tmp_path,
        {"010_births.yaml": "id: births\nkind: delivery\ndisease: bacterial_pneumonia\nexpect:\n  all: [a.b]\n"},
    )
    with pytest.raises(ValueError, match=r"010_births\.yaml.*disease"):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_a_file_name_must_end_in_its_scenario_id(tmp_path):
    directory = _corpus(tmp_path, {"010_alpha.yaml": _FORCED.format(id="other")})
    with pytest.raises(ValueError, match=r"010_alpha\.yaml.*other"):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_a_file_name_must_start_with_the_order_number(tmp_path):
    directory = _corpus(tmp_path, {"alpha.yaml": _FORCED.format(id="alpha")})
    with pytest.raises(ValueError, match=r"alpha\.yaml"):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_an_unknown_key_in_the_defaults_fails_naming_the_file(tmp_path):
    directory = _corpus(tmp_path, {"_defaults.yaml": "countrys: [US]\n", "010_alpha.yaml": _FORCED.format(id="alpha")})
    with pytest.raises(ValueError, match=r"_defaults\.yaml.*countrys"):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_a_file_that_is_not_a_mapping_fails_naming_the_file(tmp_path):
    directory = _corpus(tmp_path, {"010_alpha.yaml": "- id: alpha\n"})
    with pytest.raises(ValueError, match=r"010_alpha\.yaml"):
        runner.load_scenarios(directory)


@pytest.mark.unit
def test_an_empty_corpus_fails(tmp_path):
    with pytest.raises(ValueError, match="no scenario"):
        runner.load_scenarios(_corpus(tmp_path, {"_defaults.yaml": "countries: [US, JP]\n"}))


@pytest.mark.unit
def test_the_committed_corpus_loads_and_has_no_single_file_left():
    scenarios = runner.load_scenarios()
    assert len({s["id"] for s in scenarios}) == len(scenarios)
    assert not (runner.SCENARIOS_DIR.parent / "scenarios.yaml").exists()
