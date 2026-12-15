"""LOINC licence conditions (Issue #4932): English displays are LOINC display names of the four kinds, no
Japanese text is stored with a LOINC code, third-party copyright notices are recorded and carried in NOTICE."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from clinosim.codes import display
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


def _names_by_kind() -> dict[str, dict[str, set[str]]]:
    """``{code: {kind: names}}`` for the four LOINC display name kinds: the fully specified name or
    LONG_COMMON_NAME (the snapshot ``display``), SHORTNAME, and DisplayName. ConsumerName and related names are not
    display names in the sense of the licence."""
    snapshot = json.loads((_CODES / "authoritative" / "loinc_2_83_tx.json").read_text(encoding="utf-8"))
    out: dict[str, dict[str, set[str]]] = {}
    for concept in snapshot["concept"]:
        kinds: dict[str, set[str]] = {"LONG_COMMON_NAME": {concept["display"]}}
        for des in concept.get("designation") or []:
            if des.get("use") in ("SHORTNAME", "DisplayName"):
                kinds.setdefault(des["use"], set()).add(des["value"])
        out[concept["code"]] = kinds
    return out


def test_every_english_display_is_a_loinc_display_name() -> None:
    names = _names_by_kind()
    bad = []
    for code, entry in _registry().items():
        allowed = set().union(*names.get(code, {}).values()) if code in names else set()
        if entry["en"] not in allowed:
            bad.append((code, entry["en"]))
    assert not bad, f"not a LONG_COMMON_NAME, SHORTNAME or DisplayName of LOINC 2.83: {bad}"


def test_the_loinc_registry_holds_english_only() -> None:
    extra = {c: sorted(set(e) - {"en"}) for c, e in _registry().items() if set(e) - {"en"}}
    assert not extra, f"non-English text stored with a LOINC code: {extra}"


def test_japanese_is_clinosims_own_concept_wording() -> None:
    table = yaml.safe_load((_CODES / "data" / "clinosim-observation-label.yaml").read_text(encoding="utf-8"))
    codes = _registry()
    for key, concept in table["concepts"].items():
        assert concept["loinc"] in codes, f"{key}: LOINC code {concept['loinc']} is not registered"
    assert display("loinc", "2345-7", "ja") == concept_label("2345-7", "ja") == "血糖"
    assert display("loinc", "2345-7", "en") == codes["2345-7"]["en"]


def test_instrument_wording_names_the_scale_and_never_renders_an_item() -> None:
    """For a code that carries a third-party notice (and the PHQ-9 items), Japanese is clinosim's short name of the
    scale or total score, or a numbered item label; the Braden subscales show the English LOINC name."""
    import re

    codes = _registry()
    assert concept_label("44249-1", "ja") == "PHQ-9 合計点"
    items = ["44250-9", "44255-8", "44259-0", "44254-1", "44251-7", "44258-2", "44252-5", "44253-3", "44260-8"]
    assert [concept_label(c, "ja") for c in items] == [f"PHQ-9 項目{i}" for i in range(1, 10)]
    for code in ("38222-6", "38229-1", "38223-4", "38224-2", "38225-9", "38226-7"):
        assert concept_label(code, "ja") is None
        assert display("loinc", code, "ja") == codes[code]["en"]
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
