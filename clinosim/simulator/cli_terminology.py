"""The ``clinosim terminology status / fetch / import`` commands.

These commands show, download and import the external code lists and FHIR
packages that clinosim reads but does not ship (for example JP-CLINS). They
change no generated data by themselves; they make the packages available so
that generation and validation can use them.

Obtain and inspect the external terminologies and FHIR packages clinosim reads.
Everything is driven by the manifest ``clinosim/codes/sources.yaml``; the rules
are in ``docs/design-guides/terminology-sources-spec.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from typing import Any

from clinosim.codes import fetched
from clinosim.codes.provenance import load_provenance, origin_of, provenance_table, registry_displays
from clinosim.codes.refresh import RefreshRefusedError, plan_refresh
from clinosim.codes.sources import Package, Source, UpstreamFile, load_sources
from clinosim.codes.terminology_cache import (
    FetchError,
    RollingPageError,
    cache_dir,
    content_dir_name,
    fetch_file,
    fetch_package,
    fetch_rolling_file,
    install_for_validator,
    install_rolling_file,
    locate_artifact,
    locate_package,
    package_dir_name,
    rolling_editions,
)
from clinosim.codes.update_check import DEFAULT_TIMEOUT_SECONDS, NEWER, check_source

_FETCH_HINT = "clinosim terminology fetch --country {country}"


def register(sub: argparse._SubParsersAction) -> None:
    """Add the ``terminology`` command and its subcommands to the CLI parser."""
    t = sub.add_parser(
        "terminology",
        help="Show, fetch and import the external terminologies and FHIR packages (JP-CLINS, JP Core, ...)",
        description=(
            "External terminologies are listed in clinosim/codes/sources.yaml. Packages that clinosim "
            "does not bundle (JP-CLINS, jpfhir-terminology, JP Core, JP-eCheckup, ...) are fetched into "
            "the cache directory ($CLINOSIM_TERMINOLOGY_DIR, else the platform user cache) after their "
            "SHA256 and version are verified."
        ),
    )
    tsub = t.add_subparsers(
        dest="terminology_command", metavar="{status,fetch,validator,update,refresh,provenance,import}"
    )

    st = tsub.add_parser("status", help="Per source: handling, pinned edition, installed location, license")
    st.add_argument("--country", default=None, help="Only the sources of this country (ISO 3166-1 alpha-2, e.g. jp)")
    st.add_argument(
        "--dir", default=None, help="Cache directory (default: $CLINOSIM_TERMINOLOGY_DIR or the user cache)"
    )
    st.add_argument("--json", action="store_true", help="Machine-readable output")
    st.set_defaults(handler=run_status)

    fe = tsub.add_parser(
        "fetch",
        help="Download fetched-package and fetched-file sources into the cache (SHA256 verified)",
        description=(
            "Select by --country (the packages and files generation needs; add --with-validation for the "
            "packages only the validators use) or by SOURCE_ID (every package and file of the source). "
            "Already installed and verified packages and files are skipped."
        ),
    )
    fe.add_argument("sources", nargs="*", metavar="SOURCE_ID", help="Source ids (see `clinosim terminology status`)")
    fe.add_argument("--country", default=None, help="Fetch what this country's generation needs (e.g. jp)")
    fe.add_argument(
        "--with-validation",
        action="store_true",
        help="With --country: also the packages only validators use (JP Core, JP-eCheckup)",
    )
    fe.add_argument(
        "--dir", default=None, help="Cache directory (default: $CLINOSIM_TERMINOLOGY_DIR or the user cache)"
    )
    fe.add_argument(
        "--accept-license",
        action="append",
        default=[],
        metavar="SOURCE_ID",
        help=(
            "Confirm that you hold the owner's licence for this source (repeatable). Needed for a source whose "
            "owner requires a licence; recorded in the cache. In a terminal you are asked instead; "
            f"${fetched.ACK_ENV} (comma-separated ids) does the same for scripts"
        ),
    )
    fe.add_argument(
        "--snomed-rf2",
        default=None,
        metavar="PATH",
        help=(
            "For snomed-ct: a SNOMED CT release you downloaded under your own licence (the release folder or its zip; "
            "the International Edition, or the US Edition from the U.S. National Library of Medicine). The preferred "
            "term of each concept clinosim uses is read from its Description and Language snapshot files"
        ),
    )
    fe.add_argument(
        "--tx-server",
        default=None,
        metavar="URL",
        help=(
            "For snomed-ct: the base address of a FHIR terminology server you are licensed to use "
            "(its CodeSystem/$lookup is asked once per concept clinosim uses). There is no default server"
        ),
    )
    fe.add_argument(
        "--tx-delay", type=float, default=0.3, metavar="SECONDS", help="With --tx-server: pause between requests"
    )
    fe.add_argument("--force", action="store_true", help="Download again even when present and verified")
    fe.add_argument(
        "--update",
        action="store_true",
        help=(
            "For a source whose owner replaces its file at every update (a rolling source, e.g. the procedure master): "
            "read the owner's page and download the edition it offers when the cache does not hold it. Without it an "
            "edition already in the cache is used and the page is not read"
        ),
    )
    fe.set_defaults(handler=run_fetch)

    va = tsub.add_parser(
        "validator",
        help="Where the FHIR validator jar is, and install the validation packages for it",
        description=(
            "For --country: with --jar print the path of the fetched validator_cli.jar; with --args print the "
            "extra validator flags of the country, one per line (the manifest holds them); with --home DIR copy the "
            "fetched validation packages into DIR/.fhir/packages (where the validator looks, run it with "
            "-Duser.home=DIR) and print one tab-separated line per package: `ig` or `dependency`, the source "
            "id and <id>#<version>. A package is passed to the validator as `-ig <id>#<version>` when its line "
            "says `ig`. Fetch first: clinosim terminology fetch --country CC --with-validation."
        ),
    )
    va.add_argument("--country", required=True, help="Country of the validation (e.g. jp, us)")
    vg = va.add_mutually_exclusive_group(required=True)
    vg.add_argument("--jar", action="store_true", help="Print the path of validator_cli.jar")
    vg.add_argument(
        "--args",
        action="store_true",
        help="Print the extra validator flags of the country (e.g. -locale en-US -sct us), one per line",
    )
    vg.add_argument("--home", default=None, help="Install the packages under HOME/.fhir/packages")
    va.add_argument(
        "--dir", default=None, help="Cache directory (default: $CLINOSIM_TERMINOLOGY_DIR or the user cache)"
    )
    va.set_defaults(handler=run_validator)

    up = tsub.add_parser(
        "update",
        help="Report which sources have published a newer edition than the manifest records",
        description=(
            "With --check: for each source whose manifest entry declares an update_check, read the owner's "
            "version listing (FHIR package registry, a release page or API) and report up-to-date, "
            "'newer available' or unknown with the reason. Nothing is downloaded or changed. A network "
            "failure marks that source unknown and the others are still checked. The exit status is 0 unless "
            "--fail-on-newer is given and a newer edition exists (for CI). Sources with kind none publish no "
            "stable machine-readable listing and are reported unknown."
        ),
    )
    up.add_argument(
        "--check", action="store_true", required=True, help="Compare the manifest editions with the owners' listings"
    )
    up.add_argument("--country", default=None, help="Only the sources of this country (ISO 3166-1 alpha-2, e.g. jp)")
    up.add_argument("--json", action="store_true", help="Machine-readable output")
    up.add_argument(
        "--fail-on-newer", action="store_true", help="Exit with status 1 when any source has a newer edition"
    )
    up.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help="Seconds to wait per request (default: %(default)s)",
    )
    up.set_defaults(handler=run_update)

    rf = tsub.add_parser(
        "refresh",
        help="Rebuild the bundled snapshots of one source with the script its manifest entry names (maintainers)",
        description=(
            "Runs the refresh_script of a bundled source from clinosim/codes/sources.yaml (needs a repository "
            "checkout and network access to the owner's service). --dry-run reads and reports without writing. "
            "Arguments after `--` go to the script unchanged. A fetched, imported or reference-only source is "
            "refused; a bundled source without a script prints its manual procedure and exits with status 2. "
            "Review the resulting diff, then run the terminology tests."
        ),
    )
    rf.add_argument("source_id", metavar="SOURCE_ID")
    rf.add_argument("--dry-run", action="store_true", help="Read the owner's service and report; write nothing")
    rf.add_argument("script_args", nargs=argparse.REMAINDER, help="`--` then arguments for the script")
    rf.set_defaults(handler=run_refresh)

    pv = tsub.add_parser(
        "provenance",
        help="Where the display texts of the bundled code registries come from",
        description=(
            "Without arguments: a table of how many display texts come from a bundled snapshot, a fetched "
            "package, a named authority or clinosim itself, per source. With FILE (a registry file name under "
            "clinosim/codes/data, e.g. loinc.yaml): its default origin per language and its exceptions. With "
            "FILE and --code: the origin of that code's text in each language. The map is "
            "clinosim/codes/display_provenance.yaml."
        ),
    )
    pv.add_argument("file", nargs="?", metavar="FILE", help="Registry file name (e.g. icd-10.yaml)")
    pv.add_argument("--code", default=None, help="With FILE: the code to explain")
    pv.add_argument("--json", action="store_true", help="Machine-readable output")
    pv.set_defaults(handler=run_provenance)

    im = tsub.add_parser(
        "import",
        help="Import a file you downloaded yourself (user-imported sources and rolling files)",
    )
    im.add_argument("source_id", metavar="SOURCE_ID")
    im.add_argument("path", metavar="PATH", help="File or directory you downloaded")
    im.add_argument(
        "--dir", default=None, help="Cache directory (default: $CLINOSIM_TERMINOLOGY_DIR or the user cache)"
    )
    im.set_defaults(handler=run_import)

    t.set_defaults(handler=lambda args, parser: t.print_help())


def _matches(source: Source, country: str | None) -> bool:
    return country is None or country.lower() in source.countries or "*" in source.countries


def _source_report(source: Source, cache: str | None) -> dict[str, Any]:
    packages = []
    for pkg in source.packages:
        loc = locate_package(pkg, cache=cache)
        packages.append(
            {
                "id": pkg.id,
                "pinned_version": pkg.version,
                "role": pkg.role,
                "fetchable": bool(pkg.url and pkg.sha256),
                "generation": bool(pkg.required_files),
                "installed": loc is not None,
                "origin": loc.origin if loc else None,
                "location": str(loc.path) if loc else None,
                "installed_version": loc.version if loc else None,
            }
        )
    files = []
    if source.rolling is not None:
        editions = rolling_editions(source, cache=cache)
        files.append(
            {
                "file": source.upstream_files[0].file.replace(source.rolling.known_edition, "<YYYYMMDD>"),
                "url": source.rolling.page_url,
                "installed": bool(editions),
                "location": str(editions[0][1]) if editions else str(cache_dir(cache)),
                "editions": [e for e, _ in editions],
            }
        )
    elif source.handling == "fetched-file":
        for entry in source.upstream_files:
            path = cache_dir(cache) / content_dir_name(source) / entry.file
            files.append({"file": entry.file, "url": entry.url, "installed": path.is_file(), "location": str(path)})
    ack = fetched.acknowledgement(source.id, cache=cache) if source.licence_acknowledgement_required else None
    return {
        "id": source.id,
        "name": source.name,
        "countries": source.countries,
        "handling": source.handling,
        "distribution": source.distribution,
        "required_for": source.required_for,
        "licence_url": source.licence_url,
        "acknowledgement_required": source.licence_acknowledgement_required,
        "acknowledged_at": ack["acknowledged_at"] if ack else None,
        "edition": source.edition,
        "license": source.license.name,
        "license_handled_as": source.license.handled_as,
        "attribution": source.attribution,
        "packages": packages,
        "files": files,
    }


def run_status(args: Any, parser: argparse.ArgumentParser) -> None:
    """Print, for each terminology source, its version and whether it is installed locally."""
    reports = [_source_report(s, args.dir) for s in load_sources().sources if _matches(s, args.country)]
    if args.json:
        print(json.dumps({"cache_dir": str(cache_dir(args.dir)), "sources": reports}, ensure_ascii=False, indent=2))
        return
    print(f"cache directory: {cache_dir(args.dir)}")
    for r in reports:
        lic = r["license"] + (f" (handled as {r['license_handled_as']})" if r["license_handled_as"] else "")
        print(f"\n{r['id']}  [{r['handling']}]  edition: {r['edition'] or '-'}  countries: {','.join(r['countries'])}")
        print(f"  license: {lic}")
        if r["distribution"] == "fetch-required":
            ack_note = ""
            if r["acknowledgement_required"]:
                ack_note = (
                    f"; licence acknowledged {r['acknowledged_at']}"
                    if r["acknowledged_at"]
                    else "; licence NOT acknowledged"
                )
            needed = ",".join(r["required_for"]) or "no country (optional)"
            print(f"  fetch-required for: {needed}{ack_note}; owner's licence: {r['licence_url']}")
        if r["attribution"]:
            print(f"  attribution: {r['attribution']}")
        for p in r["packages"]:
            if p["installed"]:
                state = f"installed ({p['origin']}) {p['location']}"
            elif p["fetchable"]:
                state = "not installed"
            else:
                state = "no URL pinned (not fetchable)"
            print(f"  package {p['id']}#{p['pinned_version']}: {state}")
        for f in r["files"]:
            print(f"  file {f['file']}: {'installed ' + f['location'] if f['installed'] else 'not installed'}")


def _selected_packages(args: Any, parser: argparse.ArgumentParser) -> list[tuple[Source, Package | UpstreamFile]]:
    """What ``fetch`` downloads: ``(source, package)`` for a fetched-package source and ``(source, file)`` for each file
    of a fetched-file source."""
    manifest = load_sources()
    if args.sources and args.country:
        parser.error("give SOURCE_ID or --country, not both")
    if not args.sources and not args.country:
        parser.error("give --country XX or one or more SOURCE_ID (see `clinosim terminology status`)")
    chosen: list[tuple[Source, Package | UpstreamFile]] = []
    if args.sources:
        known = {s.id: s for s in manifest.sources}
        for sid in args.sources:
            if sid not in known:
                parser.error(f"unknown source {sid!r}; known: {sorted(known)}")
            if known[sid].handling not in ("fetched-package", "fetched-file"):
                parser.error(
                    f"source {sid!r} is {known[sid].handling}; only fetched-package and fetched-file sources "
                    "are fetched"
                )
            chosen += _parts(known[sid])
        return chosen
    country = args.country.lower()
    for s in manifest.sources:
        if s.handling == "fetched-file" and country in s.required_for:
            chosen += _parts(s)
        elif s.handling == "fetched-package" and s.distribution == "fetch-required" and country in s.required_for:
            chosen += _parts(s)  # everything a fetch-required source lists is required
        elif s.handling == "fetched-package" and country in s.countries:
            chosen += [(s, p) for p in s.packages if p.required_files or args.with_validation]
    if args.with_validation:
        # the validator itself serves every country ("*")
        for s in manifest.sources:
            if s.handling == "fetched-package" and "*" in s.countries:
                chosen += [(s, p) for p in s.packages]
    if not chosen:
        optional = sorted(s.id for s in manifest.sources if s.optional and country in s.countries)
        hint = f"; optional sources you may fetch yourself: {', '.join(optional)}" if optional else ""
        parser.error(f"no fetched-package or fetched-file source for country {args.country!r}{hint}")
    return chosen


def _parts(source: Source) -> list[tuple[Source, Package | UpstreamFile]]:
    """Every package, or every file, a source lists."""
    if source.handling == "fetched-file":
        return [(source, f) for f in source.upstream_files]
    return [(source, p) for p in source.packages]


def _acknowledge_licences(args: Any, chosen: list[Source]) -> None:
    """Before any download: for every selected source whose owner requires a licence, record the user's
    acknowledgement (``--accept-license``, ``$CLINOSIM_ACCEPT_LICENSE`` or a yes in a terminal), or
    refuse with status 2 and download nothing. A source already acknowledged in the cache is not asked again."""
    manifest = {s.id: s for s in load_sources().sources}
    env_ids = {i.strip() for i in os.environ.get(fetched.ACK_ENV, "").split(",") if i.strip()}
    lang = fetched.message_language(args.country)
    for sid in args.accept_license:
        if sid not in manifest or not manifest[sid].licence_acknowledgement_required:
            text = fetched.message("ack_unknown_source", lang, source=sid)
            print(text, file=sys.stderr)
            sys.exit(2)
    seen: set[str] = set()
    for source in chosen:
        if source.id in seen or not source.licence_acknowledgement_required:
            continue
        seen.add(source.id)
        if fetched.acknowledgement(source.id, cache=args.dir):
            continue
        how = "flag" if source.id in args.accept_license else "env" if source.id in env_ids else None
        info = {"source": source.id, "name": source.name, "url": source.licence_url}
        if how is None and sys.stdin.isatty():
            print(fetched.message("ack_required", lang, **info), file=sys.stderr)
            if input(fetched.message("ack_prompt", lang, source=source.id)).strip().lower() in ("y", "yes"):
                how = "interactive"
        if how is None:
            print(fetched.message("ack_required", lang, **info), file=sys.stderr)
            print(fetched.message("ack_how", lang, source=source.id), file=sys.stderr)
            sys.exit(2)
        path = fetched.record_acknowledgement(source, how, cache=args.dir)
        print(fetched.message("ack_recorded", lang, source=source.id, path=path))


def _fetch_snomed(args: Any, parser: argparse.ArgumentParser) -> None:
    """Install the SNOMED CT preferred terms from the user's own release or terminology server."""
    from clinosim.codes import snomed_content

    source = {s.id: s for s in load_sources().sources}[fetched.SNOMED_SOURCE]
    if args.snomed_rf2 and args.tx_server:
        parser.error("give --snomed-rf2 or --tx-server, not both")
    if not args.snomed_rf2 and not args.tx_server:
        if fetched.is_installed(source, cache=args.dir):
            print(f"present  {source.id}  {cache_dir(args.dir)}")
            return
        print(fetched.render_missing([fetched.Missing(source, "not-installed")], "us", cache=args.dir), file=sys.stderr)
        sys.exit(2)
    _acknowledge_licences(args, [source])
    try:
        if args.snomed_rf2:
            edition, concepts = snomed_content.read_rf2(args.snomed_rf2)
            origin = "rf2"
        else:
            edition, concepts = snomed_content.lookup_tx_server(args.tx_server, delay=args.tx_delay)
            origin = "tx-server"
        path, absent = snomed_content.install(edition, origin, concepts, cache=args.dir)
    except snomed_content.SnomedContentError as exc:
        print(f"FAILED  {source.id}\n  {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"fetched  {source.id}: edition {edition}  {path}")
    if absent:
        print(
            f"  {len(absent)} of the concepts clinosim uses are not in this content, so their codes are written "
            f"without a display: {', '.join(absent)}",
            file=sys.stderr,
        )


def run_fetch(args: Any, parser: argparse.ArgumentParser) -> None:
    """Download the selected packages into the local cache and verify their checksums."""
    failures = 0
    snomed_requested = fetched.SNOMED_SOURCE in args.sources or bool(args.snomed_rf2 or args.tx_server)
    if snomed_requested:
        args.sources = [i for i in args.sources if i != fetched.SNOMED_SOURCE]
        _fetch_snomed(args, parser)
        if not args.sources and not args.country:
            return
    selected = _selected_packages(args, parser)
    _acknowledge_licences(args, [s for s, _ in selected])
    for source, item in selected:
        label = f"{source.id}: {item.file if isinstance(item, UpstreamFile) else package_dir_name(item)}"
        try:
            if source.rolling is not None:
                path, downloaded, edition = fetch_rolling_file(
                    source, cache=args.dir, force=args.force, update=args.update
                )
                label = f"{source.id}: {path.name} (edition {edition})"
            elif isinstance(item, UpstreamFile):
                path, downloaded = fetch_file(source, item, cache=args.dir, force=args.force)
            else:
                path, downloaded = fetch_package(item, cache=args.dir, force=args.force)
        except RollingPageError as exc:
            failures += 1
            lang = fetched.message_language(args.country)
            assert source.rolling is not None
            print(
                fetched.message("rolling_page_failed", lang, source=source.id, page=exc.page, detail=exc.detail),
                file=sys.stderr,
            )
            print(
                fetched.message(
                    "rolling_manual", lang, pattern=source.rolling.link_pattern, command=fetched.import_command(source)
                ),
                file=sys.stderr,
            )
            continue
        except FetchError as exc:
            failures += 1
            print(f"FAILED  {label}\n  {exc}", file=sys.stderr)
            continue
        print(f"{'fetched' if downloaded else 'present'}  {label}  {path}")
    if failures:
        sys.exit(1)


def run_validator(args: Any, parser: argparse.ArgumentParser) -> None:
    """Run the HL7 FHIR validator against a country's fetched profile packages.

    The validator jar and the packages come from the local terminology cache
    (download them first with ``clinosim terminology fetch``).
    """
    manifest = load_sources()
    country = args.country.lower()
    fetched = [s for s in manifest.sources if s.handling == "fetched-package"]
    if args.args:
        for s in manifest.sources:
            for flag in s.validator_args.get(country, []):
                print(flag)
        return
    if args.jar:
        for s in fetched:
            for pkg in s.packages:
                if pkg.url and pkg.url.endswith(".jar"):
                    jar = locate_artifact(pkg, cache=args.dir)
                    if jar is None:
                        print(
                            f"{package_dir_name(pkg)} is not in the cache {cache_dir(args.dir)}; run "
                            f"`clinosim terminology fetch --country {country} --with-validation`",
                            file=sys.stderr,
                        )
                        sys.exit(1)
                    print(jar)
                    return
        parser.error("the manifest lists no validator jar")
    chosen = [(s, p) for s in fetched if country in s.countries for p in s.packages if p.validator]
    if not chosen:
        parser.error(f"no validation package for country {args.country!r}")
    try:
        for s, pkg in chosen:
            name = install_for_validator(pkg, args.home, cache=args.dir)
            print(f"{pkg.validator}\t{s.id}\t{name}")
    except FetchError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


def run_update(args: Any, parser: argparse.ArgumentParser) -> None:
    """Print, per source, the pinned edition, the newest published one and whether a newer edition exists."""
    results = [check_source(s, args.timeout) for s in load_sources().sources if _matches(s, args.country)]
    if args.json:
        print(json.dumps({"sources": [r.to_dict() for r in results]}, ensure_ascii=False, indent=2))
    else:
        rows = [("source", "current", "latest", "status")]
        for r in results:
            status = r.status if r.reason is None else f"{r.status} ({r.reason})"
            rows.append((r.source_id, r.current or "-", r.latest or "-", status))
        widths = [max(len(row[i]) for row in rows) for i in range(3)]
        for row in rows:
            print("  ".join(row[i].ljust(widths[i]) for i in range(3)) + "  " + row[3])
    if args.fail_on_newer and any(r.status == NEWER for r in results):
        sys.exit(1)


def run_refresh(args: Any, parser: argparse.ArgumentParser) -> None:
    """Run the refresh script a bundled source declares in the manifest, or explain why none applies."""
    import subprocess

    try:
        plan = plan_refresh(args.source_id)
    except KeyError as exc:
        parser.error(str(exc.args[0]))
    except RefreshRefusedError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)
    extra = [a for a in args.script_args if a != "--"]
    command = plan.command(args.dry_run, extra)
    print("running:", " ".join(command), file=sys.stderr)
    code = subprocess.run(command, check=False).returncode  # noqa: S603  (script path comes from the manifest)
    if code == 0 and not args.dry_run and "--limit" not in extra:
        print(
            f"refreshed {plan.source_id}: review `git diff`, update NOTICE / THIRD_PARTY_TERMINOLOGIES, then run "
            "pytest tests/unit/codes -k terminology",
            file=sys.stderr,
        )
    sys.exit(code)


