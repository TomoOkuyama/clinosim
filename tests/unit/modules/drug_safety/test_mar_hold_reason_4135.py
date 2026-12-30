"""The MAR hold checks of ``generate_mar`` (Issue #4135).

A scheduled dose is held by checks in a fixed order; this file covers four of them: vasoactive
infusion, potassium, acute kidney injury, lactate (the sodium check has its own test, Issue
#5346). Each check that applies counts
``mar_hold.<kind>`` and the last one that applies gives the reason. The table
below states, per drug, which checks can apply to it (its catalog classes), and
covers every combination of the four hold sources being absent, present but not
applying at the dose, and applying; the MAR row of each drug must carry the
reason of the last applying check, and the counters must count each applying
check once per dose.
"""

from __future__ import annotations

import itertools
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

import clinosim
from clinosim import fired_counters
from clinosim.modules.drug_safety.hyperkalemia import PotassiumHold
from clinosim.modules.drug_safety.mar_holds import MarHoldFlags, MarHolds, mar_hold_flags, mar_hold_reason
from clinosim.modules.drug_safety.vasoactive_hold import (
    load_vasoactive_hold_rules,
    vasoactive_hold_reason,
    vasoactive_infusions,
)
from clinosim.modules.order.mar import generate_mar
from clinosim.modules.renal.aki_response import AkiCourse, LactateCourse, load_aki_response_rules
from clinosim.types.encounter import Order, OrderStatus, OrderType
from clinosim.types.patient import PatientProfile

pytestmark = pytest.mark.unit

_REPO_ROOT = Path(clinosim.__file__).resolve().parent.parent

_ADMIT = datetime(2026, 3, 1, 14, 0)
# The one dose of a once-daily order on stay day 1 (the 08:00 slot).
_DOSE = datetime(2026, 3, 2, 8, 0)

# Which checks can hold each drug (from its catalog classes): ``vasoactive``
# (antihypertensive, beta-blocker, diuretic, nitrate), ``potassium`` (held from
# the potassium result on), ``potassium_while_high`` (held while the latest
# potassium is high), ``aki``, ``lactate``.
_APPLIES: dict[str, frozenset[str]] = {
    "Lisinopril 10mg PO daily": frozenset({"vasoactive", "potassium", "aki"}),
    "Spironolactone 25mg PO daily": frozenset({"vasoactive", "potassium", "aki"}),
    "Metformin 500mg PO daily": frozenset({"aki", "lactate"}),
    "Digoxin 0.125mg PO daily": frozenset({"potassium_while_high"}),
    "Amlodipine 5mg PO daily": frozenset({"vasoactive"}),
    "Furosemide 40mg PO daily": frozenset({"vasoactive"}),
    "Ibuprofen 400mg PO daily": frozenset({"aki"}),
    "Acetaminophen 500mg PO daily": frozenset(),
}

# Each hold source: absent, present but not applying at the dose, applying.
_VASOACTIVE = {"none": None, "after": _DOSE + timedelta(hours=2), "running": _DOSE - timedelta(hours=2)}
_POTASSIUM = {
    "none": None,
    "after": PotassiumHold(hold_start=_DOSE + timedelta(hours=2), value=6.5),
    "high": PotassiumHold(hold_start=_DOSE - timedelta(hours=4), value=6.5),
    # Held from the result on; the latest potassium before the dose has fallen.
    "fallen": PotassiumHold(
        hold_start=_DOSE - timedelta(hours=10),
        value=6.5,
        history=((_DOSE - timedelta(hours=10), 6.5), (_DOSE - timedelta(hours=2), 5.0)),
    ),
}
_AKI = {
    "none": None,
    "inactive": AkiCourse(((_DOSE - timedelta(hours=4), 1.0, False),)),
    "active": AkiCourse(((_DOSE - timedelta(hours=4), 2.0, True),)),
}
_LACTATE = {
    "none": None,
    "low": LactateCourse(((_DOSE - timedelta(hours=4), 1.5),)),
    "high": LactateCourse(((_DOSE - timedelta(hours=4), 5.0),)),
}

_COMBOS = list(itertools.product(_VASOACTIVE, _POTASSIUM, _AKI, _LACTATE))


class _StubRoster:
    members: list = []

    def get_by_role(self, role: str, department: str | None = None) -> list:
        return []


def _order(order_id: str, drug: str, *, at: datetime = _ADMIT, route: str = "PO", **kw) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="ENC-4135",
        patient_id="POP-4135",
        order_type=OrderType.MEDICATION,
        display_name=drug,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        route=route,
        **kw,
    )


