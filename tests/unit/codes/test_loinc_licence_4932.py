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


def test_third_party_instruments_have_no_japanese_rendering() -> None:
    """A code that carries a third-party notice (PHQ-9 and its items, GAD-7, Braden, Barthel...) shows the
    English LOINC name; the PHQ-9 items without a notice in the server data are covered too."""
    codes = _registry()
    for code in [*loinc_external_copyright(), "44250-9", "44255-8"]:
        assert concept_label(code, "ja") is None, code
        assert display("loinc", code, "ja") == codes[code]["en"], code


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
