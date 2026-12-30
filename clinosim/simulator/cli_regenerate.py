"""CLI subcommand handler: `clinosim regenerate-goldens`.

Split from `clinosim/simulator/cli.py` — see PR K.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from clinosim.simulator.golden_tokens import normalize
from clinosim.types.document import LLM_GENERATOR_PREFIX

#: Variant directory of the template narrative goldens; LLM variants are ``llm-<tag>``.
TEMPLATE_VARIANT = "template"

# A document id becomes a file name: letters, digits, ``.``, ``_``, ``-``, not starting with a dot.
_SAFE_DOCUMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def golden_variant_dir(fixture_dir: Path, profile_id: str, variant: str) -> Path:
    """Directory holding one file per document: ``<fixture_dir>/<profile>/<variant>/`` (Issue #3982)."""
    return fixture_dir / profile_id / variant


def collect_narrative_documents(narr_dir: Path) -> dict[str, dict]:
    """Walk ``narratives/<version>/documents/<enc>/<doc>.json`` -> ``{document id: payload}``.

    The document id is the file stem. Two files with one stem would have
    collapsed silently into one golden entry, so a duplicate is an error.
    """
    documents: dict[str, dict] = {}
    for enc_dir in sorted(narr_dir.iterdir()):
        if not enc_dir.is_dir():
            continue
        for doc_file in sorted(enc_dir.iterdir()):
            if doc_file.suffix != ".json":
                continue
            if doc_file.stem in documents:
                raise ValueError(f"duplicate document id {doc_file.stem!r} (second copy: {doc_file})")
            documents[doc_file.stem] = json.loads(doc_file.read_text(encoding="utf-8"))
    return documents


def write_variant_goldens(variant_dir: Path, documents: dict[str, dict]) -> tuple[list[str], list[str]]:
    """Write ``<document id>.json`` for every document; remove the ``*.json`` it no longer produces.

    Files are written in sorted order, each as ``json.dumps(payload, indent=2,
    ensure_ascii=False, sort_keys=True) + "\\n"`` so a rewritten file shows no
    whitespace-only change. Only ``*.json`` files of ``variant_dir`` are
    managed; nothing outside it is touched, so a regeneration of one profile
    and variant cannot disturb another. An empty ``documents`` is a failed
    run, not a request to delete every golden: it raises before touching disk.

    Returns ``(written file names, removed file names)``, both sorted.
    """
    if not documents:
        raise ValueError(f"no documents to write into {variant_dir}; refusing to remove the existing goldens")
    for doc_id in documents:
        if not _SAFE_DOCUMENT_ID.fullmatch(doc_id):
            raise ValueError(f"document id {doc_id!r} is not a safe file name")
    variant_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for doc_id in sorted(documents):
        name = f"{doc_id}.json"
        (variant_dir / name).write_text(
            json.dumps(documents[doc_id], indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
        )
        written.append(name)
    removed = []
    for stale in sorted(p for p in variant_dir.glob("*.json") if p.name not in set(written)):
        stale.unlink()
        removed.append(stale.name)
    return written, removed


def _run_regenerate_goldens(args: Any) -> None:
    """Regenerate narrative goldens for canonical profiles.

    For each target profile: run test-disease pipeline into a tmpdir, walk
    cif/narratives/<version>/documents/**/*.json, write the merged dict to
    ``<fixture dir>/<profile>/<variant>/<document id>.json`` (one file per
    document, Issue #3982; documents the run no longer produces lose their
    file). Names that belong to the terminology owners are stored as ``{system:code}`` tokens, not as text
    (:mod:`clinosim.simulator.golden_tokens`; needs the fetched files). Emits stderr note prompting user to
    `git diff + commit if intentional`.

    ``--provider mock|bedrock|ollama`` inserts a
    ``narrate --provider`` subprocess step on top of the structural CIF and
    writes the ``llm-<tag>`` variant directory instead of ``template``.
    ``<tag>`` defaults to the provider name; override
    with ``--model-tag`` (e.g. a real model id on the remote LLM server).
    """
    import subprocess
    import tempfile

    from clinosim.types.config import PATIENT_PROFILE_DIR, load_patient_profile

    if getattr(args, "patient_filter", None):
        print(
            "ERROR: regenerate-goldens must never write partial goldens — "
            "--patient-filter is not allowed here. Iterate with "
            "`clinosim narrate --patient-filter`, then regenerate WITHOUT a filter",
            file=sys.stderr,
        )
        sys.exit(2)

    provider: str = getattr(args, "provider", "template")
    if provider == "template" and (args.model_tag or args.llm_config):
        print(
            "ERROR: --model-tag / --llm-config require an LLM --provider "
            "(mock/bedrock/ollama); they have no effect with --provider template",
            file=sys.stderr,
        )
        sys.exit(2)
    tag = args.model_tag or provider

    # Support env var override for test isolation
    fixture_dir_env = os.environ.get("CLINOSIM_PATIENT_PROFILE_DIR")
    fixture_dir = Path(fixture_dir_env) if fixture_dir_env else PATIENT_PROFILE_DIR

    if args.all:
        profile_paths = sorted(p for p in fixture_dir.glob("*.yaml") if not p.name.endswith(".llm-expectations.yaml"))
    else:
        p = fixture_dir / f"{args.profile}.yaml"
        if not p.is_file():
            print(f"ERROR: profile not found: {p}", file=sys.stderr)
            sys.exit(2)
        profile_paths = [p]

    if not profile_paths:
        print(f"ERROR: no profiles found in {fixture_dir}", file=sys.stderr)
        sys.exit(2)

    def _run_step(cmd: list[str], label: str) -> None:
        """Run one pipeline subprocess; fail loud with its stderr on error."""
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            print(f"ERROR: {label} failed (exit {result.returncode}):", file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            sys.exit(1)

    count = 0
    for profile_path in profile_paths:
        profile_id = profile_path.stem
        with tempfile.TemporaryDirectory() as tmpdir:
            _run_step(
                [
                    sys.executable,
                    "-m",
                    "clinosim.simulator.cli",
                    "test-disease",
                    "--patient-profile",
                    str(profile_path),
                    "--format",
                    "cif",
                    "-o",
                    str(tmpdir),
                ],
                label=f"test-disease ({profile_id})",
            )
            cif_dir = Path(tmpdir) / "cif"

            if provider == "template":
                narr_version = TEMPLATE_VARIANT
            else:
                # LLM golden: narrate the structural CIF with the requested
                # provider. Country/seed come from the profile (the pipeline
                # subprocess above already used them for Stage 1).
                narr_version = f"{LLM_GENERATOR_PREFIX}{tag}"
                profile = load_patient_profile(str(profile_path))
                narrate_cmd = [
                    sys.executable,
                    "-m",
                    "clinosim.simulator.cli",
                    "narrate",
                    "--cif-dir",
                    str(cif_dir),
                    "--provider",
                    provider,
                    "--country",
                    profile.country,
                    "--seed",
                    str(profile.random_seed),
                    "--version-id",
                    narr_version,
                    "--no-set-current",
                ]
                if args.llm_config:
                    narrate_cmd += ["--llm-config", args.llm_config]
                _run_step(narrate_cmd, label=f"narrate --provider {provider} ({profile_id})")

            narr_dir = cif_dir / "narratives" / narr_version / "documents"
            # A golden keeps the system and code of an owner's name, never the name itself (golden_tokens.py).
            actual = normalize(collect_narrative_documents(narr_dir)) if narr_dir.is_dir() else {}
            variant_dir = golden_variant_dir(fixture_dir, profile_id, narr_version)
            try:
                written, removed = write_variant_goldens(variant_dir, actual)
            except ValueError as exc:
                print(f"ERROR: {profile_id}: {exc}", file=sys.stderr)
                sys.exit(1)
            count += 1
            print(
                f"regenerated: {variant_dir} ({len(written)} document file(s), {len(removed)} removed)",
                file=sys.stderr,
            )

    # Issue #428 (F1): make the variant explicit, and remind authors that
    # narrative-changing PRs must regenerate EACH variant they touch. The old
    # message ("Regenerated 6 golden(s)") looked complete even when it was
    # only 1 of 2 variants — the llm-mock leg fell out of sync without a
    # visible signal until `pytest -m regression` was run.
    variant_name = "template" if provider == "template" else f"{LLM_GENERATOR_PREFIX}{tag}"
    other_variants_hint = (
        "  Other variants (llm-mock, llm-<provider>) were NOT touched. If your\n"
        "  change alters narrative output, rerun with --provider mock (and any\n"
        "  LLM providers you use) or 'pytest -m regression' will fail on the\n"
        "  variants you skipped."
        if provider == "template"
        else "  The `template` variant was NOT touched. Rerun without --provider,\n"
        "  or with --provider template, to regenerate it as well when narrative\n"
        "  output changes."
    )
    print(
        f"Regenerated {count} {variant_name} golden(s). Review + git diff + commit if intentional.\n"
        f"{other_variants_hint}",
        file=sys.stderr,
    )


def register(sub: argparse._SubParsersAction) -> None:
    """Add the `regenerate-goldens` command (rebuild the reference narratives of the canonical patient profiles) and its
    options to the command-line parser."""
    # === regenerate-goldens: golden narrative bootstrap ===
    rg = sub.add_parser(
        "regenerate-goldens",
        help="Regenerate narrative goldens for canonical patient profiles",
    )
    rg_group = rg.add_mutually_exclusive_group(required=True)
    rg_group.add_argument(
        "--profile",
        default=None,
        help="Regenerate a single profile by name",
    )
    rg_group.add_argument(
        "--all",
        action="store_true",
        help="Regenerate goldens for all profiles in the fixtures dir",
    )
    # LLM parallel goldens. template (default) writes
    # <name>/template/; LLM providers write <name>/llm-<tag>/ via a
    # `narrate --provider` subprocess step (one file per document, Issue #3982).
    rg.add_argument(
        "--provider",
        default="template",
        choices=["template", "mock", "bedrock", "ollama"],
        help=(
            "Narrative generator for the golden run: 'template' (default, "
            "writes <name>/template/<document_id>.json) or an LLM provider "
            "(mock/bedrock/ollama, writes <name>/llm-<tag>/<document_id>.json)"
        ),
    )
    rg.add_argument(
        "--llm-config",
        default=None,
        help="LLM service YAML passed through to narrate (LLM providers only)",
    )
    rg.add_argument(
        "--model-tag",
        default=None,
        help=("Variant tag for LLM goldens: <name>/llm-<tag>/ (default: provider name, e.g. mock). LLM providers only"),
    )
    # T3 guard: declared ONLY so that combining it with regenerate-goldens is
    # rejected loudly (goldens must always cover the full profile cohort —
    # a partial golden would silently pass byte-diff on the subset).
    rg.add_argument(
        "--patient-filter",
        default=None,
        help="NOT allowed here — goldens must never be partial. Use `narrate --patient-filter`",
    )
    rg.set_defaults(handler=run)


def run(args: Any, parser: argparse.ArgumentParser) -> None:
    _run_regenerate_goldens(args)
