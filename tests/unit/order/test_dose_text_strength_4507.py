"""The strength parser of ``order/dose_text.py`` (Issue #4507).

Each named variant is the exact pattern one caller used before the parsers were
gathered into one module, so the same text gives the same match and the same
rewrite as before. The tests pin:

* each variant's result on representative dose texts (written out by hand);
* each variant against the frozen former pattern on every string of the shipped
  YAML files that holds a digit (the characterization corpus);
* that no module outside ``dose_text.py`` defines its own strength pattern.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

import clinosim
from clinosim.modules.order import dose_text
from clinosim.modules.order.dose_text import StrengthVariant, parse_strength, rewrite_dose

ROOT = Path(clinosim.__file__).parent

# The patterns as the callers wrote them before Issue #4507 (frozen copies).
FORMER = {
    StrengthVariant.MG_ONLY: re.compile(r"(\d+(?:\.\d+)?)\s*mg\b", re.IGNORECASE),
    StrengthVariant.MG_ONLY_ANCHORED: re.compile(r"^\s*(\d+(?:\.\d+)?)\s*mg\b", re.IGNORECASE),
    StrengthVariant.MG_OR_G: re.compile(r"(\d+(?:\.\d+)?)\s*(mg|g)\b", re.IGNORECASE),
    StrengthVariant.COMBINATION: re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*(mg|g)\b", re.IGNORECASE),
    StrengthVariant.VOLUME: re.compile(r"(\d+(?:\.\d+)?)\s*(mL|L)\b", re.IGNORECASE),
    StrengthVariant.RATE_ML_H: re.compile(r"\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\s*mL/h\b", re.IGNORECASE),
    StrengthVariant.MG_PER_KG: re.compile(r"(\d+(?:\.\d+)?)\s*mg\s*/\s*kg\b", re.IGNORECASE),
    StrengthVariant.NARRATIVE_UNITS: re.compile(r"(\d+(?:\.\d+)?)\s*(mg|mcg|μg|g|units?|IU|mL)\b", re.IGNORECASE),
    # Issue #4509: the order engine's parse_dose_string and the FHIR MAR parser
    StrengthVariant.ORDER_FIRST_QUANTITY: re.compile(
        r"\d+(?:\.\d+)?\s*(?:mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%|mEq(?!\s*/\s*m?L\b))", re.IGNORECASE
    ),
    StrengthVariant.ORDER_RATE_ANCHORED: re.compile(
        r"(\d+(?:\.\d+)?)\s*((?:mg|mcg|ug|mL|U|units|IU|mEq)\s*/\s*(?:kg/)?(?:min|hr|h))\b", re.IGNORECASE
    ),
    StrengthVariant.ORDER_PER_BODY: re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg/m2|mg/kg|mcg/kg|mcg/m2|ug/kg|U/kg|IU/kg|units/kg)\b", re.IGNORECASE
    ),
    StrengthVariant.ORDER_COMBINATION_FIRST: re.compile(
        r"(\d+(?:\.\d+)?)\s*/\s*\d+(?:\.\d+)?\s*(mg|g|mcg|ug)\b", re.IGNORECASE
    ),
    StrengthVariant.ORDER_AMOUNT: re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%|puffs?|vials?\b|tablets?\b|tabs?\b|capsules?\b|caps?\b|mEq(?!\s*/\s*m?L\b))",
        re.IGNORECASE,
    ),
    StrengthVariant.MAR_AMOUNT: re.compile(
        r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%)\b(\s*/\s*[A-Za-z0-9²]+)?", re.IGNORECASE
    ),
    StrengthVariant.ML_PER_KG_BOLUS: re.compile(r"(\d+(?:\.\d+)?)\s*mL/kg\s+bolus", re.IGNORECASE),
}

# Variants whose caller applied the former pattern with ``re.match`` (at the
# text's start); the variant writes that anchor as a leading ``^``. The former
# ``MG_ONLY_ANCHORED`` already wrote its ``^``.
MATCHED_AT_START = {StrengthVariant.ORDER_RATE_ANCHORED}


def test_every_variant_has_a_frozen_former_pattern() -> None:
    assert set(FORMER) == set(StrengthVariant)


def _shape(m: re.Match[str] | None) -> tuple[str, tuple[str | None, ...], tuple[int, int]] | None:
    return None if m is None else (m.group(0), m.groups(), m.span())


# (variant, text, expected (matched text, groups) or None)
PINNED = [
    (StrengthVariant.MG_ONLY, "Ibuprofen 600mg PO", ("600mg", ("600",))),
    (StrengthVariant.MG_ONLY, "Atorvastatin 40 MG", ("40 MG", ("40",))),
    (StrengthVariant.MG_ONLY, "Ceftriaxone 1g IV", None),
    (StrengthVariant.MG_ONLY, "Acetaminophen 12.5mg/kg", ("12.5mg", ("12.5",))),
    (StrengthVariant.MG_ONLY, "Insulin 10mgx", None),
    (StrengthVariant.MG_ONLY_ANCHORED, "20mg daily", ("20mg", ("20",))),
    (StrengthVariant.MG_ONLY_ANCHORED, "  40 mg", ("  40 mg", ("40",))),
    (StrengthVariant.MG_ONLY_ANCHORED, "Atorvastatin 40mg", None),
    (StrengthVariant.MG_OR_G, "Piperacillin-tazobactam 4.5g IV q6h", ("4.5g", ("4.5", "g"))),
    (StrengthVariant.MG_OR_G, "Vancomycin 1250 mg IV", ("1250 mg", ("1250", "mg"))),
    (StrengthVariant.MG_OR_G, "Heparin 5000 units", None),
    (StrengthVariant.COMBINATION, "Amoxicillin-clavulanate 875/125mg PO bid", ("875/125mg", ("875", "125", "mg"))),
    (StrengthVariant.COMBINATION, "Piperacillin-tazobactam 4 / 0.5 g", ("4 / 0.5 g", ("4", "0.5", "g"))),
    (StrengthVariant.COMBINATION, "Ibuprofen 400mg", None),
    (StrengthVariant.VOLUME, "Normal saline 1000mL bolus", ("1000mL", ("1000", "mL"))),
    (StrengthVariant.VOLUME, "Lactated Ringer's 1 L IV", ("1 L", ("1", "L"))),
    (StrengthVariant.VOLUME, "Normal saline 125 mL/h", ("125 mL", ("125", "mL"))),
    (StrengthVariant.RATE_ML_H, "Normal saline 80-125 mL/h IV", ("80-125 mL/h", ())),
    (StrengthVariant.RATE_ML_H, "D5W 75mL/h", ("75mL/h", ())),
    (StrengthVariant.RATE_ML_H, "Normal saline 1000mL bolus", None),
    (StrengthVariant.MG_PER_KG, "Vancomycin 15mg/kg IV q12h", ("15mg/kg", ("15",))),
    (StrengthVariant.MG_PER_KG, "Gentamicin 5 mg / kg", ("5 mg / kg", ("5",))),
    (StrengthVariant.MG_PER_KG, "Vancomycin 1g IV", None),
    (StrengthVariant.NARRATIVE_UNITS, "81mg PO daily", ("81mg", ("81", "mg"))),
    (StrengthVariant.NARRATIVE_UNITS, "8.4 g", ("8.4 g", ("8.4", "g"))),
    (StrengthVariant.NARRATIVE_UNITS, "Heparin 5000 units SC q8h", ("5000 units", ("5000", "units"))),
    (StrengthVariant.NARRATIVE_UNITS, "Levothyroxine 50mcg", ("50mcg", ("50", "mcg"))),
    (StrengthVariant.NARRATIVE_UNITS, "Insulin 10 IU", ("10 IU", ("10", "IU"))),
    (StrengthVariant.NARRATIVE_UNITS, "as directed", None),
]


@pytest.mark.parametrize(("variant", "text", "expected"), PINNED)
def test_variant_result_on_representative_text(variant, text, expected) -> None:
    m = parse_strength(text, variant=variant)
    assert (None if m is None else (m.group(0), m.groups())) == expected


# (variant, text, replacement, expected text)
PINNED_REWRITES = [
    (StrengthVariant.MG_ONLY, "Ibuprofen 800mg PO 800mg", "600mg", "Ibuprofen 600mg PO 800mg"),
    (StrengthVariant.MG_OR_G, "Cefepime 2g IV q8h", "1g", "Cefepime 1g IV q8h"),
    (StrengthVariant.MG_PER_KG, "Vancomycin 15mg/kg IV", "1000mg", "Vancomycin 1000mg IV"),
    (StrengthVariant.RATE_ML_H, "Normal saline 80-125 mL/h IV", "40 mL/h", "Normal saline 40 mL/h IV"),
    (StrengthVariant.MG_OR_G, "as directed", "1g", "as directed"),
]


@pytest.mark.parametrize(("variant", "text", "replacement", "expected"), PINNED_REWRITES)
def test_rewrite_replaces_the_first_strength(variant, text, replacement, expected) -> None:
    assert rewrite_dose(text, replacement, variant=variant) == expected


def _strings(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


def _shipped_dose_texts() -> list[str]:
    texts: set[str] = set()
    for path in sorted(ROOT.rglob("*.yaml")):
        with path.open(encoding="utf-8") as fh:
            for doc in yaml.safe_load_all(fh):
                texts.update(s for s in _strings(doc) if any(c.isdigit() for c in s))
    return sorted(texts)


@pytest.fixture(scope="module")
def shipped_texts() -> list[str]:
    texts = _shipped_dose_texts()
    assert len(texts) > 1000  # the corpus is the shipped data, not an empty walk
    return texts


@pytest.mark.parametrize("variant", list(StrengthVariant))
def test_variant_equals_former_pattern_on_shipped_texts(variant: StrengthVariant, shipped_texts: list[str]) -> None:
    former = FORMER[variant]
    caret = "^" if variant in MATCHED_AT_START else ""
    assert dose_text._PATTERNS[variant].pattern == caret + former.pattern
    assert dose_text._PATTERNS[variant].flags == former.flags
    matched = 0
    for text in shipped_texts:
        new = parse_strength(text, variant=variant)
        anchored = variant is StrengthVariant.MG_ONLY_ANCHORED or variant in MATCHED_AT_START
        old = former.match(text) if anchored else former.search(text)
        assert _shape(new) == _shape(old), text
        if variant not in MATCHED_AT_START:  # the former caller never rewrote with it
            assert rewrite_dose(text, "<X>", variant=variant) == former.sub("<X>", text, count=1), text
        matched += new is not None
    assert matched > 0  # every variant meets at least one shipped text


# Dose-shaped patterns left outside ``dose_text.py`` on purpose: per-kg / per-m²
# units and their maximum (``absolute_dose.py``, parsed with the order's unit), the
# administered rate of a FHIR administration, and a name check that is not a
# parser (``encounter/protocol.py``). The per-kg bolus volume of the order engine
# moved to ``ML_PER_KG_BOLUS`` (Issue #4509).
ALLOWED = {
    ("modules/order/absolute_dose.py", "_PER_UNIT"),
    ("modules/order/absolute_dose.py", "_WRITTEN_MAXIMUM"),
    ("modules/order/absolute_dose.py", "_PER_KG_RATE"),
    ("modules/output/fhir_r4/medications/medications.py", "_GIVEN_RATE"),
    ("modules/encounter/protocol.py", "DOSE_IN_NAME"),
}
_STRENGTH_REGEX = re.compile(r"re\.compile\(.*(mg|mcg|g\\b|mL|units?|IU)")
_ASSIGNED = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?::[^=]+)?=")


def test_no_strength_pattern_outside_dose_text() -> None:
    found = set()
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "modules/order/dose_text.py":
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if _STRENGTH_REGEX.search(line):
                name = _ASSIGNED.match(line)
                found.add((rel, name.group(1) if name else line.strip()))
    assert found - ALLOWED == set(), "parse a strength with clinosim.modules.order.dose_text.parse_strength"
    assert ALLOWED - found == set(), "an allowed pattern is gone: drop it from ALLOWED"
