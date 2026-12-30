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
from clinosim.types.encounter import OrderStatus, OrderType

pytestmark = pytest.mark.integration

_STAYS = {
    # a bleed holds heparin (a bolus and an infusion) and warfarin: the flip. The stay is in hospital
    # through the bleed's day (an early release before day 3 would leave nothing to hold).
    "bleed_stops_warfarin": (
        "US",
        dict(
            disease="acute_mi",
            severity="moderate",
            archetype="smooth_recovery",
            patient={"age": 74, "sex": "M", "chronic_conditions": ["I48", "I25"]},
            complications={"gi_bleeding": 3},
            alive_through_day=3,
            expect=["complication.stop_markers.hold_anticoagulation"],
        ),
        {"complication_hold"},
    ),
    "ketoacidosis_transition": (
        "US",
        dict(disease="diabetic_ketoacidosis", severity="moderate", patient={"age": 34, "sex": "F"}),
        {"subcutaneous_insulin_transition"},
    ),
    # a severe sepsis weaned off the vasopressor, with a class switch, a renal
    # dose change of the prophylaxis and (Issue #4316) of the antibiotics. The
    # day-3 vancomycin start repeats the regimen the renal dose review already
    # set, so it is not placed and supersedes nothing (Issue #4339).
    "sepsis_weaned": (
        "US",
        dict(
            # not every such stay lives to be weaned off the vasopressor, so eight are run
            count=8,
            disease="sepsis",
            severity="severe",
            archetype="treatment_resistant",
            patient={"age": 70, "sex": "M"},
            complications={"acute_respiratory_distress_syndrome": 1},
        ),
        {"hemodynamics_stable", "archetype_switch", "renal_dose_change"},
    ),
    # a later order of the running ceftriaxone replaces it: superseded
    "pneumonia_superseded": (
        "US",
        dict(
            disease="bacterial_pneumonia",
            severity="severe",
            archetype="treatment_resistant",
            patient={"age": 60, "sex": "M"},
        ),
        {"superseded", "oral_intake_resumed"},
    ),
    "hai_clabsi": (
        "US",
        dict(
            disease="asthma_exacerbation",
            severity="severe",
            archetype="dip_then_recovery",
            patient={"age": 55, "sex": "M"},
            complications={"respiratory_failure": 1},
            hai={"hai_type": "clabsi", "onset_offset_days": 3, "organism_snomed": "3092008"},
        ),
        {"de_escalation", "oral_intake_resumed"},
    ),
    # nil by mouth through the maintenance fluid's last day: the stay admitted in the evening, whose fluid is
    # still running when it is intubated on day 1 (Issue #5345; not every stay is, so eight are run)
    "maintenance_fluid_day_limit": (
        "JP",
        dict(
            count=8,
            disease="asthma_exacerbation",
            severity="severe",
            archetype="treatment_resistant",
            patient={"age": 80, "sex": "M"},
            complications={"respiratory_failure": 1},
        ),
        {"maintenance_fluid_day_limit"},
    ),
}


@pytest.mark.parametrize("name", sorted(_STAYS))
def test_every_stopped_order_records_a_reason(name: str, stay_factory) -> None:
    country, fields, expected = _STAYS[name]
    result = stay_factory(country=country, **fields)
    records = result if isinstance(result, list) else [result]
    reasons: set[str] = set()
    for record in records:
        meds = [o for o in record.orders if o.order_type == OrderType.MEDICATION]
        stopped = [o for o in meds if o.status == OrderStatus.STOPPED and not is_stop_order_id(o)]
        assert [o.order_id for o in stopped if o.stop_reason not in STOP_REASONS] == []
        # a one-time dose ran its course: it is never stopped
        assert [o.order_id for o in stopped if o.single_dose] == []
        # an order that is not stopped records no stop reason (markers aside)
        assert [
            o.order_id for o in meds if o.status != OrderStatus.STOPPED and o.stop_reason and not is_stop_order_id(o)
        ] == []
        reasons |= {o.stop_reason for o in stopped}
    assert reasons, name
    assert expected <= reasons
