"""The per-item checks of the discharge prescription (Issue #4189).

``build_discharge_rx`` passes every candidate item through the same checks:
allergy, renal hold, AKI hold, disease-protocol hold, class reconciliation
(drop the candidate or evict the listed item). Each check is a module-level
function over one draft state (``_DischargeDraft``) and names itself with a
fired counter when it removes or substitutes an item. These tests pin each
check's effect on the prescription, the hold log and its counter through
``build_discharge_rx``.
"""

from __future__ import annotations

import inspect
import types
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from clinosim import fired_counters
from clinosim.locale.i18n import t
from clinosim.modules.renal.renal_antibiotic_dose import RenalDoseContext
from clinosim.simulator import discharge_rx
from clinosim.simulator.discharge_rx import build_discharge_rx
from clinosim.types.allergy import Allergy
from clinosim.types.encounter import OrderResult

pytestmark = pytest.mark.unit

ASPIRIN_ALLERGEN = "387458008"
CHECK_COUNTERS = (
    "discharge.hold.renal",
    "discharge.hold.protocol",
    "discharge.hold.aki",
    "discharge.hold.allergy",
    "discharge.reconcile.dropped",
    "discharge.reconcile.evicted",
)


def _protocol(*drugs: str, holds: list[dict] | None = None) -> SimpleNamespace:
    entries = [{"drug_name": d, "dose": "1 tab", "route": "PO", "frequency": "daily"} for d in drugs]
    return SimpleNamespace(
        disease_id="t4189",
        drugs={"discharge_oral": {"us": entries}},
        medication_holds=holds or [],
    )


def _build(patient, protocol, **kw):
    """The prescription and the new check counters of one build."""
    fired_counters.reset()
    try:
        rx = build_discharge_rx(
            patient=patient,
            disease_id="t4189",
            protocol=protocol,
            prescriber_id="md",
            admission_datetime=datetime(2026, 3, 1, 9, 0),
            country_key="us",
            encounter_id="enc-4189",
            **kw,
            rng=np.random.default_rng(0),
        )
        counts = fired_counters.snapshot()
    finally:
        fired_counters.reset()
    return [it["drug_name"] for it in rx.items], {k: counts.get(k, 0) for k in CHECK_COUNTERS}


def _held(patient) -> list[tuple[str, str]]:
    return [(e.candidate_drug, e.active_conflict) for e in patient.safety_skip_log if e.event_type == "hold"]


def _only(name: str, n: int = 1) -> dict[str, int]:
    return {k: (n if k == name else 0) for k in CHECK_COUNTERS}


def test_renal_hold_removes_the_item(patient_factory) -> None:
    patient = patient_factory(current_meds=["Metformin"])
    # Issue #4548: a discharge creatinine of 6.0 mg/dL (eGFR below the label's 30).
    creatinine = OrderResult(result_datetime=datetime(2026, 3, 1, 10, 0), lab_name="Creatinine", value=6.0)
    names, counts = _build(patient, _protocol("Metformin", "Acetaminophen"), renal=RenalDoseContext([creatinine], "us"))
    assert names == ["Acetaminophen"]
    assert _held(patient) == [("Metformin", t("order_intent.renal_impairment", "en"))]
    # One hold is logged for the drug, reached twice: as the protocol's item and as the
    # home medication (Issue #4241); the counter, like the protocol and AKI ones, counts
    # each entry of the check and the queue keeps the drug once.
    assert counts == _only("discharge.hold.renal", 2)


def test_protocol_hold_removes_the_item(patient_factory) -> None:
    patient = patient_factory()
    holds = [{"drugs": ["Furosemide"], "applies_at_discharge": True}]
    names, counts = _build(patient, _protocol("Furosemide", "Acetaminophen", holds=holds), ordered_drugs=["Furosemide"])
    assert names == ["Acetaminophen"]
    assert [drug for drug, _ in _held(patient)] == ["Furosemide"]
    assert counts == _only("discharge.hold.protocol")


def test_a_hold_not_applying_at_discharge_keeps_the_item(patient_factory) -> None:
    patient = patient_factory()
    holds = [{"drugs": ["Furosemide"]}]
    names, counts = _build(patient, _protocol("Furosemide", holds=holds), ordered_drugs=["Furosemide"])
    assert names == ["Furosemide"]
    assert counts == _only("discharge.hold.protocol", 0)


def test_aki_hold_removes_the_item(patient_factory) -> None:
    patient = patient_factory(current_meds=["Lisinopril"])
    names, counts = _build(patient, _protocol("Acetaminophen"), aki_active=True)
    assert names == ["Acetaminophen"]
    assert [drug for drug, _ in _held(patient)] == ["Lisinopril"]
    assert counts == _only("discharge.hold.aki")


def test_allergy_substitutes_the_item(patient_factory) -> None:
    patient = patient_factory()
    patient.allergies = [Allergy(allergy_id="1", allergen_code=ASPIRIN_ALLERGEN, category="medication")]
    names, counts = _build(patient, _protocol("Ibuprofen"))
    assert names == ["Acetaminophen"]
    assert [(e.candidate_drug, e.substituted_with) for e in patient.safety_skip_log] == [("Ibuprofen", "Acetaminophen")]
    assert counts == _only("discharge.hold.allergy")


def test_reconciliation_drops_the_class_duplicate(patient_factory) -> None:
    patient = patient_factory(current_meds=["Candesartan"])
    names, counts = _build(patient, _protocol("Lisinopril"))
    assert names == ["Lisinopril"]
    assert [drug for drug, _ in _held(patient)] == ["Candesartan"]
    assert counts == _only("discharge.reconcile.dropped")


def test_reconciliation_evicts_the_listed_nsaid(patient_factory) -> None:
    patient = patient_factory(current_meds=["Celecoxib"])
    names, counts = _build(patient, _protocol("Celecoxib", "Enoxaparin"))
    assert names == ["Enoxaparin"]
    assert [drug for drug, _ in _held(patient)] == ["Celecoxib"]
    assert counts == _only("discharge.reconcile.evicted")


def test_the_checks_are_module_functions_over_one_draft() -> None:
    """The checks are not closures of ``build_discharge_rx``: each is a
    module-level function whose first parameter is the draft state."""
    nested = [
        c.co_name
        for c in build_discharge_rx.__code__.co_consts
        if isinstance(c, types.CodeType) and not c.co_name.startswith("<")
    ]
    assert nested == []
    fields = set(discharge_rx._DischargeDraft.__dataclass_fields__)
    assert {"items", "seen_dedup_keys", "pending_holds", "taken", "protocol_held"} <= fields
    for name in ("_record_hold", "_has_aki_hold", "_has_reconcile_conflict", "_has_allergy_conflict", "_append_item"):
        first = next(iter(inspect.signature(getattr(discharge_rx, name)).parameters))
        assert first == "state", name
