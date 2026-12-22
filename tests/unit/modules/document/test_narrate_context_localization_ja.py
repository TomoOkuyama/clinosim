"""JA context localization helpers (session-88j Phase B).

These helpers translate CIF enum-style tokens (mild/moderate/severe,
nasal_cannula, walk_in, low_risk, barthel_full, Creatinine, …) into
natural Japanese so they never leak into the LLM prompt as raw English
under target_language=ja.

The v14 review (seed=300 vLLM FP8 narrate) found 165 unique EN tokens
in the JA output — the largest offenders were severity labels (mild
634, moderate 442) and device names (nasal_cannula 155). Every case
below is anchored on one of those observed leaks.
"""

from __future__ import annotations

import pytest

from clinosim.locale.loader import lab_display
from clinosim.modules.document.narrative._replacement_localization import localize_oxygen_device, localize_token
from clinosim.modules.document.narrative.replacement_strategy import (
    _render_abnormal_labs,
    _render_chronic_list,
    _render_supplemental_oxygen_today,
)


def _localize_severity_ja(raw: str) -> str:
    return localize_token(raw, "severity", "ja")


def _localize_oxygen_device_ja(raw: str) -> str:
    return localize_oxygen_device(raw, "ja")


def _localize_arrival_mode_ja(raw: str) -> str:
    return localize_token(raw, "arrival_mode", "ja")


def _localize_risk_level_ja(raw: str) -> str:
    return localize_token(raw, "risk_level", "ja")


def _localize_barthel_band_ja(raw: str) -> str:
    return localize_token(raw, "barthel_band", "ja")


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("mild", "軽度"),
        ("moderate", "中等度"),
        ("severe", "重度"),
        ("very severe", "最重度"),
        ("very_severe", "最重度"),
        ("critical", "重篤"),
        ("MILD", "軽度"),  # case-insensitive
        ("Moderate", "中等度"),
    ],
)
def test_severity_ja_mapping(raw, expected):
    assert _localize_severity_ja(raw) == expected


@pytest.mark.unit
def test_severity_ja_unknown_returns_input():
    # Safe fallback: an unmapped severity token must not disappear.
    assert _localize_severity_ja("mild-to-moderate") == "mild-to-moderate"


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("nasal_cannula", "鼻カニューラ"),
        ("oxygen_mask", "酸素マスク"),
        ("non_rebreather", "リザーバー付き酸素マスク"),
        ("high_flow_nc", "ハイフローネーザルカニューラ"),
        ("room_air", "大気吸入"),
        ("mechanical_ventilation", "人工呼吸器"),
        ("CPAP", "CPAP"),  # kept as-is (JA standard)
        ("BiPAP", "BiPAP"),
    ],
)
def test_oxygen_device_ja_mapping(raw, expected):
    assert _localize_oxygen_device_ja(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("walk_in", "独歩来院"),
        ("walk-in", "独歩来院"),
        ("Walk-in", "独歩来院"),
        ("ambulance", "救急車搬送"),
        ("helicopter", "ドクターヘリ搬送"),
        ("transfer", "転院搬送"),
    ],
)
def test_arrival_mode_ja_mapping(raw, expected):
    assert _localize_arrival_mode_ja(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("low_risk", "低リスク"),
        ("moderate_risk", "中等度リスク"),
        ("high_risk", "高リスク"),
        ("very_high_risk", "非常に高リスク"),
    ],
)
def test_risk_level_ja_mapping(raw, expected):
    assert _localize_risk_level_ja(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("barthel_full", "Barthel 自立"),
        ("barthel_moderate", "Barthel 部分介助"),
        ("barthel_dependent", "Barthel 全介助"),
    ],
)
def test_barthel_band_ja_mapping(raw, expected):
    assert _localize_barthel_band_ja(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Creatinine", "クレアチニン"),
        ("Glucose", "血糖"),
        ("Lactate", "乳酸"),
        ("Albumin", "アルブミン"),
        ("Sodium", "ナトリウム"),
        ("Potassium", "カリウム"),
        ("creatinine", "クレアチニン"),
        # Kept as-is: standard abbreviations used in JA medical practice.
        ("BUN", "BUN"),
        ("CRP", "CRP"),
        ("BNP", "BNP"),
        ("WBC", "WBC"),
        ("HbA1c", "HbA1c"),
        ("eGFR", "eGFR"),
        ("Cr", "Cr"),
        ("Na", "Na"),
        ("K", "K"),
        ("PT-INR", "PT-INR"),
        ("PT_INR", "PT-INR"),
    ],
)
def test_lab_name_ja_mapping(raw, expected):
    assert lab_display(raw, "ja") == expected


