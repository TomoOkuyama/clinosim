"""Integration: every stopped medication order of a forced stay records why (Issue #4353).

The stays run through the whole simulator and its POST_ENCOUNTER enrichers
(the antibiotic narrowing, the VTE prophylaxis, the post-stay stop flip and the
supersede pass) and between them reach every way an order is stopped: a stop
marker, the maintenance IV fluid when the patient eats or at its last day, the
ketoacidosis infusions at the subcutaneous transition, a weaned vasopressor, a
narrowed empirical antibiotic and a superseded order.
"""

from __future__ import annotations

import pytest

from clinosim.modules.order.stop_marker import STOP_REASONS, is_stop_order_id
from clinosim.simulator.engine import run_forced
from clinosim.types.config import ForcedScenario, SimulatorConfig
from clinosim.types.encounter import OrderStatus, OrderType

pytestmark = pytest.mark.integration

_STAYS = {
    # a bleed holds heparin (a bolus and an infusion) and warfarin: the flip
    "bleed_stops_warfarin": (
        "US",
        dict(
            disease_id="acute_mi",
            severity="moderate",
            archetype="smooth_recovery",
            patient_overrides={"age": 74, "sex": "M", "chronic_conditions": ["I48", "I25"]},
            force_complications=[{"name": "gi_bleeding", "day": 3}],
        ),
        {"complication_hold"},
    ),
    "ketoacidosis_transition": (
        "US",
        dict(disease_id="diabetic_ketoacidosis", severity="moderate", patient_overrides={"age": 34, "sex": "F"}),
        {"subcutaneous_insulin_transition"},
    ),
    # a severe sepsis weaned off the vasopressor, with a class switch, a renal
    # dose change of the prophylaxis and (Issue #4316) of the antibiotics. The
    # day-3 vancomycin start repeats the regimen the renal dose review already
    # set, so it is not placed and supersedes nothing (Issue #4339).
    "sepsis_weaned": (
        "US",
        dict(
            disease_id="sepsis",
            severity="severe",
            archetype="treatment_resistant",
            patient_overrides={"age": 70, "sex": "M"},
            force_complications=[{"name": "acute_respiratory_distress_syndrome", "day": 1}],
        ),
        {"hemodynamics_stable", "archetype_switch", "renal_dose_change"},
    ),
    # a later order of the running ceftriaxone replaces it: superseded
    "pneumonia_superseded": (
        "US",
        dict(
            disease_id="bacterial_pneumonia",
            severity="severe",
            archetype="treatment_resistant",
            patient_overrides={"age": 60, "sex": "M"},
        ),
        {"superseded", "oral_intake_resumed"},
    ),
    "hai_clabsi": (
        "US",
        dict(
            disease_id="asthma_exacerbation",
            severity="severe",
            archetype="dip_then_recovery",
            patient_overrides={"age": 55, "sex": "M"},
            force_complications=[{"name": "respiratory_failure", "day": 1}],
            force_hai_event={"hai_type": "clabsi", "onset_offset_days": 3, "organism_snomed": "3092008"},
        ),
        {"de_escalation", "oral_intake_resumed"},
    ),
    # nil by mouth through the maintenance fluid's last day
    "maintenance_fluid_day_limit": (
        "JP",
        dict(
            disease_id="asthma_exacerbation",
            severity="severe",
            archetype="treatment_resistant",
            patient_overrides={"age": 80, "sex": "M"},
            force_complications=[{"name": "respiratory_failure", "day": 1}],
        ),
        {"maintenance_fluid_day_limit"},
    ),
}


_SEEDS = {
    # Seed 43 since the perfusion readers of Issue #4539 changed the random course: with seed 42
    # the stay (with a chronic cardiac shortfall that no longer blocks discharge) went home on day
    # 3 before the forced day-3 bleed, so nothing was held.
    "bleed_stops_warfarin": 43,
}
"""The seed of a stay that does not reach its stop with seed 42."""


@pytest.mark.parametrize("name", sorted(_STAYS))
def test_every_stopped_order_records_a_reason(name: str) -> None:
    country, fields, expected = _STAYS[name]
    seed = _SEEDS.get(name, 42)
    dataset = run_forced(ForcedScenario(count=1, **fields), SimulatorConfig(random_seed=seed, country=country))
    meds = [o for rec in dataset.patients for o in rec.orders if o.order_type == OrderType.MEDICATION]
    stopped = [o for o in meds if o.status == OrderStatus.STOPPED and not is_stop_order_id(o)]
    assert stopped, name
    assert [o.order_id for o in stopped if o.stop_reason not in STOP_REASONS] == []
    assert expected <= {o.stop_reason for o in stopped}
    # a one-time dose ran its course: it is never stopped
    assert [o.order_id for o in stopped if o.single_dose] == []
    # an order that is not stopped records no stop reason (markers aside)
    assert [
        o.order_id for o in meds if o.status != OrderStatus.STOPPED and o.stop_reason and not is_stop_order_id(o)
    ] == []
