# Authoritative code system snapshots

Editions of every snapshot and registry file are listed once in [`../sources.yaml`](../sources.yaml) ([spec](../../../docs/design-guides/terminology-sources-spec.md)); the table below is a description, not the source of an edition.

Machine-readable snapshots of authoritative code system displays used to
verify `clinosim/codes/data/*.yaml` against the original terminology sources.
These are **verification references**, not the source of truth — the source
of truth for what clinosim emits stays in `clinosim/codes/data/*.yaml`,
which allows small, deliberate clinical overrides (registered in the
allowlist below).

Companion documentation: [`docs/design-guides/code-display-authoritative-sync.md`](../../../docs/design-guides/code-display-authoritative-sync.md).

Which display texts equal which snapshot (and which are clinosim's own wording or a named authority's) is recorded per registry file and language in [`../display_provenance.yaml`](../display_provenance.yaml) (spec section 8a); `tests/unit/codes/test_display_provenance_4818.py` checks it against these files, so a snapshot that lacks a code of its registry is found there.

## Files

| File | Source | Fetched | Notes |
|---|---|---|---|
| `yj_tx_fragment.json` | `jpfhir-terminology 2.2606.0` / `CodeSystem-jp-medicationcodeyj-cs.json` (`http://capstandard.jp/iyaku.info/CodeSystem/YJ-code`) | 2026-07-19 | Fragment (2000 concepts on the tx-server), filtered to the 9 codes clinosim currently emits. |
| `loinc_2_83_tx.json` | LOINC 2.83 as served by tx.fhir.org (`$lookup`: display + designations) | 2026-11-10 | The codes of `loinc.yaml` with `display` (LONG_COMMON_NAME), `short_display` (SHORTNAME), the other English designations and `status`. Each `en` display must be one of them: the FHIR validator rejects clinical shorthand (Issue #3127, replacing the 2.82 extract). |
| `icd10cm_2027_cms.json` | CMS ICD-10-CM FY2027 code descriptions in tabular order (`https://www.cms.gov/files/zip/2027-code-descriptions-tabular-order.zip`, `icd10cm_order_2027.txt`) | 2026-11-10 | The codes of `icd-10-cm.yaml` with the CMS long description; the `en` field must equal it (Issue #3127). |
| `snomed_ct_tx.json` | SNOMED CT International Edition 2025-02-01 via tx.fhir.org (`$lookup`) | 2026-11-10 | The codes of `snomed-ct.yaml` with the preferred term, synonyms and FSN; the `en` field must be one of them (Issue #3127). |
| `icd10_who_tx.json` | `fhir.tx.support.r4 0.37.0` / `CodeSystem-icd-10.json` (`http://hl7.org/fhir/sid/icd-10`, content `complete`) | 2026-07-19 | The WHO ICD-10 codes clinosim emits (`metadata.clinosim_codes_missing_from_source` counts the referenced codes absent upstream). |
| `icd10_mhlw_2013_ja.json` | MHLW 基本分類表 (ICD-10 2013年版準拠), `https://www.mhlw.go.jp/toukei/sippei/xls/kihon2013.xlsx` (sheet 基本分類表データ) | 2026-11-01 | Official Japanese names of the ICD-10 codes in `icd-10.yaml`; the `ja` field must equal them verbatim (Issue #2360). |
| `shinryo_koui_ssk_20261013_ja.json` | 社会保険診療報酬支払基金 基本マスター 医科診療行為マスター (`s_ALL20261013.csv`), `https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/kihonmasta_01.html` | 2026-11-01 | Master names of the codes registered in `k-codes.yaml` (keyed by 点数表区分番号 or 区分番号-枝番); each `ja` display must be one of them, or the 区分 name they start with (Issue #2340). |
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | 2026-12-12 (RxNav data 2026-12-07) | Status / name / term type for every RxCUI clinosim ships (`rxnorm.yaml`, `drugs.yaml`, US drug mapping); read offline by `tests/unit/codes/test_rxnorm_codes_name_their_drug.py`. |
| `yj_mhlw_snapshot.json` | MHLW drug-price list (薬価基準収載品目リスト, applied 2026-06-12), `https://www.mhlw.go.jp/topics/2026/04/xls/tp20260612-01_05.xlsx` | 2026-10-31 (one code added 2026-12-02 from a new download of the same list, Issue #4426) | MHLW ingredient and product names for the YJ codes of the drug catalog (`drugs.yaml` `codes.yj`); read offline by the JP drug-code tests (e.g. `tests/unit/codes/test_jp_yj_class_codes_name_their_drug.py`) (Issue #2347). A product the list carries under a generic-name (統一名収載) code is keyed by its MEDIS product code with the list's code in `mhlw_code` (Issue #3013). |
| `yj_medis_hot_used.json` | MEDIS-DC 医薬品HOTコードマスター `MEDIS20261031.TXT` (edition `2026.10.31`), `https://www2.medis.or.jp/hcode/moto_data/h20261031.zip`; written by `scripts/refresh_authoritative_yj_used.py` (Issue #4426; it recorded edition 2026.8.31 before, first filtered from the complete YJ CodeSystem formerly shipped as `JP_MedicationCodeYJ_CS_full.json`, removed in Issue #4026) | 2026-12-02 | The YJ codes clinosim uses: the 379 codes of `yj.yaml`, each with the `ja` name `yj.yaml` curates (no other master text). Read at run time by `clinosim.codes.yj.is_verified_yj` (YJ slice or eCS `nocoded`); `tests/unit/codes/test_yj_used_subset_4026.py` fails when a catalog or registry code is missing. See "Verifying a new YJ code" below. |
| `yj_medis_hot_20261031.json` | MEDIS-DC 医薬品HOTコードマスター (2026-10-31), `https://www2.medis.or.jp/hcode/moto_data/h20261031.zip` (`MEDIS20261031.TXT`), and the jpfhir-terminology 2.2606.0 YJ CodeSystem fragments | 2026-11-10 (one code added 2026-12-02 from a new download of the same archive, Issue #4426) | The YJ codes of `yj.yaml` with their product name (販売名); the `ja` display of every `yj.yaml` code must be one of them (`tests/unit/codes/test_display_matches_authoritative.py`, Issue #3127). |
| `snomed_allergy_tx.json` | tx.fhir.org R4 `CodeSystem/$lookup`, SNOMED CT International Edition 2025-02-01 | 2026-11-10 | The allergen substance, No Known Allergy and reaction manifestation codes of `allergens.yaml`, with display, FSN and `inactive`; read offline by `tests/unit/modules/allergy/test_allergen_codes_3128.py` (Issue #3128). |
| `jfagy_jpfhir_terminology.json` | `jpfhir-terminology 2.2606.0` (the JFAGY allergen CodeSystems in `JP_AllergyIntolerance_VS`; medication CodeSystems are fragments) | 2026-11-10 | The JFAGY codes JP AllergyIntolerance emits (`allergens.yaml` `country_codes.JP`), with the CodeSystem display each `ja` must equal (Issue #3128). |
| `jlac10_jslm_137.json` | JSLM 検査項目コード委員会「JLAC10コード表_臨床検査」v137 (2026-06), `https://www.jslm.org/committees/code/137jlac10_1.xlsx` (sheet 分析物コード) | 2026-11-10 | The analyte codes registered in `jlac10.yaml`, with the master's name, abbreviation and English name; read offline by `tests/unit/codes/test_jlac10_master_3164.py` (Issue #3164). |

Snapshot sizes follow clinosim's emit surface and grow with it, so they
are not listed above; count a snapshot's entries with
`len(json.load(open(path))["concept"])`.

Follow-on snapshots (SNOMED / MEDIS / BCP-47 etc.) are
tracked in the design guide and land in subsequent PRs as each Chain migrates
to the framework.

## Verifying a new YJ code

A YJ code that clinosim emits must be listed in the MEDIS 医薬品HOTコードマスター;
an unlisted code is emitted in the JP-CLINS eCS `nocoded` slice. The master is
not bundled; to add a code:

1. Download the current master from the MEDIS download page
   (`https://www2.medis.or.jp/hcode/`, archive `h<YYYYMMDD>.zip`) and extract
   `MEDIS<YYYYMMDD>.TXT`.
2. Find the code in the `個別医薬品コード` column, and the product the drug
   catalog means (form and strength) in the same row.
3. Add the code to `clinosim/codes/data/yj.yaml` (and to `drugs.yaml`
   `codes.yj` when a drug uses it), then run
   `python scripts/refresh_authoritative_yj_used.py --source h<YYYYMMDD>/MEDIS<YYYYMMDD>.TXT --fetched <YYYY-MM-DD>`.
   It writes `yj_medis_hot_used.json` with the master edition and fetch date,
   and stops without writing when any `yj.yaml` code is not in the master.
4. Record the edition and fetch date in the table above and in
   [`THIRD_PARTY_TERMINOLOGIES.md`](../../../THIRD_PARTY_TERMINOLOGIES.md).

The other strengths of a catalog drug's tablet or capsule (`codes/data/yj_strengths.yaml`,
Issue #4297) are not added by hand: `scripts/refresh_yj_strengths.py` reads the 2026.8.31
and 2026.10.31 masters, keeps the products listed in both with the same name, and adds
their codes to `yj.yaml`, `yj_medis_hot_used.json` and `yj_medis_hot_20261031.json`.

## Content mode: `fragment`

Every snapshot inherits its source CodeSystem's `content` semantics. When
`content == "fragment"`, codes NOT in the snapshot **may still be valid**
per the source terminology — the tx-server's loaded partial listing simply
doesn't have them. The cross-check test treats missing codes as *unable to
verify* (SKIP), not *invalid* (FAIL). The `metadata.clinosim_codes_missing_from_fragment`
field records exactly which clinosim codes are outside the fragment so a
future snapshot refresh can decide whether to widen the fetch.

## Cross-check semantics

For every `(system, code)` pair with an entry in the authoritative snapshot,
the cross-check test asserts that the clinosim-curated display matches
either:

- the authoritative `display` (preferred term), OR
- one of the authoritative `designation[].value` entries (synonyms), OR
- an entry in the override allowlist with a documented clinical rationale.

A drift (curated display ≠ authoritative AND not in allowlist) fails CI.
This is the 5th layer of the silent-no-op defense.

## Refresh workflow

1. Change the edition of the source in `../sources.yaml`.
2. Run `clinosim terminology refresh <source id>` (`--dry-run` first). SNOMED CT and
   LOINC are rebuilt from tx.fhir.org by `scripts/refresh_authoritative_tx.py`, RxNorm by
   `scripts/refresh_rxnorm_scd.py`, the MEDIS YJ subset by
   `scripts/refresh_authoritative_yj_used.py` (see "Verifying a new YJ code"); a source
   without a script prints its manual procedure (`refresh_procedure` in the manifest).
3. Inspect the diff in the snapshot files.
4. For every changed entry:
   - Match now → curated data was already correct, no clinosim change needed.
   - Match now, curated stale → update `clinosim/codes/data/*.yaml`.
   - Deliberate divergence (clinical shorthand override) → add to allowlist
     with a clinical rationale.
5. PR: snapshot diff + allowlist / YAML edit + cross-check test refresh.

## What does NOT belong here

- Full CodeSystem definitions (structure, filters, hierarchies) — those live
  on the tx-server, not in clinosim.
- Locale translations that the authoritative source does not carry — those
  live in `clinosim/codes/data/*.yaml` under the `ja` / other-language keys
  and are considered clinosim-curated (not verifiable against upstream).
- Codes clinosim never emits — the fragment is intentionally scoped to
  clinosim's emit surface so the shipped snapshots stay small.
