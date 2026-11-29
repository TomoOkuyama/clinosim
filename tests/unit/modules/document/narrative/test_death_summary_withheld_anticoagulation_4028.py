"""Issue #4028: the death discharge summary states a withheld anticoagulant.

The discharge summary and the progress notes state that an anticoagulant was withheld for a
venous thromboembolism (Issues #3960, #3972). The death discharge summary is built by its own
section builder and did not; its treatment course now carries the same sentence, from
``withheld_anticoagulation_sentence``.
"""

from __future__ import annotations

import pytest

from clinosim.modules.document.narrative import _hospital_course as hc
from clinosim.modules.document.narrative.renderers.section_builders.mortality import build_dds_treatment_course
from tests.unit.modules.document.narrative.test_death_summary_course_3256 import _course, _ctx
from tests.unit.simulator.test_ich_vte_withhold_note_3972 import _withhold_skip

pytestmark = pytest.mark.unit

_SKIPS = [_withhold_skip("DVT", "深部静脈血栓症")]


@pytest.mark.parametrize(("lang", "needle"), [("en", "intracranial hemorrhage"), ("ja", "頭蓋内出血")])
def test_the_death_summary_course_carries_the_withhold_sentence(lang, needle):
    ctx = _ctx(lang)
    ctx.safety_skips = list(_SKIPS)
    sentence, fact = hc.withheld_anticoagulation_sentence(ctx)
    assert sentence and needle in sentence
    text, facts = build_dds_treatment_course(None, ctx)
    assert sentence in text
    assert fact in facts
    # the sentence precedes the closing statement of the course
    closing = "could not be saved" if lang == "en" else "救命に至らなかった"
    assert text.index(sentence) < text.index(closing)
    if lang == "en":
        assert f". {sentence}" in text, "separated from the previous sentence"


@pytest.mark.parametrize("lang", ["en", "ja"])
def test_a_death_stay_without_a_withhold_is_unchanged(lang):
    ctx = _ctx(lang)
    before = _course(ctx)
    ctx.safety_skips = [dict(_SKIPS[0], rule_id="some-other-rule")]
    assert _course(ctx) == before
    assert "ctx.safety_skips" not in build_dds_treatment_course(None, ctx)[1]
