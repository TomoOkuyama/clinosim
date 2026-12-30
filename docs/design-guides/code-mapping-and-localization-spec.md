# Code mapping, name resolution and localization — specification

Status: **normative**. Every change that adds, maps, resolves or displays a code, a code system, or a localized name follows this document. A change that cannot follow it updates this document in the same PR, with the reason.

Japanese counterpart: [`code-mapping-and-localization-spec.ja.md`](code-mapping-and-localization-spec.ja.md).

Editions, package pins, checksums and license facts of the external terminologies behind these code systems are written once, in the manifest `clinosim/codes/sources.yaml`, and governed by [`terminology-sources-spec.md`](terminology-sources-spec.md). A snapshot or registry `metadata.version` equals the manifest edition (§8 step 3 updates both). An upstream file that clinosim bundles unmodified, or that the user fetches, is read only through the shared cached loader described in [`upstream-files-spec.md`](upstream-files-spec.md); a display or code table is never rewritten from it.

## 1. Principles

1. **One source per fact.** Each code, code-system URI, display name and mapping lives in exactly one data file. Python reads it; Python never restates it.
2. **One accessor per authority, one resolver per vocabulary.** Each authority's data sits in its own files and is read by its own module (§2.2). Every kind of lookup — a LOINC display, a drug's Japanese name, a department label — has one named function. Emitters, narrative, LLM prompts, CSV, eval, audit and benchmarks all call that function. None of them re-implements it.
3. **Codes in CIF, names at output.** CIF stores codes and internal ids (AD-30). Displays are resolved when FHIR, narrative or CSV output is written.
4. **No fabrication.** A code is registered only after it is verified against its authority (§8). Something with no verified code stays uncoded rather than getting a guessed code. A display is shown only for the code it belongs to.
5. **English is the base language.** Every translatable entry has English. Every other language is optional and falls back to English (§6).
6. **Adding a language is a data change.** Code never compares a language with a literal such as `"ja"`. It selects text through the functions in §5, so a new language is new keys in the data and one line in `country_language.yaml`.
7. **Every rule has a guard.** A rule in this document is enforced by a test (§10). A rule without one is listed as a gap in §11.

## 2. Layers and authority separation

### 2.1 Layers

| Layer | Package | Owns | May import |
|---|---|---|---|
| Authority code systems | `clinosim/codes/` | registered codes, URIs, displays, value sets, the drug / procedure / role catalogs, UCUM, JIS X 0401, named SNOMED concepts | `clinosim.countries` only (no `clinosim.locale`, no `clinosim.modules`) |
| Country and display data | `clinosim/locale/` | per-country code mappings, display tables for non-code vocabularies, translation tables, the phrase catalog | `clinosim.codes`, `clinosim.countries` |
| Language selection | `clinosim/countries/__init__.py` | country → language, language-tag normalization (§5.1) | nothing in clinosim |
| Data files | `clinosim/datafiles.py` | the one data-YAML reader (`load_data_yaml`, `data_metadata`) and the list of kinds (§3.1) | nothing in clinosim |
| Consumers | `clinosim/modules/`, `clinosim/simulator/`, `clinosim/eval/`, `clinosim/audit/`, `clinosim/benchmarks/` | decision logic, emitters | the layers above, only through the functions in §4 |

### 2.2 One authority, one set of files

An **authority** is the body that defines a code system (NLM, WHO, MHLW, Regenstrief, SNOMED International, HL7, AMA, JSLM, MEDIS, ...). Each authority's material is kept apart from every other authority's:

1. **Data.** Each code system has one registry file named by its system key (§3.3). Internal-key maps and crosswalks for that system are separate files named after it (`loinc-maps.yaml`, `snomed-maps.yaml`).
2. **Accessor.** Every code system is an instance of the `CodeSystem` base class (§2.3). An authority that needs lookups of its own — a mapping, a product choice, a canonical-URI rule — has one module `clinosim/codes/<authority>.py` of functions over its registry, and that module reads only its authority's files. An authority that needs a hook of the base class has a `CodeSystem` subclass there; today that is `Icd10CodeSystem` in `codes/icd10.py` (the `parents` hook, shared by ICD-10 and ICD-10-CM). Authorities served by the base class alone (HL7 terminology, DICOM, OMB, clinosim-owned systems) are plain instances built from their registry file and need no module.
3. **Snapshot.** Verified extracts from the authority live in `clinosim/codes/authoritative/`, one file per authority and release (`rxnorm_rxnav_snapshot.json`, ...), and a test checks the registry against them.
4. **Catalogs join authorities, they do not own them.** A catalog (drugs, procedures, staff roles) holds internal ids, names and the codes of several authorities. It resolves each code through that authority's accessor; it never re-implements an authority's lookup rule.

Current layout:

| Authority | Registry files | Accessor | Snapshot |
|---|---|---|---|
| ICD-10-CM (CDC / NCHS) | `icd-10-cm.yaml` | `codes/icd10.py`, `codes/icd10cm.py` | none: the CDC file bundled unmodified (`clinosim/codes/upstream/`) supplies the English names |
| ICD-10 (WHO; MHLW Japanese names) | `icd-10.yaml` (codes only; alias `icd-10-mhlw`) | `codes/icd10.py`, `codes/icd10_text.py` | none: the Japanese names are the MHLW table `kihon2013.xlsx` and the English titles the WHO package `fhir.tx.support.r4`, both fetched by the user (fetched-terminology spec §4a) |
| MEDIS 病名管理番号 | `icd10-medis-disease-keyno.yaml` | `codes/medis.py` | — |
| LOINC | `loinc.yaml`, `loinc-maps.yaml` | `codes/loinc.py` | the LOINC 2.83 files bundled unmodified (`codes/upstream/`) |
| SNOMED CT | `snomed-ct.yaml`, `snomed-maps.yaml`, `procedure-phrase-to-snomed.yaml`, `procedure-snomed-metadata.yaml` | `codes/snomed.py`, `codes/snomed_concepts.py` | none: identifiers only; displays are the user's fetched content (`codes/snomed_content.py`) |
| RxNorm | `rxnorm.yaml` | through `codes/drugs.py` | `rxnorm_rxnav_snapshot.json` |
| YJ / HOT (MHLW; HOT7 is a system URI only) | `yj.yaml`, `hot7.yaml` | `codes/yj.py` (formats, `is_verified_yj`); `codes/mhlw_price_list.py` (the bundled list); products per drug in the `codes/drugs.py` catalog | the 薬価基準収載品目リスト workbooks under `codes/upstream/` |
| JLAC10 / JP-CLINS lab | (fetched package: `fetched_systems.yaml`) | `codes/jlac10.py` | the JP-CLINS package |
| CPT / K-codes | `cpt.yaml`, `k-codes.yaml` | `codes/procedures.py`; the Japanese names of the K-codes: `codes/ssk.py` | the 医科診療行為マスター the user fetches (`ssk-medical-procedures`); no bundled snapshot |
| UCUM | `ucum-aliases.yaml` | `codes/ucum.py` | — |
| JIS X 0401 | `jis-x-0401-prefectures.yaml` | `codes/prefectures.py` | — |
| HL7 terminology | `hl7-*.yaml` | generic functions; `codes/tho.py` (the English displays, read from the bundled THO files); `codes/hl7_encounter.py` (typed names, checked against the registry) | the HL7-owned THO files bundled unmodified (`codes/upstream/`) |
| CVX | `cvx.yaml` | generic functions; `codes/cvx.py` (the English names, read from the bundled CDC file) | the CDC CVX file bundled unmodified (`codes/upstream/`) |
| JP Core / JP-CLINS / JP eCheckup / jpfhir-terminology code systems | none in the tree: read from the packages the user fetches, listed in `fetched_systems.yaml` (`codes/fetched.py`); the files that stay are `jp-care-level.yaml`, `mhlw-echeckup-section-codes.yaml` and the profile lists `fhir-profiles-*.yaml` | generic functions | the fetched packages |
| clinosim-owned systems | `clinosim-*.yaml` | generic functions | — |

### 2.3 Base classes

The operations every source shares are implemented once, in a base class, and are not re-implemented or overridden per source.

**`CodeSystem` (codes layer).** One instance per system key, built from its registry file (§3.3).

- **Owns, final.** `own_entry`, `entry`, `text`, `display(code, lang)` and `code_exists(code, *, exact)` (`CodeSystem.FINAL_OPERATIONS`), which carry language normalization (§5.1), the resolution order (§4.4), the fallback order (§6) and miss handling (`None`, never the code). The system's `uri` is a field of the instance. A subclass never overrides the final operations; a test checks it.
- **Hooks a subclass may implement.** `parents(code)`: the codes a code generalizes to, most specific first (default: none; ICD-10 and ICD-10-CM: the code without its decimal part). Lookup siblings are declared data (§3.3), not code.
- **Authority lookups.** A subclass adds its authority's own lookups as methods, for example the YJ product for a drug and route class, the LOINC code of an internal key, the SNOMED code of a procedure phrase.
- **Registry.** Every system key resolves to exactly one instance, so tests can iterate over all systems (snapshot, URI, `en` coverage).

**`LocalizedTable` (locale layer).** One instance per display table or translation table (§3.7, §3.8).

- **Owns, final.** Loading and kind validation, `get(key, lang, *, fallback)` with the fallback order of §6, and the `en` rule.
- **Declared properties.** Whether an unknown slug is humanised (§6.4) is a property of the table, allowed only for a table whose slug coverage is tested.

