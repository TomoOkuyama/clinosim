"""Unit tests for document enricher (Tier 1 #3 α-min-1 Task 8).

Tests cover:
- ADMISSION_HP emission for inpatient encounter
- PROGRESS_NOTE daily emission (LOS=5 → 5 entries)
- DISCHARGE_SUMMARY emission for completed inpatient
- DISCHARGE_SUMMARY skipped for in-progress encounter (AD-32)
- ClinicalImpressionRecord daily emission (LOS=5 → 5 entries)
- Cancelled encounter skip
- Locale gating: US context excludes JP-only specs
- Determinism: same seed + encounter → identical documents
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from clinosim.modules.document import (
    CLINICAL_IMPRESSION_ID_PREFIX,
    DOC_REFERENCE_ID_PREFIX,
)
from clinosim.modules.document.engine import document_enricher
from clinosim.modules.document.narrative.registry import DocumentTypeSpec
from clinosim.types.clinical import ClinicalDocument, ClinicalImpressionRecord
from clinosim.types.document import DocumentType, FormatType

# ─── Fixtures ────────────────────────────────────────────────────────────────

ADMISSION_DT = datetime(2026, 7, 1, 10, 0)
LOS_5_DT = ADMISSION_DT + timedelta(days=5)


def _make_patient(pid: str = "pt1") -> SimpleNamespace:
    return SimpleNamespace(
        patient_id=pid,
        chronic_conditions=[],
        current_medications=[],
        allergies=[],
        smoking_status="never",
        alcohol_use="none",
        occupation="",
    )


def _make_encounter(
    enc_id: str = "enc1",
    enc_type: str = "inpatient",
    status: str = "completed",
    admission_dt: datetime = ADMISSION_DT,
    discharge_dt: datetime | None = LOS_5_DT,
    attending_id: str = "dr1",
) -> SimpleNamespace:
    return SimpleNamespace(
        encounter_id=enc_id,
        encounter_type=enc_type,
        status=status,
        admission_datetime=admission_dt,
        discharge_datetime=discharge_dt,
        attending_physician_id=attending_id,
    )


def _make_record(
    encounter: SimpleNamespace | None = None,
    extra_docs: list | None = None,
) -> SimpleNamespace:
    if encounter is None:
        encounter = _make_encounter()
    return SimpleNamespace(
        patient=_make_patient(),
        encounters=[encounter],
        documents=extra_docs if extra_docs is not None else [],
        extensions={},
        vital_signs=[],
        lab_results=[],
        medication_administrations=[],
        diagnoses=[],
        procedures=[],
        physiological_states=[],
    )


def _make_ctx(
    record: SimpleNamespace,
    country: str = "us",
    master_seed: int = 42,
) -> SimpleNamespace:
    return SimpleNamespace(
        master_seed=master_seed,
        records=[record],
        config=SimpleNamespace(country=country),
    )


# ─── Tests ───────────────────────────────────────────────────────────────────


def test_document_enricher_emits_admission_hp_for_inpatient_encounter() -> None:
    """INPATIENT encounter → exactly 1 ADMISSION_HP document."""
    record = _make_record()
    ctx = _make_ctx(record)
    document_enricher(ctx)

    docs = record.documents
    hp_docs = [d for d in docs if d.task_type == "admission_hp"]
    assert len(hp_docs) == 1

    hp = hp_docs[0]
    assert hp.encounter_id == "enc1"
    assert hp.patient_id == "pt1"
    assert hp.loinc_code == "34117-2"
    assert hp.document_id.startswith(f"{DOC_REFERENCE_ID_PREFIX}enc1-")
    assert hp.author_practitioner_id == "dr1"
    assert isinstance(hp, ClinicalDocument)


def test_document_enricher_emits_progress_note_daily() -> None:
    """LOS=5 days → 5 PROGRESS_NOTE documents, one per day."""
    encounter = _make_encounter(
        admission_dt=ADMISSION_DT,
        discharge_dt=ADMISSION_DT + timedelta(days=5),
    )
    record = _make_record(encounter)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    progress_docs = [d for d in record.documents if d.task_type == "progress_note"]
    assert len(progress_docs) == 5
    assert all(d.encounter_id == "enc1" for d in progress_docs)
    assert all(d.loinc_code == "11506-3" for d in progress_docs)
    assert all(isinstance(d, ClinicalDocument) for d in progress_docs)


def test_document_enricher_emits_discharge_summary_for_completed_inpatient() -> None:
    """Completed inpatient encounter → exactly 1 DISCHARGE_SUMMARY."""
    record = _make_record()  # default: completed, LOS=5
    ctx = _make_ctx(record)
    document_enricher(ctx)

    ds_docs = [d for d in record.documents if d.task_type == "discharge_summary"]
    assert len(ds_docs) == 1
    assert ds_docs[0].loinc_code == "18842-5"
    assert ds_docs[0].encounter_id == "enc1"


def test_document_enricher_skips_discharge_summary_for_in_progress_encounter() -> None:
    """AD-32: in-progress encounter (discharge_datetime=None) must NOT emit DISCHARGE_SUMMARY."""
    encounter = _make_encounter(
        status="in_progress",
        discharge_dt=None,
    )
    record = _make_record(encounter)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    ds_docs = [d for d in record.documents if d.task_type == "discharge_summary"]
    assert len(ds_docs) == 0, "DISCHARGE_SUMMARY must be skipped for in-progress encounter"

    # ADMISSION_HP still emitted
    hp_docs = [d for d in record.documents if d.task_type == "admission_hp"]
    assert len(hp_docs) == 1


def test_document_enricher_emits_clinical_impressions_daily() -> None:
    """LOS=5 → 5 ClinicalImpressionRecords in extensions['clinical_impressions']."""
    encounter = _make_encounter(
        admission_dt=ADMISSION_DT,
        discharge_dt=ADMISSION_DT + timedelta(days=5),
    )
    record = _make_record(encounter)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    impressions = record.extensions.get("clinical_impressions", [])
    assert len(impressions) == 5
    assert all(isinstance(imp, ClinicalImpressionRecord) for imp in impressions)

    assert impressions[0].encounter_id == "enc1"
    assert impressions[0].day_index == 0
    assert impressions[0].impression_id == f"{CLINICAL_IMPRESSION_ID_PREFIX}enc1-0"

    assert impressions[4].day_index == 4
    assert impressions[4].impression_id == f"{CLINICAL_IMPRESSION_ID_PREFIX}enc1-4"

    # Dates are sequential from admission — Issue #821 (N-7): the engine now
    # preserves the full datetime (admission time-of-day + N days) so
    # ClinicalImpression.effectiveDateTime carries time-of-day precision.
    for i, imp in enumerate(impressions):
        expected_dt = ADMISSION_DT + timedelta(days=i)
        assert imp.date == expected_dt


def test_document_enricher_skips_cancelled_encounter() -> None:
    """CANCELLED encounter → no documents and no clinical impressions emitted."""
    encounter = _make_encounter(status="cancelled", discharge_dt=None)
    record = _make_record(encounter)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    assert record.documents == []
    assert record.extensions.get("clinical_impressions", []) == []


def test_document_enricher_locale_gating_us_excludes_jp_only_specs() -> None:
    """US context: only US-supported specs applied; JP-only spec produces 0 docs for US."""
    jp_only_spec = DocumentTypeSpec(
        type_key="admission_hp",  # valid DocumentType value
        loinc_code="34117-2",
        format_type=FormatType.COMPOSITION,
        countries_supported=("jp",),
        generation_frequency="admission_once",
        composition_sections=("chief_complaint",),
    )

    with patch("clinosim.modules.document.engine.specs_for_country") as mock_specs:
        # "jp" gets the JP-only spec; "us" gets nothing
        mock_specs.side_effect = lambda c: [jp_only_spec] if c == "jp" else []

        # US context: 0 docs (no applicable specs)
        record_us = _make_record()
        ctx_us = _make_ctx(record_us, country="us")
        document_enricher(ctx_us)
        assert record_us.documents == [], "US context must not generate JP-only docs"

        # JP context: 1 doc (jp_only_spec, admission_once)
        record_jp = _make_record()
        ctx_jp = _make_ctx(record_jp, country="jp")
        document_enricher(ctx_jp)
        assert len(record_jp.documents) == 1
        assert record_jp.documents[0].task_type == "admission_hp"
        # JP locale → language field should be "ja"
        assert record_jp.documents[0].language == "ja"


# NOTE (AD-65): the former test_document_enricher_preserves_sections_for_composition
# asserted that document_enricher populates ClinicalDocument.sections with composition
# content. That is no longer this stage's responsibility: per the AD-65 two-pass
# architecture, document_enricher (POST_ENCOUNTER) only creates structural stubs with
# narrative=None; TemplateNarrativePass (Stage 2) is what populates
# ClinicalDocument.narrative.sections. That behavior is covered at the correct
# boundary by tests/unit/modules/document/test_template_narrative_pass.py. Deleted rather than
# force-passed against a stub.


def test_document_enricher_stub_has_no_narrative() -> None:
    """AD-65 Stage 1/Stage 2 boundary: document_enricher only creates structural
    stubs; narrative content (text/sections) is populated later by
    TemplateNarrativePass, not by the enricher. Every doc emitted here must
    carry narrative=None regardless of format_type.
    """
    record = _make_record()
    ctx = _make_ctx(record)
    document_enricher(ctx)

    assert len(record.documents) > 0
    assert all(d.narrative is None for d in record.documents), (
        "document_enricher must not populate narrative — that is Stage 2's job"
    )


def test_document_enricher_sets_format_type_for_dispatch() -> None:
    """I-1 regression: ClinicalDocument.format_type must match the
    DocumentTypeSpec.format_type.value so Task 9 builder can dispatch.
    Task 8 fix: enricher now passes format_type=spec.format_type.value at all 3 emission sites.
    """
    record = _make_record()
    ctx = _make_ctx(record)
    document_enricher(ctx)

    # PROGRESS_NOTE → free_text
    progress_docs = [d for d in record.documents if d.task_type == "progress_note"]
    assert len(progress_docs) > 0
    for d in progress_docs:
        assert d.format_type == "free_text", f"progress_note must have format_type='free_text', got '{d.format_type}'"

    # ADMISSION_HP → composition
    hp_docs = [d for d in record.documents if d.task_type == "admission_hp"]
    assert len(hp_docs) == 1
    assert hp_docs[0].format_type == "composition", (
        f"admission_hp must have format_type='composition', got '{hp_docs[0].format_type}'"
    )

    # DISCHARGE_SUMMARY → composition
    ds_docs = [d for d in record.documents if d.task_type == "discharge_summary"]
    assert len(ds_docs) == 1
    assert ds_docs[0].format_type == "composition", (
        f"discharge_summary must have format_type='composition', got '{ds_docs[0].format_type}'"
    )


def test_document_enricher_deterministic() -> None:
    """Same master_seed + same encounter → identical document IDs and task types.

    AD-65 note: narrative text is no longer produced by document_enricher (it
    stays None until TemplateNarrativePass runs), so text-equality is no
    longer part of this stage's determinism contract; see
    tests/unit/modules/document/test_template_narrative_pass.py::test_template_pass_deterministic
    for narrative-stage determinism coverage.
    """

    def _run(seed: int) -> tuple[list[ClinicalDocument], list[ClinicalImpressionRecord]]:
        record = _make_record(encounter=_make_encounter())
        ctx = _make_ctx(record, master_seed=seed)
        document_enricher(ctx)
        impressions: list[ClinicalImpressionRecord] = record.extensions.get("clinical_impressions", [])
        return record.documents, impressions

    docs1, imps1 = _run(42)
    docs2, imps2 = _run(42)

    assert len(docs1) == len(docs2)
    for d1, d2 in zip(docs1, docs2):
        assert d1.document_id == d2.document_id
        assert d1.task_type == d2.task_type
        assert d1.language == d2.language

    assert len(imps1) == len(imps2)
    for i1, i2 in zip(imps1, imps2):
        assert i1.impression_id == i2.impression_id
        assert i1.day_index == i2.day_index
        assert i1.date == i2.date


def test_nursing_loincs_derived_from_yaml() -> None:
    """F-7 adv-1: NURSING_LOINCS is derived from document_type_specs.yaml, not hardcoded.

    Prior state was a hardcoded frozenset({"34746-8", "78390-2", "34745-0"})
    that duplicated the YAML values. A future LOINC swap in the YAML would
    silently leave the author-dispatch gate reading stale codes. Verify the
    derived set matches the current YAML content.
    """
    from clinosim.modules.document.engine import (
        _NURSING_DOC_TYPE_KEYS,
        NURSING_LOINCS,
        _load_nursing_loincs,
    )
    from clinosim.modules.document.narrative.registry import load_document_type_specs

    specs = load_document_type_specs()
    expected = {specs[DocumentType(k)].loinc_code for k in _NURSING_DOC_TYPE_KEYS}
    assert NURSING_LOINCS == expected
    # Cross-check derivation still returns the same value (cache is populated).
    _load_nursing_loincs.cache_clear()
    assert _load_nursing_loincs() == NURSING_LOINCS
    # 3 distinct nursing document types → 3 distinct LOINC codes.
    assert len(NURSING_LOINCS) == 3


# ─── N-3 Phase B: ED-companion doc dispatch for via-ED IMP encounters ──────


def _make_via_ed_imp(imp_id: str = "enc-imp-1") -> SimpleNamespace:
    """Build an IMP encounter whose admit_source is EMD (via ED)."""
    return SimpleNamespace(
        encounter_id=imp_id,
        encounter_type="inpatient",
        status="completed",
        admission_datetime=ADMISSION_DT,
        discharge_datetime=LOS_5_DT,
        attending_physician_id="dr1",
        admit_source="emd",
    )


def test_via_ed_imp_emits_ed_note_stub_targeting_ed_bridge() -> None:
    """N-3 Phase B: an IMP with `admit_source=EMD` gets ED_NOTE stubs
    added to its documents list, targeting the ``{IMP_id}-ED`` bridge."""
    record = _make_record(_make_via_ed_imp())
    ctx = _make_ctx(record)
    document_enricher(ctx)

    ed_notes = [d for d in record.documents if d.task_type == "ed_note"]
    assert len(ed_notes) == 1
    stub = ed_notes[0]
    assert stub.encounter_id == "enc-imp-1-ED"
    assert stub.loinc_code == "34878-9"
    assert stub.document_id.startswith(f"{DOC_REFERENCE_ID_PREFIX}enc-imp-1-ED-")


def test_via_ed_imp_emits_ed_triage_note_stub_targeting_ed_bridge() -> None:
    """ED_TRIAGE_NOTE parallel to ED_NOTE when the record holds the ED
    phase's triage data."""
    imp = _make_via_ed_imp()
    imp.triage_data = SimpleNamespace(level="2", level_system="ESI", arrival_mode="ambulance")
    record = _make_record(imp)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    triage = [d for d in record.documents if d.task_type == "ed_triage_note"]
    assert len(triage) == 1
    assert triage[0].encounter_id == "enc-imp-1-ED"
    assert triage[0].loinc_code == "54094-8"


