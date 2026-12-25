"""Compare two generated output trees, masking only the named wall-clock fields (Issue #5145)."""

from __future__ import annotations

import csv
import json
import shutil
from collections.abc import Sequence
from pathlib import Path

# Files masked before comparing, and the only fields blanked in them:
# cif/metadata.json -> "generation_timestamp" (wall-clock time of the run);
# cif/narratives/template/manifest.json -> "generated_at" (wall-clock time the narrative pass finished).
# fhir_r4/_generator_metadata.json -> "generated_at" and "cif_metadata.generation_timestamp" (wall-clock times;
# the second is a copy of cif/metadata.json).
# fhir_r4/manifest.json -> "transactionTime" (wall-clock time of the export).
# simulator.log is not under cif/ or fhir_r4/, so it is not compared.
MASKED_FIELDS = {
    "cif/metadata.json": ("generation_timestamp",),
    "cif/narratives/template/manifest.json": ("generated_at",),
    "fhir_r4/manifest.json": ("transactionTime",),
    "fhir_r4/_generator_metadata.json": ("generated_at", "cif_metadata.generation_timestamp"),
}


def read_masked(root: Path, rel: Path | str) -> bytes:
    """The bytes of ``root/rel`` with the masked fields of its file blanked."""
    rel = Path(rel)
    data = (root / rel).read_bytes()
    fields = MASKED_FIELDS.get(rel.as_posix())
    if not fields:
        return data
    obj = json.loads(data)
    for field in fields:
        *parents, leaf = field.split(".")
        holder = obj
        for key in parents:
            holder = holder[key]
        assert leaf in holder, f"{rel} lost the masked field {field}"
        holder[leaf] = None
    return json.dumps(obj, sort_keys=True).encode()


def output_files(root: Path, sub: str) -> list[Path]:
    """The files under ``root/sub`` as paths relative to ``root``, sorted."""
    return sorted(p.relative_to(root) for p in (root / sub).rglob("*") if p.is_file())


def assert_same_outputs(a: Path, b: Path, subs: Sequence[str]) -> None:
    """Assert the files under ``a/<sub>`` and ``b/<sub>`` are identical for every ``sub``.

    The failure message names the first differing file and the first differing line.
    """
    for sub in subs:
        files_a, files_b = output_files(a, sub), output_files(b, sub)
        assert files_a, f"{a / sub} holds no files"
        assert files_a == files_b, f"file sets of {sub} differ: {sorted(set(files_a) ^ set(files_b))[:5]}"
        for rel in files_a:
            x, y = read_masked(a, rel), read_masked(b, rel)
            if x == y:
                continue
            la, lb = x.splitlines(), y.splitlines()
            for n, (p, q) in enumerate(zip(la, lb, strict=False), 1):
                if p != q:
                    raise AssertionError(f"{rel} line {n}: {p[:300]!r} != {q[:300]!r}")
            raise AssertionError(f"{rel}: {len(la)} lines against {len(lb)} lines")


def _read_ndjson(path: Path) -> dict[str, str]:
    """The lines of an ndjson file by resource id; a missing file holds none."""
    out: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out[json.loads(line)["id"]] = line
    return out


def _read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return (rows[0], rows[1:]) if rows else ([], [])


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def _narrative_dirs(record_path: Path) -> list[str]:
    """The narrative directory names a structural record file refers to."""
    from clinosim.simulator.state.delta import record_narrative_dirs

    return record_narrative_dirs(json.loads(record_path.read_text(encoding="utf-8")))


def _docs_dir(cif: Path) -> Path:
    pointer = cif / "narratives" / "current_version.txt"
    version = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else "template"
    return cif / "narratives" / version / "documents"


def _apply_fhir_delta(base: Path, delta: Path) -> None:
    fhir, dfhir = base / "fhir_r4", delta / "fhir_r4"
    if not dfhir.is_dir():
        return
    fhir.mkdir(parents=True, exist_ok=True)
    for path in sorted(dfhir.glob("*.ndjson")):
        if path.name == "_deleted.ndjson":
            continue
        merged = _read_ndjson(fhir / path.name)
        merged.update(_read_ndjson(path))
        (fhir / path.name).write_text("".join(f"{merged[i]}\n" for i in sorted(merged)), encoding="utf-8")
    deleted = dfhir / "_deleted.ndjson"
    if deleted.is_file():
        gone: dict[str, set[str]] = {}
        for line in deleted.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                gone.setdefault(item["resourceType"], set()).add(item["id"])
        for rtype, ids in gone.items():
            kept = {i: ln for i, ln in _read_ndjson(fhir / f"{rtype}.ndjson").items() if i not in ids}
            (fhir / f"{rtype}.ndjson").write_text("".join(f"{kept[i]}\n" for i in sorted(kept)), encoding="utf-8")


