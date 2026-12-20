"""Issue #5071: the per-country onset-rate and stage-mix loaders read each YAML entry once.

The longitudinal engine asks ``load_onset_rate_bands`` for every onset event of every
person-year. A bounded cache smaller than the number of event names evicted every entry
and parsed the YAML again on each call, which doubled the unit-test run time.
"""

from __future__ import annotations

from clinosim.locale._io import _LOCALE_DIR
from clinosim.locale.loaders.clinical import load_onset_rate_bands, load_stage_initial_mix

_EVENT_DIR = _LOCALE_DIR / "shared" / "longitudinal" / "event"
_STAGED = ("N18", "I50", "I25", "J44", "F03", "C50")


def test_onset_rate_loader_hits_the_cache_after_one_round_of_every_event() -> None:
    names = sorted(p.stem for p in _EVENT_DIR.glob("*.yaml"))
    assert len(names) > 8
    load_onset_rate_bands.cache_clear()
    try:
        for country in ("US", "JP"):
            for name in names:
                load_onset_rate_bands(country, name)
        misses = load_onset_rate_bands.cache_info().misses
        for country in ("US", "JP"):
            for name in names:
                load_onset_rate_bands(country, name)
        info = load_onset_rate_bands.cache_info()
        assert info.misses == misses == 2 * len(names)
        assert info.hits == 2 * len(names)
    finally:
        load_onset_rate_bands.cache_clear()


def test_stage_mix_loader_hits_the_cache_on_the_second_round() -> None:
    load_stage_initial_mix.cache_clear()
    try:
        for _ in range(2):
            for country in ("US", "JP"):
                for icd in _STAGED:
                    load_stage_initial_mix(country, icd)
        info = load_stage_initial_mix.cache_info()
        assert info.misses == 2 * len(_STAGED)
        assert info.hits == 2 * len(_STAGED)
    finally:
        load_stage_initial_mix.cache_clear()
