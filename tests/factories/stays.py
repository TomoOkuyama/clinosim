"""``build_stay``: a forced stay that reaches its path by construction (Issue #4591).

A test that needs a death on a given day, a bleed on day 3 or a deep vein
thrombosis states it here instead of choosing a seed and a stay count. The stay
is made by ``run_forced`` (a forced disease, severity, archetype, complications
and hospital-acquired infection), the two test-only stay knobs of
``ForcedScenario`` (``force_death_day``, ``force_alive_through_day``) and the
fired counters of ``clinosim.fired_counters``. The builder never scans seeds and
never skips: a path that did not fire is an ``AssertionError`` naming the path
and the scenario.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from clinosim import fired_counters
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedComplication, ForcedScenario, SimulatorConfig
from clinosim.types.output import CIFPatientRecord


def build_stay(
    disease: str,
    *,
    country: str = "US",
    severity: str | None = None,
    archetype: str | None = None,
    patient: Mapping[str, Any] | None = None,
    complications: Mapping[str, int] | None = None,
    hai: Mapping[str, Any] | None = None,
    death_day: int | None = None,
    alive_through_day: int | None = None,
    count: int = 1,
    expect: Iterable[str] = (),
    seed: int = 42,
    secondary_disease: str | None = None,
) -> CIFPatientRecord | list[CIFPatientRecord]:
    """Run a forced stay and return its record (a list when ``count > 1``).

    ``patient`` is the ``patient_overrides`` of the scenario (``{"age": 74, "sex": "M",
    "chronic_conditions": [...]}``). ``complications`` is ``{name: hospital day}``: each
    named complication of the disease protocol is certain to fire on its day (an unknown
    name raises ``ValueError``). ``hai`` is ``force_hai_event``. ``death_day`` makes the
    patient die in hospital on that hospital day; ``alive_through_day`` keeps the stay in
    hospital and alive through that day (so a complication forced on that day is reached).
    ``expect`` lists fired-counter paths that must have fired in the run; a path that did
    not raises ``AssertionError``.
    """
    scenario = ForcedScenario(
        disease_id=disease,
        count=count,
        severity=severity,
        archetype=archetype,
        patient_overrides=dict(patient or {}),
        secondary_disease_id=secondary_disease,
        force_hai_event=dict(hai) if hai is not None else None,
        force_complications=[ForcedComplication(name=n, day=d) for n, d in (complications or {}).items()],
        force_death_day=death_day,
        force_alive_through_day=alive_through_day,
    )
    dataset = run_forced(scenario, SimulatorConfig(country=country, random_seed=seed))
    fired = fired_counters.snapshot()
    missing = [path for path in expect if not fired.get(path)]
    if missing:
        raise AssertionError(
            f"build_stay: the path(s) {missing} did not fire for {scenario.model_dump(exclude_defaults=True)} "
            f"(country={country}, seed={seed}); fired: {sorted(fired)}"
        )
    records = list(dataset.patients)
    if death_day is not None:
        wrong = {r.patient.patient_id: r.death_day for r in records if not r.deceased or r.death_day != death_day}
        if wrong:
            raise AssertionError(
                f"build_stay: death_day={death_day} requested but death_day of {wrong} differs ({scenario})"
            )
    return records[0] if count == 1 else records