def run_provenance(args: Any, parser: argparse.ArgumentParser) -> None:
    """Print the display provenance table, one file's claims, or the origin of one code's texts."""
    if args.file is None:
        if args.code:
            parser.error("--code needs FILE")
        print("\n".join(provenance_table("en")))
        return
    entry = load_provenance().files.get(args.file)
    if entry is None:
        parser.error(f"{args.file!r} is not in the display provenance map; known: {sorted(load_provenance().files)}")
    if args.code is None:
        claims = {"other": entry.other} if entry.other else entry.langs()
        report: dict[str, Any] = {lang: claim.model_dump(exclude_none=True) for lang, claim in claims.items() if claim}
    else:
        shown = registry_displays(args.file).get(args.code)
        if shown is None:
            parser.error(f"{args.code!r} is not a code of {args.file}")
        report = {lang: {"text": text, **(origin_of(args.file, args.code, lang) or {})} for lang, text in shown.items()}
    print(json.dumps(report, ensure_ascii=False, indent=None if args.json else 2))


def _import_rolling(source: Source, args: Any, parser: argparse.ArgumentParser) -> None:
    """Install the owner's file of a rolling source that the user downloaded (the file name carries the edition); the
    structural check of a fetched file applies."""
    try:
        path, edition = install_rolling_file(source, args.path, cache=args.dir)
    except FetchError as exc:
        print(f"FAILED  {source.id}\n  {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"imported  {source.id}: {path.name} (edition {edition})  {path}")


def run_import(args: Any, parser: argparse.ArgumentParser) -> None:
    """Copy a user-supplied terminology file into the cache for a source that cannot be downloaded."""
    manifest = load_sources()
    importable = sorted(s.id for s in manifest.sources if s.handling == "user-imported" or s.rolling is not None)
    known = {s.id: s for s in manifest.sources}
    if args.source_id in known and known[args.source_id].rolling is not None:
        _import_rolling(known[args.source_id], args, parser)
        return
    if args.source_id not in known or known[args.source_id].handling != "user-imported":
        listing = ", ".join(importable) if importable else "none yet"
        print(
            f"clinosim terminology import: {args.source_id!r} is not an importable source. "
            f"Importable sources: {listing}. (No clinosim run reads a user-imported master yet; "
            "see docs/design-guides/terminology-sources-spec.md section 2.)",
            file=sys.stderr,
        )
        sys.exit(2)
    from pathlib import Path

    src = Path(args.path).expanduser()
    if not src.exists():
        parser.error(f"{src} does not exist")
    source = known[args.source_id]
    dest = cache_dir(args.dir) / f"{source.id}#{source.edition or 'user'}"
    dest.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dest / src.name)
    print(f"imported  {source.id}  {dest}")
