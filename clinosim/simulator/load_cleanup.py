"""Remove the output of a run after ``clinosim load`` sent all of it (``--delete-after-load``).

What may be removed follows from the layout a run writes, never from whatever a directory holds:

- ``fhir_r4/``: ``manifest.json``, the files its ``output`` lists, ``_deleted.ndjson`` and ``_generator_metadata.json``;
- ``cif/`` next to it, when ``cif/metadata.json`` is that of a clinosim CIF: the files matching ``CIF_PATTERNS``;
- ``csv/`` next to it, together with such a ``cif/``: the tables of ``CSV_FILES``.

Every other file stays and is reported. Nothing is removed when the output is not a clinosim output, is inside or
holds a saved state, or holds a symbolic link, or when a planned file changed while it was loaded.
"""

from __future__ import annotations

import json
import os
import re
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from clinosim.simulator.fhir_load import LoadError

__all__ = ["CIF_PATTERNS", "CSV_FILES", "CleanupPlan", "plan_cleanup", "run_cleanup"]

_STATE_DIRS = ("state", "state.new", "state.prev")
_CHECKPOINT = "checkpoint.json"
_FHIR_SIDECARS = ("manifest.json", "_deleted.ndjson", "_generator_metadata.json")

# Paths under cif/ (with "/" separators) that a run or `clinosim narrate` writes.
CIF_PATTERNS = tuple(
    re.compile(p)
    for p in (
        r"metadata\.json",
        r"hospital\.json",
        r"structural/patients/[^/]+\.json",
        r"structural/_deleted_records\.txt",
        r"narratives/current_version\.txt",
        r"narratives/[^/]+/manifest\.json",
        r"narratives/[^/]+/documents/[^/]+/[^/]+\.json",
        r"summary/cohort-summary\.json",
        r"recompute\.json",
    )
)

# The tables of the CSV export, and the list of replaced records a delta adds.
CSV_FILES = (
    "patients.csv",
    "encounters.csv",
    "diagnoses.csv",
    "lab_results.csv",
    "vital_signs.csv",
    "orders.csv",
    "medication_administrations.csv",
    "procedures.csv",
    "rehab_sessions.csv",
    "intake_output.csv",
    "adl_assessments.csv",
    "nursing_risk.csv",
    "prescriptions.csv",
    "microbiology.csv",
    "immunizations.csv",
    "family_history.csv",
    "code_status.csv",
    "care_level.csv",
    "_replaced_records.csv",
)


@dataclass(frozen=True)
class CleanupPlan:
    """The files one ``--delete-after-load`` may remove, fixed before anything is sent."""

    root: Path
    """The output directory (resolved) that holds ``fhir_r4/``."""
    files: dict[Path, tuple[int, int]]
    """Each file to remove, with its size and modification time when the plan was made."""
    kept: list[Path]
    """Files of fhir_r4/, cif/ and csv/ that are not part of the run's output and stay."""


def _refuse(reason: str) -> LoadError:
    return LoadError(f"--delete-after-load refused: {reason}")


