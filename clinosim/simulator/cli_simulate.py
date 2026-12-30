"""``clinosim simulate`` (alias ``generate``): population-driven simulation
and its output pipeline (CIF, template narratives, format exports)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Collection, Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from clinosim.codes.fetched import enforce_fetched_content
from clinosim.codes.notices import NOTICE_FILENAME
from clinosim.country_profile import country_profile
from clinosim.modules.output.adapter import PartialExport
from clinosim.next_change import NextChanges, collecting
from clinosim.simulator.cli_common import (
    _print_summary,
    _run_exports,
    _validate_formats,
    normalize_formats,
    seed_arg,
)
from clinosim.simulator.engine import run_beta, run_resume
from clinosim.simulator.state.affected import REASONS, Affected, affected_patients
from clinosim.simulator.state.checkpoint import StateError, read_checkpoint
from clinosim.simulator.state.delta import (
    ChangedResources,
    HeldElsewhere,
    RecordInputs,
    WorkingRecords,
    add_contributions,
    gone_records,
    ledger_from_output,
    patients_with_a_lost_resource,
    record_inputs,
    records_to_refresh,
    records_to_write,
    write_cohort_totals,
    write_fhir_delta,
    write_record_delta,
)
from clinosim.simulator.state.engine_state import add_ledger_to_state, check_restorable, save_engine_state
from clinosim.simulator.state.home import (
    WORK_PREFIX,
    DatasetHome,
    clear_leftover_new_state,
    clear_leftover_work,
    commit_state,
    lock_home,
    point_latest,
    prepare_fresh,
    prepare_resume,
)
from clinosim.simulator.state.ledger import (
    changed_patients,
    create_ledger,
    keep_next_changes,
    merge_ledger,
    open_ledger,
)
from clinosim.simulator.state.loaded import stamp_output
from clinosim.simulator.state.resume import ResumeSettings, resolve_resume
from clinosim.types.config import SimulatorConfig
from clinosim.types.output import CIFDataset


def _enforce_jp_clins_pkg_gate(allow_legacy: bool) -> None:
    """Fail-loud when JP-CLINS package is not detected (Issue #418).

    Called at CLI entry for `--country JP`. Prior behavior silently degraded
    to legacy 5-digit JLAC10 OIDs without any signal — the axis surfaced
    Outcome.NA but the generator itself produced non-compliant output
    invisibly. Post-#418: exit 2 unless the caller explicitly opts into the
    legacy fallback via `--allow-legacy` (option C from the Issue body).

    Env var override `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1` has the same
    effect as `--allow-legacy` — meant for CI test harnesses and shell
    scripts (`scripts/reproduce.sh`) that deliberately run in a pkg-less
    environment for byte-diff / cohort verification rather than JP-CLINS
    compliance. Product code should NOT set this env var — it defeats
    the fail-loud silent-harm protection Issue #418 tracks.

    Import is inside the function so non-JP runs never pay the lookup cost
    and so the test suite can monkeypatch the loader cleanly.
    """
    from clinosim.modules.output.fhir_r4.labs.coding_package import load_lab_coding_package

    pkg = load_lab_coding_package()
    if pkg.is_available():
        return
    if os.environ.get("CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG") == "1":
        allow_legacy = True
    if not allow_legacy:
        print(
            "ERROR: JP-CLINS package not detected. `clinosim simulate --country JP`\n"
            "requires either:\n"
            "  - `clinosim terminology fetch --country jp` (downloads the JP-CLINS and\n"
            "    jpfhir-terminology packages, checks their checksums, one time), OR\n"
            "  - set $CLINOSIM_JP_CLINS_PKG_DIR to a directory holding the package files.\n"
            "`clinosim terminology status --country jp` shows what is installed.\n"
            "Without the package, output would fall back to legacy 5-digit JLAC10 OIDs\n"
            "(non-JP-CLINS eCS compliant) with no signal to downstream consumers.\n"
            "Pass `--allow-legacy` to acknowledge non-compliant output and continue.",
            file=sys.stderr,
        )
        sys.exit(2)
    print(
        "WARN: JP-CLINS package not detected — --allow-legacy was passed, so\n"
        "  the run will continue with legacy 5-digit JLAC10 OID output.\n"
        "  Output will NOT be JP-CLINS eCS compliant. Downstream validators\n"
        "  (jp_clins_lab_compliance axis) will surface Outcome.NA rather than PASS.",
        file=sys.stderr,
    )


def simulation_window(start: str | None, end: str | None, *, today: date) -> tuple[date, date]:
    """The (start, end) dates of a run (Issue #3618).

    Without ``--end`` the window ends on the day before ``today``: the snapshot
    day is then complete, so no generated timestamp (a result, dose, note or
    discharge scheduled later in the day) lies after the moment the cohort is
    generated. Without ``--start`` it begins one year before the end.
    """
    end_date = datetime.strptime(end, "%Y-%m-%d").date() if end else today - timedelta(days=1)
    start_date = datetime.strptime(start, "%Y-%m-%d").date() if start else end_date - timedelta(days=365)
    return start_date, end_date


def register(sub: argparse._SubParsersAction) -> None:
    """Add the `simulate` command (population-driven simulation, with the deprecated alias `generate`) and its
    options to
    the command-line parser."""
    # === simulate: population-driven simulation ===
    # The original command name was "generate"; the canonical command is
    # now "simulate", reflecting that this is a physiology-driven simulator
    # rather than a random generator. "generate" is kept as a deprecation
    # alias. A deprecation warning is emitted on stderr only when the
    # alias is invoked (checked in run() via sys.argv).
    gen = sub.add_parser(
        "simulate",
        aliases=["generate"],
        help="Simulate patient data from population + physiology (alias: generate — deprecated)",
    )
    gen.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output directory (default: ./output; with --save-state or --resume: HOME/deltas/<end date>)",
    )
    gen.add_argument(
        "-p",
        "--population",
        type=int,
        default=argparse.SUPPRESS,
        help="Catchment population (default: hospital recommended)",
    )
    # --seed, --country, --format and --jp-insurance default to None so that "not given" can be told apart on
    # --resume (the saved value is used); a fresh run fills the defaults in _fresh_defaults().
    gen.add_argument(
        "-s", "--seed", type=seed_arg, default=None, help="Random seed, an integer in [0, 4294967295] (default: 42)"
    )
    gen.add_argument("--country", default=None, help="Country code (US or JP) (default: US)")
    gen.add_argument(
        "--start",
        default=None,
        help="Simulation start date YYYY-MM-DD (default: 1 year before --end)",
    )
    gen.add_argument(
        "--end",
        default=None,
        help="Simulation end date / snapshot date YYYY-MM-DD (default: yesterday, so the snapshot day is complete). Inpatients still admitted on this date have no discharge.",  # noqa: E501
    )
    gen.add_argument(
        "--format",
        nargs="+",
        default=None,
        help="Output formats: cif, csv, fhir-r4 (alias: fhir) (default: cif). Add more by registering an "
        "OutputAdapter.",
    )
    gen.add_argument(
        "--hospital-config",
        default=None,
        help="Hospital operations YAML (default: config/hospital_operations.yaml)",
    )
    gen.add_argument(
        "--jp-insurance",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="(JP only) Include Japanese insurance enrollment / insurance-card member number "
        "(emitted as FHIR Coverage; default: on). Use --no-jp-insurance to omit. "
        "Ignored for non-JP countries.",
    )
    gen.add_argument(
        "--cache-dir",
        default=None,
        help="Deprecated: use --save-state and --resume, which give the data of one longer run; this option can differ "
        "from it for a patient whose earlier stay is reused. Path to a previous output directory; with the same seed, "
        "configuration and country, its finished stays are loaded instead of simulated again.",
    )
    gen.add_argument(
        "--save-state",
        default=None,
        metavar="HOME",
        help="Save the engine state of this run into the dataset home HOME: HOME/state/ (the saved state, replaced "
        "only after every output is written; the previous one is kept in HOME/state.prev/) and, without -o, the "
        "outputs in HOME/deltas/<end date>/. HOME must not hold a saved state yet (to continue one, use --resume). "
        "Cannot be combined with --cache-dir or --resume.",
    )
    gen.add_argument(
        "--resume",
        default=None,
        metavar="HOME",
        help="Continue the run saved in the dataset home HOME (see --save-state) from the day after its saved end to "
        "--end (default: yesterday). Options not given (--seed, --country, -p, --format, --jp-insurance) are taken "
        "from the saved state; a given one that differs is refused. The outputs go to HOME/deltas/<end date>/ "
        "(or -o) and the saved state is replaced after they are written. Cannot be combined with --save-state "
        "or --cache-dir.",
    )
    gen.add_argument(
        "--full-recompute",
        action="store_true",
        default=False,
        help="With --resume: recompute the output of every patient instead of only the affected ones. The delta and "
        "the saved state are the same; a patient whose output changed although it was not in the affected set is "
        "reported.",
    )
    gen.add_argument(
        "--log-file",
        default=None,
        help="Path to the structured JSONL simulator log (Issue #172). Defaults "
        "to <output-dir>/simulator.log. Each line is one JSON event with "
        "`ts` / `module` / `event` / stage timings. Use `tail -f` to watch a "
        "run live; use `jq -c '{module,event,elapsed_s}'` for post-run "
        "profiling. Log level via CLINOSIM_LOG_LEVEL (default INFO).",
    )
    gen.add_argument(
        "--decision-log",
        nargs="?",
        const="",
        default=None,
        metavar="RULE_PREFIXES",
        help="Write the per-patient decision log to <output-dir>/decisions.log: one JSON "
        "object per rule decision with patient, encounter, hospital day, whether the rule fired and why. "
        "Off by default (large: about 10^6 lines at p=10000); changes no generated record. Optionally a "
        "comma-separated list of rule prefixes (for example discharge.criterion,drug_safety.gate) keeps "
        "a targeted run small.",
    )
    gen.add_argument(
        "--allow-legacy",
        action="store_true",
        default=False,
        help="(JP only) Permit generation to proceed with legacy 5-digit JLAC10 OID "
        "output when the JP-CLINS package is not installed (Issue #418). "
        "Default is fail-loud: `--country JP` requires the pkg "
        "(one time: `clinosim terminology fetch --country jp`) "
        "so the emitted output is JP-CLINS eCS compliant. Set this flag to "
        "acknowledge non-compliant output — the run will print a warning and "
        "produce legacy fallback codes. Ignored for non-JP countries.",
    )
    gen.set_defaults(handler=run)


def _fresh_defaults(args: Any) -> None:
    """Fill the options of a fresh run that the parser leaves ``None`` with their defaults."""
    if args.seed is None:
        args.seed = 42
    if args.country is None:
        args.country = "US"
    if args.format is None:
        args.format = ["cif"]
    if args.jp_insurance is None:
        args.jp_insurance = True


def _announce_country(args: Any, country: str, jp_insurance: bool) -> None:
    """The JP-CLINS gate and the JP insurance line for ``country``, for a fresh run and a resume alike."""
    profile = country_profile(country)
    if profile.uses("jp_clins"):
        _enforce_jp_clins_pkg_gate(allow_legacy=getattr(args, "allow_legacy", False))
    if profile.has_feature("insurance_numbers_optional"):
        print(f"  JP insurance numbers (被保険者番号): {'on' if jp_insurance else 'off'}")


def _attach_logs(args: Any) -> str | None:
    """Attach the simulator log (and the decision log when asked) under ``args.output``; returns the decision arg."""
    # Issue #172: attach the unified simulator JSONL log before the run so its phase-boundary events and
    # enricher aggregates are captured. Default path is <output-dir>/simulator.log; overridable via --log-file.
    # Level via CLINOSIM_LOG_LEVEL (default INFO).
    from clinosim import log as sim_log

    log_path = getattr(args, "log_file", None) or os.path.join(args.output, "simulator.log")
    sim_log.configure(log_path)
    print(f"  Log: {log_path}")
    decision_arg = getattr(args, "decision_log", None)
    if decision_arg is not None:
        from clinosim import decision_log

        decision_path = os.path.join(args.output, "decisions.log")
        prefixes = [p for p in decision_arg.split(",") if p]
        decision_log.configure(decision_path, rules=prefixes or None)
        print(f"  Decision log: {decision_path}")
    return decision_arg


def _write_cif(
    dataset: CIFDataset,
    *,
    output: str,
    config: SimulatorConfig,
) -> str:
    """Write the CIF, the cohort summary and the F4 cache manifest of a fresh run and return the CIF directory."""
    from clinosim.modules.output.cif_writer import write_cif
    from clinosim.modules.output.cohort_summary import write_cohort_summary

    cif_dir = os.path.join(output, "cif")
    write_cif(dataset, cif_dir)
    write_cohort_summary(cif_dir)  # summary/cohort-summary.json, from the CIF just written

    # F4: write _cache_manifest.json alongside the output so a
    # future `run_beta(..., cache_dir=args.output)` call (later cursor / cron
    # advance) can validate + reuse already-discharged patients from this run.
    from clinosim.simulator.memoize import write_cache_manifest

    write_cache_manifest(Path(output), config)
    return cif_dir


def _close_decision_log(decision_arg: str | None) -> None:
    """Close and flush the decision log, when the run kept one."""
    if decision_arg is not None:
        from clinosim import decision_log

        decision_log.configure(None)


def _write_exports(
    cif_dir: str,
    *,
    output: str,
    formats: list[str],
    country: str,
    seed: int,
    on_resource: Callable[[str, str, str, str], None] | None = None,
    part: PartialExport | None = None,
    extracts: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Write the template narratives and the format exports of the CIF in ``cif_dir``, of ``part`` of it when given.

    ``on_resource`` is told which patient and record each exported resource belongs to. ``extracts`` stand
    for the patients' other records, which the notes mention (:mod:`record_extract`). Returns the narrative pass's
    per-record counts.
    """
    # Stage 2 (AD-65): auto-invoke the template narrative pass so cohorts are
    # always emit-ready. `clinosim narrate` remains available to regenerate
    # (or LLM-narrate, once the LLM pass lands) on top of an existing structural CIF.
    from clinosim.modules.document.narrative.passes import TemplateNarrativePass

    _narrative_pass = TemplateNarrativePass(
        cif_dir=cif_dir,
        version_id="template",
        country=country,
        rng_seed=seed,
        records=None if part is None else part.records,
        extracts=extracts,
    )
    _narrative_pass.run()
    os.makedirs(os.path.join(cif_dir, "narratives"), exist_ok=True)
    with open(os.path.join(cif_dir, "narratives", "current_version.txt"), "w", encoding="utf-8") as f:
        f.write("template")

    # Format exports via the adapter registry (AD-58). Add a format = register an adapter.
    # DocumentReference resources are emitted from record.documents (Stage 1 enricher).
    _run_exports(formats, cif_dir, output, country, on_resource=on_resource, part=part)
    return _narrative_pass.record_counts


def _every_record(
    inputs: RecordInputs,
    changed: Callable[[dict[str, Any]], bool] | None = None,
    written: Callable[[dict[str, Any]], None] | None = None,
) -> PartialExport:
    """An export of the whole CIF that does not gather the facts of ``inputs`` a second time."""
    return PartialExport(
        frozenset(inputs.digests),
        inputs.facts,
        lambda _type, _id, _record: False,
        changed=changed,
        written=written,
    )


def run(args: Any, parser: argparse.ArgumentParser) -> None:
    """Run the simulation with the options given on the command line and write the output; prints a deprecation warning
    when invoked as `generate`."""
    # Canonical command is "simulate"; "generate" is a deprecation alias.
    # argparse's alias mechanism returns the token the user actually typed in
    # args.command, so both are accepted and the alias path emits a
    # deprecation warning on stderr.
    if args.command == "generate":
        import sys as _sys

        print(
            "clinosim: DeprecationWarning: 'generate' subcommand is deprecated, "
            "use 'simulate' instead. Backward-compat alias will be removed in a "
            "future release.",
            file=_sys.stderr,
        )
    if args.format is not None:
        _validate_formats(args.format, parser)  # fail fast on bad --format (AD-58)
    save_state_arg = getattr(args, "save_state", None)
    resume_arg = getattr(args, "resume", None)
    if args.format is not None and (save_state_arg is not None or resume_arg is not None):
        _require_delta_formats(args.format, parser)
    if save_state_arg is not None and not save_state_arg.strip():
        parser.error("--save-state needs a directory (an empty value is not accepted)")
    if resume_arg is not None and not resume_arg.strip():
        parser.error("--resume needs a directory (an empty value is not accepted)")
    if save_state_arg is not None and getattr(args, "cache_dir", None):
        parser.error("--save-state cannot be combined with --cache-dir")
    if resume_arg is not None and save_state_arg is not None:
        parser.error("--resume cannot be combined with --save-state")
    if resume_arg is not None and getattr(args, "cache_dir", None):
        parser.error("--resume cannot be combined with --cache-dir")
    if getattr(args, "cache_dir", None):
        print(
            "clinosim: DeprecationWarning: '--cache-dir' is deprecated and will be removed in a future release; "
            "use '--save-state' and '--resume', which give the same data as one longer run.",
            file=sys.stderr,
        )
    if resume_arg is None and getattr(args, "full_recompute", False):
        parser.error("--full-recompute needs --resume")
    root = resume_arg if resume_arg is not None else save_state_arg
    home = DatasetHome(Path(root)) if root is not None else None
    # A resume of a directory that does not exist is refused below without creating it.
    lock = home is not None and (save_state_arg is not None or home.root.is_dir())
    try:
        with lock_home(home) if home is not None and lock else nullcontext():
            if resume_arg is not None:
                assert home is not None
                _run_resume(args, parser, home)
            else:
                _run_fresh(args, parser, home)
    except StateError as e:
        parser.error(str(e))


def _run_fresh(args: Any, parser: argparse.ArgumentParser, home: DatasetHome | None) -> None:
    """A run from scratch (optionally saving its state into ``home``)."""
    _fresh_defaults(args)
    enforce_fetched_content(args.country)  # stop with guidance when a fetch-required source is missing
    start_date, end_date = simulation_window(args.start, args.end, today=date.today())
    if args.output is None:  # resolved before anything (the log, the exports) uses it
        args.output = str(home.delta_dir(end_date)) if home else "./output"
    end = end_date.strftime("%Y-%m-%d")
    start = start_date.strftime("%Y-%m-%d")
    # Bug D fix: -p uses argparse.SUPPRESS as default, so args.population is only
    # present when the user explicitly passed -p/--population. None → engine.py
    # resolves to the hospital's recommended_population; never a silent sentinel.
    population_arg = getattr(args, "population", None)
    config = SimulatorConfig(
        catchment_population=population_arg,
        time_range=(start, end),
        random_seed=args.seed,
        country=args.country,
        snapshot_date=end,
        jp_insurance_numbers=args.jp_insurance,
    )
    hospital_ops = getattr(args, "hospital_config", None)
    pop_label = str(population_arg) if population_arg is not None else "hospital recommended"
    print(f"clinosim simulate: population={pop_label}, seed={args.seed}, country={args.country}, period={start}~{end}")
    _announce_country(args, args.country, args.jp_insurance)
    if hospital_ops:
        print(f"  Hospital config: {hospital_ops}")
    # F4: reuse prior snapshot's discharged patients when
    # --cache-dir is provided. run_beta validates seed / config / country
    # match; on mismatch it prints a warn and full-recomputes.
    cache_dir_arg = getattr(args, "cache_dir", None)
    if cache_dir_arg:
        print(f"  Cache dir (F4 memoize): {cache_dir_arg}")
    if home is not None:
        try:
            _require_outside_state(Path(args.output), home)  # before the log creates anything there
        except StateError as e:
            parser.error(str(e))
    decision_arg = _attach_logs(args)
    on_forward_done = None
    if home is not None:
        try:
            prepare_fresh(home)
        except StateError as e:
            parser.error(str(e))
        new_state_dir = home.new_state_dir

        def on_forward_done(forward: Any) -> None:
            """Save the state the forward loop left into ``HOME/state.new``."""
            save_engine_state(forward, new_state_dir, formats=list(args.format))

    exports: dict[str, Any] = {
        "output": args.output,
        "formats": args.format,
        "country": args.country,
        "seed": args.seed,
    }
    # The output steps report the date at which each patient's output next changes, which a resume reads.
    with collecting(end_date) as changes:
        dataset = run_beta(
            config, hospital_config_path=hospital_ops, cache_dir=cache_dir_arg, on_forward_done=on_forward_done
        )
        _close_decision_log(decision_arg)
        cif_dir = _write_cif(dataset, output=args.output, config=config)
        if home is None:
            _write_exports(cif_dir, **exports)
        else:
            inputs = record_inputs(Path(cif_dir), args.country, end_date)
            with create_ledger(home.new_state_dir) as ledger:
                narrative = _write_exports(
                    cif_dir,
                    **exports,
                    on_resource=ledger.own_resource,
                    part=_every_record(inputs, written=ledger.digest_resource),
                    extracts=inputs.extracts,
                )
    if home is not None:
        ledger_from_output(Path(args.output), args.format, home.new_state_dir, inputs)
        add_contributions(Path(args.output), home.new_state_dir, narrative, changes)
        add_ledger_to_state(home.new_state_dir)
        stamp_output(Path(args.output), home, base_end=None, end=end)
        commit_state(home)  # only now, with every output written, does the new state replace the old
        point_latest(home, Path(args.output))
        print(f"  State saved: {home.state_dir}")
    _print_summary(dataset, args.output)


def _resolve_resume_settings(args: Any, parser: argparse.ArgumentParser, home: DatasetHome) -> ResumeSettings:
    """The settings of a resume from the options and the saved checkpoint; a refusal ends the command (exit 2)."""
    try:
        start_arg = date.fromisoformat(args.start) if args.start else None
        _, end_date = simulation_window(None, args.end, today=date.today())
    except ValueError as e:  # a date that does not parse
        parser.error(f"--start or --end is not a date (YYYY-MM-DD): {e}")
    try:
        prepare_resume(home)
        return resolve_resume(
            read_checkpoint(home.state_dir),
            end=end_date,
            seed=args.seed,
            country=args.country,
            population=getattr(args, "population", None),
            start=start_arg,
            formats=args.format,
            jp_insurance=args.jp_insurance,
        )
    except StateError as e:
        parser.error(str(e))


DELTA_PARTS = ("cif", "csv", "fhir_r4", "catalog", "summary")
DELTA_FORMATS = ("cif", "csv", "fhir-r4")  # the formats a delta can be written for


def _require_delta_formats(formats: list[str], parser: argparse.ArgumentParser) -> None:
    """Refuse (exit 2) a format that has no delta support, before anything is generated or written."""
    for fmt in normalize_formats(formats):
        if fmt not in DELTA_FORMATS:
            parser.error(
                f"--save-state and --resume cannot write the format {fmt!r}: only {', '.join(DELTA_FORMATS)} "
                "have a delta; run without --save-state to export it"
            )


def _require_outside_state(output: Path, home: DatasetHome) -> None:
    """Refuse an output directory inside a directory of ``home`` that a run replaces or removes."""
    root, target = home.root.resolve(), output.resolve()
    if not target.is_relative_to(root) or target == root:
        return
    first = target.relative_to(root).parts[0]
    states = {d.name for d in (home.state_dir, home.new_state_dir, home.prev_state_dir)}
    if first in states or first.startswith(WORK_PREFIX):
        raise StateError(f"{output}: the output directory is inside the state or work directories of {home.root}")


def _require_free_output(output: Path, home: DatasetHome) -> None:
    """Refuse an output directory that is HOME itself or already holds delta files (logs at its root are fine)."""
    if output.resolve() == home.root.resolve():
        raise StateError(f"{output}: the output directory is the dataset home itself")
    for part in DELTA_PARTS:
        folder = output / part
        if folder.is_dir() and any(p.is_file() for p in folder.rglob("*")):
            raise StateError(
                f"{folder}: the output directory already holds files; choose an empty or new one. "
                "A resume that failed earlier may have left these files: delete the directories "
                f"{', '.join(DELTA_PARTS)} inside {output} to retry"
            )


def _run_resume(args: Any, parser: argparse.ArgumentParser, home: DatasetHome) -> None:
    """Continue the run saved in ``home`` to a later end date."""
    settings = _resolve_resume_settings(args, parser, home)
    if settings.has_nothing_to_do:  # decided before the log is configured: nothing is written
        print(f"Nothing to do: the saved state already ends on {settings.saved_end.isoformat()}")
        return
    enforce_fetched_content(settings.country)  # stop with guidance when a fetch-required source is missing
    hospital_ops = getattr(args, "hospital_config", None)
    try:
        # Every refusal that needs no run comes before anything is written (the log, state.new, the outputs).
        check_restorable(
            home.state_dir,
            hospital_config_path=hospital_ops,
            every_row=bool(getattr(args, "full_recompute", False)),
        )
        if args.output is None:
            args.output = str(home.delta_dir(settings.end))
        _require_outside_state(Path(args.output), home)
        _require_free_output(Path(args.output), home)
        clear_leftover_new_state(home)
        clear_leftover_work(home)
    except StateError as e:
        parser.error(str(e))
    print(
        f"clinosim simulate: resume {home.root}, population={settings.catchment_population}, seed={settings.seed}, "
        f"country={settings.country}, period={settings.first_start.isoformat()}~{settings.end.isoformat()} "
        f"(continuing after {settings.saved_end.isoformat()})"
    )
    _announce_country(args, settings.country, settings.jp_insurance)
    if hospital_ops:
        print(f"  Hospital config: {hospital_ops}")
    decision_arg = _attach_logs(args)
    new_state_dir = home.new_state_dir
    started = time.monotonic()

    def on_forward_done(forward: Any) -> None:
        """Save the state the forward loop left into ``HOME/state.new``, with the extended end chain."""
        save_engine_state(
            forward,
            new_state_dir,
            formats=settings.formats,
            end_chain=settings.end_chain,
        )

    full = bool(getattr(args, "full_recompute", False))
    selected: list[Affected] = []

    def select_patients(forward: Any) -> Collection[str] | None:
        """The patients to finish and export: the affected ones, or everyone with --full-recompute."""
        records = {r.patient.patient_id for r in forward.ctx.patient_records}
        affected = affected_patients(forward.changes.patients, records, home.state_dir, settings.end)
        selected.append(affected)
        n = affected.total if full else len(affected.patients)
        counts = ", ".join(f"{len(affected.reasons[r])} {r}" for r in REASONS)
        print(f"  Recompute: {n} of {affected.total} patients (affected: {counts})", flush=True)
        return None if full else affected.patients

    with collecting(settings.end) as changes:
        try:
            dataset = run_resume(
                home.state_dir,
                settings.end,
                hospital_config_path=hospital_ops,
                on_forward_done=on_forward_done,
                select_patients=select_patients,
                on_demand=not full,
            )
        except StateError as e:
            parser.error(str(e))
        work = Path(tempfile.mkdtemp(prefix=WORK_PREFIX, dir=home.root))
        try:
            export_delta(
                dataset,
                settings,
                previous=home.state_dir,
                new_state=new_state_dir,
                work=work,
                output=Path(args.output),
                decision_arg=decision_arg,
                patients=None if full else selected[0].patients,
                affected=selected[0],
                changes=changes,
                commit=lambda: _commit_resume(home, Path(args.output), settings),
            )
        finally:
            shutil.rmtree(work, ignore_errors=True)
    print(f"  State saved: {home.state_dir}")
    _print_summary(dataset, args.output, whole_dataset=True, recomputed_only=not full)
    elapsed = time.monotonic() - started
    print(f"clinosim resume: {settings.saved_end.isoformat()} -> {settings.end.isoformat()} done in {elapsed:.0f} s")


def _commit_resume(home: DatasetHome, output: Path, settings: ResumeSettings) -> None:
    """Name the home in the delta, replace the state (only now, with every output written) and move ``latest``."""
    stamp_output(output, home, base_end=settings.saved_end.isoformat(), end=settings.end.isoformat())
    commit_state(home)
    point_latest(home, output)


def export_delta(
    dataset: CIFDataset,
    settings: ResumeSettings,
    *,
    previous: Path,
    new_state: Path,
    work: Path,
    output: Path,
    decision_arg: str | None = None,
    patients: Collection[str] | None = None,
    affected: Affected | None = None,
    changes: NextChanges | None = None,
    commit: Callable[[], None] | None = None,
) -> None:
    """Export a finished resume and write what differs from the run before into ``output``.

    ``dataset`` holds the records of ``patients`` (everyone when ``None``), as ``finish_run`` returns them. The full
    output of those patients is built in the empty directory ``work`` and compared with the ledger in ``previous``; the
    ledger of this run is written into ``new_state``, which already holds the saved state. ``commit`` runs after the
    delta has arrived in ``output``; if it fails the delta is taken back.

    ``changes`` holds the next change dates reported while the records were finished and exported. ``affected`` is
    recorded in the delta; when it is given and ``patients`` is ``None`` (a full recompute), patients that changed
    outside it are reported.
    """
    _close_decision_log(decision_arg)
    working = WorkingRecords(dataset, work / "cif")
    inputs = working.inputs(None if patients is None else previous, settings.country, settings.end)
    # The records this run writes: all of them in a full recompute, otherwise those whose output can have changed
    # (Issue #5292). The others, and the resources written at them, stand as the run before left them.
    records = None if patients is None else records_to_write(inputs, previous, settings.end)
    exported = _export_records(working, work, settings, inputs, records, previous)
    add_contributions(work, work, exported.narrative, changes, records, patients or ())
    staging = work / "delta"
    _write_delta(previous, work, staging, settings, patients, records, inputs, exported.changed)
    missed: list[str] = []
    if affected is not None and patients is None:
        missed = sorted(changed_patients(previous, work) - affected.patients)
        keep_next_changes(previous, work, affected.patients | set(missed))
    replaced = None if records is None else records | gone_records(previous, patients, inputs.digests)
    refreshed: dict[str, str] = {}
    if changes is not None:
        days = {key: changes.record_refresh_date(key) for key in exported.refreshed}
        refreshed = {key: day.isoformat() if day else "" for key, day in days.items()}
    merge_ledger(previous, work, new_state, patients, replaced, exported.several, refreshed)
    # The totals of the whole cohort, from the ledger: a subset's export counts only its own patients, and a full
    # recompute writes them the same way so that both give the same files.
    write_cohort_totals(staging, new_state)
    add_ledger_to_state(new_state)
    if affected is not None:
        written = inputs.digests if records is None else records
        _write_recompute_note(staging, affected, full=patients is None, missed=missed, written=len(written))
    moved: list[Path] = []
    try:
        _move_delta(staging, output, moved)  # only now, with every writer done, does the delta arrive
        if commit is not None:
            commit()
    except BaseException:
        _remove_moved(moved)  # a retry must find the output free
        raise


@dataclass
class _Exported:
    """What :func:`_export_records` wrote."""

    narrative: dict[str, dict[str, Any]]  # the narrative counts per record
    several: set[tuple[str, str]]  # the resources that were left to a record not written
    changed: ChangedResources
    refreshed: set[str]  # the records of which only the resources a date changes alone were written


def _export_records(
    working: WorkingRecords,
    work: Path,
    settings: ResumeSettings,
    inputs: RecordInputs,
    records: set[str] | None,
    previous: Path,
) -> _Exported:
    """Export ``records`` (all when ``None``) of the ``working`` CIF in ``work`` into it, with the run's ledger.

    When one of them turns out to have lost a resource that a record left out may still build, the remaining records of
    that patient are added to ``records`` and the export is made again. Of the other records whose Patient or Coverage
    the date changes, those resources are written (Issue #5273).
    """
    exports: dict[str, Any] = {
        "output": str(work),
        "formats": settings.formats,
        "country": settings.country,
        "seed": settings.seed,
        "extracts": inputs.extracts,
    }
    by_date = set() if records is None else records_to_refresh(inputs, previous, settings.end)
    while True:
        refreshed = by_date - (records or set())
        working.write(inputs.digests if records is None else records | refreshed)
        with open_ledger(previous) as before, create_ledger(work) as ledger:
            changed = ChangedResources(before, ledger)
            held = HeldElsewhere(before, inputs.facts, records or ())
            part = (
                _every_record(inputs, changed)
                if records is None
                else PartialExport(records, inputs.facts, held, refreshed, changed)
            )
            narrative = _write_exports(str(work / "cif"), **exports, on_resource=ledger.own_resource, part=part)
        written = len(inputs.digests if records is None else records)
        more = f", and the insurance of {len(refreshed)} others" if refreshed else ""
        print(f"  Write: {written} of the {len(inputs.digests)} records of the recomputed patients{more}", flush=True)
        lost = patients_with_a_lost_resource(previous, work, inputs, records) if records is not None else set()
        if records is None or not lost:
            return _Exported(narrative, held.several, changed, refreshed)
        records.update(key for key, (patient, _digest) in inputs.digests.items() if patient in lost)


def _write_recompute_note(output: Path, affected: Affected, *, full: bool, missed: list[str], written: int) -> None:
    """Record in the delta how many patients were recomputed and why, and how many records were exported again
    (``cif/recompute.json`` and, when there is one, the FHIR manifest), and warn about patients a full recompute found
    outside the affected set."""
    note: dict[str, Any] = {
        "mode": "full" if full else "affected",
        "recomputed": affected.total if full else len(affected.patients),
        "total_patients": affected.total,
        "affected": {reason: len(affected.reasons[reason]) for reason in REASONS},
        "written_records": written,
        "total_records": json.loads((output / "cif" / "metadata.json").read_text(encoding="utf-8"))["total_records"],
    }
    if full:
        note["changed_outside_affected"] = missed
    (output / "cif" / "recompute.json").write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
    manifest_path = output / "fhir_r4" / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["incremental"]["recompute"] = note
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    if missed:
        print(
            f"clinosim: warning: {len(missed)} patients changed although they were not in the affected set "
            f"(a resume without --full-recompute would have left them out): {', '.join(missed[:10])}",
            file=sys.stderr,
        )


def _remove_moved(moved: list[Path]) -> None:
    """Delete exactly the paths a failed :func:`_move_delta` put into the output; nothing else is touched."""
    for path in moved:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)


def _move_delta(staging: Path, output: Path, moved: list[Path]) -> None:
    """Move the delta parts and the notice from ``staging`` into ``output`` (their targets hold no files).

    Every target is appended to ``moved`` just before it is moved, so the caller can undo a move that stops half way.
    """
    output.mkdir(parents=True, exist_ok=True)
    for name in (*DELTA_PARTS, NOTICE_FILENAME):
        source = staging / name
        if not source.exists():
            continue
        target = output / name
        if target.is_dir():
            shutil.rmtree(target)
        moved.append(target)
        shutil.move(str(source), str(target))


def _write_delta(
    previous: Path,
    full: Path,
    output: Path,
    settings: ResumeSettings,
    patients: Collection[str] | None,
    records: Collection[str] | None,
    inputs: RecordInputs,
    changed: ChangedResources,
) -> None:
    """Write what differs from the run of the ledger in ``previous`` into ``output``, from the full export in ``full``.

    ``full`` also holds this run's ledger, which receives the digests.
    """
    base_end, end = settings.saved_end.isoformat(), settings.end.isoformat()
    n_new = n_changed = n_deleted = 0
    if "fhir-r4" in settings.formats:
        counts = write_fhir_delta(
            full / "fhir_r4",
            previous,
            full,
            output / "fhir_r4",
            changed,
            base_end=base_end,
            end=end,
            patients=patients,
            records=records,
        )
        n_new, n_changed, n_deleted = counts.new, counts.changed, counts.deleted
    record_counts = write_record_delta(
        full,
        previous,
        full,
        output,
        formats=settings.formats,
        patients=patients,
        records=records,
        inputs=inputs,
    )
    notice = full / NOTICE_FILENAME
    if notice.is_file():
        shutil.copyfile(notice, output / NOTICE_FILENAME)
    print(
        f"  delta: {n_new} new, {n_changed} changed, {n_deleted} deleted resources; "
        f"{record_counts.new} new, {record_counts.changed} changed, {record_counts.deleted} deleted records"
    )
