"""N-3 fix: the ED bridge Encounter of a via-ED admission.

The ED note (LOINC 34878-9) and the ED triage note (54094-8) are routed by
their document type: their builders ask the record's encounter attribution
(``attributed_encounter_id``) and reference the ``-ED`` bridge (Issue #4193;
the document walker that used to rewrite them after the builder is gone).
Timestamp routing of documents was explored and rejected — see the module
docstring of ``ed_reattribution`` for why.
"""

from __future__ import annotations

from types import SimpleNamespace

from clinosim.modules.output.fhir_r4.documents.composition import _build_composition
from clinosim.modules.output.fhir_r4.documents.documents import _build_dref_from_clinical_doc
from clinosim.modules.output.fhir_r4.encounters.encounter import resolve_encounter_id
from clinosim.modules.output.fhir_r4.lib.ed_reattribution import EncounterAttribution, encounter_attribution

# Issue #854 PR-encounter: cross-refs use the shared opaque resolver.
_IMP_CIF = "ENC-POP-000001-111"
_IMP_REF = f"Encounter/{resolve_encounter_id(_IMP_CIF)}"
_ED_REF = f"Encounter/{resolve_encounter_id(f'{_IMP_CIF}-ED')}"
_OTHER_CIF = "OTHER-ENC-999"
_OTHER_REF = f"Encounter/{resolve_encounter_id(_OTHER_CIF)}"


def _ctx_with_ed_imp(imp_id: str = _IMP_CIF):
    """Minimal ctx whose record has an ED-admitted IMP encounter."""
    record = {"encounters": [{"encounter_id": imp_id, "admit_source": "emd"}]}
    return SimpleNamespace(record=record)


def _ctx_without_ed(imp_id: str = _IMP_CIF):
    record = {"encounters": [{"encounter_id": imp_id, "admit_source": "outp"}]}
    return SimpleNamespace(record=record)


def _doc(loinc: str, encounter_id: str, format_type: str) -> dict:
    return {
        "document_id": "doc-1",
        "loinc_code": loinc,
        "format_type": format_type,
        "encounter_id": encounter_id,
        "patient_id": "POP-000001",
        "author_practitioner_id": "DR-1",
        "authored_datetime": "2026-02-10T06:00:00",
        "period_start": "2026-02-10T06:00:00",
        "language": "en",
    }


def _composition_ref(loinc: str, ctx, encounter_id: str = _IMP_CIF) -> str:
    comp = _build_composition(
        _doc(loinc, encounter_id, "composition"),
        {"body": "text"},
        "en",
        country="US",
        attribution=encounter_attribution(ctx),
    )
    return comp["encounter"]["reference"]


def _document_reference_ref(loinc: str, ctx, encounter_id: str = _IMP_CIF) -> str:
    narrative = {"text": "note", "sections": {}, "structured": {}, "generator": "template"}
    dref = _build_dref_from_clinical_doc(
        _doc(loinc, encounter_id, "free_text"), narrative, "POP-000001", "us", encounter_attribution(ctx)
    )
    assert dref is not None and "encounter" not in dref  # R4: the encounter sits in context.encounter[]
    return dref["context"]["encounter"][0]["reference"]


# ---- doc_type trigger (ED_NOTE, ED_TRIAGE_NOTE) -------------------------------


def test_ed_note_composition_references_the_ed_bridge():
    """LOINC 34878-9 (ED note) on Composition → -ED."""
    assert _composition_ref("34878-9", _ctx_with_ed_imp()) == _ED_REF


def test_ed_triage_documentreference_context_encounter_references_the_ed_bridge():
    """FHIR R4 DocumentReference carries its encounter under context.encounter[];
    the ED triage note (54094-8) there references the -ED bridge."""
    assert _document_reference_ref("54094-8", _ctx_with_ed_imp()) == _ED_REF


def test_admission_hp_composition_stays_on_imp():
    """LOINC 34117-2 (H&P) — NOT an ED type, stays on IMP even when timestamped
    in the ED window (a timestamp-based draft misrouted these)."""
    assert _composition_ref("34117-2", _ctx_with_ed_imp()) == _IMP_REF


def test_nursing_documentreference_stays_on_imp():
    """LOINC 34746-8 (nursing note) is not an ED type — never routed, even if
    its timestamp lands in the ED window (an 08:00 nursing note before an 08:37
    admission was misrouted by the pre-doc_type-only draft)."""
    assert _document_reference_ref("34746-8", _ctx_with_ed_imp()) == _IMP_REF


# ---- gate conditions ----------------------------------------------------------


def test_no_bridge_when_not_ed_admission():
    """admit_source != emd → no -ED bridge exists; the ED note stays on IMP."""
    assert _composition_ref("34878-9", _ctx_without_ed()) == _IMP_REF
    assert _document_reference_ref("54094-8", _ctx_without_ed()) == _IMP_REF


