"""``clinosim load``: send generated FHIR NDJSON to a FHIR server with transaction Bundles of PUT entries,
and DELETE entries for the resources a resumed run removed."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any


def register(sub: argparse._SubParsersAction) -> None:
    """Add the `load` command (send a cohort to a FHIR server) and its options to the command-line parser."""
    ld = sub.add_parser(
        "load",
        help="Load the generated FHIR NDJSON into a FHIR server (standard REST interface)",
    )
    ld.add_argument("output_dir", help="Output directory of a run (reads its fhir_r4/*.ndjson)")
    ld.add_argument(
        "--server", default=None, help="FHIR base URL, e.g. http://localhost:8080/fhir (not needed with --dry-run)"
    )
    ld.add_argument(
        "--batch-size",
        type=int,
        default=None,
        help="Resources per Bundle (default from clinosim/config/fhir_load.yaml)",
    )
    ld.add_argument(
        "--method",
        choices=["transaction", "batch", "import"],
        default=None,
        help="Bundle type (default transaction), or import: the Bulk Data $import operation",
    )
    ld.add_argument(
        "--source-base-url",
        default=None,
        metavar="URL",
        help="With --method import: URL under which the FHIR server fetches <type>.ndjson (your fhir_r4/ folder)",
    )
    ld.add_argument(
        "--import-timeout",
        type=float,
        default=None,
        help="With --method import: seconds to wait for the job (default from the config)",
    )
    ld.add_argument(
        "--header",
        action="append",
        default=[],
        metavar="'NAME: VALUE'",
        help="Extra HTTP header; repeatable. Values are never printed",
    )
    ld.add_argument(
        "--bearer-token-env",
        default=None,
        metavar="VAR",
        help="Name of an environment variable that holds a bearer token (sent as Authorization: Bearer ...)",
    )
    ld.add_argument("--types", default=None, help="Comma-separated resource types to load (default: all present)")
    ld.add_argument(
        "--dry-run",
        default=None,
        metavar="DIR",
        help="Write the Bundles to DIR as numbered JSON files and send nothing",
    )
    ld.add_argument(
        "--timeout", type=float, default=None, help="Seconds to wait for one request (default from the config)"
    )
    ld.add_argument(
        "--max-retries", type=int, default=None, help="Retries per Bundle on 429/502/503/504 or a dropped connection"
    )
    ld.add_argument(
        "--continue-on-error", action="store_true", help="Keep going after a Bundle fails (exit code is still non-zero)"
    )
    ld.add_argument(
        "--delete-after-load",
        action="store_true",
        help="After everything loaded, delete the loaded fhir_r4/ and the cif/ and csv/ next to it (never state/)",
    )
    ld.set_defaults(handler=run)


def run(args: Any, parser: argparse.ArgumentParser) -> None:
    """Run the loader, print the per-type summary and exit non-zero when any entry failed."""
    from clinosim.simulator import fhir_load as fl
    from clinosim.simulator import load_cleanup

    cfg = fl.load_config()
    try:
        if args.dry_run is None and not args.server:
            raise fl.LoadError("--server is required unless --dry-run is given")
        method = args.method or str(cfg["default_method"])
        if method != "import" and (args.source_base_url or args.import_timeout is not None):
            raise fl.LoadError("--source-base-url and --import-timeout need --method import")
        headers, secrets = fl.build_headers(args.header, args.bearer_token_env)
        batch_size = args.batch_size if args.batch_size is not None else int(cfg["default_batch_size"])
        if batch_size < 1:
            raise fl.LoadError("--batch-size must be at least 1")
        settings = fl.LoadSettings(
            server=args.server.rstrip("/") if args.server else None,
            batch_size=batch_size,
            method=method,
            source_base_url=args.source_base_url,
            import_timeout=(
                args.import_timeout if args.import_timeout is not None else float(cfg["import_timeout_seconds"])
            ),
            import_poll_max=float(cfg["import_poll_max_seconds"]),
            headers=headers,
            timeout=args.timeout if args.timeout is not None else float(cfg["request_timeout_seconds"]),
            max_retries=args.max_retries if args.max_retries is not None else int(cfg["max_retries"]),
            backoff_initial=float(cfg["backoff_initial_seconds"]),
            backoff_max=float(cfg["backoff_max_seconds"]),
            retry_statuses=frozenset(int(c) for c in cfg["retry_status_codes"]),
            continue_on_error=args.continue_on_error,
            dry_run_dir=Path(args.dry_run) if args.dry_run else None,
            types=[t.strip() for t in args.types.split(",") if t.strip()] if args.types else None,
            error_messages_per_type=int(cfg["error_messages_per_type"]),
            error_message_max_chars=int(cfg["error_message_max_chars"]),
            secrets=secrets,
            verify_responses=args.delete_after_load,
        )
        source = Path(args.output_dir)
        plan = None
        if args.delete_after_load:
            if args.dry_run is not None:
                raise fl.LoadError("--delete-after-load cannot be combined with --dry-run: nothing would be loaded")
            if args.types is not None:
                raise fl.LoadError(
                    "--delete-after-load cannot be combined with --types: the files not loaded would be lost"
                )
            plan = load_cleanup.plan_cleanup(source)  # decided before anything is sent
            source = plan.root
        summaries, ok = fl.load_cohort(source, settings, list(cfg["load_order"]))
    except fl.LoadError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)

    verb = "written" if settings.dry_run_dir else "succeeded"
    print(f"{'type':<28}{'sent':>10}{verb:>12}{'failed':>10}")
    for rtype, s in summaries.items():
        print(f"{rtype:<28}{s.sent:>10}{s.succeeded:>12}{s.failed:>10}")
        for message in s.errors:
            print(f"    error: {message}")
    total = sum(s.sent for s in summaries.values())
    failed = sum(s.failed for s in summaries.values())
    print(f"total entries: {total}, failed: {failed}")
    if plan is not None:
        if ok:
            ok = load_cleanup.run_cleanup(plan)
        else:
            print("nothing was deleted because the load failed")
    if not ok:
        sys.exit(1)