def test_via_ed_imp_without_triage_data_emits_no_triage_note() -> None:
    """Issue #2998: without the ED phase's triage data a triage note would
    read only "Triage information: not recorded", so none is emitted; the
    ED note still is."""
    record = _make_record(_make_via_ed_imp())
    ctx = _make_ctx(record)
    document_enricher(ctx)

    assert not [d for d in record.documents if d.task_type == "ed_triage_note"]
    assert [d for d in record.documents if d.task_type == "ed_note"]


def test_via_ed_imp_ed_stub_period_is_within_synth_bridge_window() -> None:
    """ED stub period must fall inside the synth Encounter.period
    ([admission-3.5h, admission]) so FHIR-side attribution is coherent."""
    record = _make_record(_make_via_ed_imp())
    ctx = _make_ctx(record)
    document_enricher(ctx)

    ed_notes = [d for d in record.documents if d.task_type == "ed_note"]
    assert ed_notes
    stub = ed_notes[0]
    period_start = datetime.fromisoformat(stub.period_start)
    period_end = datetime.fromisoformat(stub.period_end)
    # ED window edges match _make_synth_ed_enc_dict.
    assert period_start == ADMISSION_DT - timedelta(hours=3, minutes=30)
    assert period_end == ADMISSION_DT


def test_non_ed_imp_does_not_emit_ed_companion_stubs() -> None:
    """IMP with `admit_source != emd` gets NO ED companion stubs (no -ED
    bridge exists on the FHIR side for direct admissions)."""
    encounter = _make_encounter()  # default: no admit_source (not EMD)
    record = _make_record(encounter)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    ed_notes = [d for d in record.documents if d.task_type == "ed_note"]
    triage = [d for d in record.documents if d.task_type == "ed_triage_note"]
    assert not ed_notes
    assert not triage


