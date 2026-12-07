"""Measure the expectations behind the stay-evaluated condition names (Issues #4554, #4555).

Two reference tables are measured on a population run, not authored:

- ``clinosim/modules/clinical_course/reference_data/risk_factor_expectation.yaml``: per disease and
  complication, the mean over the draws of the product of the multipliers of the risk-factor entries
  named in ``stay_risk_factors.yaml`` that hold (``engine.evaluate_complications`` divides the
  probability of a draw by it);
- ``clinosim/modules/clinical_course/reference_data/archetype_modifier_prevalence.yaml``: per disease,
  the share of the admitted patients for whom an archetype-modifier condition the record decides at
  admission holds (a home medication, a history name, a count of earlier stays; Issues #4554, #4641).

Run a population once per country and seed, then merge the runs and write the tables::

    PYTHONPATH=. python scripts/measure_risk_factor_expectation.py run --country US -p 1000 -s 42 --out us.json
    PYTHONPATH=. python scripts/measure_risk_factor_expectation.py run --country JP -p 1000 -s 42 --out jp.json
    PYTHONPATH=. python scripts/measure_risk_factor_expectation.py merge us.json jp.json --write

The conditions measured here read the stay's labs, medications and the patient, not the rescaling, so a
re-measurement is valid whatever the tables hold. The script draws nothing of its own.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

REF = Path(__file__).resolve().parent.parent / "clinosim" / "modules" / "clinical_course" / "reference_data"
MIN_DRAWS = 30
"""A complication with fewer draws than this in the merged runs keeps factor 1 (reported, not written)."""


def _run(args: argparse.Namespace) -> None:
    from clinosim.modules.clinical_course import engine
    from clinosim.modules.clinical_course.modifier_conditions import (
        ARCHETYPE_MODIFIER_PREDICATES,
        ARCHETYPE_STAY_KINDS,
        ArchetypeFacts,
    )
    from clinosim.modules.clinical_course.stay_risk_conditions import STAY_LAB, STAY_MEDICATION
    from clinosim.simulator import daily_loop, inpatient
    from clinosim.simulator.engine import run_beta
    from clinosim.types.config import SimulatorConfig

    risk: dict[str, dict[str, dict[str, Any]]] = defaultdict(
        lambda: defaultdict(lambda: {"draws": 0, "product_sum": 0.0, "holds": defaultdict(int)})
    )
    arch: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    current = {"disease": ""}

    original_apply = daily_loop._apply_complications
    original_eval = daily_loop.evaluate_complications
    original_admission = inpatient._admission_state

    def apply_wrapper(stay: Any, run: Any, day: int, comp_list: list) -> None:
        current["disease"] = stay.disease_id
        original_apply(stay, run, day, comp_list)

    def eval_wrapper(day, state, patient, complications, active, rng, severity="moderate", context=None, **kw):  # type: ignore[no-untyped-def]
        for comp in complications:
            name = comp.get("name", "")
            if name in active:
                continue
            lo, hi = comp.get("onset_day_range", engine.COMPLICATION_ONSET_RANGE_DEFAULT)
            if not (lo <= day <= hi):
                continue
            parent = comp.get("parent_complication")
            if parent and parent not in active:
                continue
            product = 1.0
            cell = risk[current["disease"]][name]
            for rf in comp.get("risk_factors", []):
                cond = rf.get("condition", "")
                predicate = engine.RISK_FACTOR_PREDICATES.resolve(cond)
                if predicate is None or predicate.kind not in (STAY_LAB, STAY_MEDICATION):
                    continue
                if engine._evaluate_risk_condition(cond, state, patient, day, severity, context):
                    product *= rf.get("multiplier", engine.COMPLICATION_RISK_MULTIPLIER_DEFAULT)
                    cell["holds"][cond] += 1
            cell["draws"] += 1
            cell["product_sum"] += product
        return original_eval(day, state, patient, complications, active, rng, severity, context, **kw)

    def admission_wrapper(patient: Any, event: Any, protocol: Any, *a: Any, **kw: Any) -> Any:
        for mod in protocol.archetype_modifiers or []:
            cond = mod.get("condition", "")
            predicate = ARCHETYPE_MODIFIER_PREDICATES.resolve(cond)
            if predicate is not None and predicate.kind in ARCHETYPE_STAY_KINDS:
                cell = arch[protocol.disease_id][cond]
                cell[1] += 1
                facts = ArchetypeFacts(patient.physiological_profile, patient, event.timestamp)
                cell[0] += bool(predicate.evaluate(facts))
        return original_admission(patient, event, protocol, *a, **kw)

    daily_loop._apply_complications = apply_wrapper
    daily_loop.evaluate_complications = eval_wrapper
    inpatient._admission_state = admission_wrapper
    config = SimulatorConfig(
        catchment_population=args.population,
        time_range=(args.start, args.end),
        random_seed=args.seed,
        country=args.country,
        snapshot_date=args.end,
    )
    run_beta(config)
    out = {
        "risk": {d: {c: {**v, "holds": dict(v["holds"])} for c, v in cs.items()} for d, cs in risk.items()},
        "archetype": {d: {c: v for c, v in cs.items()} for d, cs in arch.items()},
    }
    Path(args.out).write_text(json.dumps(out, indent=1, sort_keys=True))


def _merge(args: argparse.Namespace) -> None:
    risk: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    holds: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    arch: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for path in args.runs:
        data = json.loads(Path(path).read_text())
        for d, cs in data["risk"].items():
            for c, v in cs.items():
                risk[d][c][0] += v["draws"]
                risk[d][c][1] += v["product_sum"]
                for name, k in v["holds"].items():
                    holds[d][c][name] += k
        for d, cs in data["archetype"].items():
            for c, (k, n) in cs.items():
                arch[d][c][0] += k
                arch[d][c][1] += n
    factors: dict[str, dict[str, float]] = {}
    print("risk factors: disease / complication: draws, expected multiplier, holds")
    for d in sorted(risk):
        for c in sorted(risk[d]):
            draws, psum = risk[d][c]
            if not holds[d][c]:
                continue
            factor = psum / draws
            print(f"  {d} / {c}: {int(draws)} draws, {factor:.4f}, {dict(holds[d][c])}")
            if draws >= MIN_DRAWS:
                factors.setdefault(d, {})[c] = round(factor, 4)
    prevalence: dict[str, dict[str, float]] = {}
    print("archetype modifiers: disease / condition: patients, holds, share")
    for d in sorted(arch):
        for c in sorted(arch[d]):
            k, n = arch[d][c]
            print(f"  {d} / {c}: {n} patients, {k} hold, {k / n:.4f}" if n else f"  {d} / {c}: 0 patients")
            if n:
                prevalence.setdefault(d, {})[c] = round(k / n, 4)
    if args.write:
        _write(REF / "risk_factor_expectation.yaml", "expected_multiplier", factors)
        _write(REF / "archetype_modifier_prevalence.yaml", "prevalence", prevalence)


def _write(path: Path, key: str, table: dict[str, dict[str, float]]) -> None:
    text = path.read_text()
    head = text[: text.index(f"\n{key}:") + 1]
    body = f"{key}:\n" if table else f"{key}: {{}}\n"
    for d in sorted(table):
        body += f"  {d}:\n"
        for c in sorted(table[d]):
            body += f"    {c}: {table[d][c]}\n"
    path.write_text(head + body)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run one population and write its counts")
    run.add_argument("--country", required=True)
    run.add_argument("-p", "--population", type=int, default=1000)
    run.add_argument("-s", "--seed", type=int, default=42)
    run.add_argument("--start", default="2023-01-01")
    run.add_argument("--end", default="2025-01-01")
    run.add_argument("--out", required=True)
    merge = sub.add_parser("merge", help="merge runs, print the tables, optionally write the YAMLs")
    merge.add_argument("runs", nargs="+")
    merge.add_argument("--write", action="store_true")
    args = parser.parse_args()
    _run(args) if args.cmd == "run" else _merge(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
