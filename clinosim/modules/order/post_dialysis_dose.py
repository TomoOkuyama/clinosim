"""Charts the supplemental dose given after each hemodialysis session for renally dosed antibiotics
whose label states one (US piperacillin/tazobactam 0.75 g, US aztreonam one-eighth of the initial
dose). It adds these administrations to generated dialysis patients' stays and draws no random
number.

A renally dosed antibiotic of a patient on maintenance dialysis takes the
label's hemodialysis row (``renal.renal_antibiotic_dose``); two labels state a
dose after each hemodialysis session in addition to the regimen (US
piperacillin/tazobactam 0.75 g, US aztreonam one-eighth of the initial dose).
The band records that dose on the order (``Order.hemodialysis_supplemental_dose_mg``);
this step charts it as an administration at the end of each session of the
stay, for every running order that carries it. No random draw: the staff
member comes from the caller.

See Issue #4657.
"""

from __future__ import annotations

from datetime import datetime

from clinosim.fired_counters import count
from clinosim.modules.order.mar import earliest_dose_time
from clinosim.modules.order.mar_schedule import start_day
from clinosim.modules.order.route import determine_route
from clinosim.modules.order.stop_marker import is_stop_marker
from clinosim.types.encounter import MedicationAdministration, Order, OrderStatus, OrderType

__all__ = ["supplemental_dose_text", "post_dialysis_administrations"]

_MG_PER_G = 1000.0


def supplemental_dose_text(order: Order, dose_mg: float) -> str:
    """``dose_mg`` in the unit the order is written in (g or mg), in the form
    of the MAR's dose text (``0.75g``)."""
    if str(order.dose_unit).lower() == "g":
        return f"{dose_mg / _MG_PER_G:g}g"
    return f"{dose_mg:g}mg"


def _is_running_at(
    order: Order, session_end: datetime, admission_datetime: datetime, dose_floor: datetime | None
) -> bool:
    """Whether the order is a placed medication order that has started by the
    end of the session and is still within its stated course or lead-in."""
    if order.order_type != OrderType.MEDICATION or order.status != OrderStatus.PLACED or is_stop_marker(order):
        return False
    if earliest_dose_time(order, admission_datetime, dose_floor) > session_end:
        return False
    if order.administration_end is not None:
        return session_end < order.administration_end
    if order.duration_days:
        order_day = max(
            0, (earliest_dose_time(order, admission_datetime, dose_floor).date() - admission_datetime.date()).days
        )
        day = (session_end.date() - admission_datetime.date()).days
        return day - max(order_day, start_day(order, admission_datetime)) < order.duration_days
    return True


def post_dialysis_administrations(
    orders: list[Order],
    session_end: datetime,
    admission_datetime: datetime,
    *,
    nurse_id: str,
    dose_floor: datetime | None = None,
) -> list[MedicationAdministration]:
    """The supplemental administrations after a hemodialysis session that ended
    at ``session_end``: one per running medication order that carries a
    supplemental dose, given at the end of the session."""
    doses: list[MedicationAdministration] = []
    for order in orders:
        dose_mg = order.hemodialysis_supplemental_dose_mg
        if dose_mg is None or not _is_running_at(order, session_end, admission_datetime, dose_floor):
            continue
        count("order.post_dialysis_dose.charted")
        doses.append(
            MedicationAdministration(
                order_id=order.order_id,
                drug_name=order.display_name,
                drug_id=order.drug_id,
                scheduled_datetime=session_end,
                actual_datetime=session_end,
                status="given",
                dose=supplemental_dose_text(order, dose_mg),
                route=order.route or determine_route(order.display_name, order.clinical_intent, order.drug_id),
                administered_by=nurse_id,
            )
        )
    return doses
