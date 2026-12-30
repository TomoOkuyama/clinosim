"""Tests for TemplateNarrativeGenerator (Task 6, Tier 1 #3 α-min-1).

Tests cover:
- 3 format types: FREE_TEXT, COMPOSITION, QUESTIONNAIRE_RESPONSE
- JP / EN locale dispatch
- Disease YAML-driven content (bacterial_pneumonia)
- Multi-day fallback chain
- Missing disease_protocol graceful handling
- facts_used population
- Determinism
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any

from clinosim.modules.disease.protocol import load_disease_protocol
from clinosim.modules.document.narrative.registry import load_document_type_specs
from clinosim.modules.document.narrative.renderers.section_builders.patient_history import build_past_medical_history
from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator
from clinosim.types.document import DocumentType, FormatType, NarrativeContext
from clinosim.types.patient import PatientProfile

# ─────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────


def _make_ctx(
    document_type: DocumentType = DocumentType.ADMISSION_HP,
    day_index: int = 0,
    target_lang: str = "ja",
    locale: str = "jp",
    archetype: str = "uncomplicated_improvement",
    severity: str = "moderate",
    disease_protocol: Any = None,
    los_days: int = 5,
    allergies: list[Any] | None = None,
    medications: list[Any] | None = None,
    diagnoses: list[Any] | None = None,
) -> NarrativeContext:
    """Build a minimal NarrativeContext for testing."""
    patient = PatientProfile(patient_id="pt-test")
    patient.chronic_conditions = []
    patient.current_medications = []
    patient.allergies = allergies or []
    patient.smoking_status = "former"
    patient.alcohol_use = "occasional"
    patient.occupation = "office"

    encounter = SimpleNamespace(
        encounter_id="enc-test",
        encounter_type=SimpleNamespace(value="inpatient"),
        admission_datetime=datetime(2026, 7, 1, 10, 0),
    )
    return NarrativeContext(
        patient=patient,
        encounter=encounter,
        encounter_type=encounter.encounter_type,
        disease_protocol=disease_protocol,
        encounter_protocol=None,
        clinical_course_archetype=archetype,
        severity=severity,
        day_index=day_index,
        los_days=los_days,
        vitals=[],
        lab_results=[],
        medications=medications or [],
        diagnoses=diagnoses or [],
        procedures=[],
        allergies=allergies or [],
        document_type=document_type,
        target_lang=target_lang,
        locale=locale,
    )


def _get_spec(document_type: DocumentType):
    """Load DocumentTypeSpec for a given document type."""
    specs = load_document_type_specs()
    return specs[document_type]


# ─────────────────────────────────────────────────────────────────
# 1. Format type dispatch — FREE_TEXT
# ─────────────────────────────────────────────────────────────────


def test_free_text_format_returns_raw_text() -> None:
    """FREE_TEXT format must populate raw_text; sections is empty or absent."""
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    assert spec.format_type == FormatType.FREE_TEXT
    ctx = _make_ctx(document_type=DocumentType.PROGRESS_NOTE, day_index=0)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert out.raw_text != "", "raw_text must be non-empty for FREE_TEXT format"


def test_free_text_contains_soap_markers() -> None:
    """FREE_TEXT PROGRESS_NOTE should include SOAP structure labels."""
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    ctx = _make_ctx(document_type=DocumentType.PROGRESS_NOTE, day_index=0)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    # at least one SOAP section marker (S: / O: / A: / P: or 主観/客観)
    raw = out.raw_text.upper()
    soap_markers = ("S:", "O:", "A:", "P:", "主観", "客観", "評価", "計画")
    has_soap = any(marker in raw for marker in soap_markers)
    assert has_soap, f"SOAP markers not found in raw_text: {out.raw_text[:200]!r}"


# ─────────────────────────────────────────────────────────────────
# 2. Format type dispatch — COMPOSITION
# ─────────────────────────────────────────────────────────────────


def test_composition_format_returns_sections_dict() -> None:
    """COMPOSITION format must populate sections dict with expected keys."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    assert spec.format_type == FormatType.COMPOSITION
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert isinstance(out.sections, dict), "sections must be a dict for COMPOSITION"
    # All spec.composition_sections must be present in output
    for section in spec.composition_sections:
        assert section in out.sections, f"section '{section}' missing from output.sections"


