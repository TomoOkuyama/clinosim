# Fetched terminology — specification

Status: **normative**. Every change that adds, moves or reads content whose owner's terms do not allow free redistribution follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`fetched-terminology-spec.ja.md`](fetched-terminology-spec.ja.md).

Editions, package pins, checksums and licence facts stay in the manifest `clinosim/codes/sources.yaml` and are governed by [`terminology-sources-spec.md`](terminology-sources-spec.md). This document adds one decision to each source: is it shipped, or does the user fetch it before generating. The same shape as [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md): rules, canonical functions, guard tests.

## 1. Principles

1. **Not shipped means not shipped.** A source marked `fetch-required` has no copy in the repository, the package or a release asset. Its registry files and snapshots are removed, not hidden.
2. **Stop, do not degrade.** When a fetch-required source of the requested country is missing, the command stops with guidance. It never falls back to bundled or built-in text.
3. **One resolver.** An emitter reads a fetch-required source only through `clinosim/codes/fetched.py` (section 4). It never opens a bundled file for that source.
4. **The user holds the licence.** Where the owner requires a licence, the fetch records the user's acknowledgement first; clinosim does not grant or check the licence.
5. **Messages in two languages.** Every message the user sees has English and Japanese text in `clinosim/codes/fetched_messages.yaml`; English is the fallback.

## 2. Manifest fields

Each entry of `clinosim/codes/sources.yaml` may carry:

| Field | Meaning |
|---|---|
| `distribution` | `bundled` (default) or `fetch-required` |
| `required_for` | countries whose generation needs the source (lower-case ISO 3166-1 alpha-2, or `"*"`); only for `fetch-required` |
| `optional` | `true` for a `fetch-required` source that no country needs; the user installs it to improve the output. Exactly one of `required_for` and `optional` is given |
| `licence_url` | the owner's licence or permission page, shown in the guidance; required for `fetch-required` |
| `licence_acknowledgement_required` | `true` when `terminology fetch` must record the user's acknowledgement before it downloads; only for `fetch-required` |

A `fetch-required` source has `handling` `fetched-package` (packages pinned with a URL and a checksum) or `user-imported` (content the user installs), lists `required_for` (or is `optional`) and `licence_url`, and feeds no registry file or snapshot. The loader rejects any other combination. Marking a source fetch-required is therefore one edit in the manifest plus switching its readers to the resolver (section 4).

## 3. Preflight

`enforce_fetched_content(country)` runs at the start of every command that writes codes for a country: `simulate` (and its alias `generate`), `narrate` (narratives print displays read from the sources), `validate`, `test-disease`, `test-encounter`, `export-fhir`, `catalog-codes` and `enumerate`. It lists every fetch-required source of the country that is not installed, or is installed without the acknowledgement it needs, prints to standard error and exits with status 2. For each source the message gives: which source, the exact command (`clinosim terminology fetch --country jp`, with `--accept-license SOURCE_ID` where an acknowledgement is required; `clinosim terminology import SOURCE_ID PATH` for a user-imported source other than SNOMED CT, `clinosim terminology fetch snomed-ct --snomed-rf2 PATH` for SNOMED CT) and the owner's licence page.

The message language is `$CLINOSIM_LANG`, else the country's language, else English. Library callers use `check_fetched_content(country)`, which raises `FetchedContentMissingError` with the same text.

## 4. Resolver

| Function | Returns |
|---|---|
| `required_sources(country)` | the fetch-required sources a country needs |
| `missing_sources(country)` | those not installed or not acknowledged |
| `content_dir(source_id, package_id=None)` | the directory of the fetched content; raises `FetchedContentMissingError` when absent |
| `load_table(source_id, relpath)` | the parsed JSON or YAML file of the content |
| `codesystem_entries(source_id, relpath, package_id=None, kind="codesystem")` | `{code: {"ja": text, "en": text}}` of a FHIR CodeSystem file of a fetched package (a language with no text is left out; the `analyte5` kind reads JLAC10 as its 5-character analyte codes). The loader uses it for the systems listed in `clinosim/codes/fetched_systems.yaml` |
| `display(source_id, relpath, code, lang)` | a display from a table `code -> text` or `code -> {language: text}`; English when `lang` has none; `None` when the code is absent |

Content is read from the terminology cache (`$CLINOSIM_TERMINOLOGY_DIR`, else the platform user cache), by the same location rules as every fetched package (terminology-sources spec section 4). An absent source raises; there is no default text.

## 5. Acknowledgement

`clinosim terminology fetch` refuses, before downloading anything, a selected source with `licence_acknowledgement_required` that has no recorded acknowledgement, unless one of these is given: `--accept-license SOURCE_ID` (repeatable), `$CLINOSIM_ACCEPT_LICENSE` (comma-separated ids, for scripts), or a yes at the prompt when standard input is a terminal. The record is written to `acknowledgements.json` in the terminology cache: per source the time, how (`flag`, `env`, `interactive`), the edition and the licence page. A source that is downloaded but has no record is reported missing by the preflight. `clinosim terminology status` shows the state.

