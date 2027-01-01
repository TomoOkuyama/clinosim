"""The two dose-string parsers read a dose text through ``order/dose_text.py``
(Issue #4509).

``parse_dose_string`` (the order engine) and ``_parse_dose_for_mar`` (the FHIR
administration) used to carry their own regular expressions for the strength,
the route, the loading and phased parts and the stated course length. They now
name ``dose_text`` variants. The tests pin:

* each parser against a frozen copy of its former body, over every string of
  the shipped YAML files (the characterization corpus): the same result dict;
* the new route variants, the phase helpers and the per-kg bolus on
  representative texts (written out by hand).

The strength variants themselves are compared with their frozen former
patterns in ``test_dose_text_strength_4507.py``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

import clinosim
from clinosim.codes.route import canonical_route
from clinosim.modules.order.dose_text import (
    RouteVariant,
    first_phase,
    parse_route,
    split_loading_dose,
    stated_course_days,
)
from clinosim.modules.order.engine import (
    _apply_range_cadence,
    _apply_weight_based_bolus,
    _freq_per_day,
    _interval_days_by_token,
    parse_dose_string,
)
from clinosim.modules.output.fhir_r4.lib.dosage import _parse_dose_for_mar
from clinosim.types.encounter import Order, OrderType

ROOT = Path(clinosim.__file__).parent

# --- Frozen copies of the parsers as they were before Issue #4509 -----------------------------------

_OLD_LOADING_THEN = re.compile(r"^(?P<load>.+?)\s+load(?:ing)?(?:\s+dose)?\s*,?\s*then\s+(?P<maint>.+)$", re.IGNORECASE)
_OLD_STATED_COURSE = re.compile(r"\bx\s*(\d+)(?:\s*-\s*(\d+))?\s*days?\b(?!.*\bthen\b)", re.IGNORECASE | re.DOTALL)
_OLD_PHASED_THEN = re.compile(r"^(?P<first>.+?\bx\s*\d+(?:\s*-\s*\d+)?\s*days?)\s*,?\s*then\b.+$", re.IGNORECASE)
_OLD_PER_KG_BOLUS = re.compile(r"(\d+(?:\.\d+)?)\s*mL/kg\s+bolus", re.IGNORECASE)


def _old_split_loading_dose(dose_str: str) -> tuple[str, str] | None:
    m = _OLD_LOADING_THEN.match((dose_str or "").strip())
    return (m.group("load").strip(), m.group("maint").strip()) if m else None


def _old_parse_dose_string(dose_str: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not dose_str:
        return result

    s = dose_str.strip()
    _loading = _old_split_loading_dose(s)
    if _loading:
        s = _loading[1]
    full_text = s
    _phased = _OLD_PHASED_THEN.match(s)
    if _phased:
        s = _phased.group("first")

    first = re.search(
        r"\d+(?:\.\d+)?\s*(?:mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%|mEq(?!\s*/\s*m?L\b))", s, re.IGNORECASE
    )
    m = (
        re.match(
            r"(\d+(?:\.\d+)?)\s*((?:mg|mcg|ug|mL|U|units|IU|mEq)\s*/\s*(?:kg/)?(?:min|hr|h))\b",
            s[first.start() :],
            re.IGNORECASE,
        )
        if first
        else None
    )
    if not m:
        m = re.search(
            r"(\d+(?:\.\d+)?)\s*(mg/m2|mg/kg|mcg/kg|mcg/m2|ug/kg|U/kg|IU/kg|units/kg)\b",
            s,
            re.IGNORECASE,
        )
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)\s*/\s*\d+(?:\.\d+)?\s*(mg|g|mcg|ug)\b", s, re.IGNORECASE)
    if not m:
        m = re.search(
            r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%|puffs?|vials?\b|tablets?\b|tabs?\b|capsules?\b|caps?\b|mEq(?!\s*/\s*m?L\b))",
            s,
            re.IGNORECASE,
        )
    if m:
        try:
            result["dose_quantity"] = float(m.group(1))
            result["dose_unit"] = re.sub(r"\s+", "", m.group(2)).replace("/hr", "/h")
            if result["dose_unit"].lower() in ("puffs", "vials"):
                result["dose_unit"] = result["dose_unit"][:-1]
            # Issue #4908: a count of tablets or capsules is a dose (the former body, extended).
            result["dose_unit"] = {
                "tablets": "tablet",
                "tab": "tablet",
                "tabs": "tablet",
                "caps": "capsule",
                "cap": "capsule",
                "capsules": "capsule",
            }.get(result["dose_unit"].lower(), result["dose_unit"])
        except ValueError:
            pass

    from clinosim.modules.order.absolute_dose import written_maximum

    _max = written_maximum(s)
    if _max is not None:
        result["dose_max_quantity"] = _max

    route_match = re.search(r"\b(PO|IV|SC|IM|SL|PR|NG|inhaled|topical|nebulized)\b", s, re.IGNORECASE)
    if route_match:
        result["route"] = route_match.group(1).upper()

    s_lower = s.lower()
    for token, per_day in _freq_per_day().items():
        if re.search(rf"\b{re.escape(token)}\b", s_lower):
            result["frequency"] = token.upper()
            result["frequency_per_day"] = per_day
            break
    else:
        for token in _interval_days_by_token():
            if re.search(rf"\b{re.escape(token)}\b", s_lower):
                result["frequency"] = token.upper()
                break
        else:
            _apply_range_cadence(s_lower, result)
    if re.search(r"\bprn\b", s_lower):
        result["frequency"] = f"{result.get('frequency', '')} PRN".strip()

    course = _OLD_STATED_COURSE.search(full_text)
    if course:
        result["duration_days"] = int(course.group(2) or course.group(1))

    return result


def _old_parse_dose_for_mar(text: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    if not text:
        return result
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(mg|g|mcg|ug|mL|ml|L|IU|U|unit|units|%)\b(\s*/\s*[A-Za-z0-9²]+)?", text, re.IGNORECASE
    )
    if m and not m.group(3):
        try:
            result["dose_quantity"] = float(m.group(1))
            result["dose_unit"] = m.group(2)
        except ValueError:
            pass
    route_match = re.search(r"\b(PO|IV|SC|IM|SL|PR|NG|inhaled|topical)\b", text, re.IGNORECASE)
    if route_match:
        result["route"] = route_match.group(1).upper()
    return result


def _old_weight_based_bolus(detail: str, weight_kg: float | None) -> tuple[Any, ...] | None:
    m = _OLD_PER_KG_BOLUS.search(detail or "")
    if not m or not weight_kg:
        return None
    return (float(round(float(m.group(1)) * float(weight_kg))), "mL", "once", 1, True)


# --- The characterization corpus: every string of the shipped YAML files ------------------------------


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


@pytest.fixture(scope="module")
def shipped_texts() -> list[str]:
    texts: set[str] = {""}
    for path in sorted(ROOT.rglob("*.yaml")):
        with path.open(encoding="utf-8") as fh:
            for doc in yaml.safe_load_all(fh):
                texts.update(_strings(doc))
    assert len(texts) > 10000  # the corpus is the shipped data, not an empty walk
    return sorted(texts)


def _with_route_token(parsed: dict[str, Any]) -> dict[str, Any]:
    """The former bodies returned the matched word upper-cased; the parser now returns its token
    (Issue #5367: "inhaled" → INH, "nebulized" → NEB)."""
    return {**parsed, "route": canonical_route(parsed["route"])} if "route" in parsed else parsed


def _with_unit_spelling(parsed: dict[str, Any]) -> dict[str, Any]:
    """The former body returned the unit of insulin and heparin as written ("units/min", and "u" for
    "10 units"); the parser now returns "U"."""
    head, slash, rest = str(parsed.get("dose_unit", "")).partition("/")
    return {**parsed, "dose_unit": f"U{slash}{rest}"} if head.lower() in ("u", "unit", "units") else parsed


def _with_frequency_label(parsed: dict[str, Any]) -> dict[str, Any]:
    """The former body returned the cadence upper-cased; the parser now returns it in lower case and
    keeps as-needed as PRN (Issue #5360: "Q6H PRN" → "q6h PRN")."""
    if "frequency" not in parsed:
        return parsed
    words = [word if word == "PRN" else word.lower() for word in parsed["frequency"].split(" ")]
    return {**parsed, "frequency": " ".join(words)}


def test_parse_dose_string_equals_its_former_body_on_shipped_texts(shipped_texts: list[str]) -> None:
    seen = {"dose_quantity": 0, "route": 0, "frequency": 0, "duration_days": 0, "dose_max_quantity": 0}
    for text in shipped_texts:
        new = parse_dose_string(text)
        assert new == _with_unit_spelling(_with_frequency_label(_with_route_token(_old_parse_dose_string(text)))), text
        for key in seen:
            seen[key] += key in new
    # every part of the parser is exercised by the shipped texts
    assert all(seen.values()), seen


def test_parse_dose_for_mar_equals_its_former_body_on_shipped_texts(shipped_texts: list[str]) -> None:
    quantities = routes = 0
    for text in shipped_texts:
        new = _parse_dose_for_mar(text)
        assert new == _with_route_token(_old_parse_dose_for_mar(text)), text
        quantities += "dose_quantity" in new
        routes += "route" in new
    assert quantities and routes


def test_weight_based_bolus_equals_its_former_body_on_shipped_texts(shipped_texts: list[str]) -> None:
    fired = 0
    for text in shipped_texts:
        order = Order(order_type=OrderType.MEDICATION)
        before = (order.dose_quantity, order.dose_unit, order.frequency, order.frequency_per_day, order.single_dose)
        _apply_weight_based_bolus(order, text, 70.0)
        after = (order.dose_quantity, order.dose_unit, order.frequency, order.frequency_per_day, order.single_dose)
        old = _old_weight_based_bolus(text, 70.0)
        assert after == (old if old is not None else before), text
        fired += old is not None
    assert fired


# --- The new named parts, on representative texts ----------------------------------------------------


@pytest.mark.parametrize(
    ("variant", "text", "expected"),
    [
        (RouteVariant.ORDER, "500mg PO BID", "PO"),
        (RouteVariant.ORDER, "2.5mg nebulized q4h", "NEB"),
        (RouteVariant.MAR, "2.5mg nebulized q4h", None),
        (RouteVariant.MAR, "1g iv q24h", "IV"),
        (RouteVariant.ORDER, "Apply topical BID", "TOPICAL"),
        (RouteVariant.ORDER, "IVPB 1g", None),
        (RouteVariant.MAR, "", None),
    ],
)
def test_route_variants(variant: RouteVariant, text: str, expected: str | None) -> None:
    assert parse_route(text, variant=variant) == expected


def test_phase_and_course_parts() -> None:
    assert split_loading_dose("300mg loading, then 75mg PO daily") == ("300mg", "75mg PO daily")
    assert split_loading_dose("0.5mg IV load, then 0.125mg PO daily") == ("0.5mg IV", "0.125mg PO daily")
    assert split_loading_dose("75mg PO daily") is None
    assert first_phase("15mg PO BID x21 days, then 20mg PO daily") == "15mg PO BID x21 days"
    assert first_phase("15mg PO BID x21 days") is None
    assert stated_course_days("500mg PO daily x5-7 days") == 7
    assert stated_course_days("500mg PO daily x 3 days") == 3
    assert stated_course_days("15mg PO BID x21 days, then 20mg PO daily") is None
    assert stated_course_days("500mg PO daily") is None
