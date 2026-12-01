"""A MedicationAdministration id follows its order and scheduled time, not its position (Issue #4390).

Adding, dropping or reordering another administration of the record (a hold
decided differently, a new order) must not rename the others.
"""

from __future__ import annotations

import re

import pytest

from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_medication_admins
from tests.unit.output.test_every_order_own_request_4070 import ENC, _ctx, _mar, _order

pytestmark = pytest.mark.unit

_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
_ORDERS = [
    _order("ORD-A", "2024-06-16T07:00:00", "2024-06-18T09:00:00", drug="A"),
    _order("ORD-B", "2024-06-16T07:00:00", "2024-06-18T09:00:00", drug="B"),
]


def _ids(mars: list[dict]) -> dict[tuple[str, str], list[str]]:
    """``(order_id, scheduled time)`` -> the ids exported for it, in export order."""
    out: dict[tuple[str, str], list[str]] = {}
    for m, r in zip(
        [m for m in mars if (m.get("drug_name") or "").strip()], _bb_medication_admins(_ctx(_ORDERS, mars))
    ):
        out.setdefault((m["order_id"], m["scheduled_datetime"]), []).append(r["id"])
    return out


def _mars() -> list[dict]:
    return [
        _mar("ORD-A", "2024-06-16T08:00:00", drug="A"),
        _mar("ORD-B", "2024-06-16T08:05:00", drug="B"),
        _mar("ORD-A", "2024-06-17T08:00:00", drug="A"),
        _mar("ORD-B", "2024-06-17T08:05:00", drug="B"),
    ]


def test_dropping_or_inserting_an_administration_keeps_the_other_ids() -> None:
    mars = _mars()
    full = _ids(mars)
    dropped = _ids(mars[1:])
    assert dropped and all(full[k] == v for k, v in dropped.items())
    extra = _mar("ORD-A", "2024-06-15T22:00:00", drug="A")
    inserted = _ids([extra, *mars])
    assert all(inserted[k] == v for k, v in full.items())


def test_reordering_the_administrations_keeps_their_ids() -> None:
    mars = _mars()
    assert _ids(mars) == _ids(list(reversed(mars)))


def test_twins_of_one_order_and_time_are_distinct_whatever_precedes_them() -> None:
    twin = _mar("ORD-A", "2024-06-16T08:00:00", drug="A")
    ids = _ids([twin, dict(twin)])[("ORD-A", "2024-06-16T08:00:00")]
    assert len(ids) == 2 and len(set(ids)) == 2
    earlier = _mar("ORD-B", "2024-06-15T08:00:00", drug="B")
    assert _ids([earlier, twin, dict(twin)])[("ORD-A", "2024-06-16T08:00:00")] == ids


def test_ids_are_unique_and_in_the_fhir_id_grammar() -> None:
    mars = _mars() + [_mar("ORD-A", "2024-06-16T08:00:00", drug="A")]
    out = _bb_medication_admins(_ctx(_ORDERS, mars))
    ids = [r["id"] for r in out]
    assert len(ids) == len(mars) == len(set(ids))
    assert all(_FHIR_ID.match(i) for i in ids)
    key = out[0]["identifier"][0]["value"]
    assert key == f"{ENC}-ORD-A-20240616T080000"
