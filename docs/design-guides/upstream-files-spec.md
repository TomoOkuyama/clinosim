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
| `retrieval_date` | the date the file was taken from there |
| `format` | `tsv`, `csv` or `psv` (a plain table, tab-, comma- or `\|`-separated), `json` (one JSON resource, for example a FHIR CodeSystem the owner publishes as its own file; `members` stays empty), `document` (a text that ships beside the data, such as the owner's licence: the hash is pinned and it is never parsed), `zip-member` (an archive), `fhir-package` (a `.tgz` FHIR package) or `xlsx` (an Excel workbook; standard library only); a `fixed-width` text is read as a member only |
| `key` | for `tsv` / `csv` / `psv`: the header of the column that identifies a row (blanks around a value are not part of the key) |
| `text_column` | the column that holds the text of a row when a caller reads one name per key (``xlsx`` `icd10-mhlw-ja`: the Japanese name); optional |
| `sheet`, `header_row` | for `xlsx`: the name of the worksheet that is read and the row (counted from 1, default 1) that names the columns; `key` names the key column, and a row is `{column name: cell text}`. A cell is the text the workbook stores (a number is its stored text); the phonetic guide (furigana) a Japanese workbook adds to a cell is not part of the text; a key that occurs again replaces the earlier row, as in a delimited file |
| `columns` | for `tsv` / `csv` / `psv` (file or member) the owner published without a header row: the names of the columns, in order |
| `encoding` | for `tsv` / `csv` / `psv` (file): how the owner encoded the text: `utf-8-sig` (the default) or `cp932` (Shift-JIS, as Japanese publishers often use). The bytes on disk are never re-encoded; the loader decodes them |
| `positions`, `width` | for a `csv` / `tsv` / `psv` member the owner published without a header row and with many columns: `positions` maps the name of each column that is kept to its 0-based place, `key` is one of them, and `width` is the number of fields every row must have (a row of another width is an error, so a layout that changed is noticed; a blank line is skipped). The other columns are not read |
| `encoding` (member) | the same as for a file: a member of a Shift-JIS archive says `cp932` |
| `members` | for `zip-member` / `fhir-package`: the members that are read, each with `name`, `format` (`tsv`, `csv`, `psv`, `fixed-width`, `json`) and, for a table, `key` (and `columns`, or `fields` for `fixed-width`) |
| `fields` | for a `fixed-width` member (no header row, no separator): one entry per column with `name`, `start` and `end`, the character positions on each line counted from 1, both ends inclusive, as the owner's layout document gives them; an `end` left out runs to the end of the line. Blanks the owner adds to align a column are not part of a value or of the key |

A source whose files ship with clinosim has `handling: bundled-upstream` and `distribution: bundled`; the files are in `clinosim/codes/upstream/`. A source that is also a package the FHIR validator needs in the terminology cache (`us-core`) keeps `handling: fetched-package` and its `packages` pin, and lists the same bytes under `upstream_files`; both carry the same SHA-256 (a test checks it). A fetch-required source lists the same fields; its files are read from `<terminology cache>/<source id>#<edition>/`. A fetch-required source of `handling: fetched-file` (the MHLW table, section 11) is also the list of what `clinosim terminology fetch` downloads: each file from its `url`, kept only if its SHA-256 is the pinned one ([`fetched-terminology-spec.md`](fetched-terminology-spec.md) section 4a). The source's `license`, `attribution` and `edition` stay where [`terminology-sources-spec.md`](terminology-sources-spec.md) puts them, and the notices ([`NOTICE`, `THIRD_PARTY_TERMINOLOGIES.md`, `clinosim/codes/third_party_notices.yaml`](../../THIRD_PARTY_TERMINOLOGIES.md)) carry the owner's copyright notice and licence.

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
| `read_file(source_id, path, edition=None, *, member=None)` | Parse the file at `path` as the manifest describes the source, without the cache or the hash check: how `fetch` and `import` check a rolling file before keeping it (section 13). |
| `release(source_id, member=None, *, file=None)` | Drop the cached parse of a file or member that a caller has already reduced to what it needs (the HL7 CodeSystems are released after their codes and displays are read). |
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

How a maintainer learns of a new release: the weekly workflow `.github/workflows/terminology-update-watch.yml` runs `clinosim terminology update --check --json` and opens one issue per source and newer edition (label `terminology-update`, title `chore(terminology): <source id> <edition> is available`). A source whose owner publishes no machine-readable listing (`update_check.kind: none`) declares `update_check.expected_months` in the manifest, and the workflow opens one "check by hand" reminder per source in each of those months (SNOMED CT GPS: January and July; Cabinet Office holidays: February; CDC CVX: quarterly, because CDC documents no schedule; LOINC: February and August, because the download needs a LOINC account). A failed check (`unknown`) is only written to the job summary. The workflow never closes or edits an issue it did not create; the maintainer closes the issue with the decision (move or stay). The decisions of the workflow are in `clinosim/codes/update_watch.py` (`tests/unit/codes/test_update_watch_4961.py`).

1. Replace the file in `clinosim/codes/upstream/` with the new release, byte for byte (the file name changes when the owner's does; remove the old file).
2. In the manifest: the new `file`, `sha256`, `retrieval_date` and the source's `edition`. Update the release in the notices and in `THIRD_PARTY_TERMINOLOGIES.md` / `.ja.md`.
3. Re-run the display comparison: list the codes clinosim uses whose text changed against the previous release, and decide each (a changed display is output change, so regenerate the goldens that show it and say so in the PR).
4. Run the guard tests. A file whose hash differs from the manifest, or an upstream file the manifest does not list, fails them.

Release versioning of an update (the policy is [Versioning & releases](../getting-started/versioning.md)): an update that changes only displays or notices (FHIR output only) is a PATCH; an update that changes CIF values (for example a code the owner retired that clinosim must remap, so generated records differ) is a MINOR. The pull request's Changelog states the old and new edition, and the release notes list the editions that changed.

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
- `tests/unit/codes/test_icd10cm_unmodified_4951.py` keeps the CDC ICD-10-CM text out of clinosim's own files and checks every registered code against the bundled file (section 10).
- `tests/unit/codes/test_loinc_unmodified_4951.py` pins the SHA-256 of the three LOINC release files and the licence text, checks every registered LOINC code against the files, keeps LOINC names out of clinosim's own registries and allows only those files from LOINC under `clinosim/codes/upstream/` (section 12).
- `tests/unit/codes/test_cao_holidays_unmodified_4951.py` checks that the Cabinet Office holiday file is read as published (Shift-JIS), that the Japanese clinic calendar holds no holiday date and follows the file, and that the file is parsed once (section 11).

## 7. SNOMED CT Global Patient Set

Source `snomed-gps`: `SnomedINTL_GPSRelease_PRODUCTION_20260101T120000Z.zip` (CC BY-ND 4.0), read by `clinosim/codes/snomed_gps.py`. The US display of a SNOMED CT code is, in order: the user's own content installed with `clinosim terminology fetch snomed-ct` (source `snomed-ct`, optional), then the GPS US preferred term of an active concept, then none (the coding carries its code only). A concept the GPS does not list (for example the US Edition extension concepts) or lists as inactive gets no display from the GPS, so a retired concept's term is never shown as current. Only the concepts in `clinosim/codes/data/snomed-ct.yaml` are kept in memory.

## 8. CDC CVX and the US Core package

**CVX** (source `cvx`, CDC public-domain material under the conditions of the CDC page "Use of Agency Materials": attribution, a non-endorsement disclaimer, no change of the substantive content, a statement that the material is available free from CDC; all four are in `NOTICE`). The file is `cvx.txt` as CDC publishes it (seven `|`-separated fields per line and no header row, so the manifest names the columns; a byte order mark, CRLF line ends and codes padded with blanks, all kept). `clinosim/codes/cvx.py` reads it: the English name of a CVX code is the Short Description. `clinosim/codes/data/cvx.yaml` lists the codes clinosim uses with clinosim's own Japanese wording and holds no English text; the loader adds the English name when it builds the code system. A code that the CDC file does not list fails a test.

**US Core** (source `us-core`, CC0 per the package's `package.json` and the IG page). The package is `hl7.fhir.us.core-9.0.0.tgz` as the FHIR package registry serves it. `clinosim/codes/us_core_package.py` reads from it (a) the canonical URL of a StructureDefinition from the package's own `.index.json`, and (b) the concept displays of the CodeSystems `us-core-category` and `us-core-documentreference-category`. `fhir-profiles-us-core.yaml` names each profile by its id (for example `us-core-patient`); `codes.data_table("fhir-profiles-us-core")` returns the table with the addresses filled in, so callers are unchanged. The two category registries list codes with empty entries. clinosim's own mapping (a resource type to a profile id, a LOINC code to a vital-sign variant) stays clinosim data. A FHIR extension address that a builder writes in code (for example `us-core-race`) stays a literal, and a test checks that every US Core address written anywhere in `clinosim/` is one the package defines.

Updating either file follows section 5. For CVX the comparison lists the codes of `cvx.yaml` whose Short Description changed or that the file marks `Inactive` since the last release.

## 9. HL7 Terminology (THO)

Source `hl7-terminology` (HL7 International, CC0 for the content HL7 developed: the THO licence page excludes third-party intellectual property). The package `hl7.terminology.r4` is **not** bundled, because it also holds resources of other owners (for example the NUCC provider taxonomy, ADA codes, and DICOM and ISO excerpts) that the licence does not cover. Instead, each CodeSystem clinosim uses is bundled as its own file, exactly as the THO website serves it (`https://terminology.hl7.org/<version>/CodeSystem-<id>.json`, `format: json`). These are the website's files, not members of the package: the two differ in formatting. The manifest says so, and gives each file's address and SHA-256.

A CodeSystem is added only after its own `copyright` element is read: it must name HL7 and THO under CC0 (a test checks every bundled file). `clinosim/codes/tho.py` reads the files: `tho.display(codesystem_id, code)` is the English display of a code (`KeyError` when HL7 does not list it, so a misspelt code never gets a made-up display) and `tho.displays(codesystem_id)` gives every code. The registries `clinosim/codes/data/hl7-*.yaml` list the codes clinosim uses and clinosim's own Japanese wording and hold no `en` text; the loader adds HL7's display when it builds the code system, so callers are unchanged. A code that a registry lists and HL7 does not fails a test. A builder that writes a Coding of an HL7 system reads the display with `tho.display`; it never writes the text itself. Where HL7's text differs from an earlier clinosim copy (for example `v3-ActReason` `PATOBJ` is "patient objection" in lower case), HL7's text is used. clinosim's own Japanese wording and its mapping from its own keys to codes stay clinosim data.

Out of scope: CodeSystems that only the FHIR core specification defines (`http://hl7.org/fhir/...`, and a few under `terminology.hl7.org` such as `medication-admin-category`) are not part of the THO package and are not read here. Updating follows section 5, with the copyright check above for every file.

## 10. CDC ICD-10-CM

Source `icd10cm` (CDC / NCHS, a US Government publication; bundled under the conditions of the CDC page "Use of Agency Materials": attribution, a non-endorsement disclaimer, no change of the substantive content, a statement that the material is available free from CDC; all four are in `NOTICE`). The file is the release zip `icd10cm-code-descriptions-2027.zip` exactly as CDC publishes it on its FTP site; it is read, not extracted. The member read is `icd10cm-code-descriptions-2027/icd10cm-order-2027.txt`, a `fixed-width` text (order number 1-5, code 7-13, valid-for-claims flag 15, short description 17-76, long description 78 to the end of the line, as the layout document `icd10OrderFiles.pdf` in the zip says). The order member is read, not the codes member, because only the order member also lists the header codes (`E11`, `A41`: categories that are not valid for claims) that clinosim registers and outputs. CDC writes a code without its dot (`E119`); `clinosim/codes/icd10cm.py` converts the code clinosim writes (`E11.9`) and returns the long description as the English name; `icd10cm.is_valid_code` gives the flag. `clinosim/codes/data/icd-10-cm.yaml` lists the codes clinosim uses with clinosim's own Japanese wording of the codes that exist only in ICD-10-CM and holds no CDC text; the loader adds the English name when it builds the code system, and only the rows of the registered codes are held in memory. A registered code that the file does not list fails the test, and the registry holds no English text.

Rights: the zip is bundled as a US Government publication under CDC's conditions. ICD-10-CM is the US clinical modification of WHO's ICD-10, and no official statement on WHO rights in ICD-10-CM text was found (checked 2026-12-16: the CDC page, the ICD-10-CM Preface, the CMS page and the CDC FTP directory; the NCHS pages answered "Access Denied"). This is an open item recorded in `NOTICE`, `THIRD_PARTY_TERMINOLOGIES.md` and the manifest. Updating follows section 5; the comparison lists the registered codes whose long description changed or that the new file no longer lists. The update check reads the year folders of the CDC FTP directory.

## 11. Cabinet Office national holidays and the unmodified-bundling rule for Japanese government files

Source `cao-national-holidays` (内閣府, Cabinet Office). The file is `syukujitsu.csv` exactly as the Office publishes it at `https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv` (a header row, then date and holiday name; Shift-JIS, so the manifest says `encoding: cp932`; CRLF line ends; 1955 to 2027). The Office's site rule (`https://www.cao.go.jp/notice/rule.html`) puts its contents under the Public Data License 1.0 (PDL1.0) unless a rights notice says otherwise; the holiday page has none and is not in the rule's list of contents with another rule. PDL1.0 asks for a source line (出典), and for a statement that the content was edited, and by whom, when it is; the file is bundled unmodified, so `NOTICE` carries the source line only. `clinosim/locale/clinic_calendar.py` reads the file through `clinosim/codes/upstream.py` (one parse per process, `_published_holidays`); `clinosim/locale/jp/clinic_calendar.yaml` names the source with `holidays_source` and holds clinosim's own rules only (closed weekday, the year-end break). A year the file does not list closes on Sundays and the year-end break only. Updating follows section 5; the comparison lists the dates that changed for a year already used.

How Japanese government material is handled (Public Data License 1.0, and the government standard terms 2.0 that it is compatible with):

1. A published machine-readable file (CSV, TXT, XLSX) whose rows clinosim would copy is bundled unmodified and read, when the page that publishes it applies PDL1.0 and names no third party for that content. The bundled file needs the source line only.
2. A value clinosim transcribed or computed from a report or a PDF (a rate, a share, a table of qx values, a dose) stays clinosim data. PDL1.0 then needs the source line, and, because clinosim edited it, a statement that clinosim processed it: the statement is in `NOTICE` (the entry headed 厚生労働省・e-Stat の統計) and `THIRD_PARTY_TERMINOLOGIES.md` / `.ja.md`; the file header names the survey.
3. The MHLW's Japanese ICD-10 names (source `icd10-mhlw-ja`, the Excel file `kihon2013.xlsx`) are not bundled, and clinosim keeps no extract of them (Issue #4930): the table is the Japanese version of the WHO classification, and the pages read do not say whether WHO's rights are covered by the ministry's terms of use. The source is `fetched-file` and fetch-required for `jp`: `clinosim terminology fetch --country jp` downloads the file from the ministry's site (no permission is asked: the owner requires none to download), `clinosim/codes/upstream.py` reads sheet `基本分類表データ` (header row 1, key column `コード`, name column `コード名`) from the terminology cache, and `clinosim/codes/data/icd-10.yaml` holds the codes only. The ministry's page states that this ICD-10 based table is scheduled to be abolished on 令和8年12月31日 and that the ICD-11 based classification takes effect on 令和9年1月1日; the file stays at its address until a later edition is chosen.
4. A file whose page applies PDL1.0 but whose list page was not read is not bundled as the owner's file until the page is read. The drug-price list (source `yj-mhlw-price-list`) was such a file; its four workbooks (`tp2026*.xlsx`) are now bundled unmodified, read by `upstream.py` (`format: xlsx`) with the list page and the terms of use read (Issue #4928). Product names are manufacturers' trademarks, which does not prevent their being printed as the list prints them.
5. The 医科診療行為マスター (source `ssk-medical-procedures`, `s_ALL<YYYYMMDD>.zip` of the 医療情報基盤・診療報酬審査支払機構) is not bundled and clinosim keeps no extract of it (Issue #4929): the owner's site says 「本ホームページ上の文書・画像等の無断使用・転載を禁止します。」 and no licence that allows redistribution was found. It is `fetched-file`, fetch-required for `jp`, and a rolling file (section 13) because the owner keeps only its newest edition. `clinosim/codes/data/k-codes.yaml` holds the fee codes, clinosim's English wording and, in `master_names`, the master row (its 診療行為コード) that names each code; `clinosim/codes/ssk.py` reads the name from that row.

## 12. LOINC (Regenstrief Institute)

Source `loinc`. Three files of the LOINC 2.83 release are bundled exactly as Regenstrief publishes them, with the licence text of the release beside them: `LoincTableCore.csv` (member `LoincTableCore/LoincTableCore.csv` of `Loinc_2.83.zip`; the "LOINC Table Core", a Group 1 Artifact of the licence), `AnswerList.csv` (member `AccessoryFiles/AnswerFile/AnswerList.csv`; the "LOINC Answer File", a Group 3 Artifact), `Part.csv` (member `AccessoryFiles/PartFile/Part.csv`; the "LOINC Part File", a Group 3 Artifact) and `LoincLicense_5.8.txt` (a member of the zip root; format `document`, hash pinned, never parsed). The three tables are `csv` files with a header row and every field quoted (RFC 4180, so the `csv` format reads quoted fields; a `tsv` or `psv` file is still read as is).

Only these files are shipped, not the whole release zip. The zip is 92.8 MB, which would take the wheel past the 100 MB file limit of PyPI and add that size to the repository history of every release. The licence defines the Table Core, the Answer File and the Part File as separate artifacts, says that the contents of their fields shall not be changed (section 2) and that every copy includes the licence and the version number (section 9); so each file is a byte-identical member of the release and none is edited, extracted into another file or re-encoded. The manifest records for each file the release zip name and its SHA-256, the member path, the file's own SHA-256 and the date. The release is downloaded from https://loinc.org/downloads/ after a free sign-in to a LOINC account, so the update check cannot read a listing: `update_check.kind: none` with `expected_months` (February and August, the release months LOINC names; LOINC says it moves to monthly releases in 2027, and the reminder stays at twice a year) makes the update watch open a "check by hand" reminder.

What is read: the English name of a code is the `LONG_COMMON_NAME` of the Table Core for a test or observation code, the `DisplayText` of the Answer File for an answer code (`LA...`) and the `PartName` of the Part File for a part code (`LP...`); `loinc_external_copyright()` is the `EXTERNAL_COPYRIGHT_NOTICE` column of the Table Core for the registered codes (the notices go in `NOTICE`). One `AnswerStringId` appears on a row for every answer list it belongs to; all its rows carry the same `DisplayText`, which the guard test checks. The one part code whose emitted name has always been the `PartDisplayName` ("Radiology", where `PartName` is `RAD`) is listed under `part_display_name_codes` in `loinc.yaml`. `clinosim/codes/data/loinc.yaml` lists the codes clinosim uses and holds no LOINC text, English or other; `clinosim/codes/loinc.py` (`english_names`) gives the loader the names of the registered codes, and only their rows are kept in memory (the Table Core has 112,405 rows). Updating follows section 5: copy the three files and the licence text out of the new release zip unchanged, remove the old ones, set the manifest and run `tests/unit/codes/test_loinc_unmodified_4951.py`; a code that the new release no longer lists, or whose name changed, is a decision recorded in the pull request.

Licence: the "LOINC Copyright Notice and License" (the file `LoincLicense_5.8.txt`) grants use, copy and distribution for any purpose without fees, subject to its terms; the notice of its section 10 and the third-party notices of the codes that carry one are in `NOTICE`. The Answer File and the Part File contain content of third parties that the licence lists under "Required Attributions for Third-Party Content" (SNOMED CT, the US Edition of SNOMED CT, RadLex and others); clinosim reads only the display names of the registered codes from them and writes no copy.

## 13. A rolling owner file (Issue #4929)

Some owners keep only their newest edition at a stable page and replace the file, with a new name and new bytes, at every update (the 医科診療行為マスター, `s_ALL<YYYYMMDD>.zip`, is replaced monthly and the previous full file then answers 404). A SHA-256 pinned in the manifest would break within a month, so such a source is marked `rolling` and the hash is not what makes it trustworthy.

- **When it applies.** Only when the owner removes old editions and its terms do not let clinosim keep a copy to pin (a fetch-required source, `handling: fetched-file`). A file that stays at its address, or whose old editions stay, is pinned by hash as before.
- **Manifest.** `rolling` gives `page_url` (the owner's page), `link_pattern` (a regular expression with one group: the edition, `YYYYMMDD`), `known_edition` and `verifier` (`module:function`). The source's one `upstream_files` entry describes `known_edition`: its file and member names carry that date, other editions are those names with the date replaced, and its `sha256` is information (the edition clinosim was last checked with), never a requirement.
- **What is verified instead of the hash.** `fetch` reads the page, takes the single link that matches `link_pattern` (none, or links of more than one address, is an error), downloads it and runs the verifier (`clinosim.codes.ssk.check_master` for the procedure master): the file is a zip archive with exactly one `s_ALL<edition>.csv` whose date is the one in the file name, the text decodes as Shift-JIS, every row has the 150 fields of the layout in the manifest, and every code clinosim uses (`master_names` in `k-codes.yaml`) resolves to a row of that code with a name. A file that fails is not stored.
- **Where it is kept and which edition is read.** Unmodified in `<cache>/<source id>#<YYYYMMDD>/<file>`, with a marker `.clinosim-file.json` (page, address, SHA-256, date). Several editions can be cached; the newest is the one read. An edition already in the cache is used without reading the page, so a run, or CI, does not depend on the owner's site; `fetch --update` reads the page and downloads its edition when the cache lacks it. If the page cannot be read or has no single matching link, `fetch` fails with guidance (English and Japanese) naming the page and the manual route `clinosim terminology import <source id> PATH`, which installs a file the user downloaded (its name carries the edition) after the same check.
- **How the edition is recorded.** The `THIRD_PARTY_NOTICES.txt` of an output states the edition read (its date and SHA-256 and where the file came from), so a run shows which master its names came from.
- **Reading.** `upstream.table` finds the newest edition in the cache and does not check a pinned hash (the check ran when the file was fetched or imported); `upstream.read_file` parses a file as the manifest describes it for that check.