**Entry points.** Consumers keep calling the module functions of §4 (`codes.display`, `loinc_display`, `vocab_display`, ...). Those functions delegate to the instances; consumers do not construct or subclass them. Catalogs (§3.5) are not `CodeSystem` subclasses: they hold internal ids and resolve codes through the `CodeSystem` instances.

## 3. YAML authoring

### 3.1 Common rules

These rules apply to every data YAML under `clinosim/codes/data/`, `clinosim/locale/` and `clinosim/modules/*/reference_data/`.

1. **Header.** The file starts with a `metadata` block: `kind` (one of §3.2), `name`, `source` (the authority, or `clinosim` for owned data), plus `uri` for a code system and `verified` (date or release) where the content was checked against an authority. A comment above the block may explain the file.
2. **Keys are identifiers.** A key is an internal identifier: a snake_case slug, a catalog id, a canonical lab name, or the authority's code as the authority writes it. Display text is never a key. The one exception is a translation table (§3.2), whose key is the English source text it translates.
3. **Codes are strings.** Every code value is quoted (`"2A010"`, `"0410"`), so leading zeros and numeric-looking codes survive parsing.
4. **Translatable text is a language map.** `{en: ..., ja: ...}`, English first. `en` is required (except in a translation table, where the key is the English, and in authored narrative content — template trajectories, chronic SOAP templates and the like — which carries only the languages listed in `authored_narrative_languages` and is used only for them). Language keys are lower-case BCP-47 tags, normally the ISO 639-1 code (`en`, `ja`). A field name never carries a language (`title_ja`, `display_en` are not allowed); a second language is a second key in the map.
5. **Style.** Two-space indent, no tabs, no anchors or aliases. An entry that fits on one line uses flow style (`office: {en: Office worker, ja: 事務職}`); an entry with nested fields uses block style.
6. **Order.** Entries are ordered by key unless the order carries meaning; when it does, `metadata` says so (for example the YJ route-class order in `drugs.yaml`, §3.5).
7. **Editing.** Files are edited by hand or by a script that edits text in place. Loading and re-dumping a file is not allowed, because it drops every comment. A generated file says in its header which script and source produced it.
8. **Reading and validation.** Every data file is parsed by `clinosim.datafiles.load_data_yaml`, which returns the content without the `metadata` header (the header is not a section); `data_metadata` returns the header. A test checks every file's `kind` and where it lives, and a loader rejects unknown fields instead of ignoring them.

### 3.2 Kinds and where they live

| `kind` | Holds | Location and name |
|---|---|---|
| `code-system` | the codes of one system with their displays | `codes/data/<system-key>.yaml` (§3.3) |
| `map` | internal key → code of one system | `codes/data/<system-key>-maps.yaml` |
| `crosswalk` | code or phrase → code of another system | `codes/data/<from>-to-<to>.yaml` or `<from>-<subject>-crosswalk.yaml` |
| `catalog` | internal identities with their codes and names | `codes/data/` (§3.5) |
| `value-set` | named groups of codes | `codes/data/valuesets.yaml` (§3.6) |
| `country-mapping` | internal name → the code one country emits | `locale/<cc>/code_mapping_<domain>.yaml` (§3.4) |
| `display-table` | internal slug → display, for a vocabulary that has no code | `locale/shared/<vocabulary>.yaml` (§3.7) |
| `translation-table` | English source text → other languages, for free text the generator writes in English | `locale/shared/` |
| `phrase-catalog` | sentence templates | `locale/shared/narrative_phrases.yaml` (§3.8) |
| `protocol` | a disease or encounter protocol (§3.9) | `modules/disease/reference_data/`, `modules/encounter/reference_data/` |
| `reference` | thresholds, keyword lists, content that is not code or display data | `<module>/reference_data/` of the module that owns the rule; `locale/shared/` when the locale layer serves it to many modules through its loaders (`load_chronic_followup`, ...) |

`codes/data` holds only `code-system`, `map`, `crosswalk`, `catalog` and `value-set` files.

### 3.3 Code-system registry

```yaml
metadata:
  kind: code-system
  name: HL7 FHIR Discharge Disposition
  uri: http://terminology.hl7.org/CodeSystem/discharge-disposition   # canonical URI (spec fixedUri)
  source: "HL7 Terminology (THO)"                                    # authority the codes were verified against
codes:
  home: {en: "Home", ja: "自宅退院"}
  exp:  {en: "Expired", ja: "死亡退院"}
```

