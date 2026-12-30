"""Decides when inside an outpatient visit an order is placed, as a fraction of the visit's length, so the orders of a
visit are in a plausible time order.

Background: see Issue #3918 for the discussion behind this module."""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from clinosim.datafiles import load_data_yaml
from clinosim.simulator._parameters import load_outpatient_visit

__all__ = ["OutpatientOrderTiming", "outpatient_order_time", "load_outpatient_order_timing"]


class OutpatientOrderTiming(BaseModel):
    """Schema of ``reference_data/outpatient_order_timing.yaml``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_fraction_of_visit: float = Field(gt=0, lt=1)


@cache
def load_outpatient_order_timing() -> OutpatientOrderTiming:
    """The validated outpatient order-timing rules."""
    return OutpatientOrderTiming.model_validate(
        load_data_yaml(Path(__file__).resolve().parent / "reference_data" / "outpatient_order_timing.yaml")
    )


def outpatient_order_time(visit_start: datetime, visit_end: datetime | None) -> datetime:
    """The time an order of an outpatient visit is placed.

    The smaller of the fixed offset after the visit start and the configured
    fraction of the visit length; the fixed offset when the visit has no
    known end.
    """
    offset = timedelta(minutes=load_outpatient_visit().lab_order_offset_minutes)
    if not isinstance(visit_end, datetime) or visit_end <= visit_start:
        return visit_start + offset
    capped = (visit_end - visit_start) * load_outpatient_order_timing().max_fraction_of_visit
    return (visit_start + min(offset, capped)).replace(microsecond=0)
