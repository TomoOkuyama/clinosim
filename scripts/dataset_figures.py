"""Print every figure that the dataset cards and the datasheet quote.

Builds each preset with the exact commands of `.github/workflows/release.yml`
(`clinosim dataset build NAME --output DIR`; for the JP presets also the strict
`clinosim eval --country JP --only-axes jp_clins_lab_compliance` gate, and a
`tar -czf` of the folder), then counts the figures from the output files, so
the maintainer can re-run it at the release tag and paste the result into the
cards (`datasets/*/README*.md`) and `docs/reference/datasheet*.md`.

Usage (from the repository root, with the JP-CLINS packages fetched by
`clinosim terminology fetch --country jp`, or CLINOSIM_JP_CLINS_PKG_DIR set):

    python scripts/dataset_figures.py                     # all four presets, one at a time
    python scripts/dataset_figures.py us-100 jp-100       # chosen presets
    python scripts/dataset_figures.py --existing us-100=./us-100-out   # count a finished build
    python scripts/dataset_figures.py --keep --workdir /tmp/figs       # keep the builds

Each build is deleted after it is counted unless --keep is given. The script
prints one block per preset and, with --json FILE, writes the same figures as
JSON. Length of stay, finished stays and deaths are those of
`summary/cohort-summary.json`; the diagnosis counts read the CIF records.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

PRESETS = ("us-100", "us-1000", "jp-100", "jp-1000")
CLI = "from clinosim.simulator.cli import main; main()"


PROTOCOL_IDS = frozenset(
    p.stem for p in (Path(__file__).resolve().parent.parent / "clinosim/modules/disease/reference_data").glob("*.yaml")
)


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the clinosim CLI in this interpreter and return the finished process."""
    return subprocess.run([sys.executable, "-c", CLI, *args], capture_output=True, text=True)


def count_lines(path: Path) -> int:
    with path.open("rb") as handle:
        return sum(1 for line in handle if line.strip())


