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


# acute_mi sits closer to the maximum-length limit than the others (8.8 % past it against 10 %, Issue #5193), so it
# is measured on enough stays that the verdict does not turn on the random draws.
_US_STAY_COUNT = {"acute_mi": 1500}


@cache
def _us_stays(disease_id: str) -> tuple[int, ...]:
    """The forced US stays both checks below read, run once per disease."""
    return tuple(_stays(disease_id, "US", count=_US_STAY_COUNT.get(disease_id, 60)))


@pytest.mark.parametrize("disease_id", COMMON)
def test_us_stays_do_not_average_past_the_target_mean(disease_id: str) -> None:
    target = load_disease_protocol(disease_id).target_los["us"]["moderate"]
    los = _us_stays(disease_id)
    assert los
    assert statistics.mean(los) <= target["mean"] + 0.5, statistics.mean(los)


@pytest.mark.parametrize("disease_id", COMMON)
def test_us_stays_stay_within_the_target_maximum(disease_id: str) -> None:
    target = load_disease_protocol(disease_id).target_los["us"]["moderate"]
    los = _us_stays(disease_id)
    assert los
    # a few slow recoveries are chance; the stays do not run past the maximum as a rule
    past = sum(n > target["max"] for n in los)
    assert past <= 0.1 * len(los), f"{past} of {len(los)} past {target['max']} days"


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
