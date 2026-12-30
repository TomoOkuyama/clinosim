"""Data types for the medication course of one drug within one encounter (when it started and stopped, how it was
given) and for the list of medications in effect on a stay day.

They are read views built from the encounter's orders; they are not stored in the CIF.

A read view built from the encounter's orders by
``clinosim.modules.order.medication_course.medication_courses``; it is not
stored in CIF and generates nothing. It is not a ``TemporalStatePeriod``
(AD-71), which stays the pattern for person-level time-boxed episodes.

``MedicationsInEffect`` is the in-effect medication list of a stay day and the
drugs of it in their washout after a stop (Issue #4280).

Background: see Issue #4187 for the discussion behind this module.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from clinosim.types.encounter import Order

__all__ = ["MedicationCourse", "MedicationsInEffect"]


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
    stop_datetime: datetime | None = None

    @property
    def order_ids(self) -> tuple[str, ...]:
        """The ``order_id`` of each order of the course, in order placed."""
        return tuple(o.order_id for o in self.orders)


class MedicationsInEffect(list[Any]):
    """The medications acting on lab values on a day of a stay, as
    ``clinosim.modules.observation.engine.medications_in_effect`` returns them
    (home medications, orders or drug ids), and which of their drugs are in
    their washout after a stop (Issue #4280).

    Attributes:
        in_washout: catalog drug ids of the drugs that still act on lab values
            but are no longer given (from the day after their stop day until
            their washout is over); they set no therapeutic range
            (``observation.engine.medications_being_given``).
    """

    def __init__(self, medications: Iterable[Any] = (), *, in_washout: Iterable[str] = ()) -> None:
        super().__init__(medications)
        self.in_washout: tuple[str, ...] = tuple(in_washout)