def test_standalone_emergency_encounter_still_emits_own_ed_note() -> None:
    """Pre-existing behavior guard: a standalone EMER encounter (not IMP,
    dispatched via triage_enricher + document_enricher on the EMER path)
    is NOT touched by the Phase B branch — its ED_NOTE points at the
    EMER encounter itself, not at a `-ED` suffix."""
    emer_encounter = SimpleNamespace(
        encounter_id="enc-emer-1",
        encounter_type="emergency",
        status="completed",
        admission_datetime=ADMISSION_DT,
        discharge_datetime=ADMISSION_DT + timedelta(hours=3),
        attending_physician_id="dr1",
        admit_source="outp",  # standalone ED (walk-in)
    )
    record = _make_record(emer_encounter)
    ctx = _make_ctx(record)
    document_enricher(ctx)

    ed_notes = [d for d in record.documents if d.task_type == "ed_note"]
    assert len(ed_notes) == 1
    # attached to the EMER encounter directly, no -ED suffix
    assert ed_notes[0].encounter_id == "enc-emer-1"


def test_via_ed_imp_still_emits_normal_inpatient_docs() -> None:
    """Regression guard: adding ED companion stubs must not suppress the
    IMP encounter's own admission_hp / progress_note / discharge_summary."""
    record = _make_record(_make_via_ed_imp())
    ctx = _make_ctx(record)
    document_enricher(ctx)

    task_counts = {}
    for d in record.documents:
        task_counts[d.task_type] = task_counts.get(d.task_type, 0) + 1
    # Normal inpatient specs still fired against the IMP encounter.
    assert task_counts.get("admission_hp", 0) == 1
    assert task_counts.get("discharge_summary", 0) == 1
    # LOS=5 days → 5 progress notes.
    assert task_counts.get("progress_note", 0) == 5
    # Plus the ED companion stub (no triage note without triage data, Issue #2998).
    assert task_counts.get("ed_note", 0) == 1
    assert task_counts.get("ed_triage_note", 0) == 0


