# Third-party terminologies bundled with clinosim

[日本語](THIRD_PARTY_TERMINOLOGIES.ja.md)

clinosim is MIT-licensed (see [`LICENSE`](LICENSE)). The repository also ships codes and code-system text taken from third-party terminologies. This file lists, for each of them, what is bundled, where it came from and which license page the owner publishes. It records facts only; it contains no legal conclusion and does not say what a user may or may not do with the data. Licensing decisions belong to the maintainer (see [Open questions for the maintainer](#5-open-questions-for-the-maintainer)).

- **As of:** 2026-11-28. The facts come from the files' own `metadata` blocks and header comments, [`clinosim/codes/authoritative/README.md`](clinosim/codes/authoritative/README.md) and counts made on the files; the license pages in section 4 were opened on 2026-11-28.
- **"License not confirmed"** means that the owner's license page could not be read, or that the page read names no license for this content. It is not a statement that no license applies.
- **What is distributed:** the sdist includes `clinosim/**/*.yaml` and `clinosim/**/*.json` (`[tool.hatch.build.targets.sdist]` in [`pyproject.toml`](pyproject.toml)), so every file below is in it. The wheel target packages `clinosim` (`packages = ["clinosim"]`), and the comment on the sdist section states that the wheel ships the YAML data without a hint; the wheel contents were not built and listed for this file. Since Issue #4027 the sdist also includes `NOTICE` and this file (en / ja), and a built wheel carries `NOTICE` and `LICENSE` in `clinosim-<version>.dist-info/licenses/` (checked by building).
- **Not bundled:** the JP Core, JP-CLINS, JP-eCheckup and jpfhir-terminology FHIR packages (JAMI) and, through the last, the JLAC10 names. They are fetch-required for Japan: generation for Japan (`simulate`, `narrate` and the other commands that write codes) stops with guidance until `clinosim terminology fetch --country jp` has installed them ([specification](docs/design-guides/fetched-terminology-spec.md)).

## For users of clinosim and its output

The generated data (CIF, FHIR, narrative documents, the dataset presets attached to a release) and the package contain the third-party codes and code-system text listed below: for example LOINC, RxNorm, ICD-10-CM and CPT in US output (SNOMED CT is in US output only, Japanese output carries no SNOMED CT coding, and clinosim does not bundle any SNOMED CT text: US users install it under their own licence), and WHO ICD-10, JLAC10, YJ / MEDIS master names and Japanese procedure codes in JP output. The MIT License covers clinosim's own code and data only; the terminology content belongs to its owners (see [`NOTICE`](NOTICE) and section 4 for each owner's page). If you use, redistribute or build products from clinosim or its output, it is your responsibility to check and hold any license the owners require for your use (for example, SNOMED CT use outside a Member country, or commercial use of CPT). This section states no legal conclusion.

## 1. Snapshots in `clinosim/codes/authoritative/`

These JSON files are verification references: unit tests compare the curated displays of `clinosim/codes/data/` with them, and `yj_medis_hot_used.json` is also read at run time by `clinosim/codes/yj.py`. "Entries" is the number of concepts in the file (`len(concept)`, or the number of keys of `codes`).

| File | Source as recorded in the file | Edition / version as recorded | Obtained (date, from) | What is copied | Entries |
|---|---|---|---|---|---|
| `icd10cm_2027_cms.json` | CMS ICD-10-CM code descriptions in tabular order | FY2027 (`icd10cm_order_2027.txt`) | 2026-11-10, `https://www.cms.gov/files/zip/2027-code-descriptions-tabular-order.zip`; later additions from the same file | code, CMS long description, billable flag | 617 |
| `icd10_who_tx.json` | WHO ICD-10 as packaged in `fhir.tx.support.r4 0.37.0` (`CodeSystem-icd-10.json`, content `complete`) | package 0.37.0; later additions "ICD-10-EN 2019-covid-expanded" on tx.fhir.org | 2026-07-19, `https://github.com/iryohjoho/fhir-jp-validator` `tx-server-build/`; additions by tx.fhir.org `$lookup` from 2026-11-16 to 2026-12-12 | code, display, definition (409), properties such as kind / parent / inclusion (421), designations (4) | 492 |
| `icd10_mhlw_2013_ja.json` | 厚生労働省 疾病、傷害及び死因の統計分類 基本分類表 (ICD-10 2013年版準拠) | 2013 | 2026-11-01, `https://www.mhlw.go.jp/toukei/sippei/xls/kihon2013.xlsx`; additions from the same file to 2026-12-12 | code, official Japanese name | 492 (the source table has 15,296 codes per the metadata) |
| `loinc_2_83_tx.json` | LOINC as served by tx.fhir.org | LOINC 2.83 | 2026-11-10, `https://tx.fhir.org/r4/CodeSystem/$lookup` | code, LONG_COMMON_NAME, SHORTNAME (300), other English designations, status | 427 |
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | not recorded | 2026-12-12 against RxNav data of 2026-12-07, RxNav REST API | RxCUI, status, name, term type | 1,507 |
| `yj_medis_hot_used.json` | MEDIS-DC 医薬品HOTコードマスター (`MEDIS20261031.TXT`); the codes of `yj.yaml` checked against it by `scripts/refresh_authoritative_yj_used.py` (until Issue #4426 the subset recorded edition 2026.8.31, first filtered from `JP_MedicationCodeYJ_CS_full.json`, the complete YJ CodeSystem that the repository shipped until Issue #4026) | 2026.10.31 | 2026-12-02, `https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` | code, and the `ja` name of the code in `yj.yaml` (no other master text) | 383 |
| `yj_medis_hot_20261031.json` | MEDIS-DC 医薬品HOTコードマスター (2026-10-31) and the jpfhir-terminology 2.2606.0 YJ CodeSystem (fragment) | master 2026-10-31; package 2.2606.0 | 2026-11-10 (two codes added 2026-12-02 and 2026-12-08 from the same archive, Issues #4426 and #4655), `https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` | code, product name (販売名), other product names (2) | 379 |
| `yj_mhlw_snapshot.json` | 厚生労働省 薬価基準収載品目リスト及び後発医薬品に関する情報 (令和8年6月12日適用) | applied 2026-06-12 | 2026-10-31 (one code added 2026-12-02 from a new download of the same list, Issue #4426), `https://www.mhlw.go.jp/topics/2026/04/xls/tp20260612-01_05.xlsx` | per YJ code: ingredient name, product name (4 with the list's own code) | 233 |
| `shinryo_koui_ssk_20261013_ja.json` | 社会保険診療報酬支払基金 基本マスター 医科診療行為マスター (`s_ALL20261013.csv`; some rows from `s_ALL20261102.csv`) | 2026-10-13 and 2026-11-02 masters | 2026-11-01 (rows added 2026-11-06, 2026-11-21, 2026-11-23), `https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html` | per code, up to 8 master names | 49 codes, 149 names |

## 2. Curated code files in `clinosim/codes/data/` that copy source text

The table lists the files of `clinosim/codes/data/` whose entries carry codes of a third-party system together with text from that system (display, name). "Version" is `metadata.version` as written in the file; where it differs from the snapshot of section 1, both are shown. How many texts of each file come from the owner, and how many clinosim wrote itself, is not written by hand: section 2.1 gives it, generated from the map `clinosim/codes/display_provenance.yaml`.

| File | System and owner as recorded | Version recorded | What is copied |
| --- | --- | --- | --- |
| `icd-10-cm.yaml` | ICD-10-CM, CMS / NCHS | `FY2027` | `en` = CMS long description; `ja` on CM-only codes is a clinosim translation (file header) |
| `icd-10.yaml` | WHO ICD-10; `ja` from MHLW 基本分類表 | `WHO 2019` | `en` = WHO display; `ja` = MHLW official name, verbatim |
| `loinc.yaml` | LOINC, Regenstrief Institute | `2.83` | `en` = a LOINC display name (LONG_COMMON_NAME unless noted, checked by a test against the snapshot); English only, no `ja` since Issue #4932 |
| `snomed-ct.yaml` | SNOMED CT, SNOMED International | none (identifiers only) | no text: the file lists the concept identifiers clinosim uses; the US display of each comes from the bundled Global Patient Set (`clinosim/codes/upstream/`, unmodified), or from the content the user installs |
| `rxnorm.yaml` | RxNorm, NLM | `RxNav 2026-12-07` (the RxNav data date the snapshot was read against; no RxNorm release is recorded) | `en` = drug name |
| `rxnorm_scd.yaml` | RxNorm SCD via NLM RxNav | fetched 2026-12-12 against RxNav data of 2026-12-07 | RxCUI, strength, unit (no names) |
| `yj_strengths.yaml` | MEDIS-DC 医薬品HOTコードマスター: `MEDIS20260831.TXT` (`https://www2.medis.or.jp/hcode/moto_data/h20260831.zip`), each product confirmed in `MEDIS20261031.TXT` (`https://www2.medis.or.jp/hcode/moto_data/h20261031.zip`) | 2026.8.31 and 2026.10.31 | the 12-character YJ code (個別医薬品コード) of each product and its strength per tablet or capsule, read from 規格単位; the product name (販売名) of each of the 102 codes new to `yj.yaml` is copied into `yj.yaml`, `yj_medis_hot_used.json` and `yj_medis_hot_20261031.json`; no other master text; each product has the same 販売名 and strength in both editions |
| `yj.yaml` | YJ code (MHLW 薬価基準 YJ / MEDIS HOT-YJ master / JP Core) | `2026-10-31` (the names' snapshot and the gate subset's edition) | `ja` = product name (販売名); `en` = English ingredient name |
| `k-codes.yaml` | 診療報酬点数表 (MHLW), checked against the 診療行為マスター | `2026-10-13` | `ja` = master name, or the 区分 name it starts with (file header); `en` = an English rendering (file header) |
| `cpt.yaml` | CPT, American Medical Association | `2024` | English and Japanese labels, which are clinosim's own plain-language names, not AMA descriptors (Issue #4835); a FHIR Coding of CPT carries the code and no `display`. The header says CPT is proprietary and "not machine-verified"; no snapshot |
| `cvx.yaml` | CVX, CDC IIS | `2026-09-10` (the newest "Last Updated" value of the bundled CDC file) | no CDC text: the codes clinosim uses and clinosim's own Japanese wording; the English name of each code is read from the CDC file `cvx.txt`, bundled unmodified (`clinosim/codes/upstream/`) |
| `fhir-profiles-us-core.yaml`, `us-core-category.yaml`, `us-core-documentreference-category.yaml` | US Core Implementation Guide, HL7 International | `9.0.0` | no US Core text: the profile ids and category codes clinosim uses; the address of each profile and the display of each category code are read from the package `hl7.fhir.us.core-9.0.0.tgz`, bundled unmodified (`clinosim/codes/upstream/`) |
| `icd10-medis-disease-keyno.yaml` | ICD-10 to MEDIS disease number pairs written by clinosim; the numbers were cross-checked against the jpfhir-terminology 2.2606.0 CodeSystem `medis-codesystem-diseasekanricodes` | `5.18-fragment-seed` | code pairs only; the disease names are read from the fetched package |
| `hl7-*.yaml` | HL7 Terminology (THO), HL7 International | `7.5.0` | no HL7 text: the codes clinosim uses and, in most files, clinosim's own Japanese wording; the English display of each code is read from HL7's CodeSystem file, bundled unmodified (`clinosim/codes/upstream/CodeSystem-<id>.json`, SHA-256 in `clinosim/codes/sources.yaml`) |
| (none) | JP Core, JP-CLINS, JP-eCheckup and jpfhir-terminology CodeSystems (JAMI) and JLAC10 (JSLM) | n/a | **Not shipped since Issue #4927.** Their codes and displays are read, when data is generated, from the packages the user fetches (`clinosim/codes/fetched_systems.yaml`); the files `jpfhir-*.yaml`, `jp-*.yaml` (except `jp-care-level.yaml`), `mhlw-checkup-*.yaml`, `medication-nocoded.yaml`, `jlac10.yaml` and the snapshots `jfagy_jpfhir_terminology.json`, `yj_tx_fragment.json`, `jlac10_jslm_137.json` are removed, and a guard test keeps them out of the tree and the package |
| `dicom-modality.yaml` | DICOM PS3.3 Table C.7-1 (NEMA) | not recorded | code with an English name; `ja` = "the common JIS / JRS (Japan Radiological Society) katakana forms" (file header) |
| `omb-race.yaml`, `omb-ethnicity.yaml` | CDC race and ethnicity CodeSystem (OID 2.16.840.1.113883.6.238), OMB categories | `2024` | code and English name |
| `bcp-47-language.yaml` | IETF BCP 47 | not recorded | language tags with an English display |
| `cdc-hsloc.yaml` | CDC NHSN Healthcare Service Location (HSLOC) code system | not recorded | one code with its display (read with `$lookup` on tx.fhir.org, 2026-12-12) |
| `ihe-formatcode.yaml` | IHE format code CodeSystem | not recorded | one code with its display (read with `$lookup` on tx.fhir.org, 2026-12-12) |
| `jis-x-0401-prefectures.yaml` | JIS X 0401:2010 都道府県コード | `2010` | prefecture name to 2-digit code |
| `ucum-aliases.yaml` | UCUM | `2.1` | clinosim unit token to UCUM code |
| `hot7.yaml` | MEDIS HOT7 | `2024` | system URI only, no codes (Issue #2347) |

The other files of `clinosim/codes/data/` are written for clinosim (for example `condition-short-name.yaml`, `clinosim-*.yaml`, `jp-care-level.yaml`, `drugs.yaml`, `valuesets.yaml`) or map clinosim keys to codes without source text (`loinc-maps.yaml`, `snomed-maps.yaml`, `procedure-phrase-to-snomed.yaml`, `procedure-snomed-metadata.yaml`, `icd10-condition-bodysite-crosswalk.yaml`, `frequency-tokens.yaml`). `drugs.yaml` (275 drugs) holds RxNorm and YJ codes with English and Japanese drug names and aliases, some of which are brand names.

### 2.1 Display texts by origin (generated)

For every registry file and language, `clinosim/codes/display_provenance.yaml` says whether the display text equals a bundled snapshot (checked by a test), equals a fetched package (checked by the same test when the package is installed), is taken from a named authority of which clinosim holds no copy (not checkable offline), or was written by clinosim; a code that differs from its file's default is named in an exception. The table counts the display texts of the `codes` tables per source and origin. It is generated: `tests/unit/codes/test_display_provenance_4818.py` fails when it differs from the files, and `clinosim terminology provenance` prints it, so the counts cannot drift. `clinosim terminology provenance FILE --code CODE` names the origin of one text.

<!-- BEGIN GENERATED: display-provenance-counts -->
| Source | Where the text comes from | English texts | Japanese texts |
|---|---|---:|---:|
| `bcp47` | named authority, no copy held | 11 | 0 |
| `cdc-hsloc` | named authority, no copy held | 1 | 0 |
| `clinosim` | written by clinosim | 917 | 1,064 |
| `dicom` | named authority, no copy held | 8 | 0 |
| `icd10-mhlw-ja` | equals a bundled snapshot | 0 | 492 |
| `icd10-who` | equals a bundled snapshot | 492 | 0 |
| `icd10cm-cms` | equals a bundled snapshot | 617 | 0 |
| `ihe-formatcode` | named authority, no copy held | 1 | 0 |
| `loinc` | equals a bundled snapshot | 427 | 0 |
| `medis-hot` | equals a bundled snapshot | 0 | 383 |
| `mhlw-care-level` | named authority, no copy held | 0 | 8 |
| `omb-race-ethnicity` | named authority, no copy held | 8 | 0 |
| `rxnorm` | equals a bundled snapshot | 1,464 | 0 |
| `ssk-medical-procedures` | named authority, no copy held | 0 | 3 |
| `ssk-medical-procedures` | equals a bundled snapshot | 0 | 46 |
<!-- END GENERATED: display-provenance-counts -->

## 3. Codes referenced elsewhere

- `clinosim/locale/<country>/code_mapping_*.yaml` map clinosim-internal names to ICD-10 / ICD-10-CM, LOINC, JLAC10, RxNorm, K codes and discharge-disposition codes. They hold codes only; their displays are resolved from `clinosim/codes/data/`. Comments in `clinosim/locale/jp/checkup_report_items.yaml` quote five MHLW health-checkup item names.
- Module `reference_data/` files refer to SNOMED CT, LOINC, ICD-10, RxNorm, CVX and K codes by value with clinosim-written labels. One file carries LOINC display text next to the codes: `clinosim/modules/observation/reference_data/lab_panels.yaml` (8 panel codes with an English `display`, 6 of which equal a LOINC 2.83 designation in `loinc_2_83_tx.json`).
- No other JSON file under `clinosim/`, and no FHIR CodeSystem resource in `tests/`, is tracked in git.

## 4. License pages published by the owners

Each row gives the page that was opened on 2026-11-28 and what it shows. Quotes are verbatim. A row says "license not confirmed" when the page could not be read or names no license for this content.

| Terminology | Owner | Page read (title — URL) | License as published |
|---|---|---|---|
| ICD-10-CM | CMS / NCHS | "ICD-10 \| CMS" — https://www.cms.gov/medicare/coding-billing/icd-10-codes ; https://www.cdc.gov/nchs/icd/icd-10-cm/index.html (read 2026-12-15) | Neither page has a copyright, licence or terms statement for the files. Only the CDC statement on agency materials (see CVX) was read. **Licence not confirmed.** |
| ICD-10 (WHO) | World Health Organization | "International Statistical Classification of Diseases and Related Health Problems (ICD)" — https://www.who.int/standards/classifications/classification-of-diseases ; "Copyright, Licensing and Permissions" — https://www.who.int/about/policies/publishing/copyright ; "User Guide" — https://icd.who.int/browse10/Help/en | The ICD page names a license for ICD-11 only ("ICD-11 is distributed under Creative Commons Attribution-NoDerivs 3.0 IGO license."). The copyright page has a section "Licensing of WHO Classifications" that refers to ICD-11. No license statement for ICD-10 was found. **License not confirmed.** |
| ICD-10 Japanese names, drug-price list | 厚生労働省 (MHLW) | 「利用規約・リンク・著作権等｜厚生労働省」 — https://www.mhlw.go.jp/chosakuken/index.html | 「公共データ利用規約（第1.0版）」（PDL1.0）, applied "権利表記の記載がない限り" (unless a rights notice says otherwise). Whether the two Excel files carry their own rights notice was not checked. |
| LOINC | Regenstrief Institute | https://loinc.org/license/ and https://loinc.org/kb/license/ | "LOINC Copyright Notice and License", read 2026-12-15: free use, copy and distribution for any purpose, conditional on the fixed notice, a LOINC display name next to each code, the EXTERNAL_COPYRIGHT_NOTICE of codes with third-party content, and notice to Regenstrief before any translation. The notice and the 22 third-party notices are in [`NOTICE`](NOTICE). |
| SNOMED CT | SNOMED International | "Get SNOMED CT \| SNOMED International" — https://www.snomed.org/get-snomed; the "SNOMED CT Affiliate License Agreement" (version updated April 2023), read on 2026-12-15 | The page names the "Affiliate License Agreement" and states "SNOMED International does not charge for Affiliate Licensing or for use of SNOMED CT in Member countries." The agreement's notice (8.3.1) and edition clause (8.3.2) are quoted in [`NOTICE`](NOTICE); they apply to a user's own SNOMED CT content, which is optional. |
| SNOMED CT Global Patient Set | SNOMED International | the Readme.txt of the GPS package (copyright notice and licence); https://www.snomed.org/gps; https://creativecommons.org/licenses/by-nd/4.0/ | Creator: SNOMED International. Release 20260101, included unmodified (`SnomedINTL_GPSRelease_PRODUCTION_20260101T120000Z.zip`, SHA-256 `f49909beb10ce0c9897863237730cfc5362d1a8a519d3f69e59121305facec75`). Licence: CC BY-ND 4.0. The pages state that the GPS needs neither Membership nor an Affiliate License to exchange and store identifiers with their terms and to display terms. Bundled; clinosim reads only the identifier, active flag, names and US preferred term. |
| RxNorm, RxNav | U.S. National Library of Medicine | "RxNorm Terms of Service" — https://www.nlm.nih.gov/research/umls/rxnorm/docs/termsofservice.html ; "RxNav Terms of Service" — https://lhncbc.nlm.nih.gov/RxNav/TermsofService.html (read 2026-12-15) | NLM requests a statement, and asks republishers to keep the data current or to say clearly that it is not; the RxNav page gives the attribution line "This product uses publicly available data from the U.S. National Library of Medicine (NLM),". The words are in [`NOTICE`](NOTICE). |
| CPT | American Medical Association | https://www.ama-assn.org/practice-management/cpt/cpt-licensing | HTTP 403. **License not confirmed.** |
| CVX | CDC | "IIS: Current HL7 Standard Code Set" — https://www2a.cdc.gov/vaccines/IIS/IISStandards/vaccines.asp?rpt=cvx ; "Use of Agency Materials" — https://www.cdc.gov/other/agencymaterials.html (read 2026-12-16) | The CVX page has no terms text. The agency page says the material "is not subject to copyright, is in the public domain, and may be freely used or reproduced" on four requirements: attribution to the agency ("Source: CDC"), a disclaimer that the use does not imply endorsement by CDC, ATSDR, HHS or the United States Government, no change of the substantive content, and a statement that the material is otherwise available on the agency website for no charge. The file `cvx.txt` is bundled unmodified (SHA-256 `efd2a6770f0f648ce76e10ac2889602b2ea8fa8ca4b63deb33ca883e7d0d7413`, retrieved 2026-12-16 from https://www2.cdc.gov/vaccines/iis/iisstandards/downloads/cvx.txt); [`NOTICE`](NOTICE) carries the source line, the disclaimer and the statement. |
| YJ codes and names (医薬品HOTコードマスター), 標準病名マスター | MEDIS-DC (一般財団法人医療情報システム開発センター) | 「医薬品HOTコードマスター」 — https://www2.medis.or.jp/hcode/ ; 「MEDIS 標準マスター総合サイト」 — https://www.medis.or.jp/4_hyojyun/medis-master/riyou/index.html ; 「ICD10対応標準病名マスター　トップページ」 — https://www2.medis.or.jp/stdcd/byomei/ | The HOT page states no terms. The standard-master page, under 【標準マスターの使用について】, states 「どなたでも自由にダウンロードして使用できます。」, 「ただし、医療機関以外での使用若しくは配布目的で利用する場合は、「使用許諾申請書（pdf; 97KB）」を提出し、許可を得る必要があります。」 and 「使用許諾を必要とするマスター種は次の通りです。」 followed by a list that begins 「医薬品HOTコードマスター、病名マスター」, and 「ダウンロードしたマスターを改変し配布する場合は、MEDIS-DCの標準マスターを利用したことを必ず明記してください。」 No license name is given. |
| 医科診療行為マスター | 社会保険診療報酬支払基金 (now 医療情報基盤・診療報酬審査支払機構) | https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html redirects to 「医科診療行為マスター｜医療情報基盤・診療報酬審査支払機構」 — https://www.hpdx.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html | No terms for the master files on the page; the site-wide terms page (`/riyo.html`) was not read. **License not confirmed.** |
| JLAC10 | 日本臨床検査医学会 (JSLM) | 「検査項目コード委員会」 — https://www.jslm.org/committees/code/ | 「JLAC10コードについては、従来どおりJLAC10コード表およびJLAC10適用細則に基づき、各利用主体における運用に応じてご利用ください。」 No license is named. **License not confirmed.** |
| JP Core, JP-CLINS, JP-eCheckup, jpfhir-terminology (incl. JFAGY) | 日本医療情報学会 (JAMI) FHIR 日本実装検討 WG | "HL7 FHIR Jp Core Implementation Guide(Jp Core実装ガイド)" — https://jpfhir.jp/fhir/core/ | "IG © 2022+ FHIR Japanese implementation research working group in Japan Association of Medical Informatics (JAMI)." No license is named on that page. **License not confirmed.** The package facts read on 2026-12-12 are in [section 4.1](#41-jami-fhir-packages-as-read-on-2026-12-12). |
| US Core Implementation Guide 9.0.0 | HL7 International | the `package.json` of the package ("license" : "CC0-1.0"); https://hl7.org/fhir/us/core/STU9/ (the footer: "IG © 2026+ HL7 International / Cross-Group Projects" with a CC0 badge that links to the FHIR licence page); https://hl7.org/fhir/R4/license.html ("This document is licensed under Creative Commons "No Rights Reserved" ( CC0 )."); read 2026-12-16 | CC0 1.0. The package `hl7.fhir.us.core-9.0.0.tgz` is bundled unmodified (SHA-256 `d7b54d2ec2a48cea94ffea5d939ad67a681f80b94d69594a08cebac36da9e059`, from https://packages.fhir.org/hl7.fhir.us.core/9.0.0, retrieved 2026-12-16). The licence page asks that nobody claim HL7 or its members endorse a derived work and keeps the HL7 and FHIR trademarks; [`NOTICE`](NOTICE) carries the notice. |
| HL7 Terminology (THO) 7.5.0 | HL7 International | https://terminology.hl7.org/7.5.0/en/license.html ; https://hl7.org/fhir/R4/license.html (read 2026-12-16); the `package.json` of `hl7.terminology.r4` ("license" : "CC0-1.0") | "Copyright © 1989+ HL7. This content is made widely and freely available for unrestricted use, and at no cost, in accordance with the Creative Commons Zero ( CC0 ) designation." "You can redistribute the HL7 Terminology." The page covers only what HL7 developed: "Acceptance of these License Terms does not grant any rights with respect to Third Party IP". The package also holds resources of other owners (NUCC, ADA, DICOM and ISO excerpts), so it is not bundled; 42 CodeSystems whose own copyright element names HL7 and THO are bundled unmodified, each as its own file from the THO website (SHA-256 in `clinosim/codes/sources.yaml`, retrieved 2026-12-16). [`NOTICE`](NOTICE) carries the notice. |
| UCUM | Regenstrief Institute (UCUM Organization) | "UCUM / License" — https://ucum.org/license (read 2026-12-15) | "UCUM Copyright Notice and License" "Version 1.2, December 2026"; copies of the Work in its entirety carry the notice and the text of or the URL to the licence. [`NOTICE`](NOTICE) carries the notice and the URL. |
| DICOM | NEMA | "Current Edition" — https://www.dicomstandard.org/current | The page says the standard's "copyright owned by the National Electrical Manufacturers Association"; no license is named. **License not confirmed.** |
| JIS X 0401 | JISC | not read (the JISC pages returned 404 and 502) | **Licence not confirmed.** |

tx.fhir.org, RxNav and the `fhir.tx.support.r4` package were used as distribution channels; their own terms were not read.

### 4.1 JAMI FHIR packages as read on 2026-12-12

The JP-CLINS, jpfhir-terminology, JP Core and JP-eCheckup packages are not bundled; users fetch them. The package URLs and checksums are in [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml). Facts as read on 2026-12-12 by downloading the packages and opening the IG pages:

| Item | What was read |
|---|---|
| `package.json` of JP-CLINS 1.13.0, jpfhir-terminology 2.2606.0, JP Core 1.1.2-clins, JP-eCheckup 1.7.0 | `license: CC0-1.0` |
| JP-CLINS IG page <https://jpfhir.jp/fhir/clins/igv1.13.0/> and its ValueSet / StructureDefinition resources, copyright | 「（一社）日本医療情報学会. CC BY-ND 4.0」 |
| JP-eCheckup resources, copyright | 「（一社）日本HL7協会、（一社）日本医療情報学会. CC(Creative Commons) BY-ND 4.0」 |
| jpfhir-terminology resources, copyright | mixed third-party copyrights (MEDIS-DC, JLAC10 / JSLM, LOINC, UCUM, JAHIS, HL7 Japan and others) |
| JP Core 1.2.0 | `package.json` has no license field; the IG page <https://jpfhir.jp/fhir/core/1.2.0/> names no license |

The `package.json` value (CC0-1.0) and the resource copyright (CC BY-ND 4.0) differ. Both are recorded as read; this document draws no legal conclusion.

**Handling applied** (a maintainer decision; JAMI was not asked): the stricter reading, CC BY-ND 4.0. The packages are not bundled. No extract of their text is kept in the repository or the package (guarded by `tests/unit/codes/test_fetched_content_4927.py`); where clinosim needs different wording it uses its own text. [`NOTICE`](NOTICE) carries the attribution 「（一社）日本医療情報学会. CC BY-ND 4.0」 and, for JP-eCheckup, 「（一社）日本HL7協会、（一社）日本医療情報学会. CC BY-ND 4.0」. The manifest records this as `license.handled_as`.

The edition of every source in this document is listed once, in [`clinosim/codes/sources.yaml`](clinosim/codes/sources.yaml), the canonical edition list ([specification](docs/design-guides/terminology-sources-spec.md)). `tests/unit/codes/test_terminology_sources_4813.py` checks every registry file and snapshot against it.

### 4.2 Statistics, names and other bundled sources (read 2026-12-15)

These sources are not in `sources.yaml` or are listed there without terms. Each entry in [`NOTICE`](NOTICE) gives the owner, the pages read and the notice or credit the owner asks for. The text is written once in [`clinosim/codes/third_party_notices.yaml`](clinosim/codes/third_party_notices.yaml); `tests/unit/codes/test_third_party_notices_4933.py` checks that `NOTICE` carries it word for word and that every source of `sources.yaml` has an entry.

| Source | Owner | What the owner states (pages read) |
|---|---|---|
| CDC / NCHS statistics, CDC race and ethnicity codes, HSLOC | CDC, NCHS, NHSN | General statement on agency materials: attribution, no change of substantive content, a statement that the material is otherwise available on the agency website for no charge. No terms text on the code-set pages. |
| 厚生労働省 and e-Stat statistics, 薬価基準収載品目リスト, 標準的な質問票, care-level codes, PMDA label doses | MHLW, 総務省統計局, PMDA | 政府標準利用規約 / 公共データ利用規約 (PDL1.0): 出典 and a statement that the content was processed and by whom. The statement in `NOTICE` names clinosim contributors as the processor. |
| NCI (SEER and cancer statistics) | National Cancer Institute | "Credit the National Cancer Institute as the source." |
| openFDA, DailyMed | FDA, NLM | openFDA: CC0 1.0, credit asked; NLM asks for "Source: National Library of Medicine". |
| HCUP Statistical Briefs | AHRQ | No reuse statement on the page read; suggested citation given. |
| Census 2010 surnames, ACS values | U.S. Census Bureau | No licence statement; citation asked. |
| SSA baby names | SSA | CC0 1.0 on the data.gov record; the ssa.gov pages returned 403. |
| IHE format code | IHE International | Royalty-free, non-sublicensable grant for copyrights IHE owns. |
| IETF BCP 47 | IETF / IANA | Registries may be freely used (CC0 1.0 dedication); the RFC is copyright IETF Trust. |
| Japan Post postal codes | 日本郵便 | "郵便番号データに限っては日本郵便株式会社は著作権を主張しません。自由に配布していただいて結構です。" |

Terms not found on the pages read are stated as such in `NOTICE` (for example the CDC race and ethnicity code set, HSLOC, the Census surnames file, HCUP).

### 4.3 The notice file in generated output

Every output directory of `clinosim simulate`, `test-encounter`, `test-disease`, `enumerate` and `export-fhir` carries `THIRD_PARTY_NOTICES.txt` at its root, next to `cif/` and the format folders. It lists the entries of the output's country (US or JP) from `third_party_notices.yaml`, which can be more than the sources a given file uses. It is written by `clinosim/codes/notices.py::write_output_notice`; no other output file changes.

## 5. Open questions for the maintainer

Each question names the facts that raise it. They are listed for a decision, not answered here.

1. **The complete YJ CodeSystem.** Until Issue #4026 the repository shipped `JP_MedicationCodeYJ_CS_full.json`, a complete code system (23,923 concepts, `content` `complete`) built from the MEDIS 医薬品HOTコードマスター and read at run time; its `copyright` field said "MEDIS-DC retains ownership; clinosim redistributes for FHIR terminology resolution alongside the upstream tx-server fragment. Contact hot@medis.or.jp for licensing questions." The file is no longer in the source tree or in a package built from it: `yj_medis_hot_used.json` lists the 272 codes of `yj.yaml`, all of which the full file listed, with the names `yj.yaml` already held, and the complete file remains in the git history and in any package built before that change. The MEDIS standard-master page carries the sentences on 使用許諾申請書 and on the masters that need it quoted in section 4. The repository records no application or permission. The question that remains open is whether the shipped YJ codes and names, and the file in the history and in earlier packages, need any action.
2. **Other MEDIS-derived names.** `yj_medis_hot_20261031.json` (375 product names), the `ja` field of `yj.yaml` (379 product names, repeated in `yj_medis_hot_used.json`) copy MEDIS master text. The MEDIS page carries the sentence 「ダウンロードしたマスターを改変し配布する場合は、MEDIS-DCの標準マスターを利用したことを必ず明記してください。」 (section 4); [`NOTICE`](NOTICE) now carries a statement of use of the MEDIS-DC standard masters (Issue #4027; see question 8). `yj_strengths.yaml` (Issue #4297) copies, from the same master, the YJ code and the strength per tablet or capsule of 218 products, and the product names of 102 of them are in the files above; its sources and editions are in the table of section 2. The MEDIS sentence quoted here asks that use of the MEDIS-DC standard master be stated; this document records the facts and claims no licence status.
3. **CPT descriptors.** `cpt.yaml` ships 95 CPT codes. Since Issue #4835 its English labels are clinosim's own wording, not AMA descriptor text, and a FHIR Coding of CPT carries no `display` (the name is in `CodeableConcept.text`). The codes themselves are AMA's; the AMA license page could not be read.
4. **SNOMED CT text.** The SNOMED International Global Patient Set (GPS), release 20260101, is bundled exactly as published (Issue #4950; CC BY-ND 4.0; creator SNOMED International; the copyright notice and licence are in [`NOTICE`](NOTICE) and in the `Readme.txt` inside the GPS package). clinosim reads only the identifier, active flag, names and US preferred term, and uses no hierarchy, relationship or definition. In US output the display text of each SNOMED CT coding is the GPS US preferred term; a concept the GPS does not list (the US Edition extension concepts, the legacy 303408005) or lists as inactive is written with its code only. Content that a user holding a SNOMED CT licence installs with `clinosim terminology fetch snomed-ct --snomed-rf2 PATH` (or `--tx-server URL`) takes precedence over the GPS (optional). clinosim ships no SNOMED CT description that it wrote itself, in English or any other language: `snomed-ct.yaml` lists 329 concept identifiers and no text, and the former snapshots `snomed_ct_tx.json` and `snomed_allergy_tx.json` are removed (Issue #4926). Generated Japanese output carries no SNOMED CT coding (Issue #4946), so Japanese users need no SNOMED CT licence.
5. **LOINC text.** 427 codes with LONG_COMMON_NAME, SHORTNAME and other designations are shipped (the registry `loinc.yaml` and the snapshot hold the same 427 codes). The license page was read on 2026-12-15 and its notice is in [`NOTICE`](NOTICE). The registry holds English only: Japanese shown next to a LOINC code is clinosim's own wording of its own concept (`clinosim-observation-label.yaml`, keyed by clinosim's concept key), not a translation of a LOINC name, and for the 22 codes that carry a third-party copyright notice (Braden, Barthel, PHQ-9 and its items, GAD-7 and others) it is only clinosim's short name of the scale or total score, or a numbered item label such as "PHQ-9 項目1"; the instrument's item and answer wording is not rendered, and the Braden subscales show the English LOINC name. Question and answer codes of the social-needs and disability screens carry short concept labels, not a rendering of the LOINC wording. Regenstrief was not notified, because no LOINC content is translated.
6. **WHO ICD-10 content.** `icd10_who_tx.json` copies displays, definitions and inclusion terms of 427 codes from a package whose source is marked `complete`; no ICD-10 license statement was found on the WHO pages read.
7. **Japanese masters without a named license.** 医科診療行為マスター names (149) are shipped (the JLAC10 names and the JAMI CodeSystem displays are not: Issue #4927); the pages read name no license.
8. **Attribution text.** [`NOTICE`](NOTICE) (Issue #4027) names, per terminology, the owner, the edition bundled and the owner's page, quoting the statements read on those pages on 2026-11-28 and marking unreadable pages as not confirmed. It carries a statement of use of the MEDIS-DC standard masters, written for clinosim in answer to the MEDIS sentence quoted in section 4, and the statement the RxNorm Terms of Service page requests. The sdist includes `NOTICE` and this file. Whether that text is sufficient for each owner is open.
9. **Version metadata.** Since Issue #4027 `metadata.version` of each code file that has a snapshot equals the edition that snapshot records: `loinc.yaml` 2.83, `icd-10-cm.yaml` FY2027, `rxnorm.yaml` RxNav 2026-12-07 (a read date: the RxNav snapshot records no RxNorm release), `yj.yaml` 2026-10-31, `k-codes.yaml` 2026-10-13 (`tests/unit/codes/test_code_file_versions_4027.py`). `cpt.yaml` (no snapshot) still says `2024`, and `icd-10.yaml` says `WHO 2019`, which its package snapshot (`fhir.tx.support.r4 0.37.0`) does not state as an edition.

## 6. Contributor rule

When a pull request adds or changes codes or code-system text (also stated in [`docs/design-guides/code-mapping-and-localization-spec.md`](docs/design-guides/code-mapping-and-localization-spec.md) §8):

- name the source (organization, edition or version, the file or service the code and its text came from) and its license name and URL as the source publishes them, and flag a source whose license has not been confirmed;
- do not paste descriptor text (display names, synonyms, definitions) from a source whose license has not been checked;
- record a new snapshot, a new code system or a new source in this file (en and ja), with its counts.

## 7. What the existing docs tell a contributor, and what is missing

What is there:

- [`AGENTS.md`](AGENTS.md) "Adding a new code": edit `clinosim/codes/data/<system>.yaml`, an `en` field with the official English description is required, the source must be authoritative "(CMS, NLM, AMA, WHO, JCCLS, MHLW)"; "Diagnosis code coverage" names the NLM ICD-10-CM API and the WHO ICD-10 browser.
- [`docs/design-guides/code-mapping-and-localization-spec.md`](docs/design-guides/code-mapping-and-localization-spec.md) §8: a table of the authority per system, register the code, update the snapshot, add the mapping, run the coverage tests.
- [`clinosim/codes/authoritative/README.md`](clinosim/codes/authoritative/README.md): one row per snapshot with source and fetch date, the cross-check semantics, a refresh workflow.
- [`docs/design-guides/code-display-authoritative-sync.md`](docs/design-guides/code-display-authoritative-sync.md): the display cross-check framework.

Where it is incomplete:

- Until this change no document asked for the license of a source, and no document said what may be copied (codes, display names, full code systems).
- The authority lists disagree: `clinosim/codes/README.md` names JCCLS as the source of JLAC10 and `AGENTS.md` lists JCCLS among the authorities, while the JLAC10 data files and the spec name JSLM. The "Adding a new code" list of `AGENTS.md` does not name Regenstrief, SNOMED International, MEDIS, CDC or JSLM, which the data files cite (its "Code systems and locale data" bullet adds Regenstrief).
- The refresh workflow of `clinosim/codes/authoritative/README.md` starts from `../fhir-jp-validator/tx-server-build/`, a checkout outside the repository, and calls the extraction scripts "TBD"; three existed (the LOINC one, `scripts/refresh_authoritative_yj.py`, `scripts/refresh_authoritative_yj_used.py`), the other snapshots had none. Issue #4817 replaced the LOINC script by `scripts/refresh_authoritative_tx.py` (SNOMED CT and LOINC from tx.fhir.org) and put every refresh script or manual procedure in the manifest.
- The snapshot `metadata` blocks use different keys for the same facts (`source` / `source_package`; `fetched` / `fetched_at` / `extracted_at` / `retrieved`); no document prescribes the provenance fields of a new snapshot.
- The "Licensing and provenance" list of `clinosim/codes/README.md` stated license terms without the pages they came from; it now points here.