@pytest.mark.unit
def test_render_chronic_list_ja_localizes_severity():
    """Severity in chronic list must be JA when lang='ja'."""
    chronic = [
        {"code": "本態性高血圧", "stage": "Stage 1", "severity": "mild"},
        {"code": "心不全", "stage": "NYHA III", "severity": "moderate"},
        {"code": "COPD", "stage": "GOLD 3", "severity": "severe"},
    ]
    ja = _render_chronic_list(chronic, lang="ja", country="US")
    assert "軽度" in ja
    assert "中等度" in ja
    assert "重度" in ja
    # Ensure the severity ENGLISH tokens are gone
    assert "mild" not in ja
    assert "moderate" not in ja
    assert "severe" not in ja
    # Ensure stage tokens are preserved as-is
    assert "Stage 1" in ja
    assert "NYHA III" in ja
    assert "GOLD 3" in ja


@pytest.mark.unit
def test_render_chronic_list_en_leaves_severity_untranslated():
    chronic = [{"code": "essential HTN", "severity": "mild"}]
    en = _render_chronic_list(chronic, lang="en", country="US")
    assert "mild" in en
    assert "軽度" not in en


# ----- Issue #1445: ICD code → display resolution to prevent LLM hallucination -----
#
# When the LLM narrative pass receives ``chronic_conditions`` as bare
# codes (``{"code": "G20", "system": "icd-10-cm"}``) with no paired
# display, the model resolves the label from parametric memory and can
# emit factually wrong pairings — observed on p=100 H100 verify: G20
# (Parkinson's disease) rendered as "glaucoma" (correctly H40). Fix:
# ``_render_chronic_list`` resolves display via ``code_lookup`` when the
# entry carries a ``system`` field, so the prompt receives an
# unambiguous ``display (code, stage, severity)`` string that the LLM
# uses verbatim.


@pytest.mark.unit
def test_render_chronic_list_resolves_icd_display_en():
    """G20 must render with its name, not just 'G20'. Issue #2994: the code
    is the one the US output emits for it (G20.C), named by its label."""
    chronic = [{"code": "G20", "system": "icd-10-cm", "severity": "mild"}]
    en = _render_chronic_list(chronic, lang="en", country="US")
    assert "Parkinson" in en, f"expected 'Parkinson' in {en!r}"
    assert "(G20.C)" in en, f"expected '(G20.C)' in {en!r}"
    assert "mild" in en


@pytest.mark.unit
def test_render_chronic_list_resolves_icd_display_ja():
    """Same case, JA locale — display must be the JA name."""
    chronic = [{"code": "G20", "system": "icd-10-cm", "severity": "mild"}]
    ja = _render_chronic_list(chronic, lang="ja", country="JP")
    assert "パーキンソン" in ja, f"expected 'パーキンソン' in {ja!r}"
    assert "(G20)" in ja
    assert "軽度" in ja


@pytest.mark.unit
def test_render_chronic_list_legacy_no_system_passes_through():
    """Backward compat: entries without a ``system`` field render as
    before (code echo only). Legacy CIFs that stored resolved labels
    directly in ``code`` (e.g. ``code = 'essential HTN'``) must not
    trigger a spurious lookup."""
    chronic = [{"code": "essential HTN", "severity": "mild"}]
    en = _render_chronic_list(chronic, lang="en", country="US")
    # No paired display appended when system is absent.
    assert "essential HTN" in en
    # No accidental duplicate resolution (would produce
    # "essential HTN (essential HTN)" if lookup fired without system gate).
    assert en.count("essential HTN") == 1


@pytest.mark.unit
def test_render_chronic_list_unknown_code_falls_back_cleanly():
    """When ``code_lookup`` cannot resolve a code (fictional / unmapped),
    ``code_lookup`` echoes the code back. The renderer must detect that
    and avoid emitting a redundant ``CODE (CODE)`` string."""
    chronic = [{"code": "ZZZ99", "system": "icd-10-cm", "severity": "mild"}]
    en = _render_chronic_list(chronic, lang="en", country="US")
    # Echoed code = no true display; renderer should skip the paren-display.
    assert "ZZZ99 (ZZZ99)" not in en
    assert "ZZZ99" in en
    assert "mild" in en


