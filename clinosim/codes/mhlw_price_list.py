"""Reads the Japanese names and strengths of the YJ drug products from the ministry's price list, which clinosim
bundles as the ministry published it.

The list (source ``yj-mhlw-price-list``: 薬価基準収載品目リスト, four Excel workbooks under
``clinosim/codes/upstream/``) carries, for every product covered by the health insurance, its 12-character YJ code
(薬価基準収載医薬品コード), its name (品名) and its strength (規格). ``codes/data/yj.yaml`` keeps the YJ codes clinosim
uses and its own English wording and no Japanese name: the name of a code in Japanese output is the 品名 of its row
here, and a YJ code is *verified* when the list holds it (:func:`is_listed`). A product that has no price under the
insurance (a vaccine, for example) is not in the list, so clinosim holds no code for it.

Reading goes through :mod:`clinosim.codes.upstream` (an ``xlsx`` file, checked against its SHA-256 on the first read,
one parse per process); only the rows of the YJ codes of ``yj.yaml`` are held. The one rule of this module is how a
strength is read from a 規格 cell (:func:`strength_mg`). The rules for upstream files are in
``docs/design-guides/upstream-files-spec.md``.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from clinosim.codes import sources as _sources
from clinosim.codes import upstream
from clinosim.datafiles import load_data_yaml

__all__ = [
    "NAME_COLUMN",
    "SOURCE",
    "SPEC_COLUMN",
    "files",
    "is_listed",
    "japanese_names",
    "listed",
    "load_registry_codes",
    "strength_mg",
]

SOURCE = "yj-mhlw-price-list"
NAME_COLUMN = "品名"
SPEC_COLUMN = "規格"
REGISTRY_FILE = Path(__file__).resolve().parent / "data" / "yj.yaml"

_FULL_WIDTH = str.maketrans("０１２３４５６７８９．，", "0123456789.,")
_AMOUNT = re.compile(r"^([0-9][0-9,]*(?:\.[0-9]+)?)(ｍｇ|μｇ|ｇ)")
_TO_MG = {"ｍｇ": 1.0, "μｇ": 0.001, "ｇ": 1000.0}


def files() -> list[str]:
    """The names of the workbooks of the list, in the order the manifest gives them."""
    return [entry.file for entry in _sources.source(SOURCE).upstream_files]


@cache
def load_registry_codes() -> frozenset[str]:
    """The YJ codes of ``yj.yaml``: the only rows of the list that clinosim holds."""
    return frozenset(str(code) for code in (load_data_yaml(REGISTRY_FILE).get("codes") or {}))


@cache
def listed() -> dict[str, dict[str, str]]:
    """``{YJ code: row}`` of the list for the codes of ``yj.yaml``, every workbook read once per process. A row is
    ``{column name: cell text}`` as the workbook holds it (full-width characters kept)."""
    wanted = load_registry_codes()
    rows: dict[str, dict[str, str]] = {}
    for name in files():
        rows.update(upstream.table(SOURCE, file=name, keys=wanted))
    return rows


def is_listed(code: str) -> bool:
    """True when the list holds ``code``: the verification of a YJ code clinosim uses."""
    return code in listed()


def japanese_names(codes: list[str] | None = None) -> dict[str, dict[str, str]]:
    """``{code: {"ja": 品名}}`` of those ``codes`` (all the codes of ``yj.yaml`` when omitted) the list holds."""
    rows = listed()
    wanted = rows if codes is None else [c for c in codes if c in rows]
    return {str(code): {"ja": rows[code][NAME_COLUMN]} for code in wanted if rows[code].get(NAME_COLUMN)}


def strength_mg(spec: str) -> float | None:
    """The strength in mg that a 規格 cell states (``２５ｍｇ１錠`` is 25.0, ``０．２５μｇ１カプセル`` is 0.00025), or
    ``None`` when the cell does not start with an amount of mass (a percentage, a volume, units). The unit is the one
    that follows the first number; ｍｇ, μｇ and ｇ are known."""
    found = _AMOUNT.match(spec.strip().translate(_FULL_WIDTH))
    if found is None:
        return None
    return float(found.group(1).replace(",", "")) * _TO_MG[found.group(2)]
