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
| `packages` | for a fetched source, each package or artifact: `id`, `version`, `url`, `sha256`, `role`, `required_files` (files the loader reads from it), `alias_id` / `alias_version` (the id and version the validator expands it under), `mirrors` (another URL serving the same version with different bytes: `url`, `sha256`, `note`), `env_dir_var` (the environment variable a loader reads as an explicit directory of this package's files, §4) |
| `refresh_script` | the script that refreshes the bundled extract, if one exists |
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

## 5. Update workflow

To move a source to a new edition:

1. Obtain the new edition from the owner (for a bundled source, with the refresh script when there is one).
2. Update the registry file(s) and snapshot(s); set each file's `metadata.version`.
3. Update the source's `edition` (and a `version` / `edition_text` override only where the file legitimately differs, with a `note`) and, for a fetched package, `version`, `url`, `sha256`, `mirrors`.
4. Run `pytest tests/unit/codes/test_terminology_sources_4813.py`. It fails for every file or pin that still names the old edition.
5. Update `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md` (counts, attribution); re-read the owner's license page and record `read_on`.

The pin files and workflows are updated in the same PR until the CI phase (§9) makes them read the manifest.

## 6. Attribution and license facts

- `license.name` is the license the owner **names**; it is `not confirmed` when the page could not be read or names none. A package whose `package.json` and resource copyright differ is recorded with both as `statements`, and the name stays `not confirmed`.
- `license.handled_as` records the handling clinosim applies when the facts conflict or the license is not confirmed. It is a maintainer decision, not a legal conclusion. For the JAMI sources (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) it is `CC-BY-ND-4.0`, the stricter reading of the package.json (CC0-1.0) versus the resource copyright (CC BY-ND 4.0), and JAMI is not asked: the packages are not bundled; extracted displays are kept verbatim, without modification (a guard test is planned for #4818); where clinosim needs different wording it uses its own text, never a modified JAMI display; `NOTICE` carries the attribution.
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
| A named license has a page and a read date | `test_license_facts_are_dated_when_a_license_is_named` |
| The JAMI package facts (CC0-1.0 vs CC BY-ND 4.0) are in the manifest, `NOTICE` and `THIRD_PARTY_TERMINOLOGIES(.ja).md`; no license conclusion is drawn | `test_jami_package_license_facts_are_recorded` |
| `coding_package.py` reads package ids and versions from the manifest, and its file-name constants equal `required_files` | `test_coding_package_reads_its_pins_from_the_manifest` |
| `.github/jp-validator-pins.env`, `.github/us-validator-pins.env` and the JP-CLINS gate workflow equal the manifest (URL, SHA256, id, version) | `test_jp_validator_pins_equal_the_manifest`, `test_us_validator_pins_equal_the_manifest`, `test_jp_clins_gate_workflow_pins_equal_the_manifest` |
| Fetch verifies SHA256 and `package.json` version, rejects unsafe archive members, is idempotent; resolution order; status output; the JP error names the fetch command | `tests/unit/codes/test_terminology_cli_4814.py` |
| NOTICE and the inventory ship in the sdist | `tests/unit/codes/test_code_file_versions_4027.py` |

## 9. Planned phases (META #4812)

Each phase adds optional fields to the manifest; none changes a field's meaning.

| Phase | Issue | Adds |
|---|---|---|
| CLI (done) | #4814 | `clinosim terminology status / fetch / import` (§4a), the cache directory of §4, loader resolution from the manifest (no version constants in Python) |
| CI | #4815 | the workflows, the release and the nightly audit fetch through the command; the pin files and the gate's inline pins are removed in favor of the manifest |
| User docs | #4816 | "Getting and updating terminologies" per country, dataset cards |
| Refresh | #4817 | refresh scripts driven by the manifest for every bundled source |
| Provenance | #4818 | a per-display provenance map and attribution checks |
| Update check | #4819 | `clinosim terminology update --check` (newer published editions) |
| Country data | #4820 | profile families and implementations declared as data |

## 10. Known deviations

Found while writing the manifest (2026-12-12); recorded, not changed, because the right value is a decision:

- `fhir-profiles-us-core.yaml` says US Core 9.0.0; `.github/us-validator-pins.env` pins 8.0.0 (no checksum). The manifest lists both (`edition` 9.0.0, package `8.0.0`).
- `fhir-profiles-jp-core.yaml` says JP Core 1.2.0; the validator pins JP Core 1.1.2-clins, the version JP-CLINS 1.13.0 depends on.
- `jpfhir-terminology` is pinned in `jp-validator-pins.env` as `jpfhir-terminology.r4#2.0.0` while the URL serves 2.2606.0. This is deliberate (the JP-CLINS package declares the 2.0.0 dependency, which no registry serves): the manifest holds it as `alias_version`.
- JP-CLINS 1.13.0 is served as two different tarballs: `.../clins/igv1.13.0/package.tgz` (SHA256 `37ac6859...`, package.json date 20260831230235) and `.../clins/igv1/package.tgz` (SHA256 `1a3a77f9...`, date 20260831023035). The validator pins use the first, the JP-CLINS gate the second; each SHA256 is correct for its URL. The manifest lists the versioned URL as the package and the other as a mirror; the CI phase (#4815) picks one.
- JP-eCheckup registry files carry the CodeSystem version `1.0.0` or no version, not the package version 1.7.0; `mhlw-echeckup-section-codes.yaml` says `jpfhir-eCheckup#1.7.0`. The manifest records each as it is (`version` override).
- `yj_strengths.yaml` and `rxnorm_scd.yaml` carry no `metadata.version`; the editions they were read from are in `metadata.source`.
