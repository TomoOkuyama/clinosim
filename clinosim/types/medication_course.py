"""The medication course of one drug within one encounter (Issue #4187).

A read view built from the encounter's orders by
``clinosim.modules.order.medication_course.medication_courses``; it is not
stored in CIF and generates nothing. It is not a ``TemporalStatePeriod``
(AD-71), which stays the pattern for person-level time-boxed episodes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from clinosim.types.encounter import Order

__all__ = ["MedicationCourse"]


@dataclass(frozen=True)
class MedicationCourse:
    """One uninterrupted course of a drug: its placed medication orders from
    the first one until the stop marker that ends them.

    Attributes:
        drug_id: the drug's identity key (``clinosim.codes.drugs.drug_key``:
            the catalog ``drug_id``, else the normalised name), the key two
            references share exactly when ``same_drug`` holds.
        orders: the course's orders in the order they were placed; the last
            is the order that gives the drug.
        start: ``ordered_datetime`` of the first order.
        stop: ``ordered_datetime`` of the stop marker that ended the course;
            ``None`` while the drug still runs.
    """

    drug_id: str
    orders: tuple[Order, ...]
    start: datetime
    stop: datetime | None = None

    @property
    def order_ids(self) -> tuple[str, ...]:
        """The ``order_id`` of each order of the course, in order placed."""
        return tuple(o.order_id for o in self.orders)
