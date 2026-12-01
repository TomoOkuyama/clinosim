#!/usr/bin/env python3
"""Build the JP YJ strength table from the MEDIS HOT master (Issue #4297).

A YJ code names one product, which fixes its form and strength. The drug
catalog (``clinosim/codes/data/drugs.yaml``, ``codes.yj``) holds one code per
drug and route class, chosen for the simulator's usual dose. This script lists,
for every catalog drug whose oral product is a tablet or capsule with a
strength in mg / g / μg, the other strengths of the same product family, so
that ``clinosim.codes.drugs.jp_product_for_dose`` can pick the product a dose
is given as (as ``rxnorm_scd.yaml`` does for the US).

Usage (both masters are the MEDIS archives ``h<YYYYMMDD>.zip``, extracted;
download page https://www2.medis.or.jp/hcode/):

    python scripts/refresh_yj_strengths.py \\
        --source h20260831/MEDIS20260831.TXT \\
        --display-source h20261031/MEDIS20261031.TXT [--dry-run]

``--source`` is the edition ``codes/authoritative/yj_medis_hot_used.json``
records (its metadata is left as it is); ``--display-source`` is the edition
of ``codes/authoritative/yj_medis_hot_20261031.json``, the product-name
snapshot the registry is cross-checked against.

A strength of a drug is listed when the master lists a product that

- has the same 7-digit ingredient and dosage-form prefix (the first 8
  characters) as the catalog's product, and the same brand stem (the 販売名
  without its digits and units: ノルバスク錠 for ノルバスク錠５ｍｇ), so the
  original brand stays the original brand and a generic keeps its maker;
- states one strength per tablet / capsule in 規格単位 (``５ｍｇ１錠``);
- is in both editions, with the same 販売名.

Per strength the product with the lowest 個別医薬品コード is taken, except that
the catalog's own product keeps its strength. It writes:

- ``clinosim/codes/data/yj_strengths.yaml`` — the selection table;
- the missing codes of ``clinosim/codes/data/yj.yaml`` (inserted as text in
  code order, leaving every comment and line untouched);
- the same codes in ``clinosim/codes/authoritative/yj_medis_hot_used.json``
  and ``yj_medis_hot_20261031.json`` (concept lists only).

Deterministic: sorted output; the two masters are the only inputs.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parents[1]
_DRUGS = _ROOT / "clinosim/codes/data/drugs.yaml"
_REGISTRY = _ROOT / "clinosim/codes/data/yj.yaml"
_TABLE = _ROOT / "clinosim/codes/data/yj_strengths.yaml"
_USED = _ROOT / "clinosim/codes/authoritative/yj_medis_hot_used.json"
_DISPLAY = _ROOT / "clinosim/codes/authoritative/yj_medis_hot_20261031.json"

COL_PRODUCT = 11  # 販売名
COL_SPEC = 13  # 規格単位
COL_YJ = 7  # 個別医薬品コード
_YJ12 = re.compile(r"^\d{7}[A-Z]\d{4}$")
# One strength per tablet / capsule: ``５ｍｇ１錠``, ``５００ｍｇ１錠(レボフロキサシンとして)``.
_SPEC = re.compile(r"^([\d.]+)(mg|μg|g)1(錠|カプセル)(\(.*\))?$")
_TO_MG = {"mg": 1.0, "g": 1000.0, "μg": 0.001}
_FORM_EN = {"錠": "tablet", "カプセル": "capsule"}
_DIGITS_UNITS = re.compile(r"[\d.]+(mg|μg|g)?")


def _nf(text: str) -> str:
    return unicodedata.normalize("NFKC", text).replace("µ", "μ")


def _stem(product: str) -> str:
    """The brand stem: 販売名 without its digit runs and units, spaces removed, and
    without 小児用 (a pediatric tablet is a strength of the same brand: ラミクタール錠
    小児用５ｍｇ and ラミクタール錠２５ｍｇ; the fewest units then keep an adult dose
    off the small pediatric strengths)."""
    return _DIGITS_UNITS.sub("", _nf(product)).replace(" ", "").replace("小児用", "")


def _read_master(path: Path) -> dict[str, list[tuple[str, str]]]:
    """YJ code -> the ``(販売名, 規格単位)`` of every master row of it."""
    out: dict[str, list[tuple[str, str]]] = {}
    with path.open("r", encoding="cp932", errors="replace") as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            if len(row) > COL_SPEC and _YJ12.match(row[COL_YJ].strip()):
                out.setdefault(row[COL_YJ].strip(), []).append((row[COL_PRODUCT].strip(), row[COL_SPEC].strip()))
    return out


def _product(master: dict[str, list[tuple[str, str]]], code: str) -> tuple[str, float, str] | None:
    """``(販売名, strength in mg, form)`` of a code the master lists with one
    販売名 and one strength per tablet / capsule; None otherwise."""
    rows = master.get(code) or []
    names = sorted({n for n, _ in rows}, key=len)
    specs = {_nf(s) for _, s in rows}
    # One product may carry several names that extend the first (ラミクタール錠２５ｍｇ
    # and its （スターターパックＡ） pack names): the shortest is the product.
    if not names or len(specs) != 1 or any(not n.startswith(names[0]) for n in names):
        return None
    names = names[:1]
    m = _SPEC.match(next(iter(specs)))
    if not m:
        return None
    return next(iter(names)), round(float(m.group(1)) * _TO_MG[m.group(2)], 6), m.group(3)


def _fmt_strength(mg: float) -> str:
    return f"{mg * 1000:g} μg" if mg < 1 else f"{mg:g} mg"


def build(source: dict, display: dict) -> tuple[dict[str, dict[str, list[dict]]], dict[str, dict]]:
    """The table and, per new code, its registry entry (ja, en, display name)."""
    catalog = yaml.safe_load(_DRUGS.read_text(encoding="utf-8"))["drugs"]
    by_prefix: dict[str, list[str]] = {}
    for code in source:
        by_prefix.setdefault(code[:8], []).append(code)
    table: dict[str, dict[str, list[dict]]] = {}
    new_codes: dict[str, dict] = {}
    for drug_id in sorted(catalog):
        body = catalog[drug_id]
        default = ((body.get("codes") or {}).get("yj") or {}).get("oral")
        if not default:
            continue
        base = _product(source, default)
        if base is None:
            continue
        strengths: dict[float, str] = {base[1]: default}
        # a pediatric product after the others of its strength, so it never takes the strength's place
        for code in sorted(
            by_prefix[default[:8]], key=lambda c: ((_product(source, c) or ("",))[0].find("小児用") >= 0, c)
        ):
            prod = _product(source, code)
            shown = _product(display, code)
            if prod is None or shown is None or prod[0] != shown[0] or prod[1] != shown[1]:
                continue
            if _stem(prod[0]) != _stem(base[0]) or prod[2] != base[2]:
                continue
            strengths.setdefault(prod[1], code)
        entries = []
        for strength in sorted(strengths):
            code = strengths[strength]
            entries.append({"yj": code, "strength": strength, "unit": "mg"})
            name = _product(source, code)[0]  # type: ignore[index]
            new_codes[code] = {
                "ja": name,
                "en": f"{body['names']['en']} {_fmt_strength(strength)} {_FORM_EN[base[2]]}",
            }
        table[drug_id] = {"oral": entries}
    return table, new_codes


def _insert_registry_codes(text: str, additions: dict[str, dict]) -> str:
    """Insert the missing codes into the registry text in code order (the
    entries are kept sorted by code), leaving every other line as it is."""
    lines = text.split("\n")
    for code in sorted(additions):
        entry_re = re.compile(r"^  (\d{7}[A-Z]\d{4}):\s*$")
        starts = [(m.group(1), i) for i, ln in enumerate(lines) if (m := entry_re.match(ln))]
        if any(c == code for c, _ in starts):
            continue
        later = [i for c, i in starts if c > code]
        if later:
            at = later[0]
        else:  # after the last entry and its fields
            at = starts[-1][1] + 1
            while at < len(lines) and lines[at].startswith("    "):
                at += 1
        lines[at:at] = [
            f"  {code}:",
            f"    en: {json.dumps(additions[code]['en'], ensure_ascii=False)}",
            f"    ja: {json.dumps(additions[code]['ja'], ensure_ascii=False)}",
        ]
    return "\n".join(lines)


def _add_concepts(path: Path, additions: dict[str, dict], key: str, indent: int, newline: str) -> int:
    """Add the codes to a snapshot's concept list, writing the file in the
    format it already has (``indent``, trailing ``newline``)."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    have = {c["code"] for c in doc["concept"]}
    added = 0
    for code in additions:
        if code not in have:
            doc["concept"].append({"code": code, key: additions[code]["ja"]})
            added += 1
    doc["concept"].sort(key=lambda c: c["code"])
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=indent) + newline, encoding="utf-8")
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="MEDIS20260831.TXT")
    parser.add_argument("--display-source", type=Path, required=True, help="MEDIS20261031.TXT")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    table, new_codes = build(_read_master(args.source), _read_master(args.display_source))
    registry = yaml.safe_load(_REGISTRY.read_text(encoding="utf-8"))["codes"]
    missing = {c: v for c, v in new_codes.items() if c not in registry}
    n_products = sum(len(e) for d in table.values() for e in d.values())
    print(f"{len(table)} drugs, {n_products} products, {len(missing)} codes new to yj.yaml")
    if args.dry_run:
        return
    header = (
        "# JP YJ products per drug, route class and strength (Issue #4297).\n"
        "# GENERATED by scripts/refresh_yj_strengths.py from the MEDIS 医薬品HOTコードマスター — do not edit by hand.\n"
        "# strength: per tablet / capsule, in mg. The order's dose selects the product:\n"
        "# dose = n x strength, n = a whole number (fewest units); no product fits -> no product code.\n"
    )
    doc = {
        "metadata": {
            "kind": "map",
            "name": "yj_strengths",
            "source": "MEDIS 医薬品HOTコードマスター 2026.8.31 (MEDIS20260831.TXT), confirmed in 2026.10.31",
        },
        "drugs": table,
    }
    _TABLE.write_text(
        header + yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, default_flow_style=None), encoding="utf-8"
    )
    if missing:
        _REGISTRY.write_text(_insert_registry_codes(_REGISTRY.read_text(encoding="utf-8"), missing), encoding="utf-8")
        print(f"yj.yaml: +{len(missing)}")
        added_used = _add_concepts(_USED, missing, "name", 1, "\n")
        added_display = _add_concepts(_DISPLAY, missing, "display", 2, "")
        print(f"used subset: +{added_used}")
        print(f"display snapshot: +{added_display}")


if __name__ == "__main__":
    main()
