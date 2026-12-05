"""Issue #4571: an ED visit gives one dose of a drug, not the same drug twice.

The JP low back pain order set gives acetaminophen 1000 mg IV (the JP
substitute for ketorolac, which is not marketed in Japan) and, as a separate
item, acetaminophen 1000 mg by mouth. Both were placed and given as one-time
doses in the same visit, 2000 mg within minutes; the acetaminophen labels give
a single dose of at most 1000 mg with at least 4 hours between doses. A
treatment item of a drug the visit already ordered is not placed: the earlier
order (the IV substitution, listed first) is given and states in a note that no
second order of the drug was written. The order time of the dropped item is
still drawn, so the other orders of the visit keep their times.
"""

from __future__ import annotations

import copy
from datetime import datetime

import pytest

from clinosim import determinism, fired_counters
from clinosim.codes.drugs import same_drug
from clinosim.modules.encounter import protocol as encounter_protocol
from clinosim.modules.encounter.protocol import load_encounter_condition
from clinosim.modules.staff.engine import generate_roster
from clinosim.simulator import emergency
from clinosim.types.encounter import Encounter, OrderType

pytestmark = pytest.mark.unit

_VISIT = datetime(2026, 3, 2, 10, 0)


def _every_item(condition: str, *, rename: dict[str, str] | None = None) -> dict:
    """The condition's order set with every treatment item drawn (probability 1)."""
    cond = copy.deepcopy(load_encounter_condition(condition))
    for tx in cond["treatment"]:
        tx["probability"] = 1.0
        for old, new in (rename or {}).items():
            if tx.get("name") == old and tx.get("route") == "PO":
                tx["name"] = new
    return cond


def _treatment(patient, country: str, protocol: dict) -> list:
    encounter = Encounter(encounter_id="ENC-4571", patient_id=patient.patient_id, admission_datetime=_VISIT)
    return emergency._ed_treatment_orders(
        patient, protocol, _VISIT, encounter, country, "low_back_pain", ["M54.5"], determinism.default_rng(11)
    )


def _medications(orders: list) -> list:
    return [o for o in orders if o.order_type == OrderType.MEDICATION]


def test_jp_low_back_pain_gives_the_iv_acetaminophen_and_no_oral_second_dose(patient_factory) -> None:
    fired_counters.reset()
    orders = _treatment(patient_factory(age=40), "JP", _every_item("low_back_pain"))
    acetaminophen = [o for o in _medications(orders) if same_drug(o.display_name, "acetaminophen")]
    assert len(acetaminophen) == 1, [(o.display_name, o.route) for o in acetaminophen]
    (kept,) = acetaminophen
    assert kept.route == "IV"
    assert kept.order_id.endswith("-ED-T0")  # the ketorolac item, substituted in Japan
    assert [n["text"] for n in kept.notes] == [
        "本受診でのアセトアミノフェン 1000mg は 1 回のみとし、同じ薬剤の 2 つ目のオーダーは出さない"
    ]
    assert fired_counters.snapshot().get("ed.treatment.same_drug_not_placed") == 1
    # The other drugs of the order set are still placed.
    assert {o.order_id.rsplit("-", 1)[-1] for o in orders} == {"T0", "T1", "T2", "T4"}


def test_the_dropped_item_keeps_the_other_orders_times(patient_factory) -> None:
    """The dropped item's order time is drawn as before: the orders after it are
    placed at the times they get when that item is a different drug."""
    dropped = {
        o.order_id: o.ordered_datetime for o in _treatment(patient_factory(age=40), "JP", _every_item("low_back_pain"))
    }
    placed = {
        o.order_id: o.ordered_datetime
        for o in _treatment(
            patient_factory(age=40),
            "JP",
            _every_item("low_back_pain", rename={"Acetaminophen 1000mg": "Ondansetron 4mg"}),
        )
    }
    assert "ORD-ENC-4571-ED-T3" in placed and "ORD-ENC-4571-ED-T3" not in dropped
    placed.pop("ORD-ENC-4571-ED-T3")
    assert dropped == placed


def test_us_low_back_pain_keeps_ketorolac_and_the_oral_acetaminophen(patient_factory) -> None:
    """Different drugs are not reconciled: the US ketorolac and acetaminophen are both placed."""
    meds = _medications(_treatment(patient_factory(age=40), "US", _every_item("low_back_pain")))
    names = [o.display_name for o in meds]
    assert any(same_drug(n, "ketorolac") for n in names)
    assert sum(same_drug(n, "acetaminophen") for n in names) == 1
    assert all(not o.notes for o in meds)


def test_jp_low_back_pain_visit_charts_one_acetaminophen_dose(monkeypatch, patient_factory) -> None:
    protocol = _every_item("low_back_pain")
    monkeypatch.setattr(encounter_protocol, "load_encounter_condition", lambda name: protocol)
    record = emergency._simulate_ed_visit(
        patient_factory(age=40),
        {"name": "low_back_pain"},
        _VISIT,
        generate_roster("medium", "JP", determinism.default_rng(7)),
        determinism.default_rng(11),
        country="JP",
        force_severity="moderate",
    )
    doses = [m for m in record.medication_administrations if same_drug(m.drug_name, "acetaminophen")]
    assert len(doses) == 1
    assert doses[0].route == "IV"


def test_the_note_is_in_english_outside_japan(patient_factory) -> None:
    """The order set of a US visit with the same drug twice states the note in English."""
    protocol = _every_item("low_back_pain")
    protocol["treatment"].append({"name": "Acetaminophen 650mg", "probability": 1.0, "route": "PO"})
    meds = _medications(_treatment(patient_factory(age=40), "US", protocol))
    (kept,) = [o for o in meds if same_drug(o.display_name, "acetaminophen")]
    assert [n["text"] for n in kept.notes] == [
        "One dose of Acetaminophen 1000mg in this visit; no second order of the drug written"
    ]