# ─── Issue #3397: the ED physician note is authored at the ED departure ──────


def test_ed_note_of_a_visit_is_authored_at_its_end_and_triage_at_arrival() -> None:
    from tests.unit.modules.document.test_engine_alpha2 import _make_encounter

    end = ADMISSION_DT + timedelta(hours=4)
    encounter = _make_encounter(enc_type="emergency", admission_dt=ADMISSION_DT, discharge_dt=end)
    record = _make_record(encounter)
    document_enricher(_make_ctx(record))

    ed = next(d for d in record.documents if d.task_type == "ed_note")
    triage = next(d for d in record.documents if d.task_type == "ed_triage_note")
    assert ed.authored_datetime == end.isoformat() and ed.period_end == end.isoformat()
    assert ed.period_start == ADMISSION_DT.isoformat()
    assert triage.authored_datetime == ADMISSION_DT.isoformat()


def test_via_ed_ed_note_is_authored_at_the_admission_and_triage_mid_ed() -> None:
    imp = _make_via_ed_imp()
    imp.triage_data = SimpleNamespace(level="2", level_system="ESI", arrival_mode="ambulance")
    record = _make_record(imp)
    document_enricher(_make_ctx(record))

    ed = next(d for d in record.documents if d.task_type == "ed_note")
    triage = next(d for d in record.documents if d.task_type == "ed_triage_note")
    assert ed.authored_datetime == ADMISSION_DT.isoformat()
    assert triage.authored_datetime == (ADMISSION_DT - timedelta(hours=2)).isoformat()
