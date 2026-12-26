"""Cuts the hospital-acquired infection outputs at the snapshot date. The general snapshot filter runs
before the device and infection enrichers, so what they append needs its own pass. It removes
events dated after the snapshot from the generated data.

Items dated after the snapshot date are dropped so that in-progress encounters stay consistent
(AD-32).

The pre-POST_ENCOUNTER snapshot filter runs before the device and hai
enrichers, so what they append needs its own pass at the snapshot date.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from clinosim.fired_counters import count
from clinosim.modules.hai.engine import hai_culture_order_id
from clinosim.next_change import report


def cut_at_snapshot(record: Any, snapshot_dt: datetime) -> None:
    """Cut the HAI outputs of ``record`` at ``snapshot_dt``, in place.

    - Drops the ``HAIEvent`` entries of ``record.extensions["hai"]`` whose
      ``onset_date`` is after the snapshot date (the patient has not acquired
      the infection as of the snapshot); an unparseable or empty onset date
      keeps the event.
    - Drops the culture order the enricher wrote for each dropped event
      (found by ``hai_culture_order_id``, the id the enricher builds).
    - Drops the microbiology results of ``record.microbiology`` reported
      after ``snapshot_dt`` (a result with no report time is kept). This part
      is not HAI-specific: it lives here only because it must re-run after
      POST_ENCOUNTER, to catch the HAI-appended cultures that the earlier
      microbiology filter could not see.

    Counts every removed event, order and culture as ``hai.snapshot.dropped``.
    """
    snapshot_date = snapshot_dt.date()
    patient_id = getattr(getattr(record, "patient", None), "patient_id", "")
    ext = record.extensions or {}
    ext_hai = ext.get("hai") or []
    if ext_hai:
        kept_hai = []
        dropped_order_ids: set[str] = set()
        for ev in ext_hai:
            onset_str = getattr(ev, "onset_date", None) or ""
            try:
                onset = date.fromisoformat(onset_str)
            except (TypeError, ValueError):
                kept_hai.append(ev)
                continue
            if onset > snapshot_date:
                report(patient_id, onset)
                dropped_order_ids.add(hai_culture_order_id(getattr(ev, "encounter_id", ""), getattr(ev, "hai_id", "")))
                continue
            kept_hai.append(ev)
        if len(kept_hai) != len(ext_hai):
            count("hai.snapshot.dropped", len(ext_hai) - len(kept_hai))
            ext["hai"] = kept_hai
        orders = getattr(record, "orders", None)
        if orders and dropped_order_ids:
            kept_orders = [o for o in orders if o.order_id not in dropped_order_ids]
            count("hai.snapshot.dropped", len(orders) - len(kept_orders))
            record.orders = kept_orders
    for m in record.microbiology:
        if m.reported_datetime is not None and m.reported_datetime > snapshot_dt:
            report(patient_id, m.reported_datetime)
    if record.microbiology:
        kept_micro = [
            m for m in record.microbiology if m.reported_datetime is None or m.reported_datetime <= snapshot_dt
        ]
        count("hai.snapshot.dropped", len(record.microbiology) - len(kept_micro))
        record.microbiology = kept_micro
