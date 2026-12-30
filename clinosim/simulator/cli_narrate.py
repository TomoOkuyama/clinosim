"""CLI subcommand handlers: `clinosim narrate` / `check-narratives`.

Split from `clinosim/simulator/cli.py` — see PR K.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from clinosim.codes.fetched import enforce_fetched_content
from clinosim.simulator.cli_common import seed_arg


def _country_from_cif_metadata(cif_dir: str) -> str | None:
    """Return the country code recorded in ``cif/metadata.json``, or ``None``
    if the file is absent / malformed. ``clinosim simulate`` always writes
    this file with the country flag it was invoked with, so a JP-generated
    CIF carries ``"country": "JP"``. Reading it here lets the narrate CLI
    default to the CIF's actual country instead of the ``--country US``
    static default (which silently produced EN narratives from JP CIFs
    for callers who forgot the flag — a verification run surfaced 34,908
    such long EN sections on a p=10000 JP sim before this fix).
    """
    meta_path = os.path.join(cif_dir, "metadata.json")
    if not os.path.exists(meta_path):
        return None
    try:
        with open(meta_path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    country = data.get("country")
    if not country or not isinstance(country, str):
        return None
    return country.upper()


def _resolve_narrate_country(args: Any) -> str:
    """Resolve the country to use for a narrate run, preferring CIF metadata
    over the CLI default and failing loud on mismatch.

    Semantics:
      * `cif/metadata.json` present and `--country` omitted (default US)
        → use the CIF's country.
      * `cif/metadata.json` present and `--country` explicitly passed and
        matches → use it.
      * `cif/metadata.json` present and `--country` explicitly passed but
        mismatches → EXIT 2 with a helpful message (the caller almost
        certainly does not intend to render EN narratives on a JP CIF or
        vice versa; forcing a mismatch would require running with
        `--country <cif-country>` explicitly).
      * `cif/metadata.json` absent (legacy CIF) → fall back to the
        `--country` flag value with a stderr warning so the caller
        notices the fallback.
    """
    # `args.country == ""` is the sentinel meaning "user did NOT pass
    # --country" (argparse default in cli.py); anything else is an
    # explicit CLI override. `"US"` is only the fallback when both
    # metadata and CLI are missing.
    cli_raw = str(args.country or "")
    cli_explicit = bool(cli_raw)
    cli_country = cli_raw.upper() or "US"
    cif_country = _country_from_cif_metadata(args.cif_dir)

    if cif_country is None:
        # Legacy CIF or missing metadata — fall back to CLI value.
        print(
            f"narrate: NOTICE: cif/metadata.json not found in '{args.cif_dir}'; "
            f"falling back to --country {cli_country}. If the CIF was "
            "generated with a different country, re-run with the correct "
            "--country to avoid producing narratives in the wrong language.",
            file=sys.stderr,
        )
        return cli_country

    if not cli_explicit:
        # CIF metadata is authoritative when CLI did not override.
        if cli_country != cif_country:
            # Silently switching from the US default to the CIF's country
            # is the whole point of this helper — no message needed.
            pass
        return cif_country

    if cli_country != cif_country:
        print(
            f"narrate: ERROR: --country {cli_country} conflicts with "
            f"cif/metadata.json country={cif_country} in '{args.cif_dir}'. "
            "Narrative text is generated in the country's language "
            f"(JP → 日本語, US → English); a mismatch would produce "
            f"wrong-language narratives against the structural CIF. Re-run "
            f"with --country {cif_country} (or generate a new CIF with "
            f"--country {cli_country}).",
            file=sys.stderr,
        )
        sys.exit(2)

    return cli_country


def _build_llm_service_for_narrate(provider: str, llm_config: str | None) -> Any:
    """Construct the LLMService behind ``narrate --provider <llm>``.

    Resolution order: explicit ``--llm-config PATH`` wins; otherwise
    bedrock → ``config/llm_service.bedrock.yaml``, ollama →
    ``config/llm_service.yaml``, mock → in-code MockProvider (no YAML).
    """
    from clinosim.modules.llm_service.factory import build_from_config_file

    if llm_config:
        return build_from_config_file(llm_config)
    if provider == "mock":
        from clinosim.modules.llm_service.engine import LLMService
        from clinosim.modules.llm_service.providers import MockProvider

        return LLMService(
            mode="llm",
            narrative_provider=MockProvider(),
            narrative_model_map={"medium": "mock"},
            provider_name_narrative="mock",
        )
    import clinosim

    config_dir = os.path.join(os.path.dirname(os.path.abspath(clinosim.__file__)), "config")
    filename = "llm_service.bedrock.yaml" if provider == "bedrock" else "llm_service.yaml"
    return build_from_config_file(os.path.join(config_dir, filename))


def _run_narrate(args: Any) -> None:
    """Stage 2 handler (AD-65): run a NarrativePass over a structural CIF directory.

    --provider template runs TemplateNarrativeGenerator (deterministic,
    default). bedrock / ollama / mock run LLMNarrativePass backed by an
    LLMService (AD-11) built from config/llm_service*.yaml (or --llm-config).
    """
    from clinosim.modules.document.narrative.passes import (
        LLMNarrativePass,
        TemplateNarrativePass,
    )

    version_id = args.version_id or ("template" if args.provider == "template" else args.provider)
    tasks = [t.strip() for t in args.tasks.split(",")] if args.tasks else None
    # Country resolution — prefer cif/metadata.json over the CLI default so a
    # JP-generated CIF does not silently render EN narratives when the caller
    # forgot `--country JP`. See `_resolve_narrate_country` for full semantics.
    _country = _resolve_narrate_country(args)
    # Narratives print display texts read from the fetched sources of the country (fetched-terminology spec, section 3).
    enforce_fetched_content(_country)

    # A filtered write into a version dir that already
    # contains documents leaves stale files from the previous generation on
    # disk (mixed version; manifest records only the last run) — refuse
    # unless the user explicitly opts in with --merge-into-version.
    if args.patient_filter:
        documents_dir = os.path.join(args.cif_dir, "narratives", version_id, "documents")
        has_existing_docs = os.path.isdir(documents_dir) and any(os.scandir(documents_dir))
        if has_existing_docs and not args.merge_into_version:
            print(
                f"narrate: ERROR: --patient-filter would write into existing "
                f"version 'narratives/{version_id}/' which already contains "
                "documents. Files not matched by the filter would remain from "
                "the previous generation (stale mixed version) and "
                "manifest.json would record only this run. Use a fresh "
                "--version-id, or pass --merge-into-version to opt in.",
                file=sys.stderr,
            )
            sys.exit(2)
        if has_existing_docs:
            print(
                f"narrate: NOTICE: merging filtered run into existing version "
                f"'narratives/{version_id}/' — mixed-generation files may "
                "coexist and manifest.json reflects only this run.",
                file=sys.stderr,
            )

    concurrency = int(getattr(args, "concurrency", 1) or 1)
    pass_impl: TemplateNarrativePass | LLMNarrativePass
    if args.provider == "template":
        pass_impl = TemplateNarrativePass(
            cif_dir=args.cif_dir,
            version_id=version_id,
            country=_country,
            tasks=tasks,
            rng_seed=args.seed,
            patient_filter=args.patient_filter,
            concurrency=concurrency,
        )
    else:
        llm = _build_llm_service_for_narrate(args.provider, args.llm_config)
        pass_impl = LLMNarrativePass(
            cif_dir=args.cif_dir,
            llm=llm,
            version_id=version_id,
            country=_country,
            tasks=tasks,
            rng_seed=args.seed,
            patient_filter=args.patient_filter,
            concurrency=concurrency,
        )

    manifest = pass_impl.run()
    # --set-current is tri-state. None (no flag) resolves to
    # True only for the template provider — an LLM/mock trial must not
    # silently repoint current_version.txt (export-fhir defaults to "current",
    # so a repointed trial would leak mock narratives into production
    # exports). With --patient-filter the default is
    # False for ALL providers — a partial version must not silently become
    # current. Explicit --set-current / --no-set-current always wins.
    if args.set_current is not None:
        set_current = args.set_current
    else:
        set_current = args.provider == "template" and not args.patient_filter
    if set_current and args.patient_filter:
        print(
            f"narrate: WARNING: partial version set as current — "
            f"'narratives/{version_id}/' was generated with --patient-filter "
            f"{args.patient_filter!r}; export-fhir (default 'current') will "
            "find narratives only for matched patients.",
            file=sys.stderr,
        )
    if set_current:
        os.makedirs(os.path.join(args.cif_dir, "narratives"), exist_ok=True)
        with open(os.path.join(args.cif_dir, "narratives", "current_version.txt"), "w", encoding="utf-8") as f:
            f.write(version_id)
        print(f"narrate: current -> {version_id}")
    print(
        f"narrate: wrote {manifest.document_count} narrative documents across "
        f"{manifest.encounter_count} encounters → narratives/{version_id}/"
    )


def _run_check_narratives(args: Any) -> None:
    """semantic check CLI over one narrative version.

    Expectations resolution: explicit ``--expectations PATH`` wins; else
    ``--profile <name>`` resolves ``<fixtures>/<name>.llm-expectations.yaml``
    (CLINOSIM_PATIENT_PROFILE_DIR env override respected, mirroring
    regenerate-goldens); neither → builtin axes only. Exit code: 0 = pass,
    1 = findings, 2 = bad inputs (missing/invalid expectations file).
    """
    import json
    from pathlib import Path

    from clinosim.modules.document.narrative.semantic_check import (
        check_narratives,
        load_expectations,
    )
    from clinosim.types.config import PATIENT_PROFILE_DIR

    expectations = None
    expectations_path: Path | None = None
    if args.expectations:
        expectations_path = Path(args.expectations)
    elif args.profile:
        fixture_dir_env = os.environ.get("CLINOSIM_PATIENT_PROFILE_DIR")
        fixture_dir = Path(fixture_dir_env) if fixture_dir_env else PATIENT_PROFILE_DIR
        expectations_path = fixture_dir / f"{args.profile}.llm-expectations.yaml"

    if expectations_path is not None:
        try:
            expectations = load_expectations(expectations_path)
        except FileNotFoundError:
            print(f"ERROR: expectations file not found: {expectations_path}", file=sys.stderr)
            sys.exit(2)
        except ValueError as e:
            print(f"ERROR: invalid expectations file: {e}", file=sys.stderr)
            sys.exit(2)

    report = check_narratives(args.cif_dir, args.version, expectations)

    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2, ensure_ascii=False)
        print(f"check-narratives: report written to {args.report}")

    print(
        f"check-narratives: version={args.version} documents={report.document_count} "
        f"findings={len(report.findings)} generator={report.info.get('generator', '?')}"
    )
    for finding in report.findings:
        loc = finding.document_id or "-"
        if finding.section:
            loc += f"/{finding.section}"
        print(f"  [{finding.axis}] {loc}: {finding.message}")

    if not report.has_passed:
        print("check-narratives: FAIL", file=sys.stderr)
        sys.exit(1)
    print("check-narratives: PASS")


def register_narrate(sub: argparse._SubParsersAction) -> None:
    """Add the `narrate` command (write the narrative layer for a structural CIF directory) and its options to the
    command-line parser."""
    # === narrate: Stage 2 template narrative generation (AD-65) ===
    nr = sub.add_parser(
        "narrate",
        help="Generate narrative CIF from a structural CIF directory (the second stage, after simulate)",
    )
    nr.add_argument("--cif-dir", required=True, help="Path to structural CIF directory")
    nr.add_argument(
        "--provider",
        default="template",
        choices=["template", "bedrock", "ollama", "mock", "vllm", "openai_compatible"],
        help=(
            "Narrative generator: 'template' (default, deterministic) or an "
            "LLM provider run through LLMNarrativePass — 'bedrock' / 'ollama' "
            "/ 'vllm' (OpenAI-compatible /v1/chat/completions, incl. SGLang "
            "and any OpenAI-compatible server) / 'openai_compatible' (alias "
            "for 'vllm') / 'mock' (deterministic MockProvider, dev/test only). "
            "All non-template providers are configured via "
            "config/llm_service*.yaml or --llm-config"
        ),
    )
    nr.add_argument(
        "--llm-config",
        default=None,
        help=(
            "Path to an LLM service YAML (see clinosim/config/llm_service*.yaml). "
            "Default: bedrock -> config/llm_service.bedrock.yaml, "
            "ollama -> config/llm_service.yaml, mock -> in-code MockProvider"
        ),
    )
    nr.add_argument(
        "--version-id",
        default=None,
        help="Narrative version directory name (default: provider name)",
    )
    nr.add_argument("--tasks", default=None, help="Comma-separated LLMTaskType filter (default: all)")
    # `--country` for narrate is auto-detected from cif/metadata.json in
    # _resolve_narrate_country (fix — a JP-generated CIF used
    # to silently render EN narratives when this flag was omitted). The
    # sentinel default "" lets the resolver distinguish "not passed" from
    # "explicitly passed" (an explicit --country US on a JP CIF fails
    # loud instead of silently drifting; anything explicit that matches
    # the CIF metadata is honored).
    nr.add_argument(
        "--country", default="", help="Country code (US or JP); auto-detected from cif/metadata.json when omitted"
    )
    nr.add_argument(
        "--set-current",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Update current_version.txt to point to the new version. "
            "Default: yes for --provider template, no for LLM providers "
            "(bedrock/ollama/mock) so a trial run cannot silently repoint "
            "production exports, and no for ANY "
            "provider when --patient-filter is set (a partial version "
            "must not silently become current). "
            "Explicit --set-current / --no-set-current always wins"
        ),
    )
    nr.add_argument("--seed", type=seed_arg, default=42, help="RNG seed for determinism, an integer in [0, 4294967295]")
    nr.add_argument(
        "--patient-filter",
        default=None,
        help=(
            "Regex over patient filename stem / patient_id — narrate only "
            "matching patients (to iterate on one patient at a time). "
            "The version manifest records the filter. Default: all patients"
        ),
    )
    nr.add_argument(
        "--merge-into-version",
        action="store_true",
        help=(
            "With --patient-filter: allow writing into an existing version "
            "directory that already contains documents (iterate-one-patient "
            "loop). Files from previous runs remain on disk and "
            "manifest.json reflects only the last run. Without this flag a "
            "filtered write into a non-empty version is refused"
        ),
    )
    nr.add_argument(
        "--concurrency",
        type=int,
        default=1,
        help=(
            "Number of narrate worker threads. Default 1 (sequential, "
            "byte-identical to the pre-concurrency baseline). Higher values "
            "let a batching LLM backend (e.g. vLLM continuous batching) "
            "absorb N in-flight generate() calls per LLM server — set to "
            "match the server's --max-num-seqs (or a fraction of it). "
            "Requires thread-safe provider (Ollama/vLLM/Mock are)."
        ),
    )
    nr.set_defaults(handler=run_narrate)


def register_check_narratives(sub: argparse._SubParsersAction) -> None:
    """Add the `check-narratives` command (semantic check of a narrative version) and its options to the command-line
    parser."""
    # === check-narratives: semantic check ===
    cn = sub.add_parser(
        "check-narratives",
        help=(
            "Semantic check of a narrative version (5 axes; the LLM-output "
            "gate where byte-diff does not apply). Exit 0 = pass, 1 = findings"
        ),
    )
    cn.add_argument("--cif-dir", required=True, help="Path to a CIF directory")
    cn.add_argument(
        "--version",
        required=True,
        help="Narrative version id to check (e.g. llm-mock, ollama)",
    )
    cn.add_argument(
        "--profile",
        default=None,
        help=(
            "Patient profile name — resolves expectations to "
            "tests/fixtures/patient_profiles/<name>.llm-expectations.yaml"
        ),
    )
    cn.add_argument(
        "--expectations",
        default=None,
        help="Explicit expectations YAML path (overrides --profile resolution)",
    )
    cn.add_argument(
        "--report",
        default=None,
        help="Write the full SemanticCheckReport as JSON to this path",
    )
    cn.set_defaults(handler=run_check_narratives)


def run_narrate(args: Any, parser: argparse.ArgumentParser) -> None:
    _run_narrate(args)


def run_check_narratives(args: Any, parser: argparse.ArgumentParser) -> None:
    _run_check_narratives(args)