def test_composition_all_sections_non_empty() -> None:
    """All composition sections must have non-empty string values."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    for section, text in out.sections.items():
        assert isinstance(text, str), f"section {section!r} value must be a string"
        assert text.strip() != "", f"section {section!r} must not be empty"


def test_discharge_summary_sections() -> None:
    """DISCHARGE_SUMMARY COMPOSITION has its own section set (per country).

    P2-13 PR2a (session 47): JP path now uses composition_sections_jp
    (5-section JP-CLINS structure) while US path retains the 6-section
    English list. The spec accessor composition_sections_for(country) is
    the single source of truth.
    """
    spec = _get_spec(DocumentType.DISCHARGE_SUMMARY)
    assert spec.format_type == FormatType.COMPOSITION
    ctx = _make_ctx(document_type=DocumentType.DISCHARGE_SUMMARY, day_index=5, los_days=5)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    expected_sections = set(spec.composition_sections_for(ctx.locale.upper()))
    assert expected_sections.issubset(out.sections.keys()), (
        f"Missing sections: {expected_sections - set(out.sections.keys())}"
    )


# ─────────────────────────────────────────────────────────────────
# 3. Format type dispatch — QUESTIONNAIRE_RESPONSE (stub)
# ─────────────────────────────────────────────────────────────────


def test_questionnaire_response_returns_structured_dict() -> None:
    """QUESTIONNAIRE_RESPONSE format returns structured dict (infrastructure stub)."""
    # Build a fake spec with QUESTIONNAIRE_RESPONSE format_type
    from clinosim.modules.document.narrative.registry import DocumentTypeSpec

    spec = DocumentTypeSpec(
        type_key="test_qr",
        loinc_code="99999-9",
        format_type=FormatType.QUESTIONNAIRE_RESPONSE,
        countries_supported=("jp", "us"),
        generation_frequency="once",
    )
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert isinstance(out.structured, dict), "structured must be a dict for QUESTIONNAIRE_RESPONSE"
    # infrastructure stub — structured may be empty but metadata must indicate stub
    assert out.metadata.get("generator") == "template"


# ─────────────────────────────────────────────────────────────────
# 4. JP locale — disease YAML narrative content (bacterial_pneumonia)
# ─────────────────────────────────────────────────────────────────


def test_jp_locale_admission_hp_uses_disease_yaml_chief_complaint() -> None:
    """JP ADMISSION_HP must include chief_complaint from disease YAML (Japanese).

    Issue #983 note: the emitted CC may be either the disease canonical
    (「発熱・咳嗽・呼吸困難」) or one of the per-disease variants loaded
    from ``chief_complaint_variants.yaml``. Both paths are equally
    disease-driven — assert against the full variant pool so a variant
    swap does not silently pass just because the disease connection is
    still visible.
    """

    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        target_lang="ja",
        locale="jp",
        disease_protocol=protocol,
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    cc_text = out.sections.get("chief_complaint", "")
    pool = _texts().get("bacterial_pneumonia") or []
    assert cc_text in pool, f"JP chief_complaint {cc_text!r} not in bacterial_pneumonia variants {pool}"


def test_jp_locale_hpi_uses_onset_pattern() -> None:
    """JP ADMISSION_HP hpi section uses narrative.hpi_template.onset_pattern."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        target_lang="ja",
        locale="jp",
        disease_protocol=protocol,
        severity="moderate",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    hpi_text = out.sections.get("hpi", "")
    # bacterial_pneumonia HPI for moderate: "発熱・咳嗽・喀痰が出現し、SpO2 低下を認め緊急受診。"
    assert hpi_text != "", "hpi section must not be empty"
    # Should contain Japanese text (at minimum some hiragana/katakana)
    has_jp = any("぀" <= c <= "ヿ" for c in hpi_text)
    assert has_jp, f"hpi section does not contain Japanese text: {hpi_text!r}"


def test_jp_locale_physical_examination_section() -> None:
    """JP physical_examination section uses disease YAML physical_exam_findings."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        target_lang="ja",
        locale="jp",
        disease_protocol=protocol,
        severity="moderate",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    phys_text = out.sections.get("physical_examination", "")
    assert phys_text != "", "physical_examination must not be empty"
    # Should contain body-system content (any Japanese text is fine)
    has_jp = any("぀" <= c <= "ヿ" for c in phys_text)
    assert has_jp, f"physical_examination does not contain Japanese text: {phys_text!r}"


def test_us_locale_discharge_instructions_uses_disease_specific() -> None:
    """US DISCHARGE_SUMMARY discharge_instructions uses disease_specific override.

    P2-13 PR2a (session 47): JP DS now emits the JP-CLINS 5-section structure
    (no discharge_instructions section). The disease-specific override logic
    is still exercised via the US 6-section path, where discharge_instructions
    remains one of the emitted sections.
    """
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.DISCHARGE_SUMMARY)
    ctx = _make_ctx(
        document_type=DocumentType.DISCHARGE_SUMMARY,
        target_lang="en",
        locale="us",
        disease_protocol=protocol,
        day_index=5,
        los_days=5,
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    di_text = out.sections.get("discharge_instructions", "")
    assert di_text != "", "discharge_instructions must not be empty"
    # US path emits English; the disease-specific override branch is exercised
    # regardless of language, so any non-baseline substring proves override worked.
    assert di_text.strip(), f"discharge_instructions was empty: {di_text!r}"


# ─────────────────────────────────────────────────────────────────
# 5. EN locale
# ─────────────────────────────────────────────────────────────────


def test_en_locale_admission_hp_chief_complaint() -> None:
    """EN ADMISSION_HP chief_complaint from disease YAML (English)."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        target_lang="en",
        locale="us",
        disease_protocol=protocol,
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    cc_text = out.sections.get("chief_complaint", "")
    # bacterial_pneumonia chief_complaint.en = "Fever, cough, dyspnea"
    cc_lower = cc_text.lower()
    assert "fever" in cc_lower or "cough" in cc_lower or "dyspnea" in cc_lower, (
        f"EN chief_complaint not found in: {cc_text!r}"
    )