def _apply_cif_delta(base: Path, delta: Path) -> None:
    cif, dcif = base / "cif", delta / "cif"
    if not dcif.is_dir():
        return
    patients, dpatients = cif / "structural" / "patients", dcif / "structural" / "patients"
    patients.mkdir(parents=True, exist_ok=True)
    deleted_file = dcif / "structural" / "_deleted_records.txt"
    deleted = set(deleted_file.read_text(encoding="utf-8").split()) if deleted_file.is_file() else set()
    sent = {p.stem for p in dpatients.glob("*.json")}
    docs, new_docs = _docs_dir(cif), _docs_dir(dcif)
    # Narrative directories a changed or deleted record held before; each goes unless a record that stays and
    # did not change still refers to it (the companion vaccination and ED-bridge directories are shared).
    old_dirs: set[str] = set()
    for key in sent | deleted:
        if (patients / f"{key}.json").is_file():
            old_dirs.update(_narrative_dirs(patients / f"{key}.json"))
    still_used: set[str] = set()
    for path in patients.glob("*.json"):
        if path.stem not in sent and path.stem not in deleted:
            still_used.update(_narrative_dirs(path))
    for enc in sorted(old_dirs - still_used):
        shutil.rmtree(docs / enc, ignore_errors=True)
    for key in deleted:
        (patients / f"{key}.json").unlink(missing_ok=True)
    for path in dpatients.glob("*.json"):
        shutil.copy2(path, patients / path.name)
    if new_docs.is_dir():
        for enc_dir in new_docs.iterdir():
            shutil.copytree(enc_dir, _docs_dir_for_write(cif, dcif) / enc_dir.name, dirs_exist_ok=True)
    for name in ("metadata.json", "hospital.json"):
        if (dcif / name).is_file():
            shutil.copy2(dcif / name, cif / name)
    if (dcif / "summary").is_dir():
        shutil.rmtree(cif / "summary", ignore_errors=True)
        shutil.copytree(dcif / "summary", cif / "summary")
    pointer = dcif / "narratives" / "current_version.txt"
    if pointer.is_file():
        (cif / "narratives").mkdir(parents=True, exist_ok=True)
        shutil.copy2(pointer, cif / "narratives" / pointer.name)
        manifest = new_docs.parent / "manifest.json"
        if manifest.is_file():
            (_docs_dir_for_write(cif, dcif).parent).mkdir(parents=True, exist_ok=True)
            shutil.copy2(manifest, _docs_dir_for_write(cif, dcif).parent / "manifest.json")


def _docs_dir_for_write(cif: Path, dcif: Path) -> Path:
    """The documents directory of ``cif`` named by the delta's version pointer."""
    target = _docs_dir(dcif).relative_to(dcif)
    path = cif / target
    path.mkdir(parents=True, exist_ok=True)
    return path


def _apply_csv_delta(base: Path, delta: Path) -> None:
    csv_dir, dcsv = base / "csv", delta / "csv"
    if not dcsv.is_dir():
        return
    csv_dir.mkdir(parents=True, exist_ok=True)
    _, replaced_rows = _read_csv(dcsv / "_replaced_records.csv")
    replaced = {r[0] for r in replaced_rows if r}
    for path in sorted(dcsv.glob("*.csv")):
        if path.name == "_replaced_records.csv":
            continue
        header, rows = _read_csv(path)
        target = csv_dir / path.name
        kept: list[list[str]] = []
        if target.is_file():
            base_header, base_rows = _read_csv(target)
            assert base_header == header, f"{path.name}: header changed between the base and the delta"
            idx = header.index("record_id")
            kept = [r for r in base_rows if r[idx] not in replaced]
        _write_csv(target, header, kept + rows)


def apply_delta(base: Path, delta: Path) -> None:
    """Bring the dataset in ``base`` to the state the delta in ``delta`` ends at.

    FHIR: upsert the delta lines by (type, id), then drop the ids of ``_deleted.ndjson``; each file keeps id order.
    CIF: replace changed records and their narrative directories whole, drop deleted records and the narrative
    directories no remaining record refers to, take the run-level files of the delta. CSV: drop the rows of the
    records in ``_replaced_records.csv`` and append the delta rows.
    """
    base, delta = Path(base), Path(delta)
    _apply_fhir_delta(base, delta)
    _apply_cif_delta(base, delta)
    _apply_csv_delta(base, delta)


def assert_same_dataset(a: Path, b: Path) -> None:
    """Assert two datasets hold the same FHIR resources, CIF files and CSV rows, naming the first difference.

    FHIR is compared by resource id per type (a missing file is an empty one), CIF file by file with the masked
    fields blanked, CSV per table with the rows sorted.
    """
    a, b = Path(a), Path(b)
    types = {p.stem for root in (a, b) for p in (root / "fhir_r4").glob("*.ndjson") if not p.name.startswith("_")}
    for rtype in sorted(types):
        x, y = _read_ndjson(a / "fhir_r4" / f"{rtype}.ndjson"), _read_ndjson(b / "fhir_r4" / f"{rtype}.ndjson")
        if x.keys() != y.keys():
            only = sorted(x.keys() ^ y.keys())[:3]
            raise AssertionError(f"fhir_r4/{rtype}.ndjson: ids differ, {len(x)} against {len(y)}, e.g. {only}")
        for rid in sorted(x):
            if x[rid] != y[rid]:
                raise AssertionError(f"fhir_r4/{rtype}.ndjson id {rid}: {x[rid][:300]!r} != {y[rid][:300]!r}")
    assert_same_outputs(a, b, ("cif",))
    tables = {p.name for root in (a, b) for p in (root / "csv").glob("*.csv") if p.name != "_replaced_records.csv"}
    for name in sorted(tables):
        for root in (a, b):
            assert (root / "csv" / name).is_file(), f"csv/{name} is missing from {root}"
        (ha, ra), (hb, rb) = _read_csv(a / "csv" / name), _read_csv(b / "csv" / name)
        assert ha == hb, f"csv/{name}: header {ha} != {hb}"
        sa, sb = sorted(ra), sorted(rb)
        if sa != sb:
            first = next((p, q) for p, q in zip(sa, sb, strict=False) if p != q) if len(sa) == len(sb) else None
            raise AssertionError(f"csv/{name}: {len(sa)} rows against {len(sb)}, first difference {first}")
