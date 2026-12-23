#!/usr/bin/env python3
"""Refresh the JP YJ strength table from the ministry's price list (Issues #4297, #4928).

A YJ code names one product, which fixes its form and strength. ``clinosim/codes/data/yj_strengths.yaml`` lists,
per catalog drug and route class, the products a dose can be coded as (``clinosim.codes.drugs.jp_product_for_dose``):
each product's code and its strength per tablet or capsule in mg. Which products a drug has is clinosim's choice; the
strength of a product is a fact of the list: the number in the 規格 cell of the row of its code in the
薬価基準収載品目リスト that clinosim bundles unmodified (source ``yj-mhlw-price-list``, the workbooks under
``clinosim/codes/upstream/``, read through ``clinosim.codes.upstream``). Nothing is downloaded.

    python scripts/refresh_yj_strengths.py            # rewrite the strengths of the products the table lists
    python scripts/refresh_yj_strengths.py --check    # exit 1 when a product is not in the list or a strength differs
    python scripts/refresh_yj_strengths.py --discover # print listed products of the same family the table lacks

``--discover`` lists, for each drug of the table, the products of the list with the same 8-character ingredient and
dosage-form prefix and the same brand stem (the 品名 without its digits and units) that state one strength per tablet or
capsule and whose strength the table does not have; a product is added to ``yj_strengths.yaml`` and, with clinosim's
English wording, to ``yj.yaml`` by hand. The strength rule is :func:`clinosim.codes.mhlw_price_list.strength_mg`.

Deterministic: sorted output; the list and the table are the only inputs.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

import yaml

from clinosim.codes import mhlw_price_list, upstream

_ROOT = Path(__file__).resolve().parents[1]
_TABLE = _ROOT / "clinosim/codes/data/yj_strengths.yaml"
_YJ12 = re.compile(r"^\d{7}[A-Z]\d{4}$")
_PER_UNIT = re.compile(r"^[\d.,]+(?:ｍｇ|μｇ|ｇ)１(?:錠|カプセル)")
_DIGITS_UNITS = re.compile(r"[\d.]+(mg|μg|g)?")


def _read_list() -> dict[str, dict[str, str]]:
    """YJ code -> its row of the bundled price list (every workbook, every row)."""
    rows: dict[str, dict[str, str]] = {}
    for name in mhlw_price_list.files():
        for code, row in upstream.table(mhlw_price_list.SOURCE, file=name).items():
            if _YJ12.match(code):
                rows[code] = row
    return rows


def _stem(product: str) -> str:
    """The brand stem: 品名 without its digit runs and units, spaces removed, and without 小児用."""
    text = unicodedata.normalize("NFKC", product).replace("µ", "μ")
    return _DIGITS_UNITS.sub("", text).replace(" ", "").replace("小児用", "")


def _strength(row: dict[str, str]) -> float | None:
    """The strength in mg of a row, rounded as the table writes it."""
    value = mhlw_price_list.strength_mg(row[mhlw_price_list.SPEC_COLUMN])
    return None if value is None else round(value, 9)


def refreshed(table: dict, rows: dict[str, dict[str, str]]) -> tuple[dict, list[str]]:
    """The table with the strength of every product read from its row, and the problems found (a code the list does not
    hold, a 規格 that is not an amount of mass)."""
    problems: list[str] = []
    for drug_id, routes in table["drugs"].items():
        for route, products in routes.items():
            for product in products:
                row = rows.get(product["yj"])
                if row is None:
                    problems.append(f"{drug_id}/{route}: {product['yj']} is not in the list")
                    continue
                value = _strength(row)
                if value is None:
                    problems.append(f"{drug_id}/{route}: {product['yj']} 規格 {row['規格']!r} is not an amount of mass")
                    continue
                if abs(value - product["strength"]) > 1e-9 * max(1.0, value):
                    problems.append(f"{drug_id}/{route}: {product['yj']} strength {product['strength']} -> {value}")
                    product["strength"] = value
    return table, problems


def discover(table: dict, rows: dict[str, dict[str, str]]) -> list[str]:
    """The products of the list that belong to the families of the table and whose strength the table lacks."""
    found: list[str] = []
    for drug_id, routes in table["drugs"].items():
        for route, products in routes.items():
            have = {p["strength"] for p in products}
            for product in products:
                base = rows.get(product["yj"])
                if base is None:
                    continue
                for code in sorted(c for c in rows if c[:8] == product["yj"][:8]):
                    row = rows[code]
                    value = _strength(row)
                    if (
                        value is not None
                        and value not in have
                        and _PER_UNIT.match(row[mhlw_price_list.SPEC_COLUMN])
                        and _stem(row[mhlw_price_list.NAME_COLUMN]) == _stem(base[mhlw_price_list.NAME_COLUMN])
                    ):
                        found.append(f"{drug_id}/{route}: {code} {row[mhlw_price_list.NAME_COLUMN]} {value:g} mg")
                        have.add(value)
    return found


def main() -> int:
    """Run the refresh (or the check, or the discovery); the exit status is 1 when ``--check`` finds a problem."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report differences and exit 1; write nothing")
    parser.add_argument("--discover", action="store_true", help="print products of the same families the table lacks")
    args = parser.parse_args()
    text = _TABLE.read_text(encoding="utf-8")
    table = yaml.safe_load(text)
    rows = _read_list()
    if args.discover:
        print("\n".join(discover(table, rows)) or "no further product of the families")
        return 0
    table, problems = refreshed(table, rows)
    print("\n".join(problems) or "every strength equals the 規格 of its row")
    if args.check:
        return 1 if problems else 0
    if problems:
        # rewrite the mapping below the header, keeping the header as it is
        header = text[: text.index("metadata:")]
        _TABLE.write_text(
            header + yaml.safe_dump(table, allow_unicode=True, sort_keys=False, default_flow_style=None),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
