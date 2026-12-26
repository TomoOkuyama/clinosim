"""clinosim's wording replaces an awkward SNOMED CT preferred term in ``text``, never in ``coding.display``."""

from __future__ import annotations

import pytest

from clinosim.codes import display
from clinosim.locale.snomed_policy import snomed_text, snomed_wording
from clinosim.modules.output.fhir_r4.lib.common import dual_slot_concept

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("code", ["105542008", "394914008", "160266009", "271807003"])
def test_text_is_reworded_and_display_is_not(code: str) -> None:
    wording = snomed_wording(code, "en")
    concept = dual_slot_concept("snomed-ct", code, "en")
    assert wording and concept["text"] == wording == snomed_text(code, "en")
    assert concept["coding"][0]["display"] == display("snomed-ct", code, "en") != wording


def test_japanese_wording_is_untouched() -> None:
    assert snomed_wording("105542008", "ja") == ""
    assert snomed_text("105542008", "ja") == "非飲酒者"