@pytest.mark.unit
def test_render_chronic_list_multiple_icd_codes_all_resolved():
    """Sanity: several conditions with system all render display + code."""
    chronic = [
        {"code": "I10", "system": "icd-10-cm"},
        {"code": "N18", "system": "icd-10-cm", "stage": "CKD G4"},
        {"code": "C34", "system": "icd-10-cm"},
    ]
    en = _render_chronic_list(chronic, lang="en", country="US")
    # I10 with N18 → hypertensive CKD (Issue #5089), N18 → chronic kidney, C34 → lung.
    # Issue #2994: the codes are the ones the US output emits.
    for token in ("hypertensive ckd", "(I12.9)", "(N18.9)", "CKD G4", "(C34.90)"):
        assert token.lower() in en.lower(), f"missing {token!r} in {en!r}"


@pytest.mark.unit
def test_render_supplemental_oxygen_today_ja_localizes_device():
    vitals = [
        {
            "day": 2,
            "on_supplemental_oxygen": True,
            "oxygen_delivery_device": "nasal_cannula",
            "oxygen_flow_rate_lpm": 2.5,
        }
    ]
    ja = _render_supplemental_oxygen_today(vitals, day_index=2, encounter=None, lang="ja")
    assert "鼻カニューラ" in ja
    assert "nasal_cannula" not in ja
    assert "2.5 L/min" in ja


@pytest.mark.unit
def test_render_supplemental_oxygen_today_en_names_the_device():
    vitals = [
        {
            "day": 2,
            "on_supplemental_oxygen": True,
            "oxygen_delivery_device": "nasal_cannula",
            "oxygen_flow_rate_lpm": 2.5,
        }
    ]
    en = _render_supplemental_oxygen_today(vitals, day_index=2, encounter=None, lang="en")
    # Issue #2449: English names the device instead of printing its slug.
    assert "nasal cannula" in en
    assert "nasal_cannula" not in en
    assert "鼻カニューラ" not in en


@pytest.mark.unit
def test_render_abnormal_labs_ja_localizes_full_english_names():
    labs = [
        {"day": 0, "lab_name": "Creatinine", "value": 1.42, "unit": "mg/dL", "flag": "H"},
        {"day": 0, "lab_name": "Glucose", "value": 214.0, "unit": "mg/dL", "flag": "H"},
        {"day": 0, "lab_name": "Sodium", "value": 130.0, "unit": "mmol/L", "flag": "L"},
        # Standard abbreviations must be kept as-is (JA medical convention).
        {"day": 0, "lab_name": "BUN", "value": 45, "unit": "mg/dL", "flag": "H"},
        {"day": 0, "lab_name": "CRP", "value": 12.4, "unit": "mg/L", "flag": "H"},
    ]
    ja = _render_abnormal_labs(labs, day_index=0, lang="ja")
    assert "クレアチニン" in ja
    assert "血糖" in ja
    assert "ナトリウム" in ja
    # No English full-word leak
    assert "Creatinine" not in ja
    assert "Glucose" not in ja
    assert "Sodium" not in ja
    # Kept-as-is checks
    assert "BUN" in ja
    assert "CRP" in ja
    # Numeric values + flags preserved verbatim
    assert "1.42" in ja
    assert "214 mg/dL" in ja
    assert "[H]" in ja
    assert "[L]" in ja


@pytest.mark.unit
def test_render_abnormal_labs_en_unchanged():
    labs = [{"day": 0, "lab_name": "Creatinine", "value": 1.42, "unit": "mg/dL", "flag": "H"}]
    en = _render_abnormal_labs(labs, day_index=0, lang="en")
    assert "creatinine 1.42 mg/dL" in en
    assert "クレアチニン" not in en


@pytest.mark.unit
def test_render_chronic_list_names_us_dementia_by_the_coded_condition():
    """Issue #2994: the internal dementia key F00 is coded F03.90 in US output."""
    en = _render_chronic_list([{"code": "F00", "system": "icd-10-cm", "stage": "CDR 2"}], lang="en", country="US")
    assert "Alzheimer" not in en
    assert "Dementia (F03.90) (CDR 2)" in en
