"""The delta of a run: what changed since the run the state was saved at."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from clinosim.modules.output.fhir_r4.lib.used_codes import UsedCodesCatalog, catalog_path_for
from clinosim.simulator.state.ledger import resource_hash

DELETED_FILE = "_deleted.ndjson"


@dataclass
class DeltaCounts:
    """How many resources are new, changed and no longer exported."""

    new: int
    changed: int
    deleted: int


def write_fhir_delta(
    full_fhir: Path,
    previous: dict[tuple[str, str], str],
    out_fhir: Path,
    *,
    base_end: str,
    end: str,
) -> tuple[dict[tuple[str, str], str], DeltaCounts]:
    """Write the new and changed resources of ``full_fhir`` and the ids that are gone.

    Returns the FHIR ledger of the full export (the next run's ``previous``) and the counts.
    """
    full_fhir, out_fhir = Path(full_fhir), Path(out_fhir)
    out_fhir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((full_fhir / "manifest.json").read_text(encoding="utf-8"))
    ledger: dict[tuple[str, str], str] = {}
    new = changed = 0
    written: list[str] = []
    for entry in manifest.get("output", []):
        rtype = entry["type"]
        out_file = out_fhir / f"{rtype}.ndjson"
        handle = None
        try:
            with open(full_fhir / f"{rtype}.ndjson", encoding="utf-8") as src:
                for line in src:
                    if not line.strip():
                        continue
                    resource = json.loads(line)
                    key = (rtype, resource["id"])
                    digest = resource_hash(resource)
                    ledger[key] = digest
                    old = previous.get(key)
                    if old == digest:
                        continue
                    if old is None:
                        new += 1
                    else:
                        changed += 1
                    if handle is None:
                        handle = open(out_file, "w", encoding="utf-8")
                    handle.write(line if line.endswith("\n") else line + "\n")
        finally:
            if handle is not None:
                handle.close()
                written.append(entry["type"])
    gone = sorted(set(previous) - set(ledger))
    if gone:
        with open(out_fhir / DELETED_FILE, "w", encoding="utf-8") as f:
            for rtype, rid in gone:
                f.write(json.dumps({"resourceType": rtype, "id": rid}, ensure_ascii=False) + "\n")
    counts = DeltaCounts(new=new, changed=changed, deleted=len(gone))
    manifest["output"] = [e for e in manifest.get("output", []) if e["type"] in written]
    manifest["incremental"] = {
        "base_end": base_end,
        "end": end,
        "new": counts.new,
        "changed": counts.changed,
        "deleted": counts.deleted,
    }
    (out_fhir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    metadata = full_fhir / "_generator_metadata.json"
    if metadata.is_file():
        shutil.copyfile(metadata, out_fhir / "_generator_metadata.json")
    return ledger, counts


def write_catalog_from_delta(out_fhir: Path) -> None:
    """Write the used-codes catalog from the resources of the delta only."""
    out_fhir = Path(out_fhir)
    manifest = json.loads((out_fhir / "manifest.json").read_text(encoding="utf-8"))
    catalog = UsedCodesCatalog()
    for rtype in sorted(e["type"] for e in manifest.get("output", [])):
        with open(out_fhir / f"{rtype}.ndjson", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    catalog.observe(json.loads(line))
    catalog.end_bundle()
    catalog.write(catalog_path_for(str(out_fhir)))
