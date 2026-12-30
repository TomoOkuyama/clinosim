"""Issue #4352: a held home medication is exported as a MedicationStatement.

R4 ``medication-statement-status``: ``on-hold`` is "Actions implied by the
statement have been temporarily halted, but are expected to continue later."
An open hold is ``on-hold`` from the hold date with the reason in the output
language; a hold that ended is ``active`` again from the day the drug is taken
again. US is base R4 (US Core defines no MedicationStatement profile); JP
claims JP_MedicationStatement (JP Core 1.2.0).
"""

from __future__ import annotations

import pytest

from clinosim.modules.output.fhir_r4.builder import available_builders
from clinosim.modules.output.fhir_r4.lib.context import BundleContext
from clinosim.modules.output.fhir_r4.medications.held_statement import (
    HELD_MEDICATION_ID_PREFIX,
    _bb_held_medication_statements,
    _build_held_medication_statement,
)

pytestmark = pytest.mark.unit

_JP_CORE = "http://jpfhir.jp/fhir/core/StructureDefinition/JP_MedicationStatement"


def _hold(**kw: object) -> dict:
    hold: dict = {
        "medication": {"drug_name": "Apixaban", "route": "PO", "dose": "5mg PO BID", "frequency": "bid"},
        "hold_date": "2025-03-10",
        "encounter_id": "ENC-1",
        "reason": "hemorrhagic_stroke",
        "hold_end_date": None,
        "outcome": "",
        "reason_text": "",
        "reason_text_ja": "",
    }
    hold.update(kw)
    return hold


def test_open_hold_is_on_hold_with_reason_and_start() -> None:
    res = _build_held_medication_statement(_hold(), "POP-1", "US")
    assert res is not None
    assert res["resourceType"] == "MedicationStatement"
    assert res["id"].startswith(HELD_MEDICATION_ID_PREFIX)
    assert res["status"] == "on-hold"
    assert res["effectivePeriod"] == {"start": "2025-03-10"}
    assert res["statusReason"] == [{"text": "hemorrhagic stroke discharge protocol"}]
    assert res["context"]["reference"].startswith("Encounter/")
    assert "meta" not in res  # US Core has no MedicationStatement profile
    assert res["dosage"][0]["text"]


def test_jp_statement_is_japanese_and_claims_jp_core() -> None:
    res = _build_held_medication_statement(_hold(), "POP-1", "JP")
    assert res is not None
    assert res["meta"]["profile"] == [_JP_CORE]
    assert res["statusReason"] == [{"text": "出血性脳卒中の退院プロトコル"}]


def test_logged_reason_text_is_used_in_the_output_language() -> None:
    hold = _hold(reason="bleed", reason_text="intracranial bleed", reason_text_ja="頭蓋内出血")
    us = _build_held_medication_statement(hold, "POP-1", "US")
    jp = _build_held_medication_statement(hold, "POP-1", "JP")
    assert us is not None and jp is not None
    assert us["statusReason"] == [{"text": "intracranial bleed"}]
    assert jp["statusReason"] == [{"text": "頭蓋内出血"}]
    # a missing Japanese text falls back to English, never to the key
    jp2 = _build_held_medication_statement(_hold(reason="bleed", reason_text="intracranial bleed"), "POP-1", "JP")
    assert jp2 is not None and jp2["statusReason"] == [{"text": "intracranial bleed"}]


def test_resumed_hold_is_active_again_and_states_the_hold() -> None:
    res = _build_held_medication_statement(_hold(hold_end_date="2025-04-28", outcome="resumed"), "POP-1", "US")
    assert res is not None
    assert res["status"] == "active"
    assert res["effectivePeriod"] == {"start": "2025-04-28"}
    assert "statusReason" not in res
    assert "2025-03-10" in res["note"][0]["text"]


def test_snapshot_gates() -> None:
    assert _build_held_medication_statement(_hold(), "POP-1", "US", "2025-03-09") is None
    res = _build_held_medication_statement(_hold(hold_end_date="2025-04-28"), "POP-1", "US", "2025-04-01")
    assert res is not None and res["status"] == "on-hold"


def test_id_is_deterministic_per_encounter_and_drug() -> None:
    a = _build_held_medication_statement(_hold(), "POP-1", "US")
    b = _build_held_medication_statement(_hold(hold_end_date="2025-04-28"), "POP-1", "US")
    c = _build_held_medication_statement(_hold(encounter_id="ENC-2"), "POP-1", "US")
    assert a and b and c
    assert a["id"] == b["id"] != c["id"]


def test_hold_without_drug_gives_nothing() -> None:
    assert _build_held_medication_statement(_hold(medication={"drug_name": ""}), "POP-1", "US") is None


def _ctx(holds: list, encounter_id: str = "ENC-1") -> BundleContext:
    return BundleContext(
        record={"encounters": [{"encounter_id": encounter_id}]},
        country="US",
        roster_map={},
        hospital_config={},
        patient_data={"held_medications": holds},
        patient_id="POP-1",
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id=encounter_id,
        patient_sex="M",
    )


def test_bundle_builder_states_only_the_holds_of_its_own_stay() -> None:
    holds = [_hold(), _hold(encounter_id="ENC-2", medication={"drug_name": "Warfarin"})]
    out = _bb_held_medication_statements(_ctx(holds))
    assert len(out) == 1 and out[0]["status"] == "on-hold"
    assert _bb_held_medication_statements(_ctx([])) == []


def test_builder_is_registered() -> None:
    assert "_bb_held_medication_statements" in available_builders()
