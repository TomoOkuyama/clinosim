# Upstream files — specification

Status: **normative**. Every change that bundles, fetches, reads or updates a file that an external owner publishes (a terminology release, a code list, a FHIR package) follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`upstream-files-spec.ja.md`](upstream-files-spec.ja.md).

Editions, package pins, checksums and licence facts stay in the manifest `clinosim/codes/sources.yaml` and are governed by [`terminology-sources-spec.md`](terminology-sources-spec.md). Content whose owner does not allow free redistribution is governed by [`fetched-terminology-spec.md`](fetched-terminology-spec.md). This document adds the common way to use the owner's file itself. The same shape as [`code-mapping-and-localization-spec.md`](code-mapping-and-localization-spec.md): rules, canonical functions, guard tests.

## 1. The rule

1. **Bundle unmodified, or fetch.** When a source's terms allow redistribution, clinosim bundles the owner's file exactly as published (same name, same bytes) and reads it at run time. When they do not, the file is `fetch-required` and the user fetches it into the terminology cache. There is no third way.
2. **No clinosim-rewritten extract of an upstream file.** No JSON or YAML subset, re-encoded copy, re-zipped archive or "cleaned" table stands in for a bundled upstream file. A derived table that clinosim wrote itself from a bundled file is the same thing and is not allowed; the file is read where it is needed, and the rows needed are kept in memory (section 3).
3. **clinosim's own data stays clinosim data.** A mapping that clinosim authored (its UCUM aliases, an internal key to a code, a localized phrase) is clinosim data under `codes/data/` and the locale files; it is not an upstream file and carries no upstream hash.
4. **Read once per process.** Every caller reads an upstream file through `clinosim/codes/upstream.py` (section 3). Nobody opens such a file, parses it, or keeps a private cache of it.
5. **Verified before use.** The first read in a process checks the file's SHA-256 against the manifest; a mismatch stops the read.
6. **Use only what the terms cover.** A source's `license` block in the manifest records what the owner allows; code reads only those parts (for the SNOMED CT Global Patient Set: identifier, active flag, names and the US preferred term; never a hierarchy, a relationship or a definition).

## 2. Manifest fields

A source lists its upstream files under `upstream_files` in `clinosim/codes/sources.yaml`:

| Field | Meaning |
|---|---|
| `file` | the file name as published; kept unchanged |
| `sha256` | the SHA-256 of the published bytes (64 lower-case hex digits) |
| `url` | where the owner publishes it |
| `retrieved` | the date the file was taken from there |
| `format` | `tsv`, `csv` or `psv` (a plain table, tab-, comma- or `\|`-separated), `json` (one JSON resource, for example a FHIR CodeSystem the owner publishes as its own file; `members` stays empty), `zip-member` (an archive) or `fhir-package` (a `.tgz` FHIR package) |
| `key` | for `tsv` / `csv` / `psv`: the header of the column that identifies a row (blanks around a value are not part of the key) |
| `columns` | for `tsv` / `csv` / `psv` (file or member) the owner published without a header row: the names of the columns, in order |
| `members` | for `zip-member` / `fhir-package`: the members that are read, each with `name`, `format` (`tsv`, `csv`, `psv`, `json`) and, for a table, `key` (and `columns`) |

A source whose files ship with clinosim has `handling: bundled-upstream` and `distribution: bundled`; the files are in `clinosim/codes/upstream/`. A source that is also a package the FHIR validator needs in the terminology cache (`us-core`) keeps `handling: fetched-package` and its `packages` pin, and lists the same bytes under `upstream_files`; both carry the same SHA-256 (a test checks it). A fetch-required source lists the same fields; its files are read from `<terminology cache>/<source id>#<edition>/`. The source's `license`, `attribution` and `edition` stay where [`terminology-sources-spec.md`](terminology-sources-spec.md) puts them, and the notices ([`NOTICE`, `THIRD_PARTY_TERMINOLOGIES.md`, `clinosim/codes/third_party_notices.yaml`](../../THIRD_PARTY_TERMINOLOGIES.md)) carry the owner's copyright notice and licence.

`clinosim/codes/upstream/` is marked `-text -diff` in `.gitattributes`, so git never rewrites the bytes, and the sdist and wheel include it unchanged.

