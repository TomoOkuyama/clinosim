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

A `fetch-required` source has `handling` `fetched-package` (packages pinned with a URL and a checksum), `fetched-file` (plain files, such as an Excel workbook, pinned with a URL and a checksum: section 4a) or `user-imported` (content the user installs), lists `required_for` (or is `optional`) and `licence_url`, and feeds no registry file or snapshot. The loader rejects any other combination. Marking a source fetch-required is therefore one edit in the manifest plus switching its readers to the resolver (section 4).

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

## 4a. Fetched files

A source with `handling: fetched-file` lists its files as `upstream_files` ([`upstream-files-spec.md`](upstream-files-spec.md) section 2: file name, SHA-256, owner URL, retrieval date, format). `clinosim terminology fetch` (by `--country`, or by source id) downloads each file from its `url`, refuses it unless its SHA-256 is the pinned one, and writes it unmodified to `<cache>/<source id>#<edition>/<file name>` (`terminology_cache.fetch_file`; a file already there with the pinned SHA-256 is left alone, so the command is idempotent). The source counts as installed when every listed file is in that directory. A reader gets the parsed table through `clinosim/codes/upstream.py` (`table`, `row`, `value`), which finds the file in the cache, checks its SHA-256 on the first read in the process and raises `FetchedContentMissingError` when it is absent; it never opens another copy. The same fields describe a plain CSV or an archive with a Shift-JIS member (`format: zip-member`), so a later source needs no new manifest shape. An `xlsx` file names the worksheet (`sheet`), the row of column names (`header_row`, default 1) and the key column (`key`); `upstream.py` reads it with the standard library only.

The English or Japanese text of a code system whose codes clinosim bundles but whose names are an owner's file is added by the loader (`_UPSTREAM_DISPLAYS` in `clinosim/codes/loader.py`), so a lookup of a code that needs no name (does the code exist?) works without the fetched files.

