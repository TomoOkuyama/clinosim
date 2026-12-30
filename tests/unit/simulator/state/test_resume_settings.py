"""Tests of the resume settings: saved values, conflicts, the end date and the terminology check."""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import io
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import clinosim
from clinosim.simulator import cli_simulate
from clinosim.simulator.state import resume
from clinosim.simulator.state.checkpoint import CHECKPOINT_SCHEMA, Checkpoint, StateError, class_fingerprint
from clinosim.simulator.state.home import DatasetHome
from clinosim.simulator.state.resume import ResumeSettings, check_terminology, resolve_resume

_SAVED_END = date(2025, 3, 31)


def _checkpoint(**over: Any) -> Checkpoint:
    """A checkpoint of a US run of 1,000 people from 2024-04-01 to 2025-03-31, overridden by ``over``."""
    base: dict[str, Any] = dict(
        schema=CHECKPOINT_SCHEMA,
        clinosim_version=clinosim.__version__,
        commit=None,
        config={"random_seed": 42, "country": "US", "jp_insurance_numbers": True},
        catchment_population=1000,
        first_start="2024-04-01",
        end="2025-03-31",
        end_chain=["2024-12-31"],
        hospital_config_hash="h",
        formats=["fhir-r4", "cif"],
        terminology={"snomed": "a"},
        files={},
        store_digest="",
        classes=[],
        class_fingerprint=class_fingerprint([]),
    )
    base.update(over)
    return Checkpoint(**base)


def _resolve(checkpoint: Checkpoint | None = None, **over: Any) -> ResumeSettings:
    """Resolve with every option not given unless ``over`` sets it."""
    args: dict[str, Any] = dict(
        end=date(2025, 6, 30), seed=None, country=None, population=None, start=None, formats=None, jp_insurance=None
    )
    args.update(over)
    return resolve_resume(checkpoint or _checkpoint(), **args)


def test_not_given_takes_saved_values() -> None:
    """Options that are not given come from the checkpoint."""
    settings = _resolve()
    assert settings == ResumeSettings(
        seed=42,
        country="US",
        catchment_population=1000,
        first_start=date(2024, 4, 1),
        saved_end=_SAVED_END,
        end=date(2025, 6, 30),
        formats=["fhir-r4", "cif"],
        jp_insurance=True,
        end_chain=["2024-12-31", "2025-03-31"],
    )
    assert not settings.has_nothing_to_do


def test_same_value_is_not_a_conflict() -> None:
    """A given value equal to the saved one is accepted."""
    settings = _resolve(
        seed=42,
        country="US",
        population=1000,
        start=date(2024, 4, 1),
        formats=["fhir-r4", "cif"],
        jp_insurance=True,
    )
    assert settings.seed == 42


@pytest.mark.parametrize(
    ("option", "given", "saved", "shown"),
    [
        ("seed", 7, 42, "--seed"),
        ("country", "JP", "US", "--country"),
        ("population", 2000, 1000, "--population"),
        ("start", date(2024, 5, 1), date(2024, 4, 1), "--start"),
        ("formats", ["csv"], ["fhir-r4", "cif"], "--format"),
        ("jp_insurance", False, True, "--jp-insurance/--no-jp-insurance"),
    ],
)
def test_each_conflict_is_refused(option: str, given: object, saved: object, shown: str) -> None:
    """A given value that differs is refused, naming the option, the saved value and the given value."""
    with pytest.raises(StateError) as info:
        _resolve(**{option: given})
    message = str(info.value)
    assert shown in message
    assert str(saved) in message
    assert str(given) in message


def test_fhir_alias_matches_fhir_r4() -> None:
    """``fhir`` is the alias of ``fhir-r4`` and is not a conflict."""
    assert _resolve(formats=["fhir", "cif"]).formats == ["fhir-r4", "cif"]


def test_end_before_saved_end_is_refused() -> None:
    """An end before the saved end is refused."""
    with pytest.raises(StateError, match="--end 2025-03-01 is before the saved end 2025-03-31"):
        _resolve(end=date(2025, 3, 1))


def test_end_equal_to_saved_end_is_nothing_to_do() -> None:
    """An end equal to the saved end is reported as nothing to do."""
    assert _resolve(end=_SAVED_END).has_nothing_to_do


def test_end_chain_appends_saved_end() -> None:
    """The new end chain is the saved chain plus the saved end."""
    assert _resolve(_checkpoint(end_chain=[])).end_chain == ["2025-03-31"]


def test_settings_are_frozen() -> None:
    """The settings cannot be changed after resolving."""
    with pytest.raises(dataclasses.FrozenInstanceError):
        _resolve().seed = 1  # type: ignore[misc]


def test_terminology_change_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A source whose identity differs from the saved one is named."""
    monkeypatch.setattr(resume, "terminology_identity", lambda country: {"snomed": "b"})
    with pytest.raises(StateError, match="snomed: saved a, current b"):
        check_terminology(_checkpoint())


def test_terminology_unchanged_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    """The same identity passes."""
    monkeypatch.setattr(resume, "terminology_identity", lambda country: {"snomed": "a"})
    check_terminology(_checkpoint())


def test_country_is_compared_case_insensitively() -> None:
    """``--country us`` is accepted for a US state, as a fresh run accepts it; a different country is refused."""
    assert _resolve(country="us").country == "US"
    with pytest.raises(StateError, match="--country"):
        _resolve(country="jp")


@pytest.mark.parametrize("key", ["random_seed", "country", "jp_insurance_numbers"])
def test_checkpoint_config_missing_key_names_the_key(key: str) -> None:
    """A checkpoint whose config lacks a key the resume reads is refused naming the key, not a bare KeyError."""
    config = {"random_seed": 42, "country": "US", "jp_insurance_numbers": True}
    del config[key]
    with pytest.raises(StateError, match=key):
        _resolve(_checkpoint(config=config))
    if key == "country":  # the only key the terminology check reads
        with pytest.raises(StateError, match=key):
            check_terminology(_checkpoint(config=config))


@pytest.mark.parametrize("field", ["first_start", "end"])
def test_checkpoint_with_unparsable_date_names_the_field(field: str) -> None:
    """A checkpoint date that does not parse is a StateError naming the field, not a bare ValueError."""
    with pytest.raises(StateError, match=field):
        _resolve(_checkpoint(**{field: "not-a-date"}))


def _resume_args(**over: Any) -> argparse.Namespace:
    """Parsed options of ``simulate --resume`` with nothing given except ``over``."""
    base: dict[str, Any] = dict(
        start=None, end="2025-06-30", seed=None, country=None, population=None, format=None, jp_insurance=None
    )
    base.update(over)
    return argparse.Namespace(**base)


def test_bad_option_date_is_reported_as_a_date_error(tmp_path: Path) -> None:
    """A --end that does not parse ends the command with the date message."""
    parser = argparse.ArgumentParser()
    with pytest.raises(SystemExit), contextlib.redirect_stderr(io.StringIO()) as err:
        cli_simulate._resolve_resume_settings(_resume_args(end="soon"), parser, DatasetHome(tmp_path))
    assert "is not a date" in err.getvalue()


def test_value_error_after_date_parsing_is_not_called_a_date_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A ValueError from the state side is not mislabelled as a bad --start/--end."""

    def boom(home: object) -> None:
        raise ValueError("internal problem")

    monkeypatch.setattr(cli_simulate, "prepare_resume", boom)
    parser = argparse.ArgumentParser()
    with pytest.raises(ValueError, match="internal problem"):
        cli_simulate._resolve_resume_settings(_resume_args(), parser, DatasetHome(tmp_path))