def _json_object(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _walk(base: Path) -> list[Path]:
    """Every file under ``base``; refuse on a symbolic link or anything that looks like a saved state.

    Links are never followed.
    """
    found: list[Path] = []

    def fail(exc: OSError) -> None:
        raise _refuse(f"{exc.filename} cannot be read")

    for top, dirs, files in os.walk(base, followlinks=False, onerror=fail):
        for name in dirs + files:
            path = Path(top) / name
            if path.is_symlink():
                raise _refuse(f"{path} is a symbolic link")
        for name in dirs:
            if name.lower() in _STATE_DIRS:
                raise _refuse(f"{Path(top) / name} looks like a state directory")
        for name in files:
            if name == _CHECKPOINT:
                raise _refuse(f"{Path(top) / name} belongs to a saved state")
            found.append(Path(top) / name)
    return found


def _locate(target: Path) -> tuple[Path, Path]:
    """The output directory and its ``fhir_r4/`` for the path the user gave (the output, or its fhir_r4)."""
    if target.name == "fhir_r4" and target.is_symlink():
        raise _refuse(f"{target} is a symbolic link")
    if not target.is_dir():
        raise _refuse(f"{target} is not a directory")
    resolved = target.resolve()
    if resolved.name == "fhir_r4":
        return resolved.parent, resolved
    fhir = resolved / "fhir_r4"
    if fhir.is_symlink():
        raise _refuse(f"{fhir} is a symbolic link")
    if not fhir.is_dir():
        raise _refuse(f"{resolved} has no fhir_r4/ directory")
    return resolved, fhir


def _fhir_files(fhir: Path) -> list[str]:
    """The names of the files the run wrote in ``fhir_r4/``, from its manifest."""
    manifest = _json_object(fhir / "manifest.json")
    request = manifest.get("request") if manifest else None
    output = manifest.get("output") if manifest else None
    if not isinstance(request, str) or not request.startswith("clinosim ") or not isinstance(output, list):
        raise _refuse(f"{fhir} is not a clinosim output (no manifest.json of clinosim)")
    names = list(_FHIR_SIDECARS)
    for entry in output:
        rtype = entry.get("type") if isinstance(entry, dict) else None
        if not isinstance(rtype, str) or not re.fullmatch(r"[A-Za-z]+", rtype):
            raise _refuse(f"{fhir} is not a clinosim output (unexpected entry in manifest.json)")
        if not (fhir / f"{rtype}.ndjson").is_file():
            raise _refuse(f"{fhir / (rtype + '.ndjson')} is listed in manifest.json and missing")
        names.append(f"{rtype}.ndjson")
    return names


def _is_csv_table(path: Path) -> bool:
    """Whether ``path`` has a table name of the CSV export and a header of one."""
    if path.name not in CSV_FILES:
        return False
    with open(path, encoding="utf-8", errors="replace") as fh:
        header = fh.readline().strip().split(",")
    return "record_id" in header or "patient_id" in header


def plan_cleanup(target: Path) -> CleanupPlan:
    """Decide what may be removed after ``target`` is loaded; raise ``LoadError`` when nothing may."""
    root, fhir = _locate(Path(target))
    if any(part.lower() in _STATE_DIRS for part in fhir.parts):
        raise _refuse(f"{fhir} is inside a state directory")
    for name in _STATE_DIRS:
        if os.path.lexists(root / name):
            raise _refuse(f"{root} holds a state directory ({name})")
    cif, csv_dir = root / "cif", root / "csv"
    for directory in (cif, csv_dir):
        if directory.is_symlink():
            raise _refuse(f"{directory} is a symbolic link")
    found = {base: _walk(base) if base.is_dir() else [] for base in (fhir, cif, csv_dir)}

    fhir_names = set(_fhir_files(fhir))
    metadata = _json_object(cif / "metadata.json")
    is_cif = metadata is not None and "clinosim_version" in metadata and "cif_schema_version" in metadata
    owned: list[Path] = [p for p in found[fhir] if p.parent == fhir and p.name in fhir_names]
    if is_cif:
        owned += [p for p in found[cif] if any(r.fullmatch(p.relative_to(cif).as_posix()) for r in CIF_PATTERNS)]
        owned += [p for p in found[csv_dir] if p.parent == csv_dir and _is_csv_table(p)]
    files: dict[Path, tuple[int, int]] = {}
    for path in owned:
        info = path.lstat()
        files[path] = (info.st_size, info.st_mtime_ns)
    kept = sorted(p for paths in found.values() for p in paths if p not in files)
    return CleanupPlan(root=root, files=files, kept=kept)


def _is_unchanged(path: Path, recorded: tuple[int, int]) -> bool:
    try:
        info = path.lstat()
        same_place = path.resolve() == path
    except OSError:
        return False
    return same_place and stat.S_ISREG(info.st_mode) and (info.st_size, info.st_mtime_ns) == recorded


def run_cleanup(plan: CleanupPlan, log: Callable[[str], None] = print) -> bool:
    """Remove the planned files and the directories that become empty; print what was removed.

    Returns False, with nothing removed, when a planned file changed or moved since the plan was made.
    """
    changed = [p for p, recorded in plan.files.items() if not _is_unchanged(p, recorded)]
    if changed:
        log(f"nothing was deleted: {changed[0]} changed while it was loaded ({len(changed)} file(s) in all)")
        return False
    per_dir: dict[Path, list[str]] = {}
    ok = True
    for path in sorted(plan.files):
        try:
            path.unlink()
        except OSError as exc:
            log(f"error: could not delete {path}: {exc.strerror}")
            ok = False
            continue
        per_dir.setdefault(path.parent, []).append(path.name)
    for name in ("fhir_r4", "cif", "csv"):
        for top, _dirs, _files in os.walk(plan.root / name, topdown=False, followlinks=False):
            try:
                os.rmdir(top)  # only removes a directory that is empty
            except OSError:
                pass
    log(f"deleted {sum(len(v) for v in per_dir.values())} file(s) of {plan.root}:")
    by_name = (plan.root / "fhir_r4", plan.root / "csv")
    counts: dict[str, int] = {}
    for directory, names in per_dir.items():
        if directory in by_name:
            log(f"  {directory.relative_to(plan.root).as_posix()}/: {', '.join(names)}")
        else:
            parts = directory.relative_to(plan.root).parts
            key = "/".join(parts[:-1] if "documents" in parts[:-1] else parts)
            counts[key] = counts.get(key, 0) + len(names)
    for key, number in sorted(counts.items()):
        log(f"  {key}/: {number} file(s)")
    for path in plan.kept:
        log(f"  kept (not part of the run's output): {path.relative_to(plan.root).as_posix()}")
    return ok