ICD-10 (Issue #4930): `codes/data/icd-10.yaml` holds the 497 codes only. The Japanese name of a code in Japanese output is the `コード名` of the ministry's basic classification table, `kihon2013.xlsx` (source `icd10-mhlw-ja`, `fetched-file`, required for `jp`, no acknowledgement). The English title of a WHO ICD-10 code is read from the package `fhir.tx.support.r4` 0.37.0 (source `icd10-who`, `fetched-package`, optional; `clinosim terminology fetch --country jp` also installs it) when it is installed, and is absent when it is not: an English request for a Japanese-output ICD-10 code then gets the code with no WHO text (the ICD-10-CM text of a code the two classifications share, which clinosim bundles from CDC, may stand in), never Japanese text and never the code as the display. WHO's text never reaches US output: `icd-10-cm` has no lookup sibling. The WHO definitions and inclusion terms that the package holds are not read by any feature. `clinosim/codes/icd10_text.py` is the one reader.

A source whose owner replaces its file at every update (a *rolling* file) has `rolling` in the manifest and is fetched differently ([`upstream-files-spec.md`](upstream-files-spec.md) section 13): no pinned hash, the owner's page is read for the one matching link, and the file is accepted when its structure passes the source's verifier. It is stored in `<cache>/<source id>#<YYYYMMDD>/`, the newest edition in the cache is the one read, and an edition already in the cache is used without reading the owner's page; `clinosim terminology fetch --update` looks for a newer one. The 医科診療行為マスター (Issue #4929, source `ssk-medical-procedures`, required for `jp`, no acknowledgement) is such a file: `codes/data/k-codes.yaml` holds the fee codes, clinosim's English wording and, per code, the master row that names it (`master_names`); the Japanese name of a code is that row's name, read by `clinosim/codes/ssk.py`. A US run needs none of it (the registry builds without the file, and the preflight for `us` does not list the source); a Japanese run whose cached edition no longer has a row clinosim reads fails with the missing row named, never with another text. When the page cannot be read, `fetch` stops with guidance (English and Japanese) naming the page and `clinosim terminology import ssk-medical-procedures PATH` for a file the user downloaded.

## 5. Acknowledgement

`clinosim terminology fetch` refuses, before downloading anything, a selected source with `licence_acknowledgement_required` that has no recorded acknowledgement, unless one of these is given: `--accept-license SOURCE_ID` (repeatable), `$CLINOSIM_ACCEPT_LICENSE` (comma-separated ids, for scripts), or a yes at the prompt when standard input is a terminal. The record is written to `acknowledgements.json` in the terminology cache: per source the time, how (`flag`, `env`, `interactive`), the edition and the licence page. A source that is downloaded but has no record is reported missing by the preflight. `clinosim terminology status` shows the state.

## 6. CI

Jobs fetch through `.github/actions/fetch-terminology`, which caches the terminology directory (the acknowledgement file included) keyed on the manifest hash. A fetch-required source that needs an acknowledgement is passed to the action as `accept-license`. A job that generates for a country fetches that country's required sources first. When the cache does not hold every package, the action first copies the missing packages from the maintainer's private CI mirror (a private repository read with a read-only deploy key from the `CI_TERMINOLOGY_DEPLOY_KEY` secret, exposed to the action as `CLINOSIM_CI_MIRROR_KEY`). The mirror holds unmodified fetch-cache copies (a package directory, or for a `fetched-file` source the directory `<source id>#<edition>/` with the file in it); fetch verifies them against the pinned SHA256 like any cached copy. A rolling file (section 4a) is mirrored the same way, as the directory `<source id>#<YYYYMMDD>/` holding the owner's file unmodified (for the procedure master `ssk-medical-procedures#20261201/s_ALL20261201.zip`): it is checked by structure, not by hash, and with an edition already in the cache `fetch` does not read the owner's page, so an owner who has since moved to a newer edition does not fail CI. It is not a distribution channel: a source is added to it only after its terms are checked to allow the maintainer to keep a copy for this internal use. Without the key (forks), the step is skipped and fetch downloads from upstream.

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

`tests/unit/codes/test_fetched_content_4930.py`:

- the MHLW table and the WHO package are never in the tree or the package (the removed files are absent; a name from either owner's file in the package data fails the test, the names being read from the fetched files; skipped with the reason when they are not installed);
- `fetched-file` manifest rules, the fetch of a file (checksum, idempotence, atomic write), the `xlsx` reader (a synthetic workbook), the preflight message for `jp` and no preflight for `us`;
- every code of `icd-10.yaml` has a Japanese name in the table and an English title in the package, and `icd-10-cm` never reads WHO text.

`tests/unit/codes/test_fetched_content_4929.py`:

- the procedure master is never in the tree or the package (the removed snapshot is absent; a master name in the package data fails the test, the names being read from the fetched file and skipped with the reason when it is not installed; the files that coincide because clinosim wrote them are listed in the test);
- the rolling-file rules: the manifest, link discovery in a saved page, the structural check (a synthetic archive in each wrong shape), fetch, `--update`, import, the newest edition read and a missing edition's guidance in both languages;
- a US run and the US registry need no master.

`tests/unit/codes/test_owner_text_4935.py` (Issue #4935) keeps the owners' names out of everything else that is published:

- what an owner's name is: every name of the Ministry's ICD-10 table, the WHO ICD-10 package and the procedure master that is long enough (`clinosim/simulator/reference_data/owner_text_policy.yaml`: 8 characters for Japanese, 16 for English; shorter names are ordinary words) and is neither one of the listed ordinary terms nor a text that also appears in a bundled redistributable file (the CDC ICD-10-CM descriptions, the SNOMED CT Global Patient Set preferred terms of clinosim's concepts, the Ministry's price list); a match inside a longer bundled text is that text. The sets are built from the fetched files at run time, so none is in the repository. The MEDIS product names, which no installed file holds any more, are checked by SHA-256 digests (`medis_removed_hashes.txt`);
- the scan: `tests/`, `docs/` and every Markdown file hold none; a data or code file of the package holds fewer than 40 (clinosim's own labels coincide with an owner's name for an ordinary condition, a table copy would hold hundreds); the built wheel and source archive are scanned the same way when `CLINOSIM_DIST_DIR` names them (the CI static-checks job). `CHANGELOG.md` is excluded because it is compiled at release;
- a test that checks a name reads it from the owner's installed file (`tests/owner_names.py`, marked `needs_fetched`), never writes it;
- a reference narrative (`tests/fixtures/patient_profiles`) stores `{system:code}` in place of an owner's name (`clinosim/simulator/golden_tokens.py`). `clinosim regenerate-goldens` writes the tokens and `tests/regression` applies the same step to the generated output before it compares, so a changed code or a name that moves still shows. The step needs the three owners' files.

## 9. Known deviations

The JAMI packages (JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology) and JLAC10 are fetch-required for Japan and need no licence acknowledgement: `clinosim/codes/fetched_systems.yaml` lists the code systems read from them, the loader builds those systems from the fetched CodeSystem files, and `tests/unit/codes/test_fetched_content_4927.py` keeps every removed file and extract out of the tree and the package. clinosim holds no English translation of their displays: an English request for a code of these systems gives no text and the emitter chooses its own fallback; JLAC10 names exist only for the analytes the package lists. The WHO ICD-10 titles and the MHLW Japanese ICD-10 names use it too (section 4a). The 医科診療行為マスター names use it too, as a rolling file (section 4a). The YJ product names are the 品名 of the ministry's 薬価基準収載品目リスト, bundled unmodified ([upstream files spec](upstream-files-spec.md)); no MEDIS master text is bundled or used (Issue #4928).

A test that generates Japanese data and meets a missing source is skipped on a developer machine and fails when `$CI` is set (`tests/conftest.py`).
