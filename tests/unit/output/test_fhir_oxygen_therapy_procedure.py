"""Unit tests for `procedures/oxygen_therapy.py` — oxygen-therapy session
Procedure emission with performedPeriod, SNOMED coding, and no bodySite
placeholder.

Report P1-8: oxygen therapy is a session, not a point in time; the
generic `_bb_procedures` order-derived path emits only performedDateTime
and stuffs the SpO2 target into code.text with a "処置部位不明" bodySite
placeholder. This builder replaces that shape with:

- SNOMED CT 57485005 coding on Procedure.code
- performedPeriod derived from on-supplemental-oxygen vitals
- SpO2 target in note[], not code.text
- usedCode carrying the delivery device SNOMED (e.g. nasal cannula)
- no bodySite (concept is irrelevant for oxygen therapy)
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.procedures.oxygen_therapy import (
    _bb_oxygen_therapy,
    is_oxygen_order,
)

pytestmark = pytest.mark.unit


def _ctx(record: dict, country: str = "JP", patient_id: str = "POP-TEST"):
    return SimpleNamespace(
        record=record,
        country=country,
        patient_id=patient_id,
        roster_map={},
        hospital_config={},
        patient_data={},
        is_readmission=False,
        prior_encounter_id=None,
        primary_dx_code="",
        admit_dx_code="",
        admit_dx_system="",
        primary_enc_id="",
        patient_sex="M",
    )


def _record_with_o2_session(
    encounter_id: str = "ENC-1",
    order_id: str = "ORD-ENC-1-ADM-S00",
    encounter_discharge: str = "2025-06-30T20:00:00",
    device: str = "nasal_cannula",
    display_name: str = "O2: Nasal cannula SpO2 >= 94%",
    on_o2_vital_count: int = 3,
    ordered_by: str = "DR-IM-001",
) -> dict:
    """Build a minimal CIF record with a single O2 order + N on-O2 vitals."""
    vital_timestamps = [
        "2025-06-21T18:22:00",
        "2025-06-25T12:00:00",
        "2025-06-30T20:00:00",
    ][:on_o2_vital_count]
    return {
        "encounters": [
            {"encounter_id": encounter_id, "discharge_datetime": encounter_discharge},
        ],
        "orders": [
            {
                "order_id": order_id,
                "encounter_id": encounter_id,
                "order_type": "procedure",
                "display_name": display_name,
                "ordered_datetime": "2025-06-21T18:26:00",
                "ordered_by": ordered_by,
            }
        ],
        "vital_signs": [
            {
                "encounter_id": encounter_id,
                "recorded_datetime": ts,
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": device,
            }
            for ts in vital_timestamps
        ],
    }


def test_is_oxygen_order_matches_display_prefix():
    assert is_oxygen_order({"display_name": "O2: Nasal cannula SpO2 >= 94%"})
    assert is_oxygen_order({"display_name": "O2 Nasal cannula"})
    assert not is_oxygen_order({"display_name": "Nebulizer treatment"})
    assert not is_oxygen_order({"display_name": ""})


def test_procedure_has_performed_period_from_vitals():
    """Session period spans the first + last on-O2 vital timestamps."""
    ctx = _ctx(_record_with_o2_session(on_o2_vital_count=3))
    resources = _bb_oxygen_therapy(ctx)
    assert len(resources) == 1
    p = resources[0]
    assert p["resourceType"] == "Procedure"
    assert "performedPeriod" in p
    # first vital was 2025-06-21T18:22; order was 18:26 → session picks earlier one
    assert p["performedPeriod"]["start"].startswith("2025-06-21T18:22:00")
    # Last on-O2 vital equals the last recorded vital → session end = encounter discharge
    assert p["performedPeriod"]["end"].startswith("2025-06-30T20:00:00")


def test_procedure_carries_snomed_oxygen_therapy_coding():
    ctx = _ctx(_record_with_o2_session())
    p = _bb_oxygen_therapy(ctx)[0]
    coding = p["code"]["coding"][0]
    assert coding["system"] == "http://snomed.info/sct"
    assert coding["code"] == "57485005"
    assert coding["display"], "display should be resolved via code_lookup"


def test_procedure_code_text_is_clean_no_target_or_device():
    """code.text must be the clean localised label — no "SpO2 >= 94%" and
    no "Nasal cannula" contamination (moved to note[] and usedCode[])."""
    ctx = _ctx(_record_with_o2_session())
    p = _bb_oxygen_therapy(ctx)[0]
    assert p["code"]["text"] == "酸素投与"
    assert "SpO2" not in p["code"]["text"]
    assert "Nasal" not in p["code"]["text"]
    assert "cannula" not in p["code"]["text"]


def test_procedure_no_body_site():
    """bodySite is not emitted — oxygen therapy has no anatomical concept
    and the "処置部位不明" placeholder is misleading."""
    ctx = _ctx(_record_with_o2_session())
    p = _bb_oxygen_therapy(ctx)[0]
    assert "bodySite" not in p


def test_procedure_note_carries_spo2_target():
    ctx = _ctx(_record_with_o2_session(display_name="O2: Nasal cannula SpO2 >= 94%"))
    p = _bb_oxygen_therapy(ctx)[0]
    notes = p.get("note", [])
    assert len(notes) == 1
    assert "SpO2 >= 94%" in notes[0]["text"]
    assert "投与目標" in notes[0]["text"]  # JP text


def test_procedure_usedcode_carries_device_snomed():
    ctx = _ctx(_record_with_o2_session(device="nasal_cannula"))
    p = _bb_oxygen_therapy(ctx)[0]
    used = p.get("usedCode", [])
    assert len(used) == 1
    coding = used[0]["coding"][0]
    assert coding["system"] == "http://snomed.info/sct"
    assert coding["code"] == "336623009"  # nasal cannula
    # Dual slot (Issue #2375): English SNOMED display, Japanese text.
    assert coding["display"] == "Oxygen nasal cannula"
    assert used[0]["text"] == "鼻カニューラ"


def test_ventilator_maps_to_ventilator_snomed():
    ctx = _ctx(_record_with_o2_session(device="ventilator"))
    p = _bb_oxygen_therapy(ctx)[0]
    coding = p["usedCode"][0]["coding"][0]
    assert coding["code"] == "706172005"  # Ventilator (26412008 is an endotracheal tube)


def test_no_emission_when_no_on_o2_vitals():
    """Order exists but the patient never went on O2 per vitals → skip."""
    record = _record_with_o2_session()
    for v in record["vital_signs"]:
        v["on_supplemental_oxygen"] = False
    ctx = _ctx(record)
    resources = _bb_oxygen_therapy(ctx)
    assert resources == []


def test_procedure_emitted_from_vitals_only_when_no_o2_order():
    """Session 88j coverage fix: encounters with on-O2 vitals but no explicit
    O2 Order still emit a Procedure derived from vitals alone. This closes
    the ~34% coverage gap where non-respiratory disease patients (stroke,
    DKA, pyelonephritis, …) receive supplemental O2 via SpO2-driven vitals
    but the disease-YAML supportive_care never placed an O2 Order."""
    record = _record_with_o2_session()
    record["orders"] = []
    record["encounters"][0]["attending_physician_id"] = "DR-IM-777"
    ctx = _ctx(record)
    resources = _bb_oxygen_therapy(ctx)
    assert len(resources) == 1
    p = resources[0]
    # Start = first on-O2 vital (no order to compare against)
    assert p["performedPeriod"]["start"].startswith("2025-06-21T18:22:00")
    # SNOMED coding still present
    assert p["code"]["coding"][0]["code"] == "57485005"
    # No SpO2 target note (no Order carried one)
    assert "note" not in p
    # Performer falls back to encounter attending
    assert p["performer"] == [{"actor": {"reference": "Practitioner/DR-IM-777"}}]
    # Post-Issue-#854: Procedure.id is opaque (`proc-<12hex>`). The
    # pre-#854 structural key `proc-o2-ENC-1` is preserved on
    # identifier[] under the PROCEDURE_KEY_SYSTEM URI so consumers can
    # still recover the encounter-derivation fact.
    from clinosim.modules.output.fhir_r4.procedures.procedures import (
        PROCEDURE_KEY_SYSTEM,
        _resolve_procedure_id,
    )

    assert p["id"] == _resolve_procedure_id("proc-o2-ENC-1")
    assert any(i.get("system") == PROCEDURE_KEY_SYSTEM and i.get("value") == "proc-o2-ENC-1" for i in p["identifier"])
    # Device still emitted from vitals
    assert p["usedCode"][0]["coding"][0]["code"] == "336623009"


def test_no_emission_when_no_on_o2_vitals_and_no_order():
    """Neither Order nor on-O2 vitals → nothing to emit."""
    record = _record_with_o2_session()
    record["orders"] = []
    for v in record["vital_signs"]:
        v["on_supplemental_oxygen"] = False
    ctx = _ctx(record)
    assert _bb_oxygen_therapy(ctx) == []


def test_vitals_only_omits_performer_when_no_attending():
    """Vitals-only path with no attending_physician_id on the encounter →
    Procedure emitted without a performer element (not a fabricated one)."""
    record = _record_with_o2_session()
    record["orders"] = []
    # encounter has no attending_physician_id set
    ctx = _ctx(record)
    p = _bb_oxygen_therapy(ctx)[0]
    assert "performer" not in p


def test_multiple_orders_per_encounter_deduplicated():
    """If two O2 Orders exist on the same encounter (theoretical titration
    scenario), only one Procedure is emitted with the earliest ordered_dt."""
    record = _record_with_o2_session()
    record["orders"].append(
        {
            "order_id": "ORD-ENC-1-ADM-S01",
            "encounter_id": "ENC-1",
            "order_type": "procedure",
            "display_name": "O2: Simple mask SpO2 >= 92%",
            "ordered_datetime": "2025-06-25T09:00:00",
            "ordered_by": "DR-IM-002",
        }
    )
    ctx = _ctx(record)
    resources = _bb_oxygen_therapy(ctx)
    assert len(resources) == 1
    # earliest Order's ordered_by wins for performer attribution
    assert resources[0]["performer"] == [{"actor": {"reference": "Practitioner/DR-IM-001"}}]


def test_procedure_encounter_reference_and_reason():
    # Issue #854 Bucket B (PR-condition): Condition.id is opaque, derive
    # expected reference via the shared resolver.
    from clinosim.modules.output.fhir_r4.conditions.primary_ref import encounter_primary_condition_id

    ctx = _ctx(_record_with_o2_session(encounter_id="ENC-XYZ"))
    p = _bb_oxygen_therapy(ctx)[0]
    assert p["encounter"] == {"reference": f"Encounter/{resolve_encounter_id('ENC-XYZ')}"}
    assert p["reasonReference"] == [{"reference": f"Condition/{encounter_primary_condition_id('POP-TEST', 'ENC-XYZ')}"}]


def test_procedure_performer_from_order_ordered_by():
    ctx = _ctx(_record_with_o2_session(ordered_by="DR-ATTND-42"))
    p = _bb_oxygen_therapy(ctx)[0]
    assert p["performer"] == [{"actor": {"reference": "Practitioner/DR-ATTND-42"}}]


def test_us_locale_english_text():
    ctx = _ctx(_record_with_o2_session(display_name="O2: Nasal cannula SpO2 >= 94%"), country="US")
    p = _bb_oxygen_therapy(ctx)[0]
    assert p["code"]["text"] == "Oxygen therapy"
    assert p["note"][0]["text"].startswith("Target:")
    assert p["usedCode"][0]["coding"][0]["display"] == "Oxygen nasal cannula"
    assert p["usedCode"][0]["text"] == "nasal cannula"


def test_jp_profile_present_on_jp_output():
    ctx = _ctx(_record_with_o2_session(), country="JP")
    p = _bb_oxygen_therapy(ctx)[0]
    assert "http://jpfhir.jp/fhir/core/StructureDefinition/JP_Procedure" in p["meta"]["profile"]


def test_session_end_uses_last_on_o2_when_patient_weaned_before_discharge():
    """If the last on-O2 vital is not the last recorded vital, the session
    end is the last on-O2 timestamp (patient was weaned before discharge)."""
    record = {
        "encounters": [{"encounter_id": "ENC-1", "discharge_datetime": "2025-06-30T20:00:00"}],
        "orders": [
            {
                "order_id": "ORD-1",
                "encounter_id": "ENC-1",
                "order_type": "procedure",
                "display_name": "O2: Nasal cannula",
                "ordered_datetime": "2025-06-21T18:00:00",
            }
        ],
        "vital_signs": [
            {
                "encounter_id": "ENC-1",
                "recorded_datetime": "2025-06-21T18:00:00",
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            },
            {
                "encounter_id": "ENC-1",
                "recorded_datetime": "2025-06-25T12:00:00",
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            },
            # patient weaned — later vital shows off O2
            {
                "encounter_id": "ENC-1",
                "recorded_datetime": "2025-06-30T20:00:00",
                "on_supplemental_oxygen": False,
                "oxygen_delivery_device": "",
            },
        ],
    }
    ctx = _ctx(record)
    p = _bb_oxygen_therapy(ctx)[0]
    # last on-O2 vital was 2025-06-25T12:00 → session ends there, not at discharge
    assert p["performedPeriod"]["end"].startswith("2025-06-25T12:00:00")


# --- session-88j P1-8: single-timestamp on-O2 no longer silently dropped ---


def _single_on_o2_vital_record(
    encounter_id: str = "ENC-STF",
    ts: str = "2025-06-21T18:22:00",
    with_order: bool = False,
    with_encounter_discharge: bool = False,
) -> dict:
    record = {
        "encounters": [{"encounter_id": encounter_id}],
        "orders": [],
        "vital_signs": [
            {
                "encounter_id": encounter_id,
                "recorded_datetime": ts,
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            }
        ],
    }
    if with_encounter_discharge:
        record["encounters"][0]["discharge_datetime"] = "2025-06-30T20:00:00"
    if with_order:
        record["orders"].append(
            {
                "order_id": "ORD-STF",
                "encounter_id": encounter_id,
                "order_type": "procedure",
                "display_name": "O2: Nasal cannula",
                "ordered_datetime": ts,
                "ordered_by": "DR-IM-002",
            }
        )
    return record


def test_single_timestamp_on_o2_emits_procedure_with_dwell_fill():
    """P1-8: an encounter whose only on-O2 vital is a single timestamp
    (start == end after `_oxygen_session_period`) previously produced 0
    Procedure resources. It now emits one with `performedPeriod.end` =
    start + 15 min and a `note[]` entry flagging the estimate."""
    ctx = _ctx(_single_on_o2_vital_record())
    resources = _bb_oxygen_therapy(ctx)
    assert len(resources) == 1
    p = resources[0]
    start = p["performedPeriod"]["start"]
    end = p["performedPeriod"]["end"]
    assert start.startswith("2025-06-21T18:22:00")
    # 15-minute dwell → end at 18:37:00
    assert end.startswith("2025-06-21T18:37:00"), f"expected 18:37:00, got {end}"
    # Auditable estimate marker in note[]
    note_texts = [n.get("text", "") for n in p.get("note", [])]
    assert any("推定" in t or "Estimated" in t for t in note_texts), (
        f"expected filled-session marker in note[], got: {note_texts}"
    )


def test_single_timestamp_dwell_fill_reports_log_reason(caplog):
    import logging as _log

    caplog.set_level(_log.INFO, logger="clinosim.modules.output.fhir_r4.procedures.oxygen_therapy")
    ctx = _ctx(_single_on_o2_vital_record())
    _bb_oxygen_therapy(ctx)
    assert any("same_ts_filled" in rec.message for rec in caplog.records), (
        f"expected same_ts_filled log event, got: {[r.message for r in caplog.records]}"
    )


def test_multi_vital_encounter_does_not_trigger_dwell_fill(caplog):
    """Regression: the normal multi-timestamp path must not emit the
    dwell-fill note. Only true single-timestamp encounters use it."""
    import logging as _log

    caplog.set_level(_log.INFO, logger="clinosim.modules.output.fhir_r4.procedures.oxygen_therapy")
    ctx = _ctx(_record_with_o2_session(on_o2_vital_count=3))
    p = _bb_oxygen_therapy(ctx)[0]
    note_texts = [n.get("text", "") for n in p.get("note", [])]
    assert not any("推定" in t or "Estimated" in t for t in note_texts)
    assert not any("same_ts_filled" in rec.message for rec in caplog.records)


def test_dwell_fill_preserves_timezone_offset():
    """CIF vital timestamps sometimes carry the +09:00 offset. The filled
    end must keep the same offset shape so downstream to_fhir_datetime
    treats it identically to the start."""
    ctx = _ctx(_single_on_o2_vital_record(ts="2025-06-21T18:22:00+09:00"))
    p = _bb_oxygen_therapy(ctx)[0]
    assert p["performedPeriod"]["end"].startswith("2025-06-21T18:37:00+09:00"), (
        f"expected +09:00 preserved, got {p['performedPeriod']['end']}"
    )


def test_multi_encounter_second_encounter_without_on_o2_vitals_is_skipped_1352(caplog):
    """Issue #1352 regression: a second encounter with no on-O2 vitals of
    its own must NOT silently inherit the first encounter's session. Prior
    to the fix, ``_oxygen_session_period`` fell back to "all vitals" when
    the per-encounter filter yielded an empty list, which caused ENC-B to
    emit a Procedure carrying ENC-A's session timestamps under ENC-B's
    encounter reference — duplicate cross-encounter emit (patient sample
    pt-37e10316320a: AIN admission + later VAX encounter both emitting
    Oxygen therapy at identical performedDateTime).

    Fix: multi-encounter records disable the unattributed-vitals fallback.
    """
    import logging as _log

    caplog.set_level(_log.INFO, logger="clinosim.modules.output.fhir_r4.procedures.oxygen_therapy")
    record = {
        "encounters": [
            {"encounter_id": "ENC-WITH", "discharge_datetime": "2025-06-30T20:00:00"},
            {"encounter_id": "ENC-WITHOUT"},
        ],
        "orders": [],
        "vital_signs": [
            # on-O2 vitals attributed to ENC-WITH only
            {
                "encounter_id": "ENC-WITH",
                "recorded_datetime": "2025-06-21T18:22:00",
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            },
            {
                "encounter_id": "ENC-WITH",
                "recorded_datetime": "2025-06-25T12:00:00",
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            },
        ],
    }
    ctx = _ctx(record)
    resources = _bb_oxygen_therapy(ctx)

    # Exactly one Procedure — the ENC-WITHOUT emit path is correctly skipped.
    # (Encounter references are opaque-migrated at emit time, so the pre-migration
    # ENC-WITH literal is not in the resource; the log + count assertions carry
    # the regression coverage.)
    assert len(resources) == 1, (
        f"multi-encounter record must not duplicate O2 Procedure onto encounters "
        f"without on-O2 vitals; got {len(resources)} procedures"
    )
    # Session period must reflect ENC-WITH's on-O2 vitals (2025-06-21 → 2025-06-25),
    # not the fallback that pulled other encounters' vitals.
    period = resources[0].get("performedPeriod", {})
    assert period.get("start", "").startswith("2025-06-21T18:22:00"), (
        f"Procedure session start must reflect ENC-WITH's first on-O2 vital; got {period!r}"
    )
    # ENC-WITHOUT's skip is logged with the no_on_o2_vitals reason.
    assert any("no_on_o2_vitals" in rec.message and "ENC-WITHOUT" in rec.message for rec in caplog.records), (
        f"expected no_on_o2_vitals skip log for ENC-WITHOUT; got {[r.message for r in caplog.records]}"
    )


def test_single_encounter_untagged_vitals_still_emit_1352_backcompat():
    """Issue #1352 backwards-compatibility check: single-encounter records
    historically omit ``encounter_id`` on vitals (the enclosing per-encounter
    CIF file implicitly scoped them). The fix must NOT regress that case —
    single-encounter records still fall back to "all vitals" so the O2
    Procedure emits normally."""
    record = {
        "encounters": [
            {"encounter_id": "ENC-ONLY", "discharge_datetime": "2025-06-30T20:00:00"},
        ],
        "orders": [],
        "vital_signs": [
            # No encounter_id on vitals — the historical single-encounter shape.
            {
                "recorded_datetime": "2025-06-21T18:22:00",
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            },
            {
                "recorded_datetime": "2025-06-25T12:00:00",
                "on_supplemental_oxygen": True,
                "oxygen_delivery_device": "nasal_cannula",
            },
        ],
    }
    ctx = _ctx(record)
    resources = _bb_oxygen_therapy(ctx)
    assert len(resources) == 1, (
        f"single-encounter record with untagged on-O2 vitals must still emit "
        f"one Procedure via the fallback; got {len(resources)}"
    )


def test_session_started_in_the_ed_starts_at_admission_2973():
    """Via-ED admission: oxygen begun in the ED (order and first on-O2 vital
    before the inpatient admission) is charted on the inpatient encounter
    from its admission on, so the Procedure lies inside that encounter."""
    record = _record_with_o2_session(on_o2_vital_count=3)
    record["encounters"][0]["admission_datetime"] = "2025-06-21T18:40:00"
    p = _bb_oxygen_therapy(_ctx(record))[0]
    assert p["performedPeriod"]["start"].startswith("2025-06-21T18:40:00")
    assert p["performedPeriod"]["end"].startswith("2025-06-30T20:00:00")


def test_session_never_ends_after_discharge_2973():
    record = _record_with_o2_session(on_o2_vital_count=3, encounter_discharge="2025-06-28T10:00:00")
    record["encounters"][0]["admission_datetime"] = "2025-06-21T18:00:00"
    p = _bb_oxygen_therapy(_ctx(record))[0]
    assert p["performedPeriod"]["end"].startswith("2025-06-28T10:00:00")


def test_session_inside_the_stay_is_unchanged_2973():
    record = _record_with_o2_session(on_o2_vital_count=3)
    record["encounters"][0]["admission_datetime"] = "2025-06-21T18:00:00"
    p = _bb_oxygen_therapy(_ctx(record))[0]
    assert p["performedPeriod"]["start"].startswith("2025-06-21T18:22:00")


def test_clamp_compares_instants_not_strings_2973():
    """An offset-qualified admission is compared as an instant."""
    record = _record_with_o2_session(on_o2_vital_count=3)
    for v in record["vital_signs"]:
        v["recorded_datetime"] = v["recorded_datetime"] + "+09:00"
    record["orders"][0]["ordered_datetime"] = "2025-06-21T18:26:00+09:00"
    record["encounters"][0]["discharge_datetime"] = "2025-06-30T20:00:00+09:00"
    record["encounters"][0]["admission_datetime"] = "2025-06-21T09:30:00Z"  # 18:30+09:00
    p = _bb_oxygen_therapy(_ctx(record))[0]
    assert p["performedPeriod"]["start"] in (
        "2025-06-21T18:30:00+09:00",
        "2025-06-21T09:30:00Z",
        "2025-06-21T09:30:00+00:00",
    )