def _expected(drug: str, vaso: str, k: str, aki: str, lactate: str) -> tuple[str | None, dict[str, int]]:
    """The reason of the last applying check and the count of each applying check."""
    applies = _APPLIES[drug]
    reason: str | None = None
    counts: dict[str, int] = {}
    if vaso == "running" and "vasoactive" in applies:
        reason = load_vasoactive_hold_rules().reason
        counts["mar_hold.vasoactive"] = 1
    if ("potassium" in applies and k in ("high", "fallen")) or ("potassium_while_high" in applies and k == "high"):
        # A hold to discharge states its triggering value (Issue #4764).
        reason = "K 6.5 mmol/L"
        counts["mar_hold.potassium"] = 1
    if aki == "active" and "aki" in applies:
        reason = load_aki_response_rules().reason
        counts["mar_hold.aki"] = 1
    if lactate == "high" and "lactate" in applies:
        reason = load_aki_response_rules().lactate_hold.reason
        counts["mar_hold.lactate"] = 1
    return reason, counts


@pytest.mark.parametrize(("vaso", "k", "aki", "lactate"), _COMBOS)
def test_generate_mar_holds_with_the_last_applying_check(vaso: str, k: str, aki: str, lactate: str) -> None:
    orders = [_order(f"ORD-{i}", drug, frequency_per_day=1) for i, drug in enumerate(_APPLIES)]
    if _VASOACTIVE[vaso] is not None:
        orders.append(_order("ORD-NE", "Norepinephrine 0.1ug/kg/min IV drip", at=_VASOACTIVE[vaso], route="IV"))
    fired_counters.reset()
    mars = generate_mar(
        PatientProfile(patient_id="POP-4135"),
        orders,
        1,
        _ADMIT,
        roster=_StubRoster(),  # type: ignore[arg-type]
        rng=np.random.default_rng(0),
        potassium_hold=_POTASSIUM[k],
        aki=_AKI[aki],
        lactate=_LACTATE[lactate],
    )
    counts = {p: n for p, n in fired_counters.snapshot().items() if p.startswith("mar_hold.")}
    fired_counters.reset()
    expected_counts: dict[str, int] = {}
    for i, drug in enumerate(_APPLIES):
        rows = [m for m in mars if m.order_id == f"ORD-{i}"]
        assert [m.scheduled_datetime for m in rows] == [_DOSE], drug
        reason, drug_counts = _expected(drug, vaso, k, aki, lactate)
        assert rows[0].hold_reason == reason, drug
        if reason is None:
            assert rows[0].status in ("given", "refused"), drug
        else:
            assert rows[0].status == "held", drug
            assert rows[0].actual_datetime is None, drug
        for path, n in drug_counts.items():
            expected_counts[path] = expected_counts.get(path, 0) + n
    assert counts == expected_counts


def _holds(vaso: str, k: str, aki: str, lactate: str) -> MarHolds:
    infusions = ()
    if _VASOACTIVE[vaso] is not None:
        ne = _order("ORD-NE", "Norepinephrine 0.1ug/kg/min IV drip", at=_VASOACTIVE[vaso], route="IV")
        infusions = vasoactive_infusions([ne])
    return MarHolds(
        infusions=infusions,
        vasoactive_rule=vasoactive_hold_reason,
        potassium=_POTASSIUM[k],
        aki=_AKI[aki],
        lactate=_LACTATE[lactate],
    )


@pytest.mark.parametrize(("vaso", "k", "aki", "lactate"), _COMBOS)
def test_mar_hold_reason_is_the_last_applying_check(vaso: str, k: str, aki: str, lactate: str) -> None:
    holds = _holds(vaso, k, aki, lactate)
    for drug in _APPLIES:
        reason, counts = _expected(drug, vaso, k, aki, lactate)
        fired_counters.reset()
        assert mar_hold_reason(drug, _DOSE, holds) == reason, drug
        assert mar_hold_reason(drug, _DOSE, holds, mar_hold_flags(drug, holds)) == reason, drug
        assert fired_counters.snapshot() == {p: 2 * n for p, n in counts.items()}, drug
    fired_counters.reset()


def test_empty_holds_hold_nothing() -> None:
    for drug in _APPLIES:
        assert mar_hold_flags(drug, MarHolds()) == MarHoldFlags()
        assert mar_hold_reason(drug, _DOSE, MarHolds()) is None


def test_flags_are_those_of_the_drug_and_the_present_sources() -> None:
    holds = _holds("none", "high", "active", "high")
    for drug, applies in _APPLIES.items():
        assert mar_hold_flags(drug, holds) == MarHoldFlags(
            potassium="potassium" in applies,
            potassium_while_high="potassium_while_high" in applies,
            aki="aki" in applies,
            lactate="lactate" in applies,
        ), drug


def test_mar_holds_imports_without_the_simulator() -> None:
    probe = (
        f"import sys; sys.path.insert(0, {str(_REPO_ROOT)!r}); "
        "import clinosim.modules.drug_safety.mar_holds; "
        "leaked = sorted(m for m in sys.modules if m.startswith('clinosim.simulator')); "
        "assert not leaked, leaked"
    )
    subprocess.run([sys.executable, "-c", probe], check=True)