## 3. Canonical functions

All in `clinosim/codes/upstream.py`:

| Function | What it does |
|---|---|
| `table(source_id, member=None, *, file=None, keys=None, cache=None)` | The parsed file or member, read once per process: `{key: {column: text}}` for a table, the parsed object for `json`. `keys` keeps only those rows (a caller that needs a few hundred of hundreds of thousands holds only those). |
| `row(source_id, key, member=None, ...)` | One row, or `None`. |
| `value(source_id, key, column, member=None, ...)` | One column of a row, or `None`. |
| `file_path(source_id, file=None, *, cache=None)` | Where the file is: the package directory for a bundled source, the terminology cache for a fetch-required one (a missing file raises `FetchedContentMissingError`, the same guidance as any fetched source). |
| `manifest_entry(source_id, file=None)` | The manifest entry of the file. |
| `clear_cache()` | Forget parsed tables, verified hashes and counts. A test that replaces a file or the manifest calls it before and after; each pytest-xdist worker has its own cache. |
| `parse_count(source_id=None, member=None)` | How often the process parsed a file; a test asserts one. |

An archive is read in place with `zipfile` / `tarfile`; nothing is written to disk. A caller adds a helper next to its domain (for example `clinosim/codes/snomed_gps.py`), never a second reader.

## 4. Adding a source

1. Read the owner's terms and record them in the manifest (`license`, with the date read). If they allow redistribution without change, bundle; otherwise mark the source `fetch-required` ([`fetched-terminology-spec.md`](fetched-terminology-spec.md)).
2. Copy the file byte for byte into `clinosim/codes/upstream/` (bundled). Do not open, extract, re-zip or reformat it.
3. Add the source with `upstream_files` (file name, SHA-256, URL, retrieval date, format, key column or members).
4. Read it with `upstream.table` through one helper; delete any table clinosim wrote from the same content.
5. Add the owner's copyright notice, licence name and URL, the release and "included unmodified" to the notices.
6. Run the guard tests (section 6).

## 5. Updating a source (a new release)

