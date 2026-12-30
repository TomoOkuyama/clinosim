"""Resume settings: what a resumed run takes from the saved checkpoint and which options conflict with it."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from clinosim.simulator.cli_common import normalize_formats
from clinosim.simulator.state.checkpoint import Checkpoint, StateError, terminology_identity


@dataclass(frozen=True)
class ResumeSettings:
    """The settings of a resumed run: the saved ones, the new end date and the extended end chain."""

    seed: int
    country: str
    catchment_population: int
    first_start: date
    saved_end: date
    end: date
    formats: list[str]
    jp_insurance: bool
    end_chain: list[str]

    @property
    def has_nothing_to_do(self) -> bool:
        """The new end is the saved end, so there is nothing to simulate."""
        return self.end == self.saved_end


def _config_value(checkpoint: Checkpoint, key: str) -> Any:
    """``checkpoint.config[key]``; a checkpoint without the key is refused naming it."""
    try:
        return checkpoint.config[key]
    except KeyError:
        raise StateError(f"the checkpoint's config has no {key!r}") from None


def _checkpoint_date(value: str, field: str) -> date:
    """A date stored in the checkpoint; one that does not parse is refused naming the field."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise StateError(f"the checkpoint's {field} is not a date (YYYY-MM-DD): {value!r}") from None


def _refuse(option: str, saved: object, given: object) -> StateError:
    """The refusal of an option that conflicts with the saved state."""
    return StateError(f"{option}: saved {saved}, given {given}")


def resolve_resume(
    checkpoint: Checkpoint,
    *,
    end: date,
    seed: int | None,
    country: str | None,
    population: int | None,
    start: date | None,
    formats: list[str] | None,
    jp_insurance: bool | None,
) -> ResumeSettings:
    """Combine the options with the checkpoint; ``None`` means not given, so the saved value is used.

    A given value that differs from the saved one raises :class:`StateError` naming the option, the saved value and
    the given value. An ``end`` before the saved end is refused too.
    """
    saved_seed = int(_config_value(checkpoint, "random_seed"))
    saved_country = str(_config_value(checkpoint, "country"))
    saved_jp = bool(_config_value(checkpoint, "jp_insurance_numbers"))
    saved_start = _checkpoint_date(checkpoint.first_start, "first_start")
    saved_end = _checkpoint_date(checkpoint.end, "end")
    saved_formats = normalize_formats(list(checkpoint.formats))

    if seed is not None and seed != saved_seed:
        raise _refuse("--seed", saved_seed, seed)
    if country is not None and country.casefold() != saved_country.casefold():
        raise _refuse("--country", saved_country, country)
    if population is not None and population != checkpoint.catchment_population:
        raise _refuse("--population", checkpoint.catchment_population, population)
    if start is not None and start != saved_start:
        raise _refuse("--start", saved_start, start)
    if formats is not None and normalize_formats(formats) != saved_formats:
        raise _refuse("--format", saved_formats, normalize_formats(formats))
    if jp_insurance is not None and jp_insurance != saved_jp:
        raise _refuse("--jp-insurance/--no-jp-insurance", saved_jp, jp_insurance)
    if end < saved_end:
        raise StateError(f"--end {end} is before the saved end {saved_end}")

    return ResumeSettings(
        seed=saved_seed,
        country=saved_country,
        catchment_population=checkpoint.catchment_population,
        first_start=saved_start,
        saved_end=saved_end,
        end=end,
        formats=saved_formats,
        jp_insurance=saved_jp,
        end_chain=[*checkpoint.end_chain, checkpoint.end],
    )


def check_terminology(checkpoint: Checkpoint) -> None:
    """Refuse when the installed terminology differs from the saved identity; names the first source that differs."""
    country = str(_config_value(checkpoint, "country"))
    now = terminology_identity(country)
    saved = checkpoint.terminology
    for source in sorted(set(saved) | set(now)):
        if saved.get(source, "absent") != now.get(source, "absent"):
            raise StateError(
                f"terminology {source}: saved {saved.get(source, 'absent')}, current {now.get(source, 'absent')}"
            )
