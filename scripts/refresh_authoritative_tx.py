#!/usr/bin/env python3
"""Rebuild the SNOMED CT and LOINC display snapshots from the public tx.fhir.org terminology server.

What it is: the refresh script of the ``snomed-ct`` and ``loinc`` sources of
``clinosim/codes/sources.yaml``. For every code of the registry file it asks the
HL7 FHIR terminology server ``CodeSystem/$lookup`` (pinned to the edition the manifest
names) for the preferred display and the English alternative names, and rewrites the
snapshot the registry is cross-checked against.

Affects: ``clinosim/codes/authoritative/snomed_ct_tx.json``, ``snomed_allergy_tx.json``
(source ``snomed-ct``) or ``loinc_<edition>_tx.json`` (source ``loinc``). It changes no
generated data by itself: the snapshots only verify the registry displays.

Usage (also reachable as ``clinosim terminology refresh <source>``)::

    python scripts/refresh_authoritative_tx.py --source-id snomed-ct [--dry-run] [--limit N]
    python scripts/refresh_authoritative_tx.py --source-id loinc     [--dry-run] [--limit N]

To move to a new edition: change ``edition`` (and the snapshot file name of LOINC) in the
manifest, run this script, review the snapshot diff, then the registry ``metadata.version``
and the attribution documents (``NOTICE``, ``THIRD_PARTY_TERMINOLOGIES.md``).

``--dry-run`` reads the server and prints what would change but writes nothing; ``--limit N``
reads only the first N codes (a connectivity check; nothing is written with it).
The snapshot keeps the order of its existing codes and appends new ones sorted. One request
per code, no retry on a missing code (a ``not-found`` answer is recorded in
``clinosim_codes_missing_from_source``).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

import yaml

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO))

from clinosim.codes.sources import Source, source  # noqa: E402

SERVER = "https://tx.fhir.org/r4"
_SNOMED_SYSTEM = "http://snomed.info/sct"
_SNOMED_INTERNATIONAL = "http://snomed.info/sct/900000000000207008/version/"
_FSN_USE = "900000000000003001"  # SNOMED description type "fully specified name"
_LOINC_SYSTEM = "http://loinc.org"
_PREFERRED_USE = "preferredForLanguage"  # a marker designation that repeats the display
_DATA = _REPO / "clinosim" / "codes" / "data"
_SNAPSHOTS = _REPO / "clinosim" / "codes" / "authoritative"
_PAUSE_SECONDS = 0.05


def _params(resp: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """The entries of a FHIR Parameters answer with this name."""
    return [p for p in resp.get("parameter", []) if p.get("name") == name]


def _part(parameter: dict[str, Any], name: str) -> Any:
    """The value of the named part of one designation / property parameter (``None`` when absent)."""
    for p in parameter.get("part", []):
        if p.get("name") == name:
            return next((v for k, v in p.items() if k.startswith("value")), None)
    return None


def parse_snomed(resp: dict[str, Any]) -> dict[str, Any]:
    """Display, English names (value ``!=`` display, deduplicated), active FSN and inactive flag of one SNOMED lookup.

    Inactive synonyms are kept: the registry cross-check accepts any recorded English name, and
    an older display clinosim still carries must stay checkable.
    """
    display = str(next((p.get("valueString") for p in _params(resp, "display")), ""))
    designation: list[dict[str, str]] = []
    fsn = None  # the active fully specified name (a concept keeps retired ones too)
    for d in _params(resp, "designation"):
        use = _part(d, "use")
        value = _part(d, "value")
        if isinstance(use, dict) and use["code"] == _FSN_USE and _part(d, "status") != "inactive" and fsn is None:
            fsn = value
        if _part(d, "language") != "en" or not isinstance(use, dict) or not value or value == display:
            continue
        item = {"use": use["code"], "value": value}
        if item not in designation:
            designation.append(item)
    inactive = next((_part(p, "value") for p in _params(resp, "property") if _part(p, "code") == "inactive"), None)
    return {"display": display, "designation": designation, "fsn": fsn, "inactive": bool(inactive)}


def parse_loinc(resp: dict[str, Any]) -> dict[str, Any]:
    """Display, SHORTNAME, other en-US names and STATUS of one LOINC lookup."""
    display = str(next((p.get("valueString") for p in _params(resp, "display")), ""))
    designation: list[dict[str, str]] = []
    for d in _params(resp, "designation"):
        use = _part(d, "use")
        value = _part(d, "value")
        if _part(d, "language") != "en-US" or not isinstance(use, dict) or not value:
            continue
        if use["code"] == _PREFERRED_USE or value == display:
            continue
        item = {"use": use["code"], "value": value}
        if item not in designation:
            designation.append(item)
    status = next((_part(p, "value") for p in _params(resp, "property") if _part(p, "code") == "STATUS"), None)
    short = next((d["value"] for d in designation if d["use"] == "SHORTNAME"), None)
    return {"display": display, "short_display": short, "designation": designation, "status": status}


def lookup(system: str, version: str, code: str, properties: list[str], server: str = SERVER) -> dict[str, Any] | None:
    """One ``CodeSystem/$lookup``; ``None`` when the server says the code is unknown (HTTP 404 or 400)."""
    query = [("system", system), ("version", version), ("code", code)]
    query += [("property", p) for p in [*properties, "designation"]]
    request = urllib.request.Request(
        f"{server}/CodeSystem/$lookup?{urllib.parse.urlencode(query)}", headers={"Accept": "application/fhir+json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result: dict[str, Any] = json.loads(response.read().decode("utf-8"))
            return result
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404):
            return None
        raise
    finally:
        time.sleep(_PAUSE_SECONDS)


def _registry_codes(file: str) -> list[str]:
    codes = yaml.safe_load((_DATA / file).read_text(encoding="utf-8"))["codes"]
    return [str(c) for c in codes]


def _existing(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"metadata": {}, "concept": []}


def _ordered(existing: list[dict[str, Any]], codes: list[str]) -> list[str]:
    """Codes in the order of the existing snapshot, then the new codes sorted."""
    seen = [c["code"] for c in existing if c["code"] in set(codes)]
    return seen + sorted(set(codes) - set(seen))


def _read(
    codes: list[str], system: str, version: str, properties: list[str], parse: Any, limit: int | None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    found: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for code in codes[:limit]:
        resp = lookup(system, version, code, properties)
        if resp is None:
            missing.append(code)
        else:
            found[code] = parse(resp)
    return found, missing


def _write(path: Path, snapshot: dict[str, Any]) -> None:
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _report(path: Path, old: list[dict[str, Any]], new: list[dict[str, Any]], missing: list[str]) -> None:
    old_by = {c["code"]: c for c in old}
    changed = [c["code"] for c in new if old_by.get(c["code"]) != c]
    added = [c["code"] for c in new if c["code"] not in old_by]
    print(f"{path.name}: {len(new)} read, {len(changed)} differ from the file ({len(added)} new), missing {missing}")


def refresh_snomed(src: Source, dry_run: bool, limit: int | None) -> None:
    """Rewrite ``snomed_ct_tx.json`` and ``snomed_allergy_tx.json`` at the manifest edition."""
    assert src.edition
    version = _SNOMED_INTERNATIONAL + src.edition.replace("-", "")
    today = date.today().isoformat()
    main_path = _SNAPSHOTS / "snomed_ct_tx.json"
    old_main = _existing(main_path)
    codes = _ordered(old_main["concept"], _registry_codes("snomed-ct.yaml"))
    found, missing = _read(codes, _SNOMED_SYSTEM, version, [], parse_snomed, limit)
    concepts = [{"code": c, "display": found[c]["display"], "designation": found[c]["designation"]} for c in found]
    meta = {
        "source_package": f"SNOMED CT International Edition {src.edition} (tx.fhir.org)",
        "source_url": _SNOMED_SYSTEM,
        "source_file": f"{SERVER}/CodeSystem/$lookup (preferred term, synonyms, FSN)",
        "extracted_at": today,
        "edition_version": version,
        "clinosim_codes_total": len(codes),
        "clinosim_codes_missing_from_source": missing,
        "note": (
            "SNOMED CT codes in codes/data/snomed-ct.yaml with their English preferred term, synonyms and FSN, "
            f"every one read at {src.edition} by scripts/refresh_authoritative_tx.py. Codes missing from the "
            "source are unknown to the International Edition."
        ),
    }
    _report(main_path, old_main["concept"], concepts, missing)

    allergy_path = _SNAPSHOTS / "snomed_allergy_tx.json"
    old_allergy = _existing(allergy_path)
    a_codes = [c["code"] for c in old_allergy["concept"]]
    a_found, a_missing = _read(a_codes, _SNOMED_SYSTEM, version, ["inactive"], parse_snomed, limit)
    a_concepts = []
    for c, r in a_found.items():
        a_concepts.append({"code": c, "display": r["display"], "fsn": r["fsn"], "inactive": r["inactive"]})
    a_meta = {
        "source": f"{SERVER} CodeSystem/$lookup",
        "system": _SNOMED_SYSTEM,
        "version": version,
        "edition": f"SNOMED CT International Edition {src.edition}",
        "fetched": today,
        "note": "Allergen substance and reaction manifestation codes of modules/allergy/reference_data/allergens.yaml.",
    }
    _report(allergy_path, old_allergy["concept"], a_concepts, a_missing)
    if dry_run or limit:
        return
    _write(main_path, {"metadata": meta, "concept": concepts})
    _write(allergy_path, {"metadata": a_meta, "concept": a_concepts})


def refresh_loinc(src: Source, dry_run: bool, limit: int | None) -> None:
    """Rewrite the LOINC snapshot (the file the manifest lists) at the manifest edition."""
    assert src.edition
    path = _SNAPSHOTS / src.snapshots[0].file
    token = src.edition.replace(".", "_")
    if token not in path.name:
        raise SystemExit(
            f"the manifest edition is {src.edition} but the snapshot is named {path.name}: rename it in the manifest"
        )
    old = _existing(path)
    codes = _ordered(old["concept"], _registry_codes("loinc.yaml"))
    found, missing = _read(codes, _LOINC_SYSTEM, src.edition, ["STATUS"], parse_loinc, limit)
    concepts = [{"code": c, **found[c]} for c in found]
    meta = {
        "source_package": f"LOINC {src.edition} (tx.fhir.org)",
        "source_url": _LOINC_SYSTEM,
        "source_file": f"{SERVER} CodeSystem/$lookup (display + designations)",
        "extracted_at": date.today().isoformat(),
        "clinosim_codes_total": len(codes),
        "clinosim_codes_missing_from_source": missing,
        "note": (
            "LOINC codes in codes/data/loinc.yaml with the LONG_COMMON_NAME (display), SHORTNAME and other "
            f"English designations of LOINC {src.edition} as served by tx.fhir.org, read by "
            "scripts/refresh_authoritative_tx.py. Codes missing from the source are unknown to this release."
        ),
    }
    _report(path, old["concept"], concepts, missing)
    if not (dry_run or limit):
        _write(path, {"metadata": meta, "concept": concepts})


def main() -> int:
    """Parse the arguments and run the refresh of the named source."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source-id", required=True, choices=["snomed-ct", "loinc"])
    parser.add_argument("--dry-run", action="store_true", help="read and report, write nothing")
    parser.add_argument("--limit", type=int, default=None, help="read only the first N codes (writes nothing)")
    args = parser.parse_args()
    src = source(args.source_id)
    (refresh_snomed if args.source_id == "snomed-ct" else refresh_loinc)(src, args.dry_run, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
