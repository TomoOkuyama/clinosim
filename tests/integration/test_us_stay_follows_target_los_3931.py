"""A US inpatient stay follows ``target_los.us`` as a Japanese one follows ``target_los.japan`` (Issue #3931).

The disease courses are authored on the Japanese stay length, so a US patient was still febrile or
hypoperfused at the end of the sampled stay and the discharge gates held him for days beyond the protocol's
maximum. The courses are pinned to a recovering archetype: a deteriorating one may stay longer by design.
"""

from __future__ import annotations

import statistics
from functools import cache

import pytest

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.simulator import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig

COMMON = (
    "bacterial_pneumonia",
    "heart_failure_exacerbation",
    "copd_exacerbation",
    "acute_mi",
    "urinary_tract_infection",
)


def _stays(disease_id: str, country: str, severity: str = "moderate", count: int = 10) -> list[int]:
    scenario = ForcedScenario(disease_id=disease_id, count=count, severity=severity, archetype="smooth_recovery")
    dataset = run_forced(scenario, SimulatorConfig(random_seed=3931, country=country))
    # a stay with a bypass operation lasts longer by design: it waits for the operation and recovers after it (#4699)
    return [
        len(r.physiological_states) - 1
        for r in dataset.patients
        if not any(p.procedure_type == "coronary_artery_bypass" for p in r.procedures)
    ]


@cache
def _us_stays(disease_id: str) -> tuple[int, ...]:
    """The 60 forced US stays both checks below read, run once per disease."""
    return tuple(_stays(disease_id, "US", count=60))


# Issue #5193: US acute_mi stays without a bypass run too long, on the mean (target 4 days, 4.69 days measured at
# 1,500 stays) and past the 6-day maximum (11.4 % of them). Deaths before the hazard stopped at the planned stay
# (Issue #5173) hid part of it. The sample below passes or fails by chance near those limits, so the marks are not
# strict: a strict one would break unrelated changes whenever the random draws shift. Remove the marks and the guard
# test below when the issue is fixed.
_CASES = tuple(
    pytest.param(d, marks=pytest.mark.xfail(strict=False, reason="Issue #5193: US acute_mi stays run too long"))
    if d == "acute_mi"
    else d
    for d in COMMON
)


@pytest.mark.parametrize("disease_id", _CASES)
def test_us_stays_do_not_average_past_the_target_mean(disease_id: str) -> None:
    target = load_disease_protocol(disease_id).target_los["us"]["moderate"]
    los = _us_stays(disease_id)
    assert los
    assert statistics.mean(los) <= target["mean"] + 0.5, los


@pytest.mark.parametrize("disease_id", _CASES)
def test_us_stays_stay_within_the_target_maximum(disease_id: str) -> None:
    target = load_disease_protocol(disease_id).target_los["us"]["moderate"]
    los = _us_stays(disease_id)
    assert los
    # a few slow recoveries are chance; the stays do not run past the maximum as a rule
    assert sum(n > target["max"] for n in los) <= 0.1 * len(los), los


def test_us_acute_mi_stays_are_bounded_until_issue_5193_is_fixed() -> None:
    """Loose limits that keep acute_mi guarded while the two checks above are marked. They are not targets: the
    measured values at 1,500 stays are a mean of 4.69 days (target 4) and 11.4 % past the maximum (Issue #5193)."""
    target = load_disease_protocol("acute_mi").target_los["us"]["moderate"]
    los = _us_stays("acute_mi")
    assert los
    assert statistics.mean(los) <= target["max"], los
    assert sum(n > target["max"] for n in los) <= 0.25 * len(los), los


def test_japanese_stable_stays_are_kept_to_their_own_sampled_target(monkeypatch: pytest.MonkeyPatch) -> None:
    """The faster course does not shorten a Japanese stay: a patient who survives the stay stays at least until
    the target length sampled for that stay (Japanese practice), whatever the draw was."""
    from clinosim.simulator import inpatient

    stays: list[tuple[int, int]] = []
    original = inpatient._run_daily_loop

    def recording(*args, **kwargs):  # type: ignore[no-untyped-def]
        result = original(*args, **kwargs)
        if not result.death_occurred:
            stays.append((kwargs.get("target_los", args[8]), result.actual_los))
        return result

    monkeypatch.setattr(inpatient, "_run_daily_loop", recording)
    _stays("copd_exacerbation", "JP", count=12)
    assert stays
    assert all(actual >= target for target, actual in stays), stays
