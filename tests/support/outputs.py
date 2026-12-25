"""Compare two generated output trees, masking only the named wall-clock fields (Issue #5145)."""

from __future__ import annotations

import json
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
