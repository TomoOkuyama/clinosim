# Terminology sources — specification

Status: **normative**. Every change that adds, updates, fetches or pins an external terminology or standard (JP Core, JP-CLINS, jpfhir-terminology, JP-eCheckup, MEDIS, JLAC10, ICD, LOINC, SNOMED CT, RxNorm, HL7 terminology, US Core, ...) follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md). Related: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md) (how codes are registered, resolved and displayed), [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md).

## 1. Purpose and principles

External terminologies publish new editions. Some may be bundled; some must not be. A user must be able to obtain and update what clinosim needs as easily as possible, for every country and language clinosim supports or will support, without breaching a source's license or the bundling policy.

1. **One manifest.** `clinosim/codes/sources.yaml` lists every external source. An edition, a package URL or a checksum is written there and nowhere else. Registry files (`codes/data/`), snapshots (`codes/authoritative/`), Python and the workflows are checked against it (§8); none restates a value the manifest owns.
2. **Handling follows the license and the bundling policy, not convenience.** A source is bundled either as the extract clinosim needs (the code and display of the codes it emits) or, where the owner's terms allow it, as the owner's file unmodified (`bundled-upstream`, [`upstream-files-spec.md`](upstream-files-spec.md)). A package that is not bundled (JP-CLINS, JP Core, jpfhir-terminology, JP-eCheckup) is fetched by the user, who then holds it under the owner's terms.
3. **License facts, not conclusions.** The manifest records what the owner's page or the package says, with the page and the date it was read. It never says what a user may do.
4. **Data, not code, per country.** Adding a country or language adds sources and registry data; it does not add version constants to Python (§7).

## 2. Handling classes

Each source has one `handling`.

| Class | Meaning | Where it lives | Updated by |
|---|---|---|---|
| `bundled-registry` | Codes and displays copied into the repository as a curated registry file | `codes/data/<system>.yaml` | a PR that changes the file and the manifest edition together |
| `bundled-snapshot` | A verified extract kept as a snapshot, which the registry is cross-checked against; also feeds a registry file | `codes/authoritative/*.json` (+ `codes/data`) | the source's refresh script (`refresh_script`), or a manual PR |
| `bundled-upstream` | The owner's file, bundled byte for byte and read at run time | `codes/upstream/` | a PR that replaces the file and the manifest pin together ([`upstream-files-spec.md`](upstream-files-spec.md)) |
| `fetched-package` | A package or artifact the user fetches. Never bundled in the repository or the PyPI package. Extracts clinosim needs for its registry may still be bundled | the user's cache (§4) | `clinosim terminology fetch` (§4a) |
| `user-imported` | Content the user obtains under their own license and installs (no clinosim copy). Today: SNOMED CT | the user's cache (§4) | `clinosim terminology fetch snomed-ct --snomed-rf2 PATH` or `clinosim terminology import` (§4a) |
| `reference-only` | Only an identifier or URL is used; nothing is copied | nowhere | — |

A source whose license is `not confirmed` is not given a handling that widens what is copied. Copying more of it needs a maintainer decision (see `THIRD_PARTY_TERMINOLOGIES.md`).

Independently of `handling`, a source is `distribution: bundled` (the default) or `distribution: fetch-required` (never shipped; the user fetches it before generating). The second axis is specified in [`fetched-terminology-spec.md`](fetched-terminology-spec.md).

## 3. The manifest

`clinosim/codes/sources.yaml`, read through `clinosim.codes.sources` (`load_sources()`, `source(id)`, `package(source_id, package_id)`), validated at load by Pydantic models with `extra="forbid"`: a misspelt or unknown key fails at the first read.

Top level: `metadata` (`schema_version`), `sources` (list), `internal_files` (registry files clinosim writes itself, listed so that a new file under `codes/data/` cannot escape the check).

A **source**:

