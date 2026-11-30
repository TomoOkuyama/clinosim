"""The ACE-I / ARB hold reasons of the AKI protocol cite the KDIGO 2012 section that supports them (#4244).

KDIGO 2012 Recommendation 3.5.2 is "We suggest not using fenoldopam to prevent or
treat AKI"; the statement the holds rely on (discontinuation of all potentially
nephrotoxic drugs) is in the text of Chapter 3.2 (General supportive management
of patients with AKI), which carries no numbered recommendation.
"""

from __future__ import annotations

from clinosim.locale.loader import hold_reason_display, load_medication_hold_reasons
from clinosim.modules.disease.protocol import load_disease_protocol

_RAAS_DRUGS = {"Enalapril", "Losartan"}


def _raas_reasons() -> list[str]:
    protocol = load_disease_protocol("acute_kidney_injury")
    return [h["reason"] for h in protocol.medication_holds if _RAAS_DRUGS & set(h["drugs"])]


def test_raas_hold_reasons_cite_chapter_3_2_not_fenoldopam_section() -> None:
    reasons = _raas_reasons()
    assert len(reasons) == 2
    for reason in reasons:
        assert "3.5.2" not in reason
        assert "KDIGO 2012, Chapter 3.2" in reason


def test_raas_hold_reasons_render_the_section_in_both_languages() -> None:
    for reason in _raas_reasons():
        for lang in ("en", "ja"):
            shown = hold_reason_display(reason, lang)
            assert shown != reason, f"{lang}: reason has no display entry"
            assert "3.5.2" not in shown
            assert "3.2" in shown


def test_no_hold_reason_display_entry_cites_the_fenoldopam_section() -> None:
    for key, entry in load_medication_hold_reasons().items():
        assert "3.5.2" not in key
        assert "3.5.2" not in entry["en"] and "3.5.2" not in entry["ja"]