def test_document_of_another_encounter_keeps_it():
    """A document attached to another encounter (e.g. a secondary one) keeps it."""
    assert _composition_ref("34878-9", _ctx_with_ed_imp(), _OTHER_CIF) == _OTHER_REF
    assert _document_reference_ref("54094-8", _ctx_with_ed_imp(), _OTHER_CIF) == _OTHER_REF


def test_document_already_on_the_bridge_keeps_it():
    """The document engine files both ED notes on the bridge in the CIF; they stay there."""
    bridge = f"{_IMP_CIF}-ED"
    assert _composition_ref("34878-9", _ctx_with_ed_imp(), bridge) == _ED_REF
    assert _document_reference_ref("54094-8", _ctx_with_ed_imp(), bridge) == _ED_REF


def test_imp_id_comes_from_the_encounter_attribution():
    """The IMP id is read from the record's encounter attribution (Issue #4192)."""
    ctx = _ctx_with_ed_imp()
    assert encounter_attribution(ctx).imp_id == "ENC-POP-000001-111"
    assert not hasattr(ctx, "_ed_imp_id_cache")


def test_no_imp_id_when_not_admitted_via_ed():
    """A record not admitted via the ED has no IMP id to route from."""
    ctx = _ctx_without_ed()
    assert encounter_attribution(ctx).imp_id is None


def test_missing_encounter_id_disables_routing():
    """No encounter_id on IMP → cannot compute -ED target → no routing."""
    att = EncounterAttribution.of_record({"encounters": [{"encounter_id": "", "admit_source": "emd"}]})
    assert (att.imp_id, att.bridge_id) == (None, None)
    assert att.encounter_for("Composition", None, "34878-9") == ""


# ---- provenance trigger: ED arrival vitals (Issue #3243) ----------------------


def _vitals_ctx(admit_source: str = "emd"):
    from clinosim.modules._shared import ED_TRIAGE_DATA_SOURCE

    record = {
        "encounters": [{"encounter_id": _IMP_CIF, "admit_source": admit_source}],
        "vital_signs": [
            {
                "recorded_datetime": "2026-03-01T14:35:00",
                "heart_rate": 118,
                "consciousness_level": "V",
                "news2_score": 7,
                "gcs_score": 13,
                "data_source": ED_TRIAGE_DATA_SOURCE,
            },
            {"recorded_datetime": "2026-03-01T20:00:00", "heart_rate": 96, "data_source": "manual"},
        ],
        "orders": [],
    }
    return SimpleNamespace(
        record=record,
        patient_data={"age": 70},
        patient_id="POP-000001",
        country="US",
        primary_enc_id=_IMP_CIF,
    )


def test_vital_sign_encounter_id_routes_only_the_ed_arrival_set():
    from clinosim.modules.output.fhir_r4.lib.ed_reattribution import vital_sign_encounter_id

    ctx = _vitals_ctx()
    arrival, ward = ctx.record["vital_signs"]
    assert vital_sign_encounter_id(arrival, ctx) == f"{_IMP_CIF}-ED"
    assert vital_sign_encounter_id(ward, ctx) == _IMP_CIF


def test_vital_sign_encounter_id_without_ed_admission_keeps_the_primary():
    from clinosim.modules.output.fhir_r4.lib.ed_reattribution import vital_sign_encounter_id

    ctx = _vitals_ctx(admit_source="outp")
    assert vital_sign_encounter_id(ctx.record["vital_signs"][0], ctx) == _IMP_CIF


def test_arrival_vital_observations_reference_the_ed_bridge():
    from clinosim.modules.output.fhir_r4.lib.inline_bb import _bb_vitals

    observations = _bb_vitals(_vitals_ctx())
    hr = [o for o in observations if o["code"]["coding"][0]["code"] == "8867-4"]
    assert [o["encounter"]["reference"] for o in hr] == [_ED_REF, _IMP_REF]


def test_arrival_news2_and_gcs_reference_the_ed_bridge():
    from clinosim.modules.output.fhir_r4.procedures.nursing import _bb_nursing_observations

    refs = {
        o["code"]["text"]: o["encounter"]["reference"]
        for o in _bb_nursing_observations(_vitals_ctx())
        if o.get("valueInteger") in (7, 13)
    }
    assert refs and set(refs.values()) == {_ED_REF}


def test_bridge_period_starts_at_the_ed_arrival():
    from datetime import datetime

    from clinosim.modules.output.fhir_r4.lib.inline_bb import _make_synth_ed_enc_dict
    from clinosim.modules.triage.engine import admitted_ed_stay

    synth = _make_synth_ed_enc_dict(None, {"admission_datetime": "2026-03-01T18:00:00"}, f"{_IMP_CIF}-ED")
    assert synth["admission_datetime"] == (datetime(2026, 3, 1, 18, 0) - admitted_ed_stay()).isoformat()
    assert synth["discharge_datetime"] == "2026-03-01T18:00:00"