| Field | Meaning |
|---|---|
| `id` | stable slug (`jp-clins`, `loinc`) |
| `name`, `owner` | what it is, who publishes it |
| `countries` | lower-case ISO 3166-1 alpha-2 codes, or `"*"` for every country |
| `handling` | a class of §2 |
| `distribution`, `required_for`, `licence_url`, `licence_acknowledgement_required`, `optional` | whether the content ships or the user fetches it, for which countries it is required, the owner's licence page, whether `fetch` records an acknowledgement first, and whether it is an optional override that no country needs: [`fetched-terminology-spec.md`](fetched-terminology-spec.md) §2 |
| `edition` | the edition clinosim is verified against, as a string; `null` when the source has none |
| `registry` | registry files it feeds: `file`, optional `version`, `note`. `version` omitted = the source `edition`; a value = that file's `metadata.version`; `null` = the file has none |
| `snapshots` | snapshots it feeds: `file`, optional `edition_text` (text the snapshot's `metadata` must contain; omitted = `edition`) |
| `upstream_files` | for a `bundled-upstream` source (or a fetched one clinosim also bundles unmodified), each file as published: `file`, `sha256`, `url`, `retrieval_date`, `format`, `key`, `columns`, `members`, `encoding`, `note`; the fields are specified in [`upstream-files-spec.md`](upstream-files-spec.md) |
| `packages` | for a fetched source, each package or artifact: `id`, `version`, `url`, `sha256`, `role`, `note`, `required_files` (files the loader reads from it), `alias_id` / `alias_version` (the id and version the validator expands it under), `mirrors` (another URL serving the same version with different bytes: `url`, `sha256`, `note`), `accepted_sha256` (SHA256 of earlier builds the owner served at `url` before republishing it; never downloaded, but a cache whose marker carries one keeps counting as installed), `env_dir_var` (the environment variable a loader reads as an explicit directory of this package's files, §4), `validator` (`ig` = passed to the FHIR validator as `-ig`; `dependency` = only placed in the validator's package cache because an IG depends on it; omitted = the validators do not use it, §4b), `validator_dependencies` (`id: version` of packages an IG needs but its `package.json` does not declare; added to the validator's copy only, §4b) |
| `validator_args` | extra FHIR validator flags by country code, for the jar's source only (§4b) |
| `refresh_script` | the repository script that rebuilds the bundled extract from the owner's public service or download (§4d); `refresh_args` are its fixed arguments |
| `refresh_procedure` | the manual procedure for a bundled source without a script, or for the extracts bundled from a fetched package (§4d) |
| `later_editions` | editions other than `edition` that some bundled concepts were read from (a mixed snapshot); empty when the snapshot has one edition |
| `update_check` | how to find the newest published edition (§4c): `kind` (`fhir-package-registry`, `url-regex`, `none`), `scheme` (`semver`, `date`, `year`), `package_id` / `registry_url`, `url` / `pattern`, `date_format`, `expected_months` (for `none`: the calendar months of the owner's releases, for which the update watch opens a check-by-hand reminder), `note`; omitted = the source was not examined |
| `license` | `name` (the license the owner names, or `not confirmed`), `url`, `read_date`, `statements` (`where`, `text`, `url`: verbatim), `handled_as` (§6), `note` |
| `attribution` | the attribution text the owner asks for, where known; NOTICE carries it |
| `notes` | anything a maintainer needs (a deviation, a decision) |

A field is never renamed in place: rename means a `schema_version` bump and a migration in the same PR.

## 4. Resolution of a fetched package

A loader that needs a fetched package (for example the JP lab coding, `clinosim/modules/output/fhir_r4/labs/coding_package.py`; the generic reader is `clinosim/codes/fetched.py`) resolves it with `locate_package` in `clinosim/codes/terminology_cache.py`, in this order, and stops at the first hit:

1. The environment variable the manifest names for the package (`env_dir_var`; today `CLINOSIM_JP_CLINS_PKG_DIR` for the JP-CLINS packages, a directory of the package files).
2. The clinosim cache: `$CLINOSIM_TERMINOLOGY_DIR`, else a `terminology` folder inside a `clinosim` folder in the platform's user cache directory (`~/Library/Caches` on macOS, `$XDG_CACHE_HOME` or `~/.cache` on Linux, `%LOCALAPPDATA%` on Windows), under `<package id>#<version>/package/`.
3. `~/.fhir/packages/<package id>#<version>/package/` (the FHIR package cache).
4. Otherwise the package is not installed, and the caller reports it with the fetch command.

The package id and version come from the manifest. Each package is resolved on its own, so no merging of packages is needed (the JP-CLINS structure definition is looked up in the JP-CLINS package, the JLAC CodeSystems in the jpfhir-terminology package). A location counts when every file in the package's `required_files` is present (a package without `required_files` counts when its directory exists). The environment variable is named in the manifest, not in Python; its directory may hold several packages' files (a merged directory), and when its `package.json` names the package at another version a warning is logged and the files are used. The location used is logged at debug level and shown by `clinosim terminology status`. There is no other lookup: a location the user cannot see or set is not a resolution step. A fetched package's bytes are verified against `sha256` when fetched; `package.json` `version` pins the release, the SHA256 pins the bytes (a URL path can be republished).

## 4a. The `clinosim terminology` command

`clinosim terminology` (`clinosim/simulator/cli_terminology.py`; the cache and fetch code is `clinosim/codes/terminology_cache.py`, standard library only):

- `status [--country XX] [--dir PATH] [--json]`: per source its handling, edition, license name and `handled_as`, attribution, and for each package its pinned version, where it resolves (§4) and the version found there (and, for a fetch-required source, its distribution and acknowledgement state).
- `fetch (--country XX [--with-validation] | SOURCE_ID ...) [--dir PATH] [--force] [--accept-license SOURCE_ID]`: downloads each package URL (then its `mirrors`), checks the SHA256 of that URL, extracts a `.tgz` safely (absolute paths, `..`, links and special files are rejected), checks that `package/package.json` carries the pinned `version` and that every `required_files` entry exists, and moves the result into `<cache>/<package id>#<version>/` atomically; a failed fetch leaves nothing in the cache. A `.jar` artifact is stored as the file. A package already present and verified (a `.clinosim-package.json` marker with a known SHA256) is skipped; `--force` downloads again. `--country` selects the `fetched-package` sources of that country and, of their packages, those that list `required_files` (what generation reads); the packages without (JP Core, JP-eCheckup: validators only) need `--with-validation`. A source of every country (`*`, e.g. the validator jar) is fetched by its id. The exit status is 1 when any package fails. `--accept-license` and the acknowledgement it records are specified in [`fetched-terminology-spec.md`](fetched-terminology-spec.md) §5; `--snomed-rf2`, `--tx-server` and `--tx-delay` install the user's own SNOMED CT content (same document, §7a).
- `import SOURCE_ID PATH [--dir PATH]`: copies a file or directory into `<cache>/<source id>#<edition, or `user` when the source has none>/` for a `user-imported` source and verifies nothing. The only such source is `snomed-ct`, whose displays are normally written by `fetch snomed-ct --snomed-rf2` instead. Any other source id is refused with the list of importable ones.
- `validator --country CC (--jar | --args | --home DIR)`: see §4b.
- `provenance [FILE [--code CODE]] [--json]`: see §8a.
- `update --check [--country XX] [--json] [--fail-on-newer] [--timeout SECONDS]`: reports newer published editions (§4c).
- `refresh SOURCE_ID [--dry-run] [-- SCRIPT_ARGS]`: runs the source's `refresh_script` (§4d).

## 4b. The FHIR validator and CI

The validation workflows (`jp-validate.yml`, `us-validate.yml`) and `scripts/validate_jp.sh` / `scripts/validate_us.sh` take the validator jar and the IG packages from the cache, never from a URL of their own:

- `clinosim terminology fetch --country CC --with-validation` fetches the packages of the country and the validator jar (the `hapi-fhir-validator` source, countries `*`).
- `clinosim terminology validator --country CC --jar` prints the jar path. `--home DIR` copies every package with a `validator` role into `DIR/.fhir/packages/<alias_id or id>#<alias_version or version>/package` (where the validator looks; run it with `-Duser.home=DIR`), drops the LOINC CodeSystem (a fragment or a complete one, with or without an index) from the copy (tx.fhir.org holds the full LOINC and refuses LOINC sent as a tx-resource), adds the package's `validator_dependencies` to the copy's `package.json` (the validator loads only what `package.json` declares), and prints one line per package: `ig` or `dependency`, the source id, `<id>#<version>`. `--args` prints the extra validator flags the manifest holds for the country (`validator_args` of the `hapi-fhir-validator` source, one per line; US: `-locale en-US -sct us`, JP: `-locale en-US`, so displays are checked in English whatever the machine language and the US Core value sets that use SNOMED CT US Edition concepts resolve). The scripts pass the `--args` flags and the `ig` lines as `-ig <id>#<version>`; no online package resolution is left, so a run never validates against an unpinned IG.
- Every workflow that needs a package calls the composite action `.github/actions/fetch-terminology`, which runs `clinosim terminology fetch` and caches the default cache directory with `actions/cache`, keyed on the hash of `clinosim/codes/sources.yaml`. The gate and `nightly.yml` use `--country jp`; the validation workflows `--with-validation`. No workflow or script holds a package URL or SHA256 (§8). CI does not set `CLINOSIM_JP_CLINS_PKG_DIR`: the loader finds each package in the cache.
- `release.yml` does not fetch packages: releases attach only the sdist and the wheel, with no dataset presets or code catalogs. The JP laboratory axis is gated by the separate JP-CLINS gate workflow.
- `clinosim simulate --country jp` first runs the fetched-content preflight (`fetched-terminology-spec.md` §3), which cannot be bypassed. Only after it, when the JP-CLINS lab coding package still cannot be loaded, the command stops with status 2 unless `--allow-legacy` (or `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1`) accepts legacy 5-digit JLAC10 output that is not JP-CLINS compliant. Nothing that ships data uses that escape hatch.

## 4c. Checking for newer editions

`clinosim terminology update --check` (`clinosim/codes/update_check.py`, standard library only) compares each source's `edition` with the newest edition its owner publishes, using the source's `update_check` field. Nothing is downloaded into the cache and nothing is changed.

- `kind: fhir-package-registry`: `GET <registry_url>/<package_id>` (default registry `https://packages.fhir.org`); the JSON `versions` object lists every published version. The newest stable version wins (a `-ballot` or other `-suffix` version counts only when no stable one exists).
- `kind: url-regex`: `GET url`; every match of `pattern` (exactly one capture group) is an edition and the newest under `scheme` wins.
- `kind: none`: the owner publishes no stable machine-readable listing; `note` records what was tried and when. A source with no `update_check` at all was not examined. Both print `unknown`.
- `scheme`: `semver` (numeric `major.minor.patch`; a release sorts after its pre-releases), `date` (ISO `2026-10-28`; `date_format` is the `strptime` format when the listing writes it differently, e.g. `%d-%b-%Y`), `year` (the first four digits: `FY2027` and `2027` compare equal).
- Output: a table `source / current / latest / status`, or `--json` (`{"sources": [{source_id, current, latest, status, reason}]}`). `status` is `up-to-date`, `newer available` or `unknown` with a `reason`. A network failure, a non-JSON answer, a listing that names no edition or an edition that does not fit the scheme makes that source `unknown`; the other sources are still checked. One request per source, no retry, a 10 s default timeout, `User-Agent: clinosim/<version>`.
- The exit status is 0 whatever the result; with `--fail-on-newer` it is 1 when any source is `newer available` (for a scheduled CI job).
- An `update_check` is added to a source only after its listing was fetched and found stable. Today `us-core` and `hl7-terminology` use the registry listing; `rxnorm` reads `https://rxnav.nlm.nih.gov/REST/version.json` (the date of the data RxNav serves, which is what the manifest edition records, not an RxNorm release name); `icd10cm` reads the year folders of the CDC directory `https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/`. The rest are `none`, each with a note of what was tried: LOINC (bot-check page), the SNOMED CT Global Patient Set and CVX (no stable listing), the Cabinet Office holiday file, JLAC10 and the four JAMI packages (not on a package registry, no `package-list.json` under jpfhir.jp), and `snomed-ct` (the owner's release list is behind a login and the user installs the release they hold). The scheduled update watch (`.github/workflows/terminology-update-watch.yml`, rules in [`upstream-files-spec.md`](upstream-files-spec.md) §5) turns a newer edition, or the months of `expected_months`, into issues.
- A `newer available` is a prompt to decide, not an instruction: moving a source follows §5 and, for a bundled source, the license and bundling rules of §2.

## 4d. Refreshing a bundled source

`clinosim terminology refresh SOURCE_ID [--dry-run] [-- SCRIPT_ARGS]` (`clinosim/codes/refresh.py`) is the one entry point for rebuilding a bundled snapshot. It needs a repository checkout and, for most scripts, the owner's public service.

- A bundled source (`bundled-registry`, `bundled-snapshot`) with a `refresh_script` runs that script with its `refresh_args`; `--dry-run` is passed through (the script reads and reports and writes nothing) and everything after `--` goes to the script unchanged (a script that needs a downloaded master takes its path there).
- A bundled source without a script (the owner publishes no stable machine-readable service, or the file is a download whose URL changes) prints its `refresh_procedure` and exits with status 2. Every bundled source has a script or a procedure; the guard tests check this.
- A `fetched-package`, `user-imported` or `reference-only` source is refused: it is not rebuilt into the repository (a fetched package is obtained with `fetch`). The procedure for the extracts clinosim bundles from a fetched package is printed with the refusal.
- Scripts today: for RxNorm, `scripts/refresh_rxnorm_scd.py` (RxNav); for the YJ strengths, `scripts/refresh_yj_strengths.py` (rewrites `yj_strengths.yaml` from the bundled price-list workbooks; `--check` verifies it). The price list itself (`yj-mhlw-price-list`) has no script: the maintainer replaces the four workbooks as the ministry published them.
- A mixed-edition snapshot is recorded as `edition` (the base) plus `later_editions`; no source needs it today.

Moving a bundled snapshot or registry source to a new edition is: change `edition` (and a snapshot file name that carries it) in the manifest, run `clinosim terminology refresh SOURCE_ID`, review the diff, update `metadata.version` of the registry files, `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md`, then run the tests of §8.

## 5. Update workflow

To move a source to a new edition:

1. Obtain the new edition from the owner (for a bundled snapshot or registry source, `clinosim terminology refresh SOURCE_ID`, §4d, or the source's manual `refresh_procedure`).
2. Update the registry file(s) and snapshot(s); set each file's `metadata.version`.
3. Update the source's `edition` (and a `version` / `edition_text` override only where the file legitimately differs, with a `note`) and, for a fetched package, `version`, `url`, `sha256`, `mirrors`.
4. Run `pytest tests/unit/codes/test_terminology_sources_4813.py`. It fails for every file or pin that still names the old edition.
5. Update `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md` (counts, attribution); re-read the owner's license page and record `read_date`.

No pin file or workflow needs changing: the validator, the gate, the release and the nightly job read the manifest (§4b). The cache key of the CI action changes with the manifest, so the new package is fetched.

## 6. Attribution and license facts

- `license.name` is the license the owner **names**; it is `not confirmed` when the page could not be read or names none. A package whose `package.json` and resource copyright differ is recorded with both as `statements`, and the name stays `not confirmed`.
- `license.handled_as` records the handling clinosim applies when the facts conflict or the license is not confirmed. It is a maintainer decision, not a legal conclusion. For the JAMI sources (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) it is `CC-BY-ND-4.0`, the stricter reading of the package.json (CC0-1.0) versus the resource copyright (CC BY-ND 4.0), and JAMI is not asked: the packages are not bundled; extracted displays are kept verbatim, without modification (guarded by section 8a); where clinosim needs different wording it uses its own text, never a modified JAMI display; `NOTICE` carries the attribution.
- `license.read_date` is the date the page or package was read. A fact is never carried forward without a date.
- `attribution` holds the text an owner asks for. `NOTICE` carries every attribution; a source with an `attribution` has it in `NOTICE`.
- Sources are cited only from what was read (never from memory).

## 7. Countries and languages

A country or language adds sources, not code: new `sources` entries (with `countries`), new registry files and snapshots listed under them, and, for a fetched package, its `packages` pins. Python selects no edition by country; the loader of a source reads its pins from the manifest. The manifest holds sources only: it does not declare country-specific profile families or implementations (§9).

## 8. Guard tests

All in `tests/unit/codes/test_terminology_sources_4813.py` unless noted.

| Rule | Test |
|---|---|
| The manifest validates (unknown or misspelt key fails), ids are unique, accessors raise `KeyError` on a miss | `test_manifest_loads_and_ids_are_unique` |
| Every file in `codes/data/` is listed exactly once (a source's `registry` or `internal_files`) | `test_every_registry_file_is_listed_exactly_once` |
| Every snapshot in `codes/authoritative/` is listed exactly once | `test_every_snapshot_is_listed_exactly_once` |
| Every registry file's `metadata.version` equals the manifest value | `test_registry_version_is_the_manifest_edition` |
| Every snapshot's `metadata` records the manifest edition | `test_snapshot_metadata_records_the_manifest_edition` |
| A `refresh_script` exists | `test_refresh_scripts_exist` |
| Every bundled source has a script or a manual procedure; scripts accept `--dry-run`; `terminology refresh` refuses fetched / imported / reference-only sources and prints the procedure of a source without a script | `tests/unit/codes/test_terminology_refresh_4817.py` |
| The attribution documents (`NOTICE`, `THIRD_PARTY_TERMINOLOGIES.md`) name each bundled source's edition and every `later_editions` entry; a snapshot file name that carries an edition equals the manifest edition; a mixed snapshot's metadata names the later edition | same file |
| A named license has a page and a read date | `test_license_facts_are_dated_when_a_license_is_named` |
| The JAMI package facts (CC0-1.0 vs CC BY-ND 4.0) are in the manifest, `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md`; no license conclusion is drawn | `test_jami_package_license_facts_are_recorded` |
| `coding_package.py` reads package ids and versions from the manifest, and its file-name constants equal `required_files` | `test_coding_package_reads_its_pins_from_the_manifest` |
| No workflow, composite action, script or `.github` file holds a URL or SHA256 of a manifest package or the validator jar, and the old pin files are gone (single source) | `test_no_workflow_or_script_restates_a_manifest_pin` (`tests/unit/codes/test_terminology_sources_4815.py`) |
| The validator packages are installed under the alias, the LOINC fragment is dropped, the jar path is printed | `tests/unit/codes/test_terminology_validator_4815.py` |
| Fetch verifies SHA256 and `package.json` version, rejects unsafe archive members, is idempotent; resolution order; status output; the JP error names the fetch command | `tests/unit/codes/test_terminology_cli_4814.py` |
| `update_check` fields validate; versions compare per scheme; network failures, bad JSON and changed pages are `unknown` per source; the CLI table, `--json` and `--fail-on-newer` (HTTP mocked, no network) | `tests/unit/codes/test_terminology_update_check_4819.py` |
| NOTICE and the inventory ship in the sdist | `tests/unit/codes/test_code_file_versions_4027.py` |
| Every registry file and language has a provenance claim; every `snapshot` claim equals its snapshot, every `package` claim its installed package; exceptions are neither stale nor unknown; attribution texts stand in NOTICE; the generated count table and the snapshot `Entries` column equal the files | `tests/unit/codes/test_display_provenance_4818.py` (§8a) |

## 8a. Display provenance

`clinosim/codes/display_provenance.yaml` records, for every file of `codes/data/` and every language it holds text in, where the display texts come from. It is read through `clinosim.codes.provenance` (`load_provenance()`, `origin_of(file, code, lang)`), validated at load (Pydantic, `extra="forbid"`), printed by `clinosim terminology provenance [FILE [--code CODE]]`, and checked by `tests/unit/codes/test_display_provenance_4818.py`.

**Representation.** A per-file, per-language default plus per-code exceptions, not an entry per code. A registry has thousands of texts and nearly all of a file follow one rule; an entry per code would be thousands of lines to keep in step with the registry and would hide the few texts that differ. The default is checked against the owner's text, so it cannot drift silently; the exceptions name the codes that need a human reason, so a legacy code whose text is not the owner's display is visible, not hidden; no value is added to a registry file, so generated data are untouched; and the check is exact, never a share or a threshold. The map lives beside the manifest, not in the registries, so a registry edit and its provenance are two small diffs reviewed together by the test.

An entry is keyed by the registry file name. Under it, `en` and `ja` each hold a claim, or `other` holds one claim for a file without a `codes` table of `{code: {lang: text}}` (a crosswalk, a catalog, a map). A claim has:

| Field | Meaning |
|---|---|
| `origin` | `snapshot`: equals a text of a bundled snapshot (`codes/authoritative/*.json`), checked offline. `package`: equals a text of a CodeSystem of a fetched package, checked when the package is installed (CI jobs fetch the packages; where a package is absent the check is skipped). `authority`: taken from a named authority of which clinosim holds no copy; the claim is the file header's own and is not machine-checked. `clinosim`: worded by clinosim; the original authors recorded no external source for it and it equals no source clinosim holds |
| `source` | the manifest source id (omitted for `clinosim`); a snapshot must be a snapshot of this source and a package a package of this source |
| `snapshots` / `package`, `codesystem` | the files, or the package id and the CodeSystem URL, the text is compared with (a code may be in any of the listed snapshots) |
| `match` | `exact` (default), `casefold` (equal ignoring case: the RxNav drug names are lower case) or `prefix` (the display is the beginning of a longer source text: a heading of the fee schedule) |
| `authority`, `note` | who the text is taken from; a plain-language note |
| `exceptions` | a list of `{origin: authority | clinosim, why, codes, source, authority}`: the codes that do not follow the default, each group with its reason |

The test fails when a code of a `snapshot` or `package` claim is not an exception and does not equal the source text, when an exception equals it (a stale exception), when an exception names a code the file does not hold, when a file or language is missing from the map, or when the map names a source id the manifest does not have. Adding a code whose text equals the snapshot needs no edit of the map; a code that does not is either corrected or added to an exception with a reason.

**Attribution checks.** For every source the map names: its `attribution` text, when the manifest has one, stands in `NOTICE` word for word (white space ignored); a source whose license facts ask for attribution (`明記`, "attribution", "acknowledg", "following statement", `BY-ND`) has an `attribution` in the manifest; `NOTICE` or `THIRD_PARTY_TERMINOLOGIES.md` names its owner. The inventory counts are not written by hand: the table of `THIRD_PARTY_TERMINOLOGIES(.ja).md` section 2.1 is generated from the map and the files and compared by the test, and the `Entries` column of section 1 equals the number of entries of each snapshot.

**Verbatim JAMI displays.** The `package` claims of the JAMI sources (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) are the guard of section 6: the Japanese display of a code equals the package's display letter for letter; clinosim's own English renderings are `clinosim` claims, never a modified JAMI text.

## 9. Not implemented

The manifest has no field for country-specific profile families or implementations; a country's profile is declared in the country profile ([`country-profile-spec.md`](country-profile-spec.md)), and the manifest only lists the sources a country uses (`countries`).

## 10. Known deviations

Facts that look like inconsistencies but are deliberate or open decisions:

- US Core: clinosim's US target is US Core 9.0.0 (USCDI v6), a maintainer decision. The manifest pins `hl7.fhir.us.core#9.0.0` by its versioned URL `https://hl7.org/fhir/us/core/STU9/package.tgz` (the same bytes as `packages.fhir.org/hl7.fhir.us.core/9.0.0`; the current-release URL `https://hl7.org/fhir/us/core/package.tgz` serves other bytes, so it is not used), and US validation uses it. The generator is not yet fully conformant to 9.0.0; the US validation workflow runs on demand, by label and nightly, and is not a required check of the pull-request gate.
- `fhir-profiles-jp-core.yaml` names JP Core 1.2.0 (the edition of the manifest source `jp-core`); the validator package is JP Core 1.1.2-clins, the version JP-CLINS 1.13.0 depends on.
- `jpfhir-terminology` is expanded for the validator as `jpfhir-terminology.r4#2.0.0` while the URL serves 2.2608.0. This is deliberate (the JP-CLINS ImplementationGuide, JP Core and JP-eCheckup declare the 2.0.0 dependency, which no registry serves): the manifest holds it as `alias_version`. The pin is 2.2608.0 because it is the edition published for JP-CLINS 1.13.0. The laboratory value sets of the pinned JP-CLINS package name no version of `JP_CLINS_ObsLabResult_CoreLabo_CS`, so they do not hold the pin back.
- JP-CLINS 1.13.0 is served as two packages. Decision: clinosim reads and validates with `jp-eCSCLINS.r4` (`https://jpfhir.jp/fhir/clins/pkghistory/jp-eCSCLINS.r4-1.13.0.tgz`), the one the owner's validation guide names. The other, `clinical-information-sharing` (`.../clins/igv1.13.0/package.tgz`), fixes every CoreLabo value set to version 2026.08 of the CodeSystem, so it resolves lab codes only with a jpfhir-terminology that carries exactly that version; it is not a `mirror`, because its content differs. The `package.json` of `jp-eCSCLINS.r4` declares only `hl7.fhir.r4.core`, while its ImplementationGuide declares JP Core and jpfhir-terminology; the manifest's `validator_dependencies` adds the two to the validator's copy (§4b).
- `mhlw-echeckup-section-codes.yaml` is written by clinosim (an `internal_files` entry) and carries `metadata.version` `jpfhir-eCheckup#1.7.0`, the package it follows, not a CodeSystem version.
- `yj_strengths.yaml` and `rxnorm_scd.yaml` carry no `metadata.version`; their `metadata` records the source instead (`yj_strengths.yaml`: the 薬価基準収載品目リスト; `rxnorm_scd.yaml`: RxNav and the fetch date).
