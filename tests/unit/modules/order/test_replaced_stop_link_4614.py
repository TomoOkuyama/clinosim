"""Issue #4614: ``Order.prior_order_id`` is the one "this order replaces that order" link.

Every key of ``STOP_REASONS`` has a class in ``reference_data/stop_reasons.yaml``:
``replaced`` (a successor names the stopped order in ``prior_order_id``, whatever
the drug) or ``ended``. An unclassified or unknown key fails at load. A class
switch, the subcutaneous insulin after the ketoacidosis infusion and the
therapeutic anticoagulant after the prophylaxis name the order they replace;
a same-drug link of the order wins over the link to another drug's order.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from clinosim.modules.metabolic.ketoacidosis_resolution import stop_ketoacidosis_infusions
from clinosim.modules.order import stop_marker as sm
from clinosim.modules.order.supersede import supersede_orders
from clinosim.types.encounter import Order, OrderStatus, OrderType
from tests.invariants.cif import RecordView
from tests.invariants.rules import replaced_stop_named_by_successor as invariant

pytestmark = pytest.mark.unit

AT = datetime(2025, 3, 1, 9, 0)


def _order(order_id: str, drug_id: str, *, at: datetime = AT, **kw) -> Order:
    return Order(
        order_id=order_id,
        encounter_id="E1",
        patient_id="P1",
        order_type=OrderType.MEDICATION,
        display_name=drug_id,
        drug_id=drug_id,
        ordered_datetime=at,
        status=OrderStatus.PLACED,
        **kw,
    )


def test_every_stop_reason_has_a_class_and_the_replaced_ones_are_the_hand_overs() -> None:
    assert {sm.stop_reason_class(k) for k in sm.STOP_REASONS} == {"replaced", "ended"}
    assert sm.REPLACED_STOP_REASONS == {
        "superseded",
        "subcutaneous_insulin_transition",
        "renal_dose_change",
        "therapeutic_anticoagulation",
    }
    assert sm.stop_reason_class("oral_intake_resumed") == "ended"
    with pytest.raises(ValueError):
        sm.stop_reason_class("no_such_reason")


def test_a_reason_without_a_class_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    classes = {k: sm.stop_reason_class(k) for k in sm.STOP_REASONS}
    del classes["superseded"]
    monkeypatch.setattr(sm, "load_data_yaml", lambda path: {"classes": classes})
    with pytest.raises(ValueError, match="unclassified.*superseded"):
        sm._load_stop_reason_classes()


def test_a_class_for_an_undefined_reason_or_an_unknown_class_fails_at_load(monkeypatch: pytest.MonkeyPatch) -> None:
    classes = {k: sm.stop_reason_class(k) for k in sm.STOP_REASONS}
    monkeypatch.setattr(sm, "load_data_yaml", lambda path: {"classes": {**classes, "invented": "ended"}})
    with pytest.raises(ValueError, match="not defined.*invented"):
        sm._load_stop_reason_classes()
    monkeypatch.setattr(sm, "load_data_yaml", lambda path: {"classes": {**classes, "superseded": "kept"}})
    with pytest.raises(ValueError):
        sm._load_stop_reason_classes()


def test_the_data_file_classifies_exactly_the_keys_of_the_module() -> None:
    import yaml

    path = Path(sm.__file__).parent / "reference_data" / "stop_reasons.yaml"
    assert set(yaml.safe_load(path.read_text(encoding="utf-8"))["classes"]) == set(sm.STOP_REASONS)


def test_a_class_switch_names_the_order_it_replaces() -> None:
    old = _order("O-old", "ceftriaxone")
    new = _order("O-new", "meropenem", at=AT + timedelta(days=1))
    supersede_orders([old, new], [])
    assert old.stop_reason == "superseded" and new.prior_order_id == "O-old"


def test_a_same_drug_link_wins_over_the_link_to_another_drug() -> None:
    other = _order("O-other", "ceftriaxone")
    same = _order("O-same", "meropenem", at=AT + timedelta(hours=1))
    new = _order("O-new", "meropenem", at=AT + timedelta(days=1))
    supersede_orders([other, same, new], [])
    assert new.prior_order_id == "O-same"
    # the first meropenem replaced the ceftriaxone and names it, so that stop stays a named replaced stop
    assert same.prior_order_id == "O-other" and other.stop_reason == "superseded"


def test_an_order_with_its_own_prior_keeps_it_and_the_order_it_also_replaced_is_not_a_replaced_stop() -> None:
    other = _order("O-other", "ceftriaxone")
    new = _order("O-new", "meropenem", at=AT + timedelta(days=1), prior_order_id="O-loading")
    supersede_orders([other, new], [])
    assert new.prior_order_id == "O-loading"
    # Nothing names the ceftriaxone: it records that it was replaced together with another order.
    assert other.stop_reason == "superseded_with_another"
    assert sm.stop_reason_class(other.stop_reason) == "ended"


def test_the_subcutaneous_basal_replaces_the_insulin_infusion_only() -> None:
    insulin = _order("O-ins", "insulin_regular_human", route="IV")
    saline = _order("O-ns", "normal_saline", route="IV")
    basal = _order("O-sc", "insulin_glargine", route="SC")
    stop_ketoacidosis_infusions([insulin, saline, basal], AT + timedelta(days=2), basal)
    assert basal.prior_order_id == "O-ins"
    assert insulin.stop_reason == "subcutaneous_insulin_transition"
    assert saline.stop_reason == "ketoacidosis_resolved"


def test_without_a_basal_order_every_infusion_ends_because_the_ketoacidosis_resolved() -> None:
    insulin = _order("O-ins", "insulin_regular_human", route="IV")
    stop_ketoacidosis_infusions([insulin], AT + timedelta(days=2), None)
    assert insulin.stop_reason == "ketoacidosis_resolved"


def _view(*orders: dict) -> RecordView:
    return RecordView.of({"orders": list(orders), "encounters": [{"encounter_id": "E1"}]}, None, {})


def _o(order_id: str, **kw) -> dict:
    return {"order_id": order_id, "order_type": "medication", "encounter_id": "E1", **kw}


def test_the_invariant_flags_a_replaced_stop_no_order_names_and_passes_a_named_one() -> None:
    stopped = _o("A", status="stopped", stop_reason="superseded")
    assert [v.item for v in invariant.violations(_view(stopped))] == ["order A (superseded)"]
    assert list(invariant.violations(_view(stopped, _o("B", prior_order_id="A")))) == []


def test_the_invariant_flags_an_order_named_twice_and_ignores_an_ended_stop() -> None:
    stopped = _o("A", status="stopped", stop_reason="therapeutic_anticoagulation")
    twice = _view(stopped, _o("B", prior_order_id="A"), _o("C", prior_order_id="A"))
    assert len(list(invariant.violations(twice))) == 1
    ended = _o("D", status="stopped", stop_reason="oral_intake_resumed")
    assert list(invariant.violations(_view(ended))) == []
