"""The Plan line of a drug held at an earlier encounter reads for every hold
reason, in both languages (Issue #4428).

A logged hold reason is a noun phrase ("renal function impairment"), a clause
("anticoagulant stopped in hospital for bleeding, not resumed at discharge") or
a sentence of the reason table ("Lactate at or above the threshold: metformin
held (lactic acidosis risk)"). The line therefore states it as a sentence of its
own ("Reason: ...", 「理由: ...」) and never inserts it into "held for {reason}"
or 「{reason}のため保留」.
"""

from __future__ import annotations

import re

import pytest

from clinosim.locale.i18n import t
from clinosim.locale.loader import hold_reason_display, load_medication_hold_reasons

pytestmark = pytest.mark.unit

_LINE_PHRASES = (
    "outpatient_results.hold_resumed",
    "outpatient_results.hold_continued",
    "outpatient_results.hold_stopped",
)
_SPAN_PHRASES = tuple(f"{p}_span" for p in _LINE_PHRASES)
# The discharge hold reasons the simulator writes as ``order_intent`` phrases
# (``simulator/discharge_rx.py``, ``complication_actions.yaml`` ``discharge_hold``).
_ORDER_INTENT_REASONS = (
    "renal_impairment",
    "renal_contraindicated_crcl",
    "antibiotic_stopped_for_complication",
    "held_antithrombotic_not_restarted",
    "held_anticoagulant_not_resumed",
    "intracranial_hemorrhage_during_stay",
)
# A reason inserted into a clause-taking frame: "...ないのため", "...中止のため".
_BROKEN_JA = re.compile(r"(ない|しない|中止|保留|再開)のため|のためのため")
_BROKEN_EN = re.compile(r"\b(held|stopped) on \S+ for ")


def _reasons(lang: str) -> list[str]:
    from_intent = [t(f"order_intent.{key}", lang, crcl="8") for key in _ORDER_INTENT_REASONS]
    from_table = [hold_reason_display(key, lang) for key in load_medication_hold_reasons()]
    return from_intent + from_table


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("phrase", _LINE_PHRASES + _SPAN_PHRASES)
def test_every_hold_reason_reads_in_every_hold_line(phrase: str, lang: str) -> None:
    reasons = _reasons(lang)
    assert len(reasons) > len(_ORDER_INTENT_REASONS)
    for reason in reasons:
        line = t(phrase, lang, drug="Drug", date="2026-02-20", start="2026-02-10", end="2026-02-20", reason=reason)
        assert reason in line
        assert not _BROKEN_JA.search(line), line
        assert not _BROKEN_EN.search(line), line


@pytest.mark.parametrize("lang", ["ja", "en"])
@pytest.mark.parametrize("phrase", _LINE_PHRASES)
def test_the_reason_is_a_sentence_of_its_own(phrase: str, lang: str) -> None:
    """The template puts the reason after "Reason: " / 「理由: 」 and ends it
    with a full stop, so a clause or a noun phrase reads the same."""
    template = t(phrase, lang, drug="{drug}", date="{date}", reason="{reason}")
    label, stop = ("理由: ", "。") if lang == "ja" else ("Reason: ", ".")
    assert f"{label}{{reason}}{stop}" in template


def test_the_clause_reason_of_the_reported_case_reads_in_japanese() -> None:
    reason = t("order_intent.held_antithrombotic_not_restarted", "ja")
    line = t("outpatient_results.hold_continued", "ja", drug="アピキサバン", date="2026-02-20", reason=reason)
    assert line == (
        "アピキサバン: 2026-02-20 に保留。"
        "理由: 出血のため入院中に中止した抗血栓薬を退院時に再開しない。"
        "本日も保留を継続。"
    )
