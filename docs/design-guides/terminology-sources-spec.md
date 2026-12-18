# Terminology sources — specification

Status: **normative**. Every change that adds, updates, fetches or pins an external terminology or standard (JP Core, JP-CLINS, jpfhir-terminology, JP-eCheckup, MEDIS, JLAC10, ICD, LOINC, SNOMED CT, RxNorm, HL7 terminology, US Core, ...) follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`terminology-sources-spec.ja.md`](terminology-sources-spec.ja.md). Related: [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md) (how codes are registered, resolved and displayed), [`configuration-and-reference-data-spec.md`](configuration-and-reference-data-spec.md).

## 1. Purpose and principles

External terminologies publish new editions. Some may be bundled; some must not be. A user must be able to obtain and update what clinosim needs as easily as possible, for every country and language clinosim supports or will support, without breaching a source's license or the bundling policy.

1. **One manifest.** `clinosim/codes/sources.yaml` lists every external source. An edition, a package URL or a checksum is written there and nowhere else. Registry files (`codes/data/`), snapshots (`codes/authoritative/`), Python, the pin files under `.github/` and the workflows are checked against it (§8); none restates a value the manifest owns.
2. **Handling follows the license and the bundling policy, not convenience.** A source is bundled only as the extract clinosim needs (the code and display of the codes it emits). A package that is not bundled (JP-CLINS, JP Core, jpfhir-terminology, JP-eCheckup) is fetched by the user, who then holds it under the owner's terms.
3. **License facts, not conclusions.** The manifest records what the owner's page or the package says, with the page and the date it was read. It never says what a user may do.
4. **Data, not code, per country.** Adding a country or language adds sources and registry data; it does not add version constants to Python (§7).

## 2. Handling classes

Each source has one `handling`.

| Class | Meaning | Where it lives | Updated by |
|---|---|---|---|
| `bundled-registry` | Codes and displays copied into the repository as a curated registry file | `codes/data/<system>.yaml` | a PR that changes the file and the manifest edition together |
| `bundled-snapshot` | A verified extract kept as a snapshot, which the registry is cross-checked against; also feeds a registry file | `codes/authoritative/*.json` (+ `codes/data`) | the source's refresh script (`refresh_script`), or a manual PR |
| `fetched-package` | A package or artifact the user fetches. Never bundled in the repository or the PyPI package. Extracts clinosim needs for its registry may still be bundled | the user's cache (§4) | `clinosim terminology fetch` (§4a) |
| `user-imported` | A master the user obtains under their own license and imports (no clinosim copy) | the user's cache (§4) | `clinosim terminology import` (§4a) |
| `reference-only` | Only an identifier or URL is used; nothing is copied | nowhere | — |