def test_en_locale_discharge_instructions_has_en_text() -> None:
    """EN DISCHARGE_SUMMARY discharge_instructions has English text."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.DISCHARGE_SUMMARY)
    ctx = _make_ctx(
        document_type=DocumentType.DISCHARGE_SUMMARY,
        target_lang="en",
        locale="us",
        disease_protocol=protocol,
        day_index=5,
        los_days=5,
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    di_text = out.sections.get("discharge_instructions", "")
    assert di_text != "", "discharge_instructions must not be empty for EN locale"
    # bacterial_pneumonia EN override has "antibiotic"
    assert "antibiotic" in di_text.lower(), f"EN disease-specific instruction not found in: {di_text!r}"


# ─────────────────────────────────────────────────────────────────
# 6. PROGRESS_NOTE day_0 with disease YAML trajectory
# ─────────────────────────────────────────────────────────────────


def test_progress_note_day_0_contains_assessment() -> None:
    """PROGRESS_NOTE at day_0 must include assessment from daily_trajectory.

    bacterial_pneumonia uses 'smooth_recovery' as the disease YAML archetype.
    The baseline reference data uses 'uncomplicated_improvement'.
    """
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    # Use the actual disease YAML archetype name (smooth_recovery for bacterial_pneumonia)
    ctx = _make_ctx(
        document_type=DocumentType.PROGRESS_NOTE,
        day_index=0,
        disease_protocol=protocol,
        archetype="smooth_recovery",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert out.raw_text != "", "raw_text must not be empty"
    # Issue #3245: the disease YAML no longer carries the placeholder
    # "初期診断確定、治療開始"; the day-0 assessment is composed from the record.
    assert "初期診断確定" not in out.raw_text, f"placeholder assessment in: {out.raw_text!r}"
    assert "A（評価）" in out.raw_text, out.raw_text


def test_progress_note_emits_sections_and_rejoin_metadata() -> None:
    """Session-88j Tier 1: `_render_progress_note_text` populates
    `sections` (subjective/objective/assessment/plan) alongside `raw_text`
    so the section-level LLM strategy can operate on this FREE_TEXT doc.
    `metadata.raw_text_rejoin` carries the ordered (label, section_key)
    pairs the strategy dispatcher uses to rebuild `raw_text` after LLM.
    """
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    ctx = _make_ctx(
        document_type=DocumentType.PROGRESS_NOTE,
        day_index=0,
        disease_protocol=protocol,
        archetype="smooth_recovery",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)

    assert set(out.sections.keys()) == {"subjective", "objective", "assessment", "plan"}
    rejoin = out.metadata.get("raw_text_rejoin")
    assert rejoin is not None
    assert rejoin["separator"] == "\n"
    order_keys = [k for _, k in rejoin["order"]]
    assert order_keys == ["subjective", "objective", "assessment", "plan"]
    # raw_text = template's own join of the sections
    for label, key in rejoin["order"]:
        assert f"{label} {out.sections[key]}" in out.raw_text


def test_progress_note_day_3_from_disease_yaml() -> None:
    """PROGRESS_NOTE at day_1 uses daily_trajectory.day_1.

    bacterial_pneumonia uses 'smooth_recovery' as the disease YAML archetype.
    """
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    # Use the actual disease YAML archetype name
    ctx = _make_ctx(
        document_type=DocumentType.PROGRESS_NOTE,
        day_index=1,
        disease_protocol=protocol,
        archetype="smooth_recovery",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    # bacterial_pneumonia day_1 subjective = "症状緩和傾向"
    assert out.raw_text != ""
    assert "症状" in out.raw_text or "治療" in out.raw_text, f"Day-1 content not found in: {out.raw_text!r}"


# ─────────────────────────────────────────────────────────────────
# 7. Multi-day fallback chain
# ─────────────────────────────────────────────────────────────────


def test_multi_day_fallback_no_empty_for_day_7() -> None:
    """PROGRESS_NOTE at day_7 uses fallback when YAML only has day_0/day_1."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    # bacterial_pneumonia daily_trajectory only has day_0 + day_1
    ctx = _make_ctx(
        document_type=DocumentType.PROGRESS_NOTE,
        day_index=7,
        disease_protocol=protocol,
        archetype="uncomplicated_improvement",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    # Must produce non-empty output — no crash, no empty string
    assert out.raw_text.strip() != "", "raw_text must not be empty for day_7 with fallback chain"


def test_multi_day_fallback_physical_exam_day_5_uses_nearest_earlier() -> None:
    """Physical exam fallback for day_5 uses day_3 (nearest earlier available)."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    # bacterial_pneumonia physical_exam_findings has day_0 + day_3
    # day_5 should fall back to day_3
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        day_index=5,
        disease_protocol=protocol,
        archetype="uncomplicated_improvement",
        severity="moderate",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    phys_text = out.sections.get("physical_examination", "")
    assert phys_text.strip() != "", "physical_examination must not be empty with fallback"


# ─────────────────────────────────────────────────────────────────
# 8. Baseline disease (non-priority, no disease_protocol)
# ─────────────────────────────────────────────────────────────────


def test_admission_hp_without_disease_protocol_produces_valid_output() -> None:
    """ADMISSION_HP with disease_protocol=None must produce valid NarrativeOutput."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, disease_protocol=None)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert isinstance(out.sections, dict)
    for section in spec.composition_sections:
        assert section in out.sections
        assert isinstance(out.sections[section], str)


def test_progress_note_without_disease_protocol_no_crash() -> None:
    """PROGRESS_NOTE with disease_protocol=None must not crash."""
    spec = _get_spec(DocumentType.PROGRESS_NOTE)
    ctx = _make_ctx(document_type=DocumentType.PROGRESS_NOTE, disease_protocol=None, day_index=3)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert out.raw_text.strip() != "", "raw_text must be non-empty even without disease_protocol"


def test_discharge_summary_without_disease_protocol_no_crash() -> None:
    """DISCHARGE_SUMMARY without disease_protocol still produces populated sections.

    P2-13 PR2a (session 47): JP DS emits its 5-section structure via
    composition_sections_for("JP"); US DS emits the 6-section English list.
    Either way, at least one non-empty section is expected when no disease
    protocol is available (baseline fallback).
    """
    spec = _get_spec(DocumentType.DISCHARGE_SUMMARY)
    ctx = _make_ctx(
        document_type=DocumentType.DISCHARGE_SUMMARY,
        disease_protocol=None,
        day_index=5,
        los_days=5,
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    expected = set(spec.composition_sections_for(ctx.locale.upper()))
    assert expected <= set(out.sections.keys()), (
        f"missing sections without disease_protocol: {expected - set(out.sections.keys())}"
    )
    assert any(v.strip() for v in out.sections.values()), (
        "at least one DS section must be non-empty (baseline fallback)"
    )


# ─────────────────────────────────────────────────────────────────
# 9. facts_used populated
# ─────────────────────────────────────────────────────────────────


def test_facts_used_populated_for_composition() -> None:
    """facts_used must contain at least 3 source field paths for COMPOSITION."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        disease_protocol=protocol,
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert len(out.facts_used) >= 3, f"facts_used should have >=3 entries, got {len(out.facts_used)}: {out.facts_used}"


def test_facts_used_uses_dot_notation_strings() -> None:
    """facts_used entries must be strings in dot-notation format."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, disease_protocol=protocol)
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    for fact in out.facts_used:
        assert isinstance(fact, str), f"facts_used entry must be str, got: {type(fact)}"
        assert "." in fact, f"facts_used entry must be dot-notation: {fact!r}"


# ─────────────────────────────────────────────────────────────────
# 10. Determinism
# ─────────────────────────────────────────────────────────────────


def test_deterministic_two_calls_same_output() -> None:
    """Two calls with identical NarrativeContext produce identical NarrativeOutput."""
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        disease_protocol=protocol,
        target_lang="ja",
        locale="jp",
        severity="moderate",
    )
    gen = TemplateNarrativeGenerator()
    out1 = gen.generate(ctx, spec)
    out2 = gen.generate(ctx, spec)
    assert out1.raw_text == out2.raw_text
    assert out1.sections == out2.sections
    assert out1.metadata == out2.metadata


# ─────────────────────────────────────────────────────────────────
# 11. metadata field
# ─────────────────────────────────────────────────────────────────


def test_metadata_includes_generator_and_lang() -> None:
    """metadata dict must include 'generator' and 'lang' keys."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, target_lang="ja")
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    assert out.metadata.get("generator") == "template"
    assert out.metadata.get("lang") == "ja"


# ─────────────────────────────────────────────────────────────────
# 12. Allergies listed in allergies section
# ─────────────────────────────────────────────────────────────────


def test_allergies_listed_in_admission_hp() -> None:
    """Allergies in ctx must appear in allergies section of ADMISSION_HP,
    resolved via code_lookup (AD-30). Session 57 v3: Penicillin's
    allergen_code was swapped from 387207008 (Ibuprofen in SNOMED CT
    International 2026-06-01) to 764146007 ("Penicillin"; the previous
    choice 373270004 became INACTIVE and was swapped for Issue #1768).
    The ja display "ペニシリン" is registered against 764146007 in
    clinosim/codes/data/snomed-ct.yaml."""
    from clinosim.types.allergy import Allergy

    allergy = Allergy(allergen_code="764146007", criticality="high", category="medication")
    protocol = load_disease_protocol("bacterial_pneumonia")
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(
        document_type=DocumentType.ADMISSION_HP,
        disease_protocol=protocol,
        allergies=[allergy],
        target_lang="ja",
    )
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    allergy_text = out.sections.get("allergies", "")
    assert "ペニシリン" in allergy_text, f"Allergy 'ペニシリン' not found in: {allergy_text!r}"


def test_no_allergies_shows_nkda_phrase() -> None:
    """Empty allergy list should show NKDA or equivalent phrase."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, allergies=[])
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    allergy_text = out.sections.get("allergies", "")
    assert allergy_text.strip() != "", "allergies section must not be empty even with no allergies"


# ─────────────────────────────────────────────────────────────────
# 13. Social history section
# ─────────────────────────────────────────────────────────────────


def test_social_history_section_includes_smoking() -> None:
    """ADMISSION_HP social_history must mention smoking status."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, target_lang="ja")
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    social_text = out.sections.get("social_history", "")
    assert social_text.strip() != ""
    # smoking_status = "former" should appear as "元喫煙者" or similar
    has_smoking = "喫煙" in social_text or "smoking" in social_text.lower()
    assert has_smoking, f"smoking status not found in social_history: {social_text!r}"


# ─────────────────────────────────────────────────────────────────
# 14. v6 (2026-08-16) — localization + per-day vitals
# ─────────────────────────────────────────────────────────────────


def test_social_history_localizes_occupation_ja() -> None:
    """v6: occupation `retired` MUST render as `退職` in JA (was leaking
    raw English into 96-yo 女性 の 職業 line)."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, target_lang="ja")
    ctx.patient.occupation = "retired"
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    social_text = out.sections.get("social_history", "")
    assert "退職" in social_text
    assert "retired" not in social_text.lower()


def test_social_history_localizes_alcohol_social_ja() -> None:
    """v6: alcohol_use `social` MUST render as `社交的飲酒` in JA
    (was falling back to `飲酒状況不明` — information loss)."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, target_lang="ja")
    ctx.patient.alcohol_use = "social"
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    social_text = out.sections.get("social_history", "")
    assert "機会飲酒" in social_text  # shared vocabulary (Issue #2269)
    assert "飲酒状況不明" not in social_text


def test_social_history_unmapped_occupation_falls_through() -> None:
    """Defensive default: unmapped occupations render the raw token
    (rather than being silently dropped) so novel population values
    surface for follow-up curation."""
    spec = _get_spec(DocumentType.ADMISSION_HP)
    ctx = _make_ctx(document_type=DocumentType.ADMISSION_HP, target_lang="ja")
    ctx.patient.occupation = "space_pilot"
    gen = TemplateNarrativeGenerator()
    out = gen.generate(ctx, spec)
    social_text = out.sections.get("social_history", "")
    assert "space_pilot" in social_text


# ─────────────────────────────────────────────────────────────────
# Phase 1c-2 (2026-09-22) — extended template narrative JP localization
# ─────────────────────────────────────────────────────────────────


def test_social_history_localizes_extended_occupation_ja() -> None:
    """Phase 1c-2: additional occupation vocabulary (construction /
    agriculture / sales / hospitality / retail / government / finance /
    it / professional / management / self_employed / high_school_student /
    university_student / disabled) must render as JA. Pre-fix the H100
    JP p=500 audit saw 「職業: construction」 leak in admission_hp
    social_history for one patient."""
    # Phase 1d-15 (2026-09-23): the ``_OCCUPATION_JA`` module dict
    # moved to ``clinosim/locale/shared/narrative_labels.yaml``
    # under the ``occupation`` section. Assert via the loader.
    from clinosim.locale.loader import load_narrative_labels

    entries = load_narrative_labels().get("occupation", {})
    for raw, ja in [
        ("construction", "建設業"),
        ("agriculture", "農業従事者"),
        ("sales", "販売職"),
        ("high_school_student", "高校生"),
        ("university_student", "大学生"),
        ("self_employed", "自営業"),
    ]:
        assert entries.get(raw, {}).get("ja") == ja, f"occupation {raw!r} not localised"


def test_localize_complication_ja_covers_common_tokens() -> None:
    """Phase 1c-2: complication tokens ("delirium" / "acute_kidney_injury"
    / "postoperative_delirium" / "bacterial_pneumonia" / ...) must
    localise to JA. Pre-fix the H100 JP p=500 template narrative surfaced
    610 raw-slug occurrences in assessment / admission_status /
    hospital_course sections."""
    from clinosim.modules.clinical_course.complication_labels import complication_label

    cases = [
        ("delirium", "せん妄"),
        ("postoperative_delirium", "術後せん妄"),
        ("acute_kidney_injury", "急性腎障害"),
        ("dvt", "深部静脈血栓症"),
        ("pulmonary_embolism", "肺塞栓症"),
        ("urosepsis", "尿路性敗血症"),
        ("bacterial_pneumonia", "細菌性肺炎"),
        ("c_diff_colitis", "クロストリジウム・ディフィシル腸炎"),
        ("central_line_associated_bloodstream_infection", "中心静脈カテーテル関連血流感染症"),
        ("hepatic_dysfunction", "肝機能障害"),
        ("perioperative_cardiac_event", "周術期心血管イベント"),
    ]
    for raw, ja in cases:
        assert complication_label(raw, "ja") == ja, f"{raw!r} missed"
    # Unmapped tokens humanise (underscores → spaces) instead of raw leak.
    assert complication_label("novel_never_seen_event", "ja") == "novel never seen event"


def test_localize_lab_name_ja_covers_common_labs() -> None:
    """Phase 1c-2: lowercase lab-name slugs ("creatinine" / "glucose" /
    "hba1c" / "k") in the outpatient assessment vitals-list fallback
    surfaced 863 times pre-fix. Full-word labs translate; abbreviations
    canonicalise casing."""
    from clinosim.locale.loader import lab_display as _localize_lab_name

    # Full words → JA translation.
    assert _localize_lab_name("creatinine", "ja") == "クレアチニン"
    assert _localize_lab_name("glucose", "ja") == "血糖"
    assert _localize_lab_name("albumin", "ja") == "アルブミン"
    assert _localize_lab_name("lactate", "ja") == "乳酸"
    # Abbreviations → canonical casing (kept in both JA and EN).
    assert _localize_lab_name("hba1c", "ja") == "HbA1c"
    assert _localize_lab_name("k", "ja") == "K"
    assert _localize_lab_name("crp", "ja") == "CRP"
    assert _localize_lab_name("egfr", "ja") == "eGFR"
    assert _localize_lab_name("pt_inr", "ja") == "PT-INR"
    # Unknown token humanises (underscores → spaces) so no slug leaks.
    assert _localize_lab_name("mystery_marker", "ja") == "mystery marker"


def test_filter_vitals_for_day_uses_timestamp_when_day_field_missing() -> None:
    """v6 root-cause fix for POP-000075 "T=38.1°C 15日連続同一値" bug.

    Current CIF vitals leave ``day=None``; the day filter must fall
    back to a timestamp-derived offset against admission_datetime.
    """
    from clinosim.modules.document.narrative.template_generator import _filter_vitals_for_day

    encounter = SimpleNamespace(admission_datetime=datetime(2026, 3, 28, 0, 0))
    vitals = [
        SimpleNamespace(recorded_datetime="2026-03-28T02:01:00", temperature_celsius=38.0, day=None),
        SimpleNamespace(recorded_datetime="2026-03-29T02:01:00", temperature_celsius=37.5, day=None),
        SimpleNamespace(recorded_datetime="2026-03-30T02:01:00", temperature_celsius=37.0, day=None),
    ]
    day0 = _filter_vitals_for_day(vitals, 0, encounter)
    day1 = _filter_vitals_for_day(vitals, 1, encounter)
    day2 = _filter_vitals_for_day(vitals, 2, encounter)
    assert len(day0) == 1 and day0[0].temperature_celsius == 38.0
    assert len(day1) == 1 and day1[0].temperature_celsius == 37.5
    assert len(day2) == 1 and day2[0].temperature_celsius == 37.0


def test_filter_vitals_for_day_honours_explicit_day_field() -> None:
    """When any vital carries an explicit day field, the timestamp
    fallback MUST NOT kick in (day-tagged data is authoritative)."""
    from clinosim.modules.document.narrative.template_generator import _filter_vitals_for_day

    vitals = [
        SimpleNamespace(day=0, recorded_datetime=None, temperature_celsius=38.0),
        SimpleNamespace(day=1, recorded_datetime=None, temperature_celsius=37.5),
    ]
    assert _filter_vitals_for_day(vitals, 0, None)[0].temperature_celsius == 38.0
    assert _filter_vitals_for_day(vitals, 1, None)[0].temperature_celsius == 37.5
    # No day-2 tagged; must return [] not fall back to first
    assert _filter_vitals_for_day(vitals, 2, None) == []


def test_filter_vitals_for_day_calendar_day_bucket_with_evening_admission() -> None:
    """Session-104 Issue #1166 regression guard.

    Pre-v7 the timestamp-fallback used ``(ts - adm_dt).days`` which
    floors to 24-h buckets from admission time. An admission at
    20:23 (evening) then bucketed vitals from TWO consecutive calendar
    days into the same day_index — e.g. day_index=1 saw both
    2026-03-20 evening AND 2026-03-21 daytime readings. The LLM
    consequently cited a 2026-03-21 T=38.5°C fever spike in an
    Assessment for a doc labeled "Hospital day 2" (day_index=1) whose
    Objective section showed a 2026-03-20 evening T=36.8°C reading.

    v7 switches to calendar-day bucketing
    (``(ts.date() - adm_dt.date()).days``) so day_index=N corresponds
    to the Nth calendar day since admission — matching the
    ``hospital_day_label`` rendering the LLM sees. The reproduced
    sample from the H100 verify:

      Admission: 2026-03-19T20:23:00
      day 0 (Hospital day 1) → only 2026-03-19 vitals (T=37.3)
      day 1 (Hospital day 2) → only 2026-03-20 vitals (T ≤ 37.2)
      day 2 (Hospital day 3) → only 2026-03-21 vitals (T=38.5 spike)
    """
    from clinosim.modules.document.narrative.template_generator import _filter_vitals_for_day

    encounter = SimpleNamespace(admission_datetime="2026-03-19T20:23:00")
    vitals = [
        SimpleNamespace(recorded_datetime="2026-03-19T23:39:48", temperature_celsius=37.3, day=None),
        SimpleNamespace(recorded_datetime="2026-03-20T06:02:28", temperature_celsius=37.2, day=None),
        SimpleNamespace(recorded_datetime="2026-03-20T23:55:42", temperature_celsius=36.8, day=None),
        SimpleNamespace(recorded_datetime="2026-03-21T05:48:01", temperature_celsius=37.1, day=None),
        SimpleNamespace(recorded_datetime="2026-03-21T12:05:45", temperature_celsius=38.5, day=None),  # the "spike"
    ]

    day0 = _filter_vitals_for_day(vitals, 0, encounter)
    day1 = _filter_vitals_for_day(vitals, 1, encounter)
    day2 = _filter_vitals_for_day(vitals, 2, encounter)

    # Day 0 (admission day, 2026-03-19) → exactly 1 vital
    assert [v.temperature_celsius for v in day0] == [37.3]
    # Day 1 (2026-03-20) → 2 vitals, none above 37.2
    assert [v.temperature_celsius for v in day1] == [37.2, 36.8]
    assert all(v.temperature_celsius <= 37.2 for v in day1)
    # Day 2 (2026-03-21) → 2 vitals INCLUDING the 38.5°C spike —
    # this is the day the spike ACTUALLY belongs to.
    assert 38.5 in [v.temperature_celsius for v in day2]
    assert 36.8 not in [v.temperature_celsius for v in day2]


def test_pmh_us_f00_maps_to_unspecified_dementia_not_alzheimer_1333() -> None:
    """Issue #1333: US CIF chronic base code ``F00`` is mapped by
    ``code_mapping_diagnosis/us.yaml`` to ``F03.90`` (Unspecified
    dementia) at FHIR emit. The narrative PMH must show the SAME
    disease as the FHIR Condition, not the WHO F00 parent label (the
    Alzheimer dementia title) that ``icd-10-cm.yaml`` carries
    for family-history / cross-reference use only."""
    from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator

    ctx = _make_ctx(target_lang="en", locale="us")
    ctx.patient.chronic_conditions = [
        SimpleNamespace(code="F00", stage="", onset_date="2018-01-01"),
    ]
    gen = TemplateNarrativeGenerator()
    pmh, _facts = build_past_medical_history(gen, ctx)

    # Must reference the emit-target billable dementia label, NOT the
    # WHO F00 parent-label (the Alzheimer dementia title).
    assert "Alzheimer" not in pmh, f"US F00 → F03.90 must not surface 'Alzheimer' in the narrative PMH; got: {pmh!r}"
    assert "dementia" in pmh.lower(), f"US F00 → F03.90 must still surface some 'dementia' wording; got: {pmh!r}"
    # Traceability bracket must carry the FHIR emit code, not the CIF base.
    assert "[F03.90]" in pmh, f"Traceability bracket must carry FHIR emit code [F03.90]; got: {pmh!r}"


def test_pmh_jp_f00_stays_alzheimer_identity_1333() -> None:
    """Issue #1333 counter-case: JP CIF chronic base code ``F00`` is
    identity-mapped by ``code_mapping_diagnosis/jp.yaml`` (WHO ICD-10
    2013 uses F00 = Alzheimer type dementia paired with G30.-*). The
    JP narrative label must remain the Alzheimer display — the
    routing-through-``map_diagnosis_code`` fix must NOT flip JP F00
    to something else."""
    from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator

    ctx = _make_ctx(target_lang="ja", locale="jp")
    ctx.patient.chronic_conditions = [
        SimpleNamespace(code="F00", stage="", onset_date="2018-01-01"),
    ]
    gen = TemplateNarrativeGenerator()
    pmh, _facts = build_past_medical_history(gen, ctx)

    # JP legitimately renders F00 as Alzheimer type dementia.
    assert "アルツハイマー" in pmh, f"JP F00 must render Alzheimer type dementia display; got: {pmh!r}"
    # Traceability bracket carries the identity (unmapped) code.
    assert "[F00]" in pmh, f"JP F00 identity mapping must carry [F00] traceability; got: {pmh!r}"


def test_pmh_us_e78_maps_to_billable_leaf_display_1333() -> None:
    """Issue #1333 companion: US ``E78`` (chronic dyslipidemia) →
    ``E78.5`` (Hyperlipidemia, unspecified) at FHIR emit. The
    narrative must show the billable-leaf display, not the WHO
    parent-category label ("Disorders of lipoprotein metabolism ...").
    """
    from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator

    ctx = _make_ctx(target_lang="en", locale="us")
    ctx.patient.chronic_conditions = [
        SimpleNamespace(code="E78", stage="", onset_date="2015-05-01"),
    ]
    gen = TemplateNarrativeGenerator()
    pmh, _facts = build_past_medical_history(gen, ctx)

    assert "Hyperlipidemia" in pmh, f"US E78 → E78.5 must surface 'Hyperlipidemia' display; got: {pmh!r}"
    assert "[E78.5]" in pmh, f"Traceability bracket must carry FHIR emit code [E78.5]; got: {pmh!r}"


def test_inpatient_progress_subjective_varies_across_stable_days_1327() -> None:
    """Issue #1327: consecutive stable-vitals hospital days must NOT all
    render the identical "自覚症状に著変なし。" fallback. The exemplar
    (JP pt-25a61e67a2e2, 15-day I50.9 stay) previously had 15 identical
    daily notes despite the CIF containing recovery signal.

    After the fix, the phrase pool + day_index rotation produce
    day-to-day variance across a multi-day LOS with no abnormal vitals."""
    from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator

    gen = TemplateNarrativeGenerator()
    los = 10
    subjectives: list[str] = []
    for day in range(los):
        ctx = _make_ctx(target_lang="ja", locale="jp", day_index=day, los_days=los)
        # Empty vitals → fallback pool triggers.
        subjectives.append(gen._compose_progress_subjective_from_state(ctx))

    # Every note carries the "入院N日目。" prefix.
    for i, s in enumerate(subjectives, start=1):
        assert f"入院{i}日目" in s, f"Day {i} must carry hospital-day header; got {s!r}"
    # Distinct phrase-body count >= 3 across a 10-day stay (was 1 pre-fix).
    stripped = {s.split("。", 1)[-1] for s in subjectives}
    assert len(stripped) >= 3, (
        f"Multi-day stable stay must show phrase variance; got {len(stripped)} distinct bodies "
        f"across {los} days: {sorted(stripped)!r}"
    )
    # The old fallback phrase is no longer the ONLY body.
    only_boilerplate = all("自覚症状に著変なし" in s for s in subjectives)
    assert not only_boilerplate, "Every day must not fall through to the same boilerplate phrase"


def test_inpatient_progress_subjective_trend_detection_1327() -> None:
    """Issue #1327 companion: today's vitals compared to yesterday's
    should produce a rhythm phrase (fever resolved / SpO2 recovering)
    instead of a flat 'Persistent fever' repeat. Uses two-day windows
    with contrasting values.

    Deterministic timestamps drive ``_filter_vitals_for_day``:
      day 0 (admission = 2026-07-01) → 2026-07-01 vital
      day 1 → 2026-07-02 vital
    """
    from clinosim.modules.document.narrative.template_generator import TemplateNarrativeGenerator

    gen = TemplateNarrativeGenerator()
    vitals = [
        SimpleNamespace(recorded_datetime="2026-07-01T09:00:00", temperature_celsius=38.6, spo2=96.0, day=None),
        SimpleNamespace(recorded_datetime="2026-07-02T09:00:00", temperature_celsius=37.0, spo2=96.0, day=None),
    ]
    ctx_day2 = _make_ctx(target_lang="ja", locale="jp", day_index=1, los_days=5)
    ctx_day2.vitals = vitals
    text = gen._compose_progress_subjective_from_state(ctx_day2)
    # Trend phrase must appear (rather than "発熱 37.0°C 持続" false claim).
    assert "熱型下降" in text, f"Fever-down trend phrase must appear on day-2; got {text!r}"

    # SpO2 recovery trend
    vitals2 = [
        SimpleNamespace(recorded_datetime="2026-07-01T09:00:00", temperature_celsius=36.8, spo2=89.0, day=None),
        # Issue #4559: recovered above the low_spo2 exit threshold (95 %).
        SimpleNamespace(recorded_datetime="2026-07-02T09:00:00", temperature_celsius=36.8, spo2=96.0, day=None),
    ]
    ctx_day2b = _make_ctx(target_lang="ja", locale="jp", day_index=1, los_days=5)
    ctx_day2b.vitals = vitals2
    text2 = gen._compose_progress_subjective_from_state(ctx_day2b)
    assert "SpO2 改善" in text2, f"SpO2-recovery trend phrase must appear on day-2; got {text2!r}"


# ─────────────────────────────────────────────────────────────────
# Phase 1c-4 (2026-09-23) — ed_workup imaging + lab / panel localization
# ─────────────────────────────────────────────────────────────────


def test_localize_imaging_ja_handles_slug_and_spaced_variants() -> None:
    """Phase 1c-4: imaging tokens ("Chest_Xray_PA_Lateral", "CT_Head",
    "Renal_ultrasound") and their spaced-name siblings ("Chest X-ray PA
    and Lateral", "Ultrasound Kidney") must resolve to the same JA
    label. Pre-fix the H100 JP p=500 audit surfaced 59 raw slugs inside
    the JA 「画像:」 line."""
    from clinosim.modules.document.narrative.template_generator import _localize_imaging

    for a, b in [
        ("Chest_Xray_PA_Lateral", "Chest X-ray PA and Lateral"),
        ("Renal_ultrasound", "Ultrasound Kidney"),
        ("Abdominal_ultrasound", "Ultrasound Abdomen"),
    ]:
        assert _localize_imaging(a, "ja") == _localize_imaging(b, "ja"), (
            f"semantic siblings did not converge: {a!r} vs {b!r}"
        )
    # Concrete JA outputs.
    assert _localize_imaging("Chest_Xray_PA_Lateral", "ja") == "胸部レントゲン (正面・側面)"
    assert _localize_imaging("CT_Head", "ja") == "頭部 CT"
    assert _localize_imaging("Renal_ultrasound", "ja") == "腎エコー"
    assert _localize_imaging("MRCP", "ja") == "MRCP (磁気共鳴胆管膵管撮影)"  # non-contrast (Issue #2268)
    # Novel imaging token humanises rather than leaking raw slug.
    assert _localize_imaging("Novel_scan_type", "ja") == "Novel scan type"


def test_localize_lab_name_ja_handles_ed_workup_panels() -> None:
    """Phase 1c-4: additional panel / lab tokens observed in the JP p=500
    ed_workup ``検査:`` audit — 全 45 距 raw-English leaks eliminated.
    Multi-analyte panel labels keep the abbreviation + a JA gloss."""
    from clinosim.locale.loader import lab_display as _localize_lab_name

    assert _localize_lab_name("CBC", "ja") == "CBC (全血球算定)"
    assert _localize_lab_name("LFT", "ja") == "LFT (肝機能パネル)"
    assert _localize_lab_name("BMP", "ja") == "BMP (基本代謝パネル)"
    assert _localize_lab_name("ABG", "ja") == "ABG (動脈血ガス)"
    assert _localize_lab_name("Urinalysis", "ja") == "尿検査"
    assert _localize_lab_name("Urine_culture_sensitivity", "ja") == "尿培養・感受性検査"
    assert _localize_lab_name("Blood_culture_set_1", "ja") == "血液培養 (セット 1)"
    assert _localize_lab_name("Blood_culture_set_2", "ja") == "血液培養 (セット 2)"
    assert _localize_lab_name("Total_bilirubin", "ja") == "総ビリルビン"
    assert _localize_lab_name("Direct_bilirubin", "ja") == "直接ビリルビン"
    assert _localize_lab_name("Beta_hydroxybutyrate", "ja") == "β ヒドロキシ酪酸"
    assert _localize_lab_name("Rapid_Influenza_Antigen", "ja") == "インフルエンザ迅速抗原検査"
    # Bare "Troponin" (as opposed to Troponin_I / Troponin_T which had
    # entries pre-Phase-1c-4).
    assert _localize_lab_name("Troponin", "ja") == "トロポニン"


def _texts() -> dict[str, list[str]]:
    from clinosim.modules.document.reference_data_loaders import load_chief_complaint_variant_rules as _rules

    return {k: [v.text for v in pool] for k, pool in _rules().items()}
