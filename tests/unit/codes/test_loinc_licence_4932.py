"""LOINC licence conditions (Issue #4932): English displays are LOINC display names (read from the release files),
no Japanese text is stored with a LOINC code, third-party copyright notices are read from the release files and carried
in NOTICE."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from clinosim.codes import display, upstream
from clinosim.codes.concept_labels import concept_label
from clinosim.codes.loinc import loinc_external_copyright

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_CODES = _ROOT / "clinosim" / "codes"
_NOTICE_TEXT = (
    "This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, "
    "Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost "
    "under the license at http://loinc.org/license. LOINC® is a registered United States trademark of "
    "Regenstrief Institute, Inc."
)


def _registry() -> dict[str, dict[str, str]]:
    return yaml.safe_load((_CODES / "data" / "loinc.yaml").read_text(encoding="utf-8"))["codes"]


def _names() -> dict[str, set[str]]:
    """``{code: the display names of the code in the release files}``: the LONG_COMMON_NAME of a test or observation
    code, the DisplayText of an answer code, the PartName or PartDisplayName of a part code."""
    codes = list(_registry())
    out: dict[str, set[str]] = {}
    for code, row in upstream.table("loinc", file="LoincTableCore.csv", keys=codes).items():
        out.setdefault(code, set()).add(row["LONG_COMMON_NAME"])
    for code, row in upstream.table("loinc", file="AnswerList.csv", keys=codes).items():
        out.setdefault(code, set()).add(row["DisplayText"])
    for code, row in upstream.table("loinc", file="Part.csv", keys=codes).items():
        out.setdefault(code, set()).update({row["PartName"], row["PartDisplayName"]})
    return out


def test_every_english_display_is_a_loinc_display_name() -> None:
    names = _names()
    bad = []
    for code in _registry():
        shown = display("loinc", code, "en")
        if shown not in names.get(code, set()):
            bad.append((code, shown))
    assert not bad, f"not a display name of the code in the LOINC 2.83 files: {bad}"


def test_the_loinc_registry_holds_no_text() -> None:
    """No LOINC text, English or other, is stored with a code: the English name is read from the release files and the
    Japanese wording is clinosim's own, in clinosim-observation-label.yaml."""
    extra = {c: sorted(e) for c, e in _registry().items() if e}
    assert not extra, f"text stored with a LOINC code: {extra}"


def test_japanese_is_clinosims_own_concept_wording() -> None:
    table = yaml.safe_load((_CODES / "data" / "clinosim-observation-label.yaml").read_text(encoding="utf-8"))
    codes = _registry()
    for key, concept in table["concepts"].items():
        assert concept["loinc"] in codes, f"{key}: LOINC code {concept['loinc']} is not registered"
    assert display("loinc", "2345-7", "ja") == concept_label("2345-7", "ja") == "血糖"
    assert display("loinc", "2345-7", "en") == "Glucose [Mass/volume] in Serum or Plasma"


def test_instrument_wording_names_the_scale_and_never_renders_an_item() -> None:
    """For a code that carries a third-party notice (and the PHQ-9 items), Japanese is clinosim's short name of the
    scale or total score, or a numbered item label; the Braden subscales show the English LOINC name."""
    import re

    assert concept_label("44249-1", "ja") == "PHQ-9 合計点"
    items = ["44250-9", "44255-8", "44259-0", "44254-1", "44251-7", "44258-2", "44252-5", "44253-3", "44260-8"]
    assert [concept_label(c, "ja") for c in items] == [f"PHQ-9 項目{i}" for i in range(1, 10)]
    for code in ("38222-6", "38229-1", "38223-4", "38224-2", "38225-9", "38226-7"):
        assert concept_label(code, "ja") is None
        assert display("loinc", code, "ja") == display("loinc", code, "en")
    total_names = re.compile(r"(合計点|合計スコア|尺度|インデックス|指示)")
    for code in loinc_external_copyright():
        label = concept_label(code, "ja")
        assert label is None or total_names.search(label) or re.fullmatch(r"PHQ-9 項目\d", label), (code, label)


def test_no_japanese_sentence_renders_a_loinc_question_or_answer() -> None:
    """Question and answer codes carry short concept labels, not a rendering of the LOINC wording."""
    table = yaml.safe_load((_CODES / "data" / "clinosim-observation-label.yaml").read_text(encoding="utf-8"))
    questions = {"88122-7", "88123-5", "93030-5", "96779-4", "89555-7", "68516-4", "69856-3", "69857-1", "69858-9"}
    questions |= {"69859-7", "69860-5", "69861-3"}
    for concept in table["concepts"].values():
        if concept["loinc"] in questions or concept["loinc"].startswith("LA"):
            assert len(concept["ja"]) <= 20 and not concept["ja"].endswith(("か", "ますか")), concept


def test_every_notice_is_recorded_for_a_registered_code_and_carried_in_notice_file() -> None:
    notices = loinc_external_copyright()
    assert len(notices) == 22
    assert set(notices) <= set(_registry())
    notice_file = " ".join((_ROOT / "NOTICE").read_text(encoding="utf-8").split())
    missing = [c for c, text in notices.items() if " ".join(text.split()) not in notice_file]
    assert not missing, f"third-party LOINC notices missing from NOTICE: {missing}"


def test_notice_carries_the_loinc_notice_verbatim() -> None:
    assert _NOTICE_TEXT in " ".join((_ROOT / "NOTICE").read_text(encoding="utf-8").split())


def test_the_code_count_in_the_inventory_is_the_registry_count() -> None:
    n = len(_registry())
    for name in ("THIRD_PARTY_TERMINOLOGIES.md", "THIRD_PARTY_TERMINOLOGIES.ja.md"):
        assert f"{n} codes" in (_ROOT / name).read_text(encoding="utf-8").replace("の ", " ").replace("  ", " ") or (
            f"{n} コード" in (_ROOT / name).read_text(encoding="utf-8")
        ), name