- The file name is the **system key** used by every resolver (`loinc`, `snomed-ct`, `icd-10-cm`, `hl7-discharge-disposition`, ...).
- `codes.<code>.en` is **required** and equals the authority's display, for example the SNOMED preferred term. Other languages are optional keys. A code system whose owner's file is bundled unmodified (`codes/upstream/`; the LOINC long common name, the CDC and HL7 displays) holds no `en`: the loader reads it from that file.
- Systems without code data, used only for their URI, are registered in `_BUILTIN_URIS` (`codes/loader.py`) under a key. Two mechanisms let several keys share data:
  - **Data aliases.** `_SYSTEM_DATA_ALIASES`: the same data under another URI, for example `icd-10-mhlw` → `icd-10`.
  - **Lookup siblings.** `_SYSTEM_LOOKUP_SIBLINGS`: display lookups that fall back to another system, for example `yj` → `hot7`, and `icd-10` / `icd-10-mhlw` falling back to `icd-10-cm` (a WHO code that ICD-10-CM shares takes its CDC English text). There is no sibling from `icd-10-cm` to `icd-10`: WHO and MHLW text never reach US output (Issue #4930).
- A system the generator addresses by slug rather than by code (OMB race and ethnicity) keeps a `slug_to_code:` block in the same file, read through `load_slug_to_code`.
- `metadata.version` names the edition of the snapshot in `codes/authoritative/`, or of the file bundled under `codes/upstream/`, that the file is verified against or reads, as that file records it (for example `FY2027` for `icd-10-cm.yaml` against the bundled CDC file, or `2.83` for `loinc.yaml` against the bundled LOINC files). It is not emitted. `tests/unit/codes/test_code_file_versions_4027.py` lists the pairs and fails when a version and its snapshot disagree; a file without a snapshot keeps the version its source states.

### 3.4 Country code mapping

```yaml
# locale/jp/code_mapping_lab.yaml
WBC: "2A010"
CRP: "5C070"
```

- Maps an **internal name** to the code that country emits, for the domains `lab`, `drug`, `diagnosis` and `procedure`.
- The code system of the value is `codes.system_key_for(kind, country)`. For example `lab`/`US` is `loinc` and `lab`/`JP` is `jlac10`.
- Every value is registered in that system's registry file.
- A complication that names a diagnosis (`complications_occurred` token) is coded by `clinical_course/reference_data/complication_diagnosis_codes.yaml`, read by `clinical_course/complication_dx.py`; the code is an internal diagnosis code that this mapping turns into the country's code, so the table never holds a country-specific code (Issue #3673; guard: `tests/unit/modules/clinical_course/test_complication_conditions_3673.py`). Every token a disease protocol can fire is classified in that file as coded or `non_diagnosis` (`pending` is empty; it holds a new disease-like token until its code is chosen), and each added code is registered in `codes/data/icd-10-cm.yaml` (CMS description) and, through `locale/jp/code_mapping_diagnosis.yaml`, in `icd-10.yaml` (WHO display and the MHLW Japanese name); the US leaf is the internal code, so the US mapping needs no row (Issue #3872; guard: `tests/unit/modules/clinical_course/test_complication_conditions_remaining_3872.py`). A coded complication whose category the stay already carries (principal, secondary, working or chronic code, or an earlier complication) adds no Condition; `clinical_diagnosis.carried_complications` records the carrying code, the discharge diagnoses name the complication with it (a chronic or earlier-complication carrier; a principal, secondary or working carrier is already listed) and `Encounter.diagnosis` references the carrying Condition (Issue #3905; guard: `tests/unit/simulator/test_carried_complication_3905.py`). A token that means a different disease in one protocol has a per-protocol code in the table's `protocol_codes` (`<disease_id>: {<token>: <code>}`, validated at load: the protocol must exist and declare the token); a code that depends on the stay's diabetes type is chosen from the stay's own diagnosis code, with no draw, and a combination code that shares the principal's category is listed in `distinct_code_categories` so it is added as its own diagnosis (Issue #3907; guard: `tests/unit/modules/clinical_course/test_protocol_complication_codes_3907.py`).
- Output for a country codes with that country's systems and international ones (SNOMED CT, LOINC, ...) only, never with another country's system. A JP Procedure with no K-code carries its Japanese `code.text` but no CPT coding and no SNOMED coding (Issues #3009, #4946).

#### Japanese procedure receipt codes

A JP Procedure is recorded with its fee-schedule section number (区分番号, `J038`), but Japanese claims and the JP Core `Procedure.code` slice `medical` (system `http://jpfhir.jp/fhir/core/CodeSystem/JP_ProcedureCodesMedical_CS`, registry key `jp-procedure-medical`) carry the 9-digit receipt code (診療行為コード) of the 医科診療行為マスター. `locale/jp/code_mapping_procedure_receipt.yaml` (kind `country-mapping`, resolver `clinosim.locale.procedure_receipt.jp_receipt_code(country, section, procedure_type, minutes)`) maps a section number, optionally narrowed by the recorded procedure type and length, to that code; `_build_procedure` emits it with the master's Japanese name as `coding.display` (read from the fetched jpfhir-terminology CodeSystem through `fetched_systems.yaml`, never written in the table) and keeps the recorded procedure's name in `code.text`. A section with no row keeps its section number, as before. A procedure that carries only a SNOMED CT concept gets its receipt code through `jp_at: {Procedure.code: ...}` of `code_mapping_snomed.yaml`; a builder's coding of the slice system wins over a replacement, so the slice holds one coding. A row exists only where the master has a line that matches the procedure as recorded; where the master splits a line by something clinosim does not record (wound area, facility class) the choice is stated next to the row (a documented default line where one line is the plain reading) or the section is listed, with the reason, in the file's "Left without a row" comment and keeps its section number or text. A procedure recorded without a section number (an examination that carries only its CPT code) is looked up by its procedure type in the table's `types` part. The codes are lines of the complete master (all 9,569 rows of the CodeSystem in jpfhir-terminology 2.2608.0; the master file `s_ALL<date>.csv` of the 支払基金 is the reference for choosing a line: its 基本名称 and 点数表区分番号 columns) (Issues #4982, #4990; guards: `tests/unit/output/test_fhir_procedure_jp_receipt_code_4982.py`, `tests/unit/output/test_fhir_procedure_jp_receipt_code_4990.py`).

#### Japanese ICD-10 code form

clinosim holds ICD-10 codes in the WHO form (`I50.9`), and US output (ICD-10-CM) writes them that way. The MHLW ICD-10 (2013) CodeSystem of jpfhir-terminology (`http://jpfhir.jp/fhir/core/mhlw/CodeSystem/ICD10-2013-full`, registry key `icd-10-mhlw`, `content: complete` since 2.2608.0) lists them without the decimal point (`I509`), keeps the dagger or asterisk mark of a few codes in the code (`E112†`, `F00*`) and splits some injury codes by a fifth character, 0 closed and 1 open (`S7200` / `S7201`). `clinosim.locale.icd10_form.icd10_emit_code(system_key, code, *, open_wound=False)` is the one place that turns a code into the form its system lists (every other system keeps the code); `locale/jp/code_mapping_icd10_form.yaml` (kind `country-mapping`) holds the exceptions (`suffixed`, `injury_fifth_character`), codes only. An injury code is closed unless the caller states an open wound (the record has no such field today, so the closed code is the default). Every builder of an ICD-10 coding writes its code through it (`system_coding`, `build_diagnosis_codeable_concept`, the vaccination and plain `Procedure.reasonCode`, the HAI Condition) and looks the display up with the WHO form, so the Japanese display names are unchanged. A reader of an emitted code (the MEDIS disease number lookup `medis_disease_keyno`) accepts both forms. Guard: `tests/unit/output/test_jp_icd10_mhlw_form_4994.py` (every code of `icd-10.yaml` resolves to a code of the fetched CodeSystem, closed and open) (Issue #4994).

#### SNOMED CT in Japanese output

Japanese output carries no `http://snomed.info/sct` coding; US output keeps SNOMED CT (country feature `snomed_ct`, `locale/_root/country.yaml`; US `true`, JP `false`). Generation still stores SNOMED identifiers internally (the CIF is unchanged); a final pass of the FHIR export (`post_process/snomed_policy.py`, called from `_finalize_resource`) rewrites every SNOMED coding of a country whose `snomed_ct` is false, using `locale/<country>/code_mapping_snomed.yaml` (kind `country-mapping`, model `locale/snomed_policy.py`):

- `concepts.<slug>.snomed`: the SNOMED identifiers the concept covers. `text.<lang>`: clinosim's own wording, never a translation attached to the SNOMED display. `jp` / `jp_at.<element path>`: the Japanese code that replaces the SNOMED coding (a clinosim code-system key from `fetched_systems.yaml` and a code; `display: false` leaves the display out). A concept with no `jp` becomes text only: the wording fills `CodeableConcept.text` when the element has none (the builder's own text wins unless it is missing or equals the SNOMED display).
- `elements.<path>`: a rule for a whole element. `uncoded: omit` drops the element when only the SNOMED coding remains (`DiagnosticReport.category`, `ServiceRequest.category`); `jp_code: false` keeps a concept to text only on that element even if it has a `jp` code (`Specimen.condition`).
- Running text (narrative, documents, CSV) reads the same wording through `clinosim.locale.snomed_policy.snomed_text(code, lang)`; a language with no wording reads the English SNOMED display.
- Binding strength per element was read in the JP Core, JP-CLINS and eCheckupReport packages; no element has a required binding to a SNOMED-based value set. Where a Japanese code system is defined, it replaces SNOMED (route: JP medication route; department and practitioner role; procedure category and outcome; blood group: JP-CLINS result classes; specimen: JLAC10 material; diagnostic interpretation: v3 ObservationInterpretation). The full list of paths and decisions is the `jp` / `jp_at` / `elements` content of the YAML and the table of the pull request that introduced it (Issue #4946).
- Guard: `tests/unit/locale/test_snomed_policy_4946.py` (the rule file loads, every Japanese code exists, every SNOMED id the generator emits has a concept, US is untouched, and a small Japanese cohort has no SNOMED coding).

#### LOINC in Japanese output

Japanese practice codes laboratory tests with JLAC10, names documents with the JP Core document code set, vital signs with the MEDIS nursing observation codes and social history with the JP Core social-history codes, so the FHIR export drops LOINC where no Japanese profile asks for it. A country that has `locale/<country>/code_mapping_loinc.yaml` (kind `country-mapping`, model `locale/loinc_policy.py`) has its finished resources rewritten by `post_process/loinc_policy.py` (called from `_finalize_resource`); a country with no such file keeps every LOINC coding (US). Builders keep emitting the international coding and never branch on the country.

- `rules`: resource type, optional category code of the resource, dotted element path and an action. `drop_if_coded` removes LOINC when another coding stays (a result with no other coding keeps it); `drop` removes it; `replace` removes it and adds the code `to` (the laboratory report slice code 11502-2 of `JP_DiagnosticReport_LabResult`); `map` replaces it by the entry of its code in the table named by `table` (`tables.document_codes`: the same kind of document in `JP_DocumentCodes_CS`; `tables.vital_signs`: the nursing observation key code of `JP_ObservationVitalSignsCode_VS`; `tables.social_history`: the code of `JP_ObservationSocialHistoryCode_CS`) and drops it when the table has none; `map_or_keep` does the same but keeps LOINC when the table has no entry (a vital sign or social-history item with no Japanese code, for example body height, weight, BMI, pain score, or level of care). The first rule that fits wins. The name of the panel, test or document stays in `CodeableConcept.text` (or the section title).
- LOINC that a Japanese profile fixes or requires is not named by any rule and stays: the report categories LP29693-6 and LP29684-5 (`JP_DiagnosticReportCategory_VS`), the instrument codes of questionnaire scores, and the elements whose Japanese code set is not yet used (listed in the pull requests that introduced the rules, Issues #4981 and #4980).
- A single laboratory test is ordered and reported by the codings of its result (17-digit JLAC10 of the JP-CLINS slice, local code), not by the 5-digit analyte part.
- Guard: `tests/unit/locale/test_loinc_policy_4981.py`.

### 3.5 Catalogs

| Catalog | File | Entry shape |
|---|---|---|
| Drugs | `codes/data/drugs.yaml` | `<drug_id>: {names: {en, ja}, codes: {rxnorm, yj: {<route_class>: <YJ12>}}, classes: [...], aliases: [...]}` |
| Procedures | `codes/data/clinosim-procedure-catalog.yaml` | `bedside: [{type, cpt, k_code, name: {en, ja}, anesthesia, aftercare, emergent, duration_minutes: {mean, sd, min, max}}]` (`emergent` marks an emergency-by-nature type, `procedure_is_emergent`; `duration_minutes` is the duration distribution, `procedure_duration`; both Issue #3550); `named: [{type, name: {en, ja}}]` (types recorded outside the bedside dispatch, named for `Procedure.code.text`); `implants: {<operation>: [<implant name>]}` (devices an operation leaves in the patient); `specimens: {<type>: [<specimen_type key>]}` (tissue a resection sends to pathology, Issue #3284; `procedure_specimens`) |
| Staff roles | `codes/data/clinosim-clinician-role.yaml` | `<role>: {title: {en, ja}, staff_prefix, suffix: {en, ja}, practitioner_role, qualification: {code, display: {en, ja}}}` |
| Departments | `locale/shared/department_display.yaml` | `<dept>: {en, ja, specialty_snomed}` |

A catalog id (`drug_id`, procedure `type`, role, department) is the stable internal identifier. Codes and names are looked up from it, never the reverse.

**JP drug codes.** A YJ code names one product, which fixes its form and strength. So `codes.yj` maps a route class (`oral`, `injection`, `inhalation`, `rectal`, `topical`, `intravesical`; the `route_classes` table at the top of `drugs.yaml`) to a full 12-character YJ code:

- **Order.** The most-used route comes first. `codes["yj"]` is that first code, for lookups that have no route.
- **Subcutaneous.** `drugs.yaml` `refined_route_classes` names routes that a drug may code more finely than their class (`subcutaneous`: SC, SQ, subcutaneous, 皮下注; all of class `injection`). A drug whose `codes.yj` has a `subcutaneous` key is coded with that product for those routes and with its `injection` product for the others (`jp_drug_code`); a drug without the key is coded the same for every injection route. The refinement only narrows: an empty or unknown route (no route class) of a drug whose products are all injections gets its first, most used, product, so such a drug is never left uncoded by it. `heparin` is the case: its `injection` product is a heparin sodium injection (intravenous) and its `subcutaneous` product a heparin calcium injection (Issue #4671).
- **Choice.** The product is the one that matches the simulator's usual dose. The original brand is preferred.
- **Verification.** Every code is a row of the MHLW 薬価基準収載品目リスト, which clinosim bundles unmodified as the ministry published it (`codes/upstream/tp*.xlsx`; source `yj-mhlw-price-list`; read by `codes/mhlw_price_list.py`, and `is_verified_yj` is membership in it). `tests/unit/codes/test_yj_used_subset_4026.py` fails when a catalog or registry code is not a row of the list, and `codes/authoritative/README.md` ("Verifying a new YJ code") gives the procedure for a new code. No product name is a registry text: `yj.yaml` holds the codes and clinosim's own `en`, and the Japanese display of a code is the 品名 of its row, read at run time (the loader hook `_UPSTREAM_DISPLAYS`). A product the list does not hold is not used: when a code leaves the list (the ministry deletes a product), it is replaced by a listed product of the same ingredient, dosage form and strength, preferring the original (先発) product, then the brand-neutral 統一名収載 row; a drug with no such product (a vaccine, which has no price, is the usual case) gets no code and is emitted without a YJ coding (`vaccineCode.text` only for an immunization, the eCS `nocoded` slice for a medication), never with an invented code. MEDIS 医薬品HOTコードマスター names are not used (Issue #4928).
- **No product.** A drug with no listed product for a route has no code there. It is emitted in the eCS `nocoded` slice.
- **Not used.** A 7-digit YJ prefix is never a code, and `hot7.yaml` registers no codes.
- **Strength by dose.** The catalog code is the product of the usual dose. A FHIR medication whose stated dose is an amount of mass is coded as the product that dose is a whole number of (the fit rule of `rxnorm_scd_selection` with its own `yj_strength_selection.tolerance`, a rounding allowance of 0.05 % of the count, and at most `yj_strength_selection.max_units` (10) units, a modelling choice that keeps a dose of dozens of tablets from being coded as a product: the fewest units win, so the largest listed strength that divides the dose is chosen): `jp_product_for_dose` selects it from `codes/data/yj_strengths.yaml` (per drug and route class: product code and strength per tablet or capsule, generated by `scripts/refresh_yj_strengths.py` from the 規格 column of the bundled list, the original brand's products only; a test checks every strength against the list). When no listed product fits the dose, the request is emitted without a product code (the eCS `nocoded` slice), never with a product of another strength. A code outside the table and a dose that is not an amount of mass (volume, rate, weight-based) keep the catalog code. Every code of the table is in `yj.yaml` and is a row of the list (Issue #4297).

### 3.6 Value sets

```yaml
groups:
  diabetes: {space: internal, match: prefix, members: [E11, E10, E13]}
```

- `space` is either `internal` (codes as stored in CIF chronic conditions) or `emitted` (codes after the country mapping).
- `match` is either `prefix` or `exact`.
- Every internal group is also a named patient condition that disease YAMLs may reference, unless it is marked `patient_condition: false` (a group that only selects data, such as the care goals of `care_goals.yaml`, Issue #4830).
- Decision logic tests code membership only through a value set; code literals in conditions are not allowed.

### 3.7 Display tables

```yaml
occupation:
  office: {en: Office worker, ja: 事務職}
```

- Keyed by the internal slug, with one language map per slug.
- One table per vocabulary. Examples:
  - `vocabulary.yaml` — occupation, smoking, alcohol, arrival mode
  - `narrative_imaging.yaml` — imaging exams
  - `lab_display.yaml` — lab analytes and panels, keyed by lower-cased lab token; the language map is the clinician short form and an optional `formal` map holds the full analyte name
  - `department_display.yaml`
- FHIR, narrative and LLM prompts read the same table. A second copy of a vocabulary is not allowed, and a vocabulary that has codes takes its labels from the code system (§5.3), not from a display table, except the clinical labels of internal tokens described in §5.3.

### 3.8 Translation tables and the phrase catalog

- **Translation table.** For names the generator writes as English free text (order strings, medication terms), a translation table maps the English text to other languages: `"dvt prophylaxis": {ja: DVT予防}`. It is read only through the free-text resolvers in §4.3. It never translates a code's display (that is the code system's own `ja`), and it never holds text whose source is a data file (that text carries its own language map at its source).
- **Phrases before words.** The free-text resolvers substitute translation-table keys longest-first, so a multi-word phrase entry wins over its words. An annotation inside an order string ("avoid hypotonic fluids", "under fluoroscopy") is a phrase entry with an idiomatic translation. A single English word that has no translation out of context ("avoid", "under", "may", "not") has no entry: translated word by word it turns an annotation into a row of unrelated words, while without an entry an untranslated phrase stays readable in English (§6 rule 6) until it gets its own entry. `tests/unit/locale/test_phrase_translation_3266.py` rejects a protocol order string whose Japanese has three or more space-separated words inside one pair of parentheses.
- **Phrase catalog.** Sentence templates keyed by dotted id (`prescription.next_visit`), with `{placeholder}` arguments, read through `t(key, lang, **kwargs)`.

### 3.9 Disease and encounter protocols

A disease YAML refers to codes it owns through its own fields: `icd_codes` (primary, variants, `by_chronic_prefix`), `implied_chronic_codes` and `sequela_code`. It refers to drugs by `drug_id` and to patient conditions by value-set name. Text it shows (chief complaints, notes) is a language map in the protocol itself. Encounter-condition YAMLs follow the same rules.

An encounter-condition YAML gives its diagnosis as either one `icd10_code` or `diagnosis_variants` (exactly one of the two; `EncounterConditionProtocol` rejects both or neither). `diagnosis_variants` is a weighted list for a condition whose code varies per visit (the site and side of a minor burn, Issue #3279); each variant's `codes` maps every country slot (`country_slot`: `us`, `jp`) to the code in that country's diagnosis system, verified like any other code (§8), and the loader fails when a country has no code. `clinosim.simulator.emergency.ed_diagnosis_code(spec, patient, country=, encounter_id=)` resolves the visit's code: a matching `by_chronic_prefix` entry first, else the variant chosen by `determinism.sha_weighted_choice` on the encounter id (no draw on the visit's RNG stream; the same visit picks the same variant in every country) in the country's code, else `icd10_code`. Guard: `tests/unit/simulator/test_minor_burn_diagnosis_3279.py`; `tests/unit/codes/test_diagnosis_code_coverage.py` checks every variant code is registered for its country.

A visit that a chronic condition schedules (`condition_schedule.chronic_condition`, e.g. the knee injection visit of M17, Issue #4693) is coded by that condition: `outpatient._visit_diagnosis_code` takes the internal condition code from the schedule, and the output maps it to the patient's country code (`map_diagnosis_code`, M17 to M17.9 in the US) like the diagnosis of a chronic follow-up visit; the protocol's `icd10_code` is the diagnosis only of a protocol with no such trigger. Guard: `tests/unit/simulator/test_condition_visit_diagnosis_4693.py`.

An injury protocol can add three more code-bearing fields (Issue #3258), all resolved by `clinosim/simulator/injury_coding.py` from a SHA of the encounter id (no draw on the stay's RNG stream). `icd_codes.sample_variants: true` makes each stay take one of the weighted `icd_codes.variants` as its admission and discharge code (`stay_primary_code`); `procedure.by_diagnosis` maps a stay's code to the operation it calls for (an override of the protocol's `procedure`, `none`, or a `by_severity` choice of the two; `surgery_for_diagnosis`); `external_cause.<country slot>` is a weighted list of secondary external-cause codes recorded as `clinical_diagnosis.external_cause_code` and emitted as one more encounter-diagnosis Condition (`external_cause_code`). A country without a list records none: JP lists none because the external-cause chapter is not recorded as a diagnosis in Japanese claims practice (not verified against a primary source). Every code is registered like any other (§8); `tests/unit/codes/test_diagnosis_code_coverage.py` covers the external-cause codes per country.

A lab-list entry (`labs`, `add_labs`, `additional_labs`, and the `test` of a medication-monitoring entry) is an internal order name. It resolves in two steps:

1. `observation/reference_data/order_routing.yaml` routes the names that are not one lab test. A vital sign or a history item places no order. An imaging study is ordered as imaging under the given study name. A named group (e.g. `DIC_panel`) is ordered as its component labs.
2. Every other name is one lab. `lab_aliases.yaml` maps the spelling (`K_stat`, `Basic_metabolic_panel`, `Blood_culture_set_1`) to a canonical lab name or panel, and the country code mapping gives its code. A `_stat` name keeps its urgency on the order; a `_repeat` or `_set_N` name is the same test again.

Every lab a protocol orders has a US code or is a panel (`tests/unit/modules/observation/test_order_routing.py`). `ServiceRequest.code.text` is the lab's display (`lab_display`, `style="formal"`), never the order name.

The reason text of a JP `Immunization` names the vaccine's program (Issue #3660). `locale/jp/immunization_schedule.yaml` gives each vaccine `program` (`routine`, the default, or `voluntary`) and, with `voluntary`, an optional `routine_from_age`; `engine.vaccine_program(country, cvx, age_years)` resolves it (the loader rejects any other value) and the FHIR builder renders `immunization_fhir.vaccination_routine` (予防接種（定期接種）) or `immunization_fhir.vaccination_voluntary` (予防接種（任意接種）). Any other country is `routine` and never reads the key.

| JP vaccine | program |
|---|---|
| seasonal influenza, COVID-19 | `voluntary` below 65, `routine` from 65 (the 60-64 disability exception is not modelled) |
| mumps | `voluntary` |
| BCG, DPT-IPV(-Hib), MR, varicella, Japanese encephalitis, Hib, PCV, hepatitis B, rotavirus, PPSV23 | `routine` |

Guard: `tests/unit/output/test_immunization_program_3660.py`.

An outpatient `Encounter.type` follows the visit's reason, not the encounter-type default (Issue #3657). `modules/output/fhir_r4/reference_data/encounter_visit_type.yaml` is the table, applied by `encounters/encounter.py` `_outpatient_type_code`; the first rule that matches wins:

| Visit | SNOMED type |
|---|---|
| chief complaint (either language, case-insensitive) holds `vaccination`, `immunization`, `screening`, `予防接種` or `健康診断`, or the reason code is Z23-Z27 | 270427003 Patient-initiated encounter |
| pediatric acute illness (`visit_condition_id` is a `presentations` entry of the pediatric schedule, `pediatric.calendar.is_acute_illness_condition`) | 11429006 Consultation |
| chief complaint starting `Follow-up`, `フォローアップ` or `Post-discharge`, or any other visit with a diagnosis | 185349003 Encounter for check up |

A visit typed 185349003 keeps the SNOMED coding and display in US output (Japanese output drops the coding, section 3.4), but `Encounter.type.text` names the visit by the simulator's visit type (`condition_event.visit_type` of the record's own encounter; Issue #3875). The `type_text` table of the same YAML holds the English and Japanese text per visit type under `by_visit_type` (`chronic_followup`, `chemo_visit`, `post_discharge`, `dialysis_visit`, `rehab_visit`, `wound_care_followup`, `health_screening`, `protocol_visit`, `pediatric_visit`) and a neutral `default` ("Follow-up visit", 再診外来) for an unlisted type; a missing language falls back to English. 定期健診 (periodic health check) is the text of a well-child visit only; the check-up term's own Japanese display (定期健診外来受診) is not used as the text of a follow-up.

Guard: `tests/unit/output/test_encounter_type_3657.py`; `tests/unit/modules/pediatric/test_acute_illness_single_source_3657.py` keeps the visit-note reason table's acute-illness conditions equal to the pediatric presentations.

## 4. Resolution functions

Consumers resolve names only through these functions.

### 4.1 Code systems (`clinosim.codes`)

| Function | Returns | Miss |
|---|---|---|
| `display(system, code, lang)` | display in `lang`, then English (§4.4) | `None` |
| `code_exists(system, code, *, exact=False)` | registration check (reads the registry only, not the owner's names) | `False`; raises on an unknown system |
| `get_system_uri(system)` / `system_key_for_uri(uri)` | URI ↔ key (reads the registry only) | `urn:clinosim:<key>` / `None` |
| `data_table(name)` | parsed `codes/data/<name>.yaml` for a table without its own accessor (a copy) | raises `FileNotFoundError` |
| `system_key_for(kind, country)` | system key for a domain and country | raises on an unknown kind |
| `is_english_only_system(key_or_uri)` | whether displays are English-only (§5.3) | — |
| `withholds_coding_display(key_or_uri)` | whether a Coding of the system carries no `display`: the registry's labels are clinosim's own, not the authority's text (§5.4) | `False` |
| `load_slug_to_code(system)` | a system's `slug_to_code:` block | `{}` |
| `code_system(system)` / `system_keys()` | the system's `CodeSystem` instance (§2.3) / every system key, for tests that iterate all systems | `None` / — |
| `jp_clins_lab_system(kind)` / `jlac10_display(code, lang)` | JP lab CodeSystem URI / JLAC10 display | raises / `None` |
| `codes.loinc`: `loinc_display`, `loinc_coding` | LOINC display / Coding | `None` / coding without display |
| `codes.loinc`: `loinc_for(kind, key)`, `loinc_map(kind)` | LOINC code of an internal key (`codes/data/loinc-maps.yaml`: anthropometric, vital_sign, blood_group, care_level, report, section, apgar, newborn_screen) | `KeyError` on an unknown kind or key |
| `modules.document.narrative.registry.document_loinc(doc_type)` | a document type's LOINC code, defined once in `document_type_specs.yaml` | raises on an unknown type |
| `codes.valuesets`: `concept_group`, `has_condition`, `patient_condition_names`, `code_by_chronic_prefix` | value-set membership | `KeyError` on an unknown group |
| `codes.drugs`: `resolve_drug`, `get_drug`, `find_drug`, `drug_key(ref)`, `is_same_drug(a, b)` | drug identity; identity key (catalog id, else the normalised name) and whether two references name the same drug — no substring matching | raises / `None` / `""` / `False` |
| `codes.yj`: `jp_drug_system_key(code)`, `is_verified_yj(code)` | registry key of a JP drug code by its format (YJ, HOT7 / HOT9 / HOT13); whether a YJ code is a row of the bundled 薬価基準収載品目リスト | `hot9` / `False` |
| `codes.drugs`: `route_class(route)`, `jp_drug_code(drug, route)`, `jp_drug_code_table(route)` | route class of an order route; the JP YJ product for a drug and route | `""` / `None` / no entry |
| `codes.drugs`: `drug_display(ref, lang)` | catalog name of a drug id, name or alias (then its longest leading-word prefix) in `lang`, then English | `None` |
| `codes.drugs`: `identify_drug(text)`, `drug_classes(ref)` | the catalog drug a free-text medication string names (exact id / name / alias, leading words, then the longest contained name or alias — whole-word for ASCII); its catalog classes with every dotted ancestor | `None` / `()` |
| `codes.drugs`: `drug_ref(name_or_id)`, `has_drug(meds, drug_id_or_class)`, `medication_matches(med, drugs, classes)` | the catalog `drug_id` a name, alias or free-text string names; whether any medication record is that drug or in that class (by its `drug_id`, else its name) | `""` / `False` |
| `codes.icd10`: `icd10_system(country)`, `icd10_display(code, country, lang)`, `condition_short_name(code, lang)`, `condition_label(code, country, lang)`, `medis_disease_keyno(icd)` | ICD-10 system of a country; official display (JP Japanese: the MHLW 2013 name, verbatim — `coding.display` only); clinical short name (`condition-short-name.yaml`: the longest key that prefixes the code, subcategory before category, Issue #3259); the name used in prose and `Condition.code.text` (short name, then official display; every code the JP output emits has a short name whose Japanese carries none of the classification's notation — ＜＞, ［］, †/＊, （症）, 「，詳細不明」, full-width digits); MEDIS 病名管理番号 | key / `None` / `None` / `None` / `None` |
| `locale.loader.resident_insurer_number(country, scheme, prefecture, city)` | JP 保険者番号 of the insurer serving a residence (Issue #3015): `identity.yaml` `payers[scheme]` entries name the `prefecture` (and `city` for 国民健康保険, with `ward_suffix` on a designated city so its ward addresses such as 横浜市西区 resolve to the city's insurer) they serve; the identity provider and the FHIR Coverage builder both resolve through it | `""` |
| `modules.document.narrative.renderers._shared_helpers`: `chronic_condition_code(code, country, sex)`, `chronic_condition_label(code, country, lang, sex)`, `diagnosis_coded(code, country, lang, sex)` | a CIF diagnosis code (a chronic condition or an encounter diagnosis, both internal) in narrative and LLM context (Issue #2994, #3259): the code the output emits (`map_diagnosis_code`), its `condition_label` for running prose (SOAP problems, comorbidities, ED diagnosis, reason for admission), and `(emitted code, name)` for a coded list (past medical history, admission / discharge diagnoses, death certificate and summary), the name chosen per language by `narrative_labels.coded_diagnosis_name` (English: the official display; Japanese: the clinical label). Narrative never prints the internal code, the internal key's category title or an MHLW classification title | code / `None` / `(code, code)` |
| `codes.procedures`: `procedure_code`, `procedure_type_display`, `procedure_code_display` | procedure codes and names | `""` / humanised type / `None` |
| `modules.document.narrative.renderers._shared_helpers`: `resolve_procedure_display(proc, lang)`, `procedure_prose_name(proc, lang)`, `procedure_names(procedures, lang, admission=, day=)` | a CIF procedure (codes only, AD-30) in narrative (Issue #3246): the code display (K-code, then CPT), as the operative note names it; the catalog's clinical name, else the code display, for a procedure in running text; the distinct prose names of a list, optionally only those started on one hospital day. Narrative never reads a `procedure_name` / `name` key | catalog name, else humanised type / same / `[]` |
| `codes.ucum`: `ucum_code`, `ucum_quantity`, `ucum_prose` | UCUM code / FHIR Quantity / the unit as written in prose (`mm[Hg]` → `mmHg`, `{INR}` → `""`, `{events}/h` → `events/h`) | unit passed through |
| `modules.observation.engine.reported_lab_value(lab_name, value, unit, country)`, `reported_lab_results(lab_results, country)` | a lab value in the unit the country reports it in (Issue #3011): `locale/<cc>/reference_range_lab.yaml` `reporting_units` (`{unit, from, factor, decimals}`, e.g. JP CRP mg/L → mg/dL) converts the internal value; that analyte's `ranges` are stated in the reported unit. CIF, flags and thresholds keep the internal unit; the FHIR Observation, the narrative context and the hospital-course summary report the converted value | value and unit unchanged |
| `codes.prefectures.prefecture_code(name)` | JIS X 0401 code | `""` |
| `codes.snomed_concepts` | named SNOMED concepts used in logic | — |
| `codes.snomed`: `snomed_display(code, lang)`, `snomed_for(kind, key)`, `load_snomed_map(kind)`, `snomed_for_phrase(text)` | SNOMED display; internal key → code (`route`, `severity`, `abo`, `rh`, `antibody_screen`, `cchd_site`, `encounter_type`, `oxygen_device`, `consciousness_level`, `stage`, `procedure_category`, `order_category`, `specimen_type`, `newborn_screen`, `laterality`, `coronary_vessel`, `arterial_access_site`, `central_vein`; `codes/data/snomed-maps.yaml`); free-text procedure / order name → code (first matching phrase in `codes/data/procedure-phrase-to-snomed.yaml`) | `None` / `None` / `KeyError` / `None` |

`lookup(system, code, lang)` is `display(...)` with `""` on a miss; it never returns the code itself. New code uses `display(...) or <explicit fallback>`.

### 4.2 Country mappings and display tables (`clinosim.locale.loader`)

| Function | Returns |
|---|---|
| `load_code_mapping(domain, country)` | internal name → code for that country |
| `lab_code(lab_name, country)` / `lab_codes(lab_name)` | `(system_key, code)` / the codes of every locale |
| `lab_order_targets(name)` (`clinosim.modules.observation.order_routing`) | the orders a protocol lab-list entry places (§3.9) |
| `map_diagnosis_code(code, country, sex, chronic_codes)` | internal diagnosis base code → the country's ICD code (`code_mapping_diagnosis.yaml`; sex-conditional leaves), the code itself when unmapped. With the patient's problem-list codes as `chronic_codes`, a code that the country's classification combines with another of them is returned as the combination code (`combined_diagnosis_code`, rule file `locale/<cc>/diagnosis_combinations.yaml`, kind `reference`; US only: `I10` with `N18` is `I12.9`, or `I12.0` with dialysis or an end-stage entry, and `I13.0` / `I13.2` with heart failure as well (ICD-10-CM Guidelines I.C.9.a.2); `I10` with heart failure and no kidney disease is `I11.0` (Guidelines I.C.9.a.1); the record keeps `I10`, so only the emitted code changes; JP has no file and is unchanged). Every site that maps a problem-list or visit diagnosis passes the list: the FHIR builders the patient's list over all records (`problem_codes_for_coding`), the narratives the list at the note (`patient_problem_codes`; discharge summary, nursing, progress, operative and death-summary lists) (Issues #5089, #5104; guard: `tests/unit/locale/test_hypertensive_ckd_combination_5089.py`). Every diagnosis coding in the output — `Condition.code`, `Encounter.reasonCode`, `Procedure.reasonCode` — goes through it (Issue #3010). JP output uses WHO ICD-10 (MHLW 2013) only: an ICD-10-CM-only code the simulator generates has a JP entry folding it to its WHO code, checked against the MHLW 基本分類表 code by code, and `tests/unit/codes/test_diagnosis_code_coverage.py` fails when an emittable code's JP target is not in `icd-10.yaml` |
| `vocab_display(vocab, slug, lang, *, fallback)` | vocabulary display (`vocabulary.yaml`) |
| `narrative_label(section, key, lang, fallback)` | narrative label |
| `oxygen_device_label(device, lang)` | clinical label of an oxygen device (§5.3), else its SNOMED CT display, else `""` |
| `imaging_exam_display(exam_id, lang)` (`clinosim.modules.imaging.display`) | imaging exam name: an English LOINC long name or an imaging LOINC code of a `body_sites.yaml` procedure resolves to the registry display (Issue #3399), else `imaging_exam_table_display`; the index of `body_sites.yaml` is owned by `imaging` (Issue #4139) |
| `imaging_exam_table_display(exam_id, lang)` | imaging exam name from the imaging-exam table (`narrative_imaging.yaml`) alone (Issue #4139) |
| `lab_display(name, lang, *, style, fallback)` | lab analyte or panel name: `style="prose"` for narrative, LLM text and `DiagnosticReport.conclusion`; `style="formal"` for the FHIR `code.text` of analytes with no standard code. A coded `Observation.code.coding.display` keeps the authority display |
| `order_test_display(test, lang)` | the test an order names (lab, panel or imaging exam) in an order reason (`clinical_intent_ja`, `ServiceRequest.reasonCode.text`): `lab_display`, else `imaging_exam_table_display` (Issue #3024); no test an order names is an imaging LOINC long name or code, so this equals the `imaging_exam_display` result (Issue #4139, guard `tests/unit/modules/imaging/test_imaging_display_4139.py`) |
| `department_display(dept, lang)` / `department_specialty_snomed(dept)` | department label / specialty code |
| `role_display(role, lang, *, facet)` | staff role title, suffix or qualification |
| `chronic_followup_vitals(code)` / `visit_vitals(key)` / `chronic_followup_interval_months(codes, country)` / `load_chronic_followup_interval_overrides(country)` | follow-up schedule data (a country's own intervals in `locale/<cc>/chronic_followup_interval.yaml` replace the shared ones, Issue #5057); vitals taken at a vaccination visit |
| `t(key, lang, **kwargs)` (`clinosim.locale.i18n`) | phrase; `""` for an unknown key (never the key) |
| `locale.localized`: `localized(entry, lang, *, fallback)`, `localized_field(record, base, lang, *, fallback)`, `label(catalog, section, key, lang, *, fallback)` | the one value selection for language maps, `<base>_<lang>` fields and vocabulary catalogs (§6). `t`, `resolve_localized_display` and `resolve_text` delegate to it |
| `locale.table`: `LocalizedTable.get(key, lang, *, fallback)`, `localized_tables()` | the base class every display and translation table is read through (§2.3); `vocab_display`, `imaging_exam_table_display`, `prompt_label` and `narrative_label` delegate to it; `localized_tables()` lists every table for tests |

### 4.3 Free-text names (`clinosim.locale.free_text`)

For names that reach the generator as English free text and have no code or catalog id. Each kind of name has its own resolver over its own table.

| Function | Table | Returns |
|---|---|---|
| `localize_drug_name(name, lang)` | drug catalog names and aliases, admin-form variants (`load_drug_display_dict`) | the name in `lang`; unchanged when `lang` has no entry; a name whose translation the string already contains is kept (a brand next to its generic) |
| `localize_procedure_name(name, lang)` | procedure phrases and imaging exams (`load_procedure_display_dict`), the whole order string first (a supportive order's `type: detail` key, so the phrase carries the type's label and the detail's parameters; Issue #3398), then the detail after the colon, then for a composite order string whose type is a named order category the category's name alone, else the free-text translator. Every protocol `admission_orders.supportive` entry needs a phrase in `clinosim_procedure_phrase.yaml` (guard `tests/unit/locale/test_supportive_order_phrases_3398.py`) | same |
| `localize_dose_text(text, lang)` | the `dose_phrases` section of `clinosim_procedure_phrase.yaml` (`load_dose_phrase_dict`), the whole dose string first (also as the tail of a "drug dose" order string in `localize_drug_name`); a rate-change slug (`increase_rate_by_20%`) as its instruction; else the dose / route / frequency terms (`med_terms.yaml`). Every disease-protocol `dose` string must render without English words (guard `tests/unit/locale/test_dose_phrases_3428.py`; Issue #3428), and so must every dose / frequency string of the encounter protocols (guard `tests/unit/locale/test_jp_sig_terms_3562.py`; Issue #3562). A term key matches case-insensitively except an all-upper-case key of at most 3 letters (`PRN`, `PO`, `IV`), so a stored `weekly` matches `WEEKLY` | the dose text in `lang`; English keeps the text |
| `localize_dose_text(text, lang)`, duration suffix | `localize_dosage_terms`: a duration suffix `x<N> day(s)` with or without a space after `x` (`x10 days`, `x 10 days`, `x1 day`) reads as `<N>` plus the `days` term of `med_terms.yaml` (`10日間`) in one step before the single-word terms, so no `x<N>` survives in a localized dose. Guard `tests/unit/locale/test_dose_duration_4160.py`; the dose-string scan of `tests/unit/locale/test_dose_phrases_3428.py` covers the simulator and every module reference-data tree (Issue #4160) | the dose text in `lang`; English keeps the text |
| `localize_allergen_name(name, lang)` | allergen and substance names (`load_allergen_display_dict`) | same |
| `localize_free_text(text, lang)` | every table (`load_narrative_display_dict`) and the dosage / route / frequency terms (`med_terms.yaml`) | same |
| `localize_dose_text(text, lang)`, interval tokens | every interval token (`q<N>h`, `q<N>-<M>h`) written in a protocol dose text or renal adjustment under a `japan` key of a reference-data tree has a `med_terms.yaml` entry with a `ja` slot (`q24h` reads `24時間毎`), and a clause that is not a term (`monitor levels`) has a whole `dose_phrases` entry, so no ASCII interval token survives in a localized JP dose. Guard `tests/unit/locale/test_jp_interval_tokens_4395.py` (Issue #4395) | the dose text in `lang`; English keeps the text |

A caller that holds a code or a catalog id uses §4.1 instead. These resolvers never translate a code display.

### 4.4 How `display` resolves a code

The `CodeSystem` base class (§2.3) resolves every system in this order:

1. The exact code in the system.
2. The codes returned by the system's `parents` hook (`E11.9` → `E11`): generalizations of the code, which are still true of it.
3. Steps 1–2 in each lookup sibling of the system (§3.3).
4. Otherwise `None`. A display of a more specific child code is never used for a less specific code: a category the generator looks up is registered itself.

The language of the entry is chosen by §6: the requested language, then the same code's entry in that language in a lookup sibling, then English, then `None`.

### 4.5 Output helpers

| Function | Use |
|---|---|
| `modules.output.fhir_r4.lib.common.dual_slot_concept(system_key, code, lang, *, text, fallback_display)` | every coded CodeableConcept (§5.3) |
| `modules.output.fhir_r4.lib.common.system_coding(system_key, code, lang, *, fallback_display)` | a Coding-typed element with no `text` slot, such as `Encounter.class` (§5.3) |
| `modules._shared.practitioner_name(staff_id, roster_map)` | practitioner display; `""` on a miss |
| `modules.validator.event_refs.event_ref_kind(value)` | namespace of a `disease_id` / ground-truth value |

The output language of a country is `countries.lang_for(country)`; CIF `<base>_<lang>` fields are read with `localized_field`.

#### Administered drug label (narrative)

A supportive order is stored as `"<type>: <detail>"` (the fluid medication of an `IV_fluid` line, as its `<detail>` alone, Issue #4398). The `<type>` is a category label for most orders (`antipyretic`, `IV_fluid`) and the drug itself for some (`lactulose: 30mL PO TID if encephalopathy`). Narratives never strip the prefix themselves: every drug named from a medication row (MAR administration or prescription) goes through `modules.document.narrative._drug_names`:

| Function | Use |
|---|---|
| `administered_drug_key(row)` | identity of the drug: `drug_id`, else the catalog id of the order text |
| `administered_drug_label(row, lang)` | drug and dose in `lang`; a category prefix is dropped, a drug prefix kept as the name, a monitoring-target clause cut (`order_detail_cuts` in `document/reference_data/administered_drug_name.yaml`); the catalog name of `drug_id` when the text does not name the drug |
| `administered_drug_name(row, lang)` | the bare catalog drug name in `lang` |

`tests/unit/modules/document/narrative/test_administered_drug_name_3560.py` fails when a module under `modules/document` other than `_drug_names.py` calls `strip_protocol_prefix`.

## 5. Localization

### 5.1 Output language

- **From the country.** The output language comes from the country: `clinosim.countries.lang_for(country)`, driven by `locale/shared/country_language.yaml`. It is case-insensitive, and an unmapped country gets English.
- **Country rules are not language rules.** Code tests `countries.is_jp` / `is_us` only for country rules (reimbursement codes, profiles, JP-only sections). It never tests them, and never compares the language with a literal, to pick a display.
- **Language tags.** Every function that takes `lang` normalizes it the same way (`countries.normalize_lang`): lower-cased; a country code becomes its language (`"JP"` → `ja`); a regional tag falls back to its primary subtag (`ja-JP` → `ja`); empty becomes `en`. The `codes` layer and the `locale` layer share this one normalization (§11).

### 5.2 Data shape

- **Translatable text in YAML** is a language map (§3.1 rule 4). Inline `x_ja if is_jp(...) else x_en` is not allowed.
- **CIF fields** (Pydantic record fields, not YAML) that carry text per language use `<base>` for English and `<base>_<lang>` for the others, read through `localized_field`, which also accepts `<base>_en`.
- **New languages** are added by putting a `<lang>` key in the data. No code change is needed.

### 5.3 English-only code systems (dual slot)

`is_english_only_system` covers LOINC, SNOMED CT, HL7 terminology, `http://hl7.org/fhir/`, DICOM, UCUM, the IHE format codes and the CDC Healthcare Service Location codes. For these systems:

- **JP output.** `coding.display` is the English canonical display. The Japanese label goes in `CodeableConcept.text`. A Japanese display inside the coding is a validation error.
- **Other systems.** JP Core, JP-CLINS, MEDIS, YJ and clinosim-owned systems keep the display in the output language.
- **Where it is built.** The concept is built at the emit site with `dual_slot_concept`. It is not filled in later by a post-process walker.
- **Own wording for an awkward preferred term.** Where a SNOMED CT preferred term reads badly to a person ("Non - drinker"), `locale/shared/snomed_text_wording.yaml` (kind `display-table`, keyed by concept identifier, language map) gives clinosim's wording. `CodeableConcept.text` (the default of `dual_slot_concept`) and running text (`snomed_text`) use it, then the preferred term. `coding.display` always keeps the preferred term (Issue #4954; guard: `tests/unit/locale/test_snomed_text_wording_4954.py`).
- **Coding-typed elements.** An element whose type is `Coding` (`Encounter.class`, `classHistory.class`) has no `text` slot. It is built with `system_coding` and carries the English display in every locale.
- **HL7 vocabularies.** Each HL7 CodeSystem the generator emits has a code-keyed registry file (`hl7-v3-actcode`, `hl7-v3-actpriority`, `hl7-observation-category`, `hl7-condition-category`, `hl7-v3-participationtype`, `hl7-diagnosis-role`, `hl7-organization-type`, `hl7-observation-interpretation`, ...). Japanese labels are looked up by code, never by the English display.
- **LOINC.** `loinc.yaml` holds no LOINC text and no translation (the English name is read from the bundled LOINC files), because the LOINC licence requires a notice to Regenstrief before LOINC content is translated and assigns the translation to Regenstrief (Issue #4932). The Japanese text shown next to a LOINC code is clinosim's own wording of its own concept: `clinosim-observation-label.yaml` is keyed by clinosim's concept key and carries the LOINC code the concept is coded with; `codes.loader.display` reads it for a LOINC code in a non-English language (`clinosim.codes.concept_labels`). It is `CodeableConcept.text` and narrative wording only; it is never a `coding.display`, and the CIF stores the English LOINC display only. A code that carries a third-party `EXTERNAL_COPYRIGHT_NOTICE` (the `EXTERNAL_COPYRIGHT_NOTICE` column of the bundled `LoincTableCore.csv`; PHQ-9 and its items, GAD-7, Braden, Barthel and others) has Japanese only as clinosim's short name of the scale or total score, or a numbered item label ("PHQ-9 項目1"); instrument items and answers are never rendered, and the Braden subscales show their English LOINC name. Question and answer codes carry short concept labels, never a rendering of the LOINC wording. At run time the lookup is reverse-indexed by LOINC code for compatibility; the stored data is keyed by clinosim concept. The notices are in `NOTICE` (`clinosim/codes/third_party_notices.yaml`).
- **Labels for coded vocabularies.** The `text` label of a coded concept comes from the language map beside that concept's code. When the generator holds an internal English token mapped to the code (an order route such as `PO`, a frequency such as `BID`), the label comes from that token's translation table (`locale/shared/fhir_text_translations.yaml`), so English keeps the token as written. Likewise, a vocabulary of internal tokens whose clinical wording differs from the code system's display has one label table keyed by the token, with a language map per token: oxygen devices use `llm_prompt_labels.yaml` `oxygen_device` (`oxygen_device_label`; "nasal cannula" / 鼻カニューラ for SNOMED CT 336623009 "Oxygen nasal cannula"). That label is the `text` and the narrative wording; `coding.display` stays the code system's display. A per-language table is never used.

### 5.4 Systems whose display is withheld (CPT)

A code system whose display text is licensed, and whose licence is not confirmed, is registered with `metadata.coding_display: false` (CPT, `cpt.yaml`). Its registry labels are then clinosim's own plain-language names, never the authority's descriptors (copying a descriptor is not allowed). `withholds_coding_display` reports it, and `system_coding` and the Procedure builder omit `coding.display`. The name goes in `CodeableConcept.text`. A validator that checks displays against the authority (US Core 9.0.0 with CPT) accepts a coding with no display and rejects any other text. A new licensed system follows the same rule.

### 5.5 Extra US Core codings

Where the code clinosim emits for every country is not in a US Core value set, `codes/data/us-core-terminology.yaml` names the code US Core accepts and `fhir_r4/lib/us_core_terminology.us_core_coding` returns it only for a country whose profile applies US Core (`profile.uses("us_core")`); other countries keep their single coding. Today: `Location.type` of an operating room (CDC HSLOC) and an added SNOMED CT coding on `PractitionerRole.code`.

## 6. Fallback rules

These rules are common to every resolver in §4, in both layers.

1. **Order.** Requested language, then English, then the caller's **explicit** fallback.
2. **What a fallback never is.** It is never another non-English language (Japanese in English output), the lookup key, the raw code, a raw id or a raw slug.
3. **A missing code or id** returns `None` / `""` from the resolver. The caller decides what to show and passes it explicitly, or omits the element ("silence beats fabrication").
4. **Humanised slugs.** A humanised slug (underscores → spaces) is allowed only as the last fallback of a display table for internal slugs. For example `imaging_exam_display`, `procedure_type_display`, `department_display`, `lab_display` and the complication names of `narrative_complications.yaml` humanise an unknown slug. It is allowed only when a unit test asserts that every slug the generator emits is in the table. A title-cased slug (`.title()`) is never allowed.
5. **A missing English entry** is a data bug, and a test detects it. A missing non-English entry falls back to English (rule 1).
5a. **An intentionally empty entry is not missing.** A language slot present with `""` (for example Japanese `list_sep.sentence_gap`, because Japanese has no space after a full stop) returns `""` for that language. Only an absent slot (or a non-string value) falls back to English. Every resolver of §4 that reads a language map selects the value through `locale.localized` (`localized_or_none` when the caller must tell empty from missing); a truthiness test on the requested-language slot is not allowed. `tests/unit/locale/test_empty_phrase_3339.py` pins both cases.
6. **Free text with no table entry** stays in English: the free-text resolvers (§4.3) return their input unchanged.
7. **Measured hold reasons and dose notation in the FHIR output.** A hold reason that is a bare measured value or threshold ("K 5.8 mmol/L", "SBP < 90") has no table entry; the FHIR adapter words it with `measured_hold_reason(reason, country)` and writes dose units in chart notation with `dose_text_notation(text, country)` (`mcg` as `μg`, no trailing `.0`). The rules are per-language data in `clinosim/modules/output/fhir_r4/reference_data/emitted_text_notation.yaml`; a language without rules keeps the text. Guard: `tests/unit/output/test_adapter_low_gaps_4765.py`.

## 7. Extending

### 7.1 A new code system or authority

1. Verify the codes (§8).
2. Add `codes/data/<system-key>.yaml` (§3.3) and, if the URI is not in the file, the key in `_BUILTIN_URIS`.
3. If the authority needs a hook or lookups of its own, add a `CodeSystem` subclass in `codes/<authority>.py` (§2.3) and list it in §2.2 and §4.1; otherwise the registry file alone gives a plain instance.
4. Add the authoritative snapshot and its test, if the authority publishes one.
5. Add the system to `is_english_only_system` when its displays are English-only.

### 7.2 A new language

1. Map the countries that use it in `locale/shared/country_language.yaml`.
2. Add the `<lang>` key to the language maps that should show it: code-system registries, catalogs, display tables, translation tables, the phrase catalog.
3. Run the coverage tests (§10). Every entry without the new key falls back to English; no code changes.

### 7.3 A new country

1. Map its language (§7.2).
2. Add `locale/<cc>/code_mapping_<domain>.yaml` for each domain whose code system differs, and the country's rows in `system_key_for`.
3. Country rules (profiles, reimbursement codes) test the country, not the language (§5.1).

### 7.4 A new vocabulary

1. If it has codes, it is a code system (§7.1) and its labels live in its registry file.
2. Otherwise add one display table `locale/shared/<vocabulary>.yaml` (§3.7) with `en` for every slug, load it as a `LocalizedTable` (§2.3), and add one entry-point function in §4.2.

## 8. Adding or changing a code

1. **Verify against the authority** before registering:

   | System | Authority |
   |---|---|
   | ICD-10-CM | NLM / CMS |
   | ICD-10 | WHO browser |
   | LOINC | loinc.org or tx.fhir.org `$lookup` |
   | SNOMED CT | tx.fhir.org `$lookup` / SNOMED browser |
   | RxNorm | RxNav |
   | YJ / HOT | MHLW 薬価基準収載品目リスト |
   | JLAC10 | JSLM master |
   | CPT | AMA CPT |
   | K-codes | MHLW 診療報酬点数表 |
   | HL7 | THO |
   | JP Core / JP-CLINS URIs | the package's fixedUri |

2. **Register the code** in `codes/data/<system>.yaml`, with `en` equal to the authority display.
3. **Update the snapshot** in `codes/authoritative/` when one exists for the system.
4. **Add the mapping or catalog entry** that uses the code (§3.4–3.6).
5. **Run the coverage tests:** diagnosis coverage, the authoritative-snapshot tests and the system-URI coverage test.
6. **Name the source and its license in the pull request.** Give the source (organization, edition or version, the file or service the code and its text were taken from) and the license name and URL as the source publishes them, and flag a source whose license has not been confirmed. Do not paste descriptor text (display names, synonyms, definitions) from a source whose license has not been checked. A new or changed snapshot, or a new code system, is also recorded in [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md).

## 9. Prohibited patterns

- A code-system URI string literal outside `clinosim/codes/`. Use `get_system_uri`. Prefix lists that name URI families are the only exception.
- Reading a `codes/data/*.yaml` file directly, or importing `clinosim.codes.loader._load_system`, outside `clinosim/codes/`. Use the per-source accessor or `data_table`.
- An authority's lookup rule implemented outside that authority's accessor (§2.2).
- A code literal in a Python comparison, or a Python dict, list or enum of codes or displays (CPT, LOINC, SNOMED, ICD, YJ, HL7, ...). Use a value set, a catalog, a registry file or a named concept. The one exception is an enum that only names registered codes for typing and checks every member against its registry file at import (`codes/hl7_encounter.py`).
- A second table for the same vocabulary or code mapping, including a per-language table beside the vocabulary's own.
- Identifying a drug, lab or condition by substring of free text. Use the catalog id, canonical lab name or value set; `identify_drug` is the one sanctioned free-text drug matcher.
- Comparing a language with a literal (`lang == "ja"`, `lang != "ja"`) or selecting by `is_jp` to pick a display. Use §4.2.
- A language in a YAML field name (`title_ja`), display text as a YAML key outside a translation table, or an unquoted code value.
- `.title()` or bare `replace("_", " ")` on a slug that reaches output, except under rule 6.4.
- Translating a code display with a free-text resolver (§4.3) instead of the code system's own `ja` display.
- `lookup(...)` in new code. Use `display(...) or <explicit fallback>`, which makes the fallback visible.

## 10. Enforcement

| Rule | Test |
|---|---|
| Functions and files named here exist; deviations name an issue | `tests/unit/docs/test_code_mapping_spec_2342.py` |
| URIs and code data only through `clinosim.codes` | `tests/unit/codes/test_codes_lint_guard_2266.py`, `tests/unit/codes/test_system_uri_coverage.py`, `tests/unit/codes/test_hl7_uri_registry_2349.py`, `tests/unit/codes/test_registry_uris_2265.py` |
| Canonical URIs match the profiles' fixedUri | `tests/unit/codes/test_registry_uri_pin.py` |
| Registry displays match the authority | `tests/unit/codes/test_display_matches_authoritative.py` |
| Emitted codes are registered | `tests/unit/codes/test_emitted_diagnosis_registered_2429.py`, `tests/unit/codes/test_procedure_codes_registered_2340.py` |
| Japanese diagnosis prose names carry no classification notation; JP codes are MHLW codes | `tests/unit/codes/test_jp_prose_names_3259.py` |
| A miss never echoes the code | `tests/unit/codes/test_no_code_echo_2416.py` |
| Dual slot for English-only systems | `tests/unit/codes/test_dual_slot_2276.py` |
| One selection API and fallback order | `tests/unit/locale/test_localized_api_2395.py` |
| No direct language selection | `tests/unit/locale/test_no_direct_language_selection_2397.py` |
| No comparison of a language with a literal (ratchet: remaining sites pinned to their issues) | `tests/unit/locale/test_no_language_literal_comparison_2455.py` |
| A literal `"en"` / `"ja"` passed to a display lookup in the output layer is pinned with its reason (English-only or US-only system, English fallback, JP-only profile, language field, matching); no `"ja" if ... else "en"` | `tests/unit/output/test_fhir_language_literals_3180.py` |
| A literal `"en"` / `"ja"` passed to a lookup in the narrative renderers (`clinosim/modules/document`) is pinned with its reason (English fallback, language field, matching); the text takes the document language (`ctx.target_lang`); no `"ja" if ... else "en"` | `tests/unit/modules/document/test_document_language_literals_3196.py` |
| Language-suffixed YAML fields that remain (§11) pair `<base>_ja` with `<base>_en` | `tests/unit/locale/test_localized_field_shape_2398.py` |
| No Japanese in non-JP output, no Japanese literals in Python | `tests/unit/modules/document/test_no_japanese_fallback_2273.py`, `tests/unit/repo/test_no_japanese_literals_2277.py`, `tests/unit/modules/document/test_narrative_literals_2400.py`, `tests/unit/repo/test_module_literals_2406.py`, `tests/unit/repo/test_simulator_literals_2405.py`, `tests/unit/output/test_fhir_lib_literals_2402.py`, `tests/unit/output/test_fhir_lab_condition_literals_2403.py`, `tests/unit/output/test_fhir_emitter_literals_2404.py` |
| A third country is not treated as the US | `tests/unit/modules/population/test_third_country_fallbacks_2203.py` |
| `CodeSystem` / `LocalizedTable` operations not overridden; every display-table entry has English | `tests/unit/codes/test_code_system_base_2470.py`, `tests/unit/locale/test_localized_table_2471.py` |
| Every data YAML has a `metadata.kind` that belongs where it lives; data YAML is parsed by `clinosim.datafiles` (configuration files excepted) | `tests/unit/repo/test_data_yaml_conventions_2465.py` |
| Every lab a protocol orders has a code or is a panel (§3.9) | `tests/unit/modules/observation/test_order_routing.py` |

## 11. Known deviations

Parts of the code base that do not conform are listed here, each with the issue that removes it ([#2452](https://github.com/TomoOkuyama/clinosim/issues/2452) brought the code base into conformance with this revision).

None: the code base conforms to this specification.