A source whose license is `not confirmed` is not given a handling that widens what is copied. Copying more of it needs a maintainer decision (`THIRD_PARTY_TERMINOLOGIES.md` section 5).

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
| `edition` | the edition clinosim is verified against, as a string; `null` when the source has none |
| `registry` | registry files it feeds: `file`, optional `version`, `note`. `version` omitted = the source `edition`; a value = that file's `metadata.version`; `null` = the file has none |
| `snapshots` | snapshots it feeds: `file`, optional `edition_text` (text the snapshot's `metadata` must contain; omitted = `edition`) |
| `packages` | for a fetched source, each package or artifact: `id`, `version`, `url`, `sha256`, `role`, `required_files` (files the loader reads from it), `alias_id` / `alias_version` (the id and version the validator expands it under), `mirrors` (another URL serving the same version with different bytes: `url`, `sha256`, `note`), `env_dir_var` (the environment variable a loader reads as an explicit directory of this package's files, §4), `validator` (`ig` = passed to the FHIR validator as `-ig`; `dependency` = only placed in the validator's package cache because an IG depends on it; omitted = the validators do not use it, §4b) |
| `validator_args` | extra FHIR validator flags by country code, for the jar's source only (§4b) |
| `refresh_script` | the repository script that rebuilds the bundled extract from the owner's public service or download (§4d); `refresh_args` are its fixed arguments |
| `refresh_procedure` | the manual procedure for a bundled source without a script, or for the extracts bundled from a fetched package (§4d) |
| `later_editions` | editions other than `edition` that some bundled concepts were read from (a mixed snapshot); empty when the snapshot has one edition |
| `update_check` | how to find the newest published edition (§4c): `kind` (`fhir-package-registry`, `url-regex`, `none`), `scheme` (`semver`, `date`, `year`), `package_id` / `registry_url`, `url` / `pattern`, `date_format`, `expected_months` (for `none`: the calendar months of the owner's releases, for which the update watch opens a check-by-hand reminder), `note`; omitted = the source was not examined |
| `license` | `name` (the license the owner names, or `not confirmed`), `url`, `read_on`, `statements` (`where`, `text`, `url`: verbatim), `handled_as` (§6), `note` |
| `attribution` | the attribution text the owner asks for, where known; NOTICE carries it |
| `notes` | anything a maintainer needs (a deviation, a decision) |

Later phases extend this schema with new optional fields (§9). A field is never renamed in place: rename means a `schema_version` bump and a migration in the same PR.

## 4. Resolution of a fetched package

The loader that needs a fetched package (today the JP lab coding, `labs/coding_package.py`) resolves it in this order and stops at the first hit:

1. The environment variable the loader documents (today `CLINOSIM_JP_CLINS_PKG_DIR`, a directory of the package files).
2. The clinosim cache: `$CLINOSIM_TERMINOLOGY_DIR`, else a `terminology` folder inside a `clinosim` folder in the platform's user cache directory (`~/Library/Caches` on macOS, `$XDG_CACHE_HOME` or `~/.cache` on Linux, `%LOCALAPPDATA%` on Windows), under `<package id>#<version>/package/`.
3. `~/.fhir/packages/<package id>#<version>/package/` (the FHIR package cache).
4. Otherwise an error that names the package, the version and the fetch command.

The package id and version come from the manifest. Each package is resolved on its own, so no merging of packages is needed (the JP-CLINS structure definition is looked up in the JP-CLINS package, the JLAC CodeSystems in the jpfhir-terminology package). A location counts when every file in the package's `required_files` is present. The environment variable is named in the manifest (`env_dir_var`), not in Python; its directory may hold several packages' files (a merged directory), and when its `package.json` names the package at another version a warning is logged and the files are used. The location used is logged at debug level and shown by `clinosim terminology status`. The development fallback to a sibling `../fhir-jp-validator` checkout is removed: a location the user cannot see or set is not a resolution step. A fetched package's bytes are verified against `sha256` when fetched; `package.json` `version` pins the release, the SHA256 pins the bytes (a URL path can be republished).

## 4a. The `clinosim terminology` command

`clinosim terminology` (`clinosim/simulator/cli_terminology.py`; the cache and fetch code is `clinosim/codes/terminology_cache.py`, standard library only):

- `status [--country XX] [--dir PATH] [--json]`: per source its handling, edition, license name and `handled_as`, attribution, and for each package its pinned version, where it resolves (§4) and the version found there.
- `fetch (--country XX [--with-validation] | SOURCE_ID ...) [--dir PATH] [--force]`: downloads each package URL (then its `mirrors`), checks the SHA256 of that URL, extracts a `.tgz` safely (absolute paths, `..`, links and special files are rejected), checks that `package/package.json` carries the pinned `version` and that every `required_files` entry exists, and moves the result into `<cache>/<package id>#<version>/` atomically; a failed fetch leaves nothing in the cache. A `.jar` artifact is stored as the file. A package already present and verified (a `.clinosim-package.json` marker with a known SHA256) is skipped; `--force` downloads again. `--country` selects the `fetched-package` sources of that country and, of their packages, those that list `required_files` (what generation reads); the packages without (JP Core, JP-eCheckup: validators only) need `--with-validation`. A source of every country (`*`, e.g. the validator jar) is fetched by its id. The exit status is 1 when any package fails.
- `import SOURCE_ID PATH`: copies a file or directory into `<cache>/<source id>#<edition>/` for a `user-imported` source. The manifest lists no `user-imported` source yet and no run reads one, so the command refuses every other source with the list of importable ones (none); what an import verifies is defined with the first such source.

- `update --check [--country XX] [--json] [--fail-on-newer] [--timeout SECONDS]`: reports newer published editions (§4c).
- `refresh SOURCE_ID [--dry-run] [-- SCRIPT_ARGS]`: runs the source's `refresh_script` (§4d).

## 4b. The FHIR validator and CI

The validation workflows (`jp-validate.yml`, `us-validate.yml`) and `scripts/validate_jp.sh` / `scripts/validate_us.sh` take the validator jar and the IG packages from the cache, never from a URL of their own:

- `clinosim terminology fetch --country CC --with-validation` fetches the packages of the country and the validator jar (the `hapi-fhir-validator` source, countries `*`).
- `clinosim terminology validator --country CC --jar` prints the jar path. `--home DIR` copies every package with a `validator` role into `DIR/.fhir/packages/<alias_id or id>#<alias_version or version>/package` (where the validator looks; run it with `-Duser.home=DIR`), drops the LOINC CodeSystem (a fragment or a complete one, with or without an index) from the copy (tx.fhir.org holds the full LOINC and refuses LOINC sent as a tx-resource, Issues #4735 and #4920), and prints one line per package: `ig` or `dependency`, the source id, `<id>#<version>`. `--args` prints the extra validator flags the manifest holds for the country (`validator_args` of the `hapi-fhir-validator` source, one per line; US: `-locale en-US -sct us`, JP: `-locale en-US`, so displays are checked in English whatever the machine language and the US Core value sets that use SNOMED CT US Edition concepts resolve). The scripts pass the `--args` flags and the `ig` lines as `-ig <id>#<version>`; no online package resolution is left, so a run never validates against an unpinned IG.
- Every workflow that needs a package calls the composite action `.github/actions/fetch-terminology`, which runs `clinosim terminology fetch` and caches the default cache directory with `actions/cache`, keyed on the hash of `clinosim/codes/sources.yaml`. The gate and `nightly.yml` use `--country jp`; the validation workflows `--with-validation`. No workflow or script holds a package URL or SHA256 (§8). The `CLINOSIM_JP_CLINS_PKG_DIR` variable is no longer set in CI: the loader finds each package in the cache.
- `release.yml` does not fetch packages: releases attach only the sdist and the wheel, with no dataset presets or code catalogs. The JP laboratory axis is gated by the separate JP-CLINS gate workflow.
- The unit and integration test harnesses keep `CLINOSIM_ALLOW_LEGACY_JP_CLINS_PKG=1` (`tests/integration/conftest.py`), the record-invariants job runs JP with `--allow-legacy`: they check structure, times and counts that the lab coding does not change, and a package fetch per shard would cost network time on every PR. Nothing that ships data uses the escape hatch.

## 4c. Checking for newer editions

`clinosim terminology update --check` (`clinosim/codes/update_check.py`, standard library only) compares each source's `edition` with the newest edition its owner publishes, using the source's `update_check` field. Nothing is downloaded into the cache and nothing is changed.

- `kind: fhir-package-registry`: `GET <registry_url>/<package_id>` (default registry `https://packages.fhir.org`); the JSON `versions` object lists every published version. The newest stable version wins (a `-ballot` or other `-suffix` version counts only when no stable one exists).
- `kind: url-regex`: `GET url`; every match of `pattern` (exactly one capture group) is an edition and the newest under `scheme` wins.
- `kind: none`: the owner publishes no stable machine-readable listing; `note` records what was tried and when. A source with no `update_check` at all was not examined. Both print `unknown`.
- `scheme`: `semver` (numeric `major.minor.patch`; a release sorts after its pre-releases), `date` (ISO `2026-10-28`; `date_format` is the `strptime` format when the listing writes it differently, e.g. `%d-%b-%Y`), `year` (the first four digits: `FY2027` and `2027` compare equal).
- Output: a table `source / current / latest / status`, or `--json` (`{"sources": [{source_id, current, latest, status, reason}]}`). `status` is `up-to-date`, `newer available` or `unknown` with a `reason`. A network failure, a non-JSON answer, a listing that names no edition or an edition that does not fit the scheme makes that source `unknown`; the other sources are still checked. One request per source, no retry, a 10 s default timeout, `User-Agent: clinosim/<version>`.
- The exit status is 0 whatever the result; with `--fail-on-newer` it is 1 when any source is `newer available` (for a scheduled CI job).
- An `update_check` is added to a source only after its listing was fetched and found stable. Checked on 2026-12-12: `us-core` (the registry listing above), `rxnorm` (`https://rxnav.nlm.nih.gov/REST/version.json`; the date of the data RxNav serves, which is what the manifest edition records, not an RxNorm release name), `icd10cm` (the year folders of the CDC FTP directory `https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/ICD10CM/`, checked 2026-12-16; the "`<year>` ICD-10-CM files" entries on `https://www.cms.gov/medicare/coding-billing/icd-10-codes` list the same years). `snomed-ct` reads the edition `tx.fhir.org` serves when no version is given (a lookup of the root concept; the server's default edition, not the owner's release list, which is behind a login). `none` with a note: LOINC (bot-check page), CVX (page has no edition), and the four JAMI packages (not on packages.fhir.org, no `package-list.json` under jpfhir.jp).
- A `newer available` is a prompt to decide, not an instruction: moving a source follows §5 and, for a bundled source, the license and bundling rules of §2.

## 4d. Refreshing a bundled source

`clinosim terminology refresh SOURCE_ID [--dry-run] [-- SCRIPT_ARGS]` (`clinosim/codes/refresh.py`) is the one entry point for rebuilding a bundled snapshot. It needs a repository checkout and, for most scripts, the owner's public service.

- A bundled source (`bundled-registry`, `bundled-snapshot`) with a `refresh_script` runs that script with its `refresh_args`; `--dry-run` is passed through (the script reads and reports and writes nothing) and everything after `--` goes to the script unchanged (a script that needs a downloaded master takes its path there).
- A bundled source without a script (the owner publishes no stable machine-readable service, or the file is a download whose URL changes) prints its `refresh_procedure` and exits with status 2. Every bundled source has a script or a procedure; the guard tests check this.
- A `fetched-package`, `user-imported` or `reference-only` source is refused: it is not rebuilt into the repository (a fetched package is obtained with `fetch`). The procedure for the extracts clinosim bundles from a fetched package is printed with the refusal.
- Scripts today: for RxNorm, `scripts/refresh_rxnorm_scd.py` (RxNav); for the MEDIS drug master, `scripts/refresh_authoritative_yj_used.py` (a master file the maintainer downloads under the MEDIS terms).
- A mixed-edition snapshot is recorded as `edition` (the base) plus `later_editions`; the SNOMED CT snapshots were built at 20250201 with later additions at 20260701, and a refresh at one edition removes the mix.

Moving a bundled source to a new edition is: change `edition` (and a snapshot file name that carries it) in the manifest, run `clinosim terminology refresh SOURCE_ID`, review the diff, update `metadata.version` of the registry files, `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md`, then run the tests of §8.

## 5. Update workflow

To move a source to a new edition:

1. Obtain the new edition from the owner (for a bundled source, `clinosim terminology refresh SOURCE_ID`, §4d, or the source's manual `refresh_procedure`).
2. Update the registry file(s) and snapshot(s); set each file's `metadata.version`.
3. Update the source's `edition` (and a `version` / `edition_text` override only where the file legitimately differs, with a `note`) and, for a fetched package, `version`, `url`, `sha256`, `mirrors`.
4. Run `pytest tests/unit/codes/test_terminology_sources_4813.py`. It fails for every file or pin that still names the old edition.
5. Update `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md` (counts, attribution); re-read the owner's license page and record `read_on`.

No pin file or workflow needs changing: the validator, the gate, the release and the nightly job read the manifest (§4b). The cache key of the CI action changes with the manifest, so the new package is fetched.

## 6. Attribution and license facts

- `license.name` is the license the owner **names**; it is `not confirmed` when the page could not be read or names none. A package whose `package.json` and resource copyright differ is recorded with both as `statements`, and the name stays `not confirmed`.
- `license.handled_as` records the handling clinosim applies when the facts conflict or the license is not confirmed. It is a maintainer decision, not a legal conclusion. For the JAMI sources (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) it is `CC-BY-ND-4.0`, the stricter reading of the package.json (CC0-1.0) versus the resource copyright (CC BY-ND 4.0), and JAMI is not asked: the packages are not bundled; extracted displays are kept verbatim, without modification (guarded by section 8a); where clinosim needs different wording it uses its own text, never a modified JAMI display; `NOTICE` carries the attribution.
- `license.read_on` is the date the page or package was read. A fact is never carried forward without a date.
- `attribution` holds the text an owner asks for. `NOTICE` carries every attribution; a source with an `attribution` has it in `NOTICE`.
- Sources are cited only from what was read (never from memory).

## 7. Countries and languages

A country or language adds sources, not code: new `sources` entries (with `countries`), new registry files and snapshots listed under them, and, for a fetched package, its `packages` pins. Python selects no edition by country; the loader of a source reads its pins from the manifest. Country-specific profile families and implementations declared as data are planned (§9).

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

**Representation (decided on the five axes).** A per-file, per-language default plus per-code exceptions, not an entry per code. A registry has thousands of texts and nearly all of a file follow one rule; an entry per code would be thousands of lines to keep in step with the registry and would hide the few texts that differ. The default is checked against the owner's text, so it cannot drift silently (data quality); the exceptions name the codes that need a human reason (clinical coherence: a legacy code whose text is not a SNOMED CT display is visible, not hidden); no value is added to a registry file, so generated data are untouched (module responsibility); and the check is exact, never a share or a threshold (statistical coherence). The map lives beside the manifest, not in the registries, so a registry edit and its provenance are two small diffs reviewed together by the test.

An entry is keyed by the registry file name. Under it, `en` and `ja` each hold a claim, or `other` holds one claim for a file without a `codes` table of `{code: {lang: text}}` (a crosswalk, a catalog, a map). A claim has:

| Field | Meaning |
|---|---|
| `origin` | `snapshot`: equals a text of a bundled snapshot (`codes/authoritative/*.json`), checked offline. `package`: equals a text of a CodeSystem of a fetched package, checked when the package is installed (the release and nightly jobs fetch them; the unit job skips the check). `authority`: taken from a named authority of which clinosim holds no copy; the claim is the file header's own and is not machine-checked. `clinosim`: worded by clinosim; the original authors recorded no external source for it and it equals no source clinosim holds |
| `source` | the manifest source id (omitted for `clinosim`); a snapshot must be a snapshot of this source and a package a package of this source |
| `snapshots` / `package`, `codesystem` | the files, or the package id and the CodeSystem URL, the text is compared with (a code may be in any of the listed snapshots) |
| `match` | `exact` (default), `casefold` (equal ignoring case: the RxNav drug names are lower case) or `prefix` (the display is the beginning of a longer source text: a heading of the fee schedule) |
| `authority`, `note` | who the text is taken from; a plain-language note |
| `exceptions` | a list of `{origin: authority | clinosim, why, codes, source, authority}`: the codes that do not follow the default, each group with its reason |

The test fails when a code of a `snapshot` or `package` claim is not an exception and does not equal the source text, when an exception equals it (a stale exception), when an exception names a code the file does not hold, when a file or language is missing from the map, or when the map names a source id the manifest does not have. Adding a code whose text equals the snapshot needs no edit of the map; a code that does not is either corrected or added to an exception with a reason.

**Attribution checks.** For every source the map names: its `attribution` text, when the manifest has one, stands in `NOTICE` word for word (white space ignored); a source whose license facts ask for attribution (`明記`, "attribution", "acknowledg", "following statement", `BY-ND`) has an `attribution` in the manifest; `NOTICE` or `THIRD_PARTY_TERMINOLOGIES.md` names its owner. The inventory counts are not written by hand: the table of `THIRD_PARTY_TERMINOLOGIES(.ja).md` section 2.1 is generated from the map and the files and compared by the test, and the `Entries` column of section 1 equals the number of entries of each snapshot.

**Verbatim JAMI displays.** The `package` claims of the JAMI sources (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) are the guard of section 6: the Japanese display of a code equals the package's display letter for letter; clinosim's own English renderings are `clinosim` claims, never a modified JAMI text.

## 9. Planned phases (META #4812)

Each phase adds optional fields to the manifest; none changes a field's meaning.

| Phase | Issue | Adds |
|---|---|---|
| CLI (done) | #4814 | `clinosim terminology status / fetch / import` (§4a), the cache directory of §4, loader resolution from the manifest (no version constants in Python) |
| CI (done) | #4815 | the gate, release, nightly and validation workflows fetch through the command (§4b); the pin files and the gate's inline pins are removed in favor of the manifest |
| User docs | #4816 | "Getting and updating terminologies" per country, dataset cards |
| Refresh (done) | #4817 | `clinosim terminology refresh` and a script or procedure for every bundled source (§4d) |
| Provenance (done) | #4818 | a per-display provenance map and attribution checks (§8a) |
| Update check (done) | #4819 | `clinosim terminology update --check` (newer published editions) |
| Country data | #4820 | profile families and implementations declared as data |

## 10. Known deviations

Found while writing the manifest (2026-12-12); recorded, not changed, because the right value is a decision:

- US Core: resolved in #4815 (2026-12-12). The maintainer decided that clinosim's US target is US Core 9.0.0 (USCDI v6). The manifest pins `hl7.fhir.us.core#9.0.0` (versioned URL `https://hl7.org/fhir/us/core/STU9/package.tgz`, SHA256 `d7b54d2e...`, identical bytes to `packages.fhir.org/hl7.fhir.us.core/9.0.0`; the current-release URL `https://hl7.org/fhir/us/core/package.tgz` served other bytes) and US validation uses it. Measured with the new path (p=100, seed 42, end 2026-06-30, validator 7.0.9, 9 profile samples): US Core 9.0.0 passes 9/9; the previous pin 8.0.0 passes 8/9 (AllergyIntolerance, a SNOMED display of the no-known-allergy code). The generator is not yet conformant to 9.0.0 (separate work); the US validation workflow runs on demand, by label and nightly, is not a required check of the pull-request gate, and keeps its pass/fail semantics.
- `fhir-profiles-jp-core.yaml` says JP Core 1.2.0; the validator pins JP Core 1.1.2-clins, the version JP-CLINS 1.13.0 depends on.
- `jpfhir-terminology` is expanded for the validator as `jpfhir-terminology.r4#2.0.0` while the URL serves 2.2608.0. This is deliberate (the JP-CLINS package declares the 2.0.0 dependency, which no registry serves): the manifest holds it as `alias_version`. The pin is 2.2608.0 and not a newer release because the JP-CLINS 1.13.0 laboratory value sets select `JP_CLINS_ObsLabResult_CoreLabo_CS` at version 2026.08, which 2.2608.0 (the edition for CLINS 1.13.0, published for the 2026-09-01 release of the electronic medical record information sharing service) carries and the later releases (2.2609.0 to 2.2611.0) replace with newer CoreLabo versions. Move the pin only with a JP-CLINS revision that names the newer version.
- JP-CLINS 1.13.0 is served as two different tarballs: `.../clins/igv1.13.0/package.tgz` (SHA256 `37ac6859...`, package.json date 20260831230235) and `.../clins/igv1/package.tgz` (SHA256 `1a3a77f9...`, date 20260831023035); each SHA256 is correct for its URL. Decision (#4815): everything uses the immutable versioned URL (`igv1.13.0`); the channel URL stays as a `mirror` fallback only. Evidence: with the `igv1.13.0` package the JP gate (p=300, seed=300, end 2026-11-22) gives `jp_clins_lab_compliance` 6247/6247 on all three checks and `jp_core_compliance` 100.0, both `--strict` exit 0; a `jp-100` preset gives 425/425.
- JP-eCheckup registry files carry the CodeSystem version `1.0.0` or no version, not the package version 1.7.0; `mhlw-echeckup-section-codes.yaml` says `jpfhir-eCheckup#1.7.0`. The manifest records each as it is (`version` override).
- `yj_strengths.yaml` and `rxnorm_scd.yaml` carry no `metadata.version`; the editions they were read from are in `metadata.source`.