## 6. CI

Jobs fetch through `.github/actions/fetch-terminology`, which caches the terminology directory (the acknowledgement file included) keyed on the manifest hash. A fetch-required source that needs an acknowledgement is passed to the action as `accept-license`. A job that generates for a country fetches that country's required sources first. When the cache does not hold every package, the action first copies the missing packages from the maintainer's private CI mirror (a private repository read with a read-only deploy key from the `CI_TERMINOLOGY_DEPLOY_KEY` secret, exposed to the action as `CLINOSIM_CI_MIRROR_KEY`). The mirror holds unmodified fetch-cache copies; fetch verifies them against the pinned SHA256 like any cached copy. It is not a distribution channel: a source is added to it only after its terms are checked to allow the maintainer to keep a copy for this internal use. Without the key (forks), the step is skipped and fetch downloads from upstream.

## 7. Tests that need fetched content

A test marked `@pytest.mark.needs_fetched("<source id>")` is skipped, with the reason and the fetch command, when that source is not installed (`tests/conftest.py`).

## 7a. SNOMED CT (US)

The US displays come from the SNOMED CT Global Patient Set (GPS), which clinosim bundles unmodified (source `snomed-gps`, CC BY-ND 4.0; [`upstream-files-spec.md`](upstream-files-spec.md) section 7), so US generation needs no fetch step. The GPS gives the US preferred term of each active concept. A concept the GPS does not list or lists as inactive is written with its code only; at the pinned release these are the three US Edition extension concepts for pregnancy intention (454381000124105, 454401000124105, 454411000124108) and four older concepts (103693007, 227037002, 256349002, 303408005).

A user who holds a SNOMED CT licence may install their own content, which takes precedence over the GPS and is the way to get the displays the GPS lacks. `clinosim terminology fetch snomed-ct --snomed-rf2 PATH --accept-license snomed-ct` reads the preferred US English term (and the fully specified name) of the concepts clinosim uses from a SNOMED CT release the user downloaded (the US Edition from the U.S. National Library of Medicine, or the International Edition; Description snapshot and Language refset). `--tx-server URL` reads them with `CodeSystem/$lookup` from a terminology server the user is licensed to use; there is no default server and none is recommended. Both write `snomed-ct#user/displays.json` in the cache with the edition. The source `snomed-ct` is `handling: user-imported`, `distribution: fetch-required` and `optional: true` (no country requires it), and the licence acknowledgement is required. `THIRD_PARTY_NOTICES.txt` of a US output states the edition the displays came from: the user's content when installed, otherwise the GPS release.

clinosim uses nothing else from SNOMED CT: no hierarchy, no relationship, no definition. `tests/unit/codes/test_snomed_not_bundled_4926.py` keeps every clinosim-written description out of the tree and allows only the unmodified GPS zip; `tests/unit/codes/test_upstream_files_4952.py` pins its bytes. Tests that need a display only the user's own content has (a concept the GPS lacks) are marked `@pytest.mark.needs_snomed` and run only where the developer installed that content; every other test runs in CI on the GPS displays. Japan writes no SNOMED CT coding and needs none of this.

## 8. Guard tests

`tests/unit/codes/test_fetched_content_4925.py`:

- the manifest rules of section 2 (a fetch-required source with a registry file, a snapshot, no countries or no licence page is rejected);
- no fetch-required source feeds a bundled registry file or snapshot, and no file of that name ships under `clinosim/codes/data` or `clinosim/codes/authoritative`;
- every message has English and Japanese text with the same placeholders, and an unknown language falls back to English;
- end to end with a stub source: `simulate` stops with the message and status 2, runs after `terminology fetch`, and is unaffected for a country the source is not required for;
- the acknowledgement is refused, recorded (flag, environment variable, terminal) and required again when the record is missing;
- the resolver reads the cache and raises when absent.

## 9. Known deviations

The JAMI packages (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) and JLAC10 are fetch-required for Japan and need no licence acknowledgement: `clinosim/codes/fetched_systems.yaml` lists the code systems read from them, the loader builds those systems from the fetched CodeSystem files, and `tests/unit/codes/test_fetched_content_4927.py` keeps every removed file and extract out of the tree and the package. clinosim holds no English translation of their displays: an English request for a code of these systems gives no text and the emitter chooses its own fallback; JLAC10 names exist only for the analytes the package lists. The other Japanese sources (the MEDIS masters, the SSK 医科診療行為マスター names, the WHO and MHLW ICD-10 text) are bundled as snapshots or registry files, with their terms recorded in the manifest; they do not use this mechanism.

A test that generates Japanese data and meets a missing source is skipped on a developer machine and fails when `$CI` is set (`tests/conftest.py`).