1. Replace the file in `clinosim/codes/upstream/` with the new release, byte for byte (the file name changes when the owner's does; remove the old file).
2. In the manifest: the new `file`, `sha256`, `retrieved` and the source's `edition`. Update the release in the notices and in `THIRD_PARTY_TERMINOLOGIES.md` / `.ja.md`.
3. Re-run the display comparison: list the codes clinosim uses whose text changed against the previous release, and decide each (a changed display is output change, so regenerate the goldens that show it and say so in the PR).
4. Run the guard tests. A file whose hash differs from the manifest, or an upstream file the manifest does not list, fails them.

For the SNOMED CT Global Patient Set the comparison is: for each concept in `clinosim/codes/data/snomed-ct.yaml`, the US preferred term and the active flag in the new release against the old one; a concept that became inactive or absent is replaced in the mapping tables first.

## 6. Guard tests

`tests/unit/codes/test_upstream_files_4952.py`:

- every bundled upstream file matches the SHA-256 of the manifest, and no file under `clinosim/codes/upstream/` is unlisted;
- the Global Patient Set zip has the published SHA-256;
- the first read refuses a modified file; a table is parsed once and shared (the counter);
- a fetch-required file that is not in the cache raises the guidance error;
- the manifest rejects an entry with no key column, no members or a malformed hash;
- no SNOMED CT hierarchy or relationship is used anywhere in `clinosim/`.

`tests/unit/codes/test_snomed_not_bundled_4926.py` keeps every clinosim-written SNOMED CT description out of the tree (YAML, JSON, Python, Markdown) and allows exactly one SNOMED CT text file, the unmodified zip the manifest pins.

- `tests/unit/codes/test_cvx_us_core_unmodified_4951.py` keeps the CDC CVX text and the US Core text out of clinosim's own files (section 8).
- `tests/unit/codes/test_hl7_terminology_unmodified_4951.py` keeps HL7's display text out of clinosim's own files and allows only HL7-owned CodeSystems among the bundled files (section 9).

## 7. SNOMED CT Global Patient Set (first consumer)

Source `snomed-gps`: `SnomedINTL_GPSRelease_PRODUCTION_20260101T120000Z.zip` (CC BY-ND 4.0), read by `clinosim/codes/snomed_gps.py`. The US display of a SNOMED CT code is, in order: the user's own content installed with `clinosim terminology fetch snomed-ct` (source `snomed-ct`, optional), then the GPS US preferred term of an active concept, then none (the coding carries its code only). A concept the GPS does not list (the US Edition extension concepts) or lists as inactive gets no display from the GPS, so a retired concept's term is never shown as current. Only the concepts in `clinosim/codes/data/snomed-ct.yaml` are kept in memory.

## 8. CDC CVX and the US Core package

**CVX** (source `cvx`, CDC public-domain material under the conditions of the CDC page "Use of Agency Materials": attribution, a non-endorsement disclaimer, no change of the substantive content, a statement that the material is available free from CDC; all four are in `NOTICE`). The file is `cvx.txt` as CDC publishes it (seven `|`-separated fields per line and no header row, so the manifest names the columns; a byte order mark, CRLF line ends and codes padded with blanks, all kept). `clinosim/codes/cvx.py` reads it: the English name of a CVX code is the Short Description. `clinosim/codes/data/cvx.yaml` lists the codes clinosim uses with clinosim's own Japanese wording and holds no English text; the loader adds the English name when it builds the code system. A code that the CDC file does not list fails a test.

**US Core** (source `us-core`, CC0 per the package's `package.json` and the IG page). The package is `hl7.fhir.us.core-9.0.0.tgz` as the FHIR package registry serves it. `clinosim/codes/us_core_package.py` reads from it (a) the canonical URL of a StructureDefinition from the package's own `.index.json`, and (b) the concept displays of the CodeSystems `us-core-category` and `us-core-documentreference-category`. `fhir-profiles-us-core.yaml` names each profile by its id (for example `us-core-patient`); `codes.data_table("fhir-profiles-us-core")` returns the table with the addresses filled in, so callers are unchanged. The two category registries list codes with empty entries. clinosim's own mapping (a resource type to a profile id, a LOINC code to a vital-sign variant) stays clinosim data. A FHIR extension address that a builder writes in code (for example `us-core-race`) stays a literal, and a test checks that every US Core address written anywhere in `clinosim/` is one the package defines.

Updating either file follows section 5. For CVX the comparison lists the codes of `cvx.yaml` whose Short Description changed or that the file marks `Inactive` since the last release.

## 9. HL7 Terminology (THO)

Source `hl7-terminology` (HL7 International, CC0 for the content HL7 developed: the THO licence page excludes third-party intellectual property). The package `hl7.terminology.r4` is **not** bundled, because it also holds resources of other owners (for example the NUCC provider taxonomy, ADA codes, and DICOM and ISO excerpts) that the licence does not cover. Instead, each CodeSystem clinosim uses is bundled as its own file, exactly as the THO website serves it (`https://terminology.hl7.org/<version>/CodeSystem-<id>.json`, `format: json`). These are the website's files, not members of the package: the two differ in formatting. The manifest says so, and gives each file's address and SHA-256.

A CodeSystem is added only after its own `copyright` element is read: it must name HL7 and THO under CC0 (a test checks every bundled file). `clinosim/codes/tho.py` reads the files: `tho.display(codesystem_id, code)` is the English display of a code (`KeyError` when HL7 does not list it, so a misspelt code never gets a made-up display) and `tho.displays(codesystem_id)` gives every code. The registries `clinosim/codes/data/hl7-*.yaml` list the codes clinosim uses and clinosim's own Japanese wording and hold no `en` text; the loader adds HL7's display when it builds the code system, so callers are unchanged. A code that a registry lists and HL7 does not fails a test. A builder that writes a Coding of an HL7 system reads the display with `tho.display`; it never writes the text itself. Where HL7's text differs from an earlier clinosim copy (for example `v3-ActReason` `PATOBJ` is "patient objection" in lower case), HL7's text is used. clinosim's own Japanese wording and its mapping from its own keys to codes stay clinosim data.

Out of scope: CodeSystems that only the FHIR core specification defines (`http://hl7.org/fhir/...`, and a few under `terminology.hl7.org` such as `medication-admin-category`) are not part of the THO package and are not read here. Updating follows section 5, with the copyright check above for every file.