def read_ndjson(path: Path):
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def dir_megabytes(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6


def measure(name: str, out: Path) -> dict:
    """Count every quoted figure of one built preset directory."""
    from clinosim.benchmarks.sepsis import extract_sepsis_labels

    fhir = out / "fhir_r4"
    files = sorted(p.stem for p in fhir.glob("*.ndjson"))
    counts = {stem: count_lines(fhir / f"{stem}.ndjson") for stem in files}
    summary = json.loads((out / "summary" / "cohort-summary.json").read_text(encoding="utf-8"))
    stays = summary["encounters"]["inpatient"]
    by_type = summary["encounters"]["by_type"]

    records = sorted((out / "cif" / "structural" / "patients").glob("*.json"))
    correct = wrong = 0
    protocols: set[str] = set()
    with_states = inpatient_records = 0
    record_kinds: Counter[str] = Counter()
    households: dict[str, set[str]] = {}
    for rec_path in records:
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        kinds = {e["encounter_type"] for e in rec["encounters"]}
        record_kinds[
            "inpatient" if "inpatient" in kinds else "emergency" if "emergency" in kinds else "outpatient"
        ] += 1
        pat = rec["patient"]
        households.setdefault(pat["household_id"], set()).add(pat["patient_id"])
        if rec["clinical_diagnosis"].get("diagnosis_correct", True):
            correct += 1
        else:
            wrong += 1
        if any(e["encounter_type"] == "inpatient" for e in rec["encounters"]):
            inpatient_records += 1
            with_states += bool(rec.get("physiological_states"))
            protocols.update(d for d in rec["condition_event"].get("ground_truth_diseases") or [] if d in PROTOCOL_IDS)

    patient_fhir_ids = {p["id"] for p in read_ndjson(fhir / "Patient.ndjson")}
    encounter_ids = set()
    classes: Counter[str] = Counter()
    open_encounters = 0
    for enc in read_ndjson(fhir / "Encounter.ndjson"):
        encounter_ids.add(enc["id"])
        classes[enc.get("class", {}).get("code", "?")] += 1
        open_encounters += "end" not in enc.get("period", {})

    # The loading recipe of docs/reference/using-the-data.md: numeric LOINC Observations joined to Encounter, Patient.
    joined = observations = 0
    for obs in read_ndjson(fhir / "Observation.ndjson"):
        observations += 1
        loinc = any(c.get("system") == "http://loinc.org" for c in obs.get("code", {}).get("coding", []))
        value = (obs.get("valueQuantity") or {}).get("value")
        enc_ref = (obs.get("encounter") or {}).get("reference", "").split("/")[-1]
        pat_ref = (obs.get("subject") or {}).get("reference", "").split("/")[-1]
        joined += bool(loinc and value is not None and enc_ref in encounter_ids and pat_ref in patient_fhir_ids)

    narrative = json.loads((out / "cif" / "narratives" / "template" / "manifest.json").read_text(encoding="utf-8"))

    figures: dict = {
        "preset": name,
        "fhir_file_count": len(files),
        "fhir_files": files,
        "patients": summary["patients"]["total"],
        "patients_by_sex": summary["patients"]["by_sex"],
        "cif_records": len(records),
        "cif_encounters_by_type": by_type,
        "finished_stays": stays["finished_stays"],
        "stays": stays["stays"],
        "mean_los_days": stays["length_of_stay_days"]["mean"],
        "deaths_total": summary["patients"]["deaths"]["total"],
        "deaths_in_hospital": summary["patients"]["deaths"]["in_hospital"],
        "fhir_counts": {
            key: counts.get(key, 0)
            for key in (
                "Patient",
                "Encounter",
                "Condition",
                "Observation",
                "MedicationRequest",
                "DiagnosticReport",
            )
        },
        "fhir_encounter_classes": dict(classes),
        "fhir_encounters_without_end": open_encounters,
        "narrative_documents": narrative["document_count"],
        "diagnosis_correct_records": correct,
        "diagnosis_wrong_records": wrong,
        "inpatient_records": inpatient_records,
        "inpatient_records_with_physiological_states": with_states,
        "inpatient_protocols_covered": len(protocols),
        "inpatient_protocols_total": len(PROTOCOL_IDS),
        "cif_records_by_kind": dict(record_kinds),
        "households": len(households),
        "households_with_several_patients": sum(len(v) > 1 for v in households.values()),
        "recipe_observations": observations,
        "recipe_joined_rows": joined,
        "sepsis_benchmark_positives": sum(r.label for r in extract_sepsis_labels(out / "cif")),
        "fhir_unpacked_mb": round(dir_megabytes(fhir), 1),
    }
    return figures


def evaluate(name: str, out: Path) -> dict:
    """Run `clinosim eval -d` (and the JP-CLINS gate for JP) and read the score."""
    country = name.split("-")[0].upper()
    report = out.parent / f"{out.name}-eval.json"
    run_cli("eval", "-d", str(out), "--country", country, "--json", str(report))
    data = json.loads(report.read_text(encoding="utf-8"))
    result: dict = {"eval_score": data["overall_score"], "eval_status": data["overall_status"]}
    for axis in data["axes"]:
        if axis["axis"] == "jp_clins_lab_compliance" and axis["applicable"]:
            check = next(c for c in axis["checks"] if c["name"] == "jp_clins_lab_cs_usage")
            result["jp_lab_compliant"] = check["detail"]["numerator"]
            result["jp_lab_total"] = check["detail"]["denominator"]
            result["jp_clins_axis_status"] = axis["status"]
    report.unlink()
    return result


def build_preset(name: str, workdir: Path) -> tuple[Path, dict]:
    """Build one preset as release.yml does and return its directory and timings."""
    out = workdir / name
    started = time.monotonic()
    build = run_cli("dataset", "build", name, "--output", str(out))
    if build.returncode != 0:
        raise SystemExit(f"build of {name} failed:\n{build.stderr[-2000:]}")
    info = {"build_seconds": round(time.monotonic() - started)}
    if name.startswith("jp-"):
        gate = run_cli("eval", "-d", str(out), "--country", "JP", "--strict", "--only-axes", "jp_clins_lab_compliance")
        info["jp_clins_strict_gate_exit"] = gate.returncode
    tarball = workdir / f"clinosim-dataset-{name}.tar.gz"
    subprocess.run(["tar", "-czf", str(tarball), name], cwd=workdir, check=True)
    info["tarball_mb"] = round(tarball.stat().st_size / 1e6, 2)
    tarball.unlink()
    return out, info


def git_commit() -> str:
    done = subprocess.run(["git", "rev-parse", "--short=9", "HEAD"], capture_output=True, text=True)
    return done.stdout.strip() or "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "presets",
        nargs="*",
        default=None,
        help="presets to build (default: all four, or none when --existing is given)",
    )
    parser.add_argument("--existing", action="append", default=[], metavar="NAME=DIR", help="count a finished build")
    parser.add_argument("--workdir", type=Path, help="parent directory for the builds (default: a new temporary one)")
    parser.add_argument("--keep", action="store_true", help="keep the built directories")
    parser.add_argument("--json", type=Path, dest="json_path", help="also write the figures as JSON")
    args = parser.parse_args()

    commit = git_commit()
    workdir = args.workdir or Path(tempfile.mkdtemp(prefix=f"clinosim-figures-{time.strftime('%Y%m%d%H%M%S')}-"))
    workdir.mkdir(parents=True, exist_ok=True)
    presets = args.presets or ([] if args.existing else list(PRESETS))
    jobs: list[tuple[str, Path | None]] = [
        (n, None) for n in presets if not any(e.startswith(n + "=") for e in args.existing)
    ]
    jobs += [(e.split("=", 1)[0], Path(e.split("=", 1)[1])) for e in args.existing]

    results = []
    for name, existing in jobs:  # one preset at a time: builds are CPU bound
        info: dict = {}
        out = existing
        if out is None:
            out, info = build_preset(name, workdir)
        figures = {**measure(name, out), **evaluate(name, out), **info, "commit": commit}
        results.append(figures)
        print(f"=== {name} (commit {commit})")
        for key, value in figures.items():
            if key != "preset":
                print(f"{key}: {value}")
        print(flush=True)
        if existing is None and not args.keep:
            shutil.rmtree(out)
    if args.json_path:
        args.json_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not args.keep and not os.listdir(workdir):
        workdir.rmdir()


if __name__ == "__main__":
    main()
