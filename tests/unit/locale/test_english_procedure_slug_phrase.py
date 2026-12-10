"""An English procedure name given as a protocol slug reads as the procedure
phrase table's English entry, never as the slug (found by the slug guard on
a US cohort: "NIV_BiPAP" in Procedure and Composition text)."""

from clinosim.locale.free_text import localize_procedure_name


def test_slug_with_an_english_phrase_reads_as_the_phrase() -> None:
    assert localize_procedure_name("NIV_BiPAP", "en") == "Noninvasive positive pressure ventilation (BiPAP)"
    assert localize_procedure_name("therapeutic_anticoagulation", "en") == "Therapeutic anticoagulation"


def test_japanese_and_plain_english_names_are_unchanged() -> None:
    assert localize_procedure_name("NIV_BiPAP", "ja") == "非侵襲的陽圧換気 (BiPAP)"
    assert localize_procedure_name("Hemodialysis", "en") == "Hemodialysis"
    assert localize_procedure_name("IV_access: 18G", "en") == "IV access: 18G"


def test_slug_with_its_setting_keeps_the_setting() -> None:
    assert (
        localize_procedure_name("NIV_BiPAP (IPAP 14 / EPAP 6 cmH2O)", "en")
        == "Noninvasive positive pressure ventilation (BiPAP) (IPAP 14 / EPAP 6 cmH2O)"
    )
