# Recipe: add a drug

Japanese: [`drug.ja.md`](drug.ja.md). Index: [`README.md`](README.md).

**What you add.** One entry of the drug catalog (the internal `drug_id`, its English and Japanese names, the pointers to the RxNorm and YJ code tables, its drug classes) and the rows of the code tables and their authoritative snapshots that the entry points to. A drug in the catalog is not yet given to anyone: it is used by naming its `drug_id` in a disease protocol, a prophylaxis rule or a rule file (see "Use it" below), which is a separate change.

**Worked example.** `fondaparinux`, added on a throw-away copy of this branch that was not committed. RxCUI `321208` (RxNav `/REST/rxcui/<name>` and `/historystatus`, status Active, term type IN, read 2026-12-06); YJ `3339400G2025` (アリクストラ皮下注２．５ｍｇ), read in the MHLW drug-price list `tp20260612-01_05.xlsx` and in the MEDIS HOT master `MEDIS20261031.TXT`. The table below is what that example needed, in the order the first failing test appeared.

## Files you touch

| # | File | What goes in it | The test that fails if it is missing or wrong |
|---|---|---|---|
| 1 | `clinosim/codes/data/drugs.yaml` | The entry: `names.en` and `names.ja`, `codes.rxnorm`, `codes.yj` per route class (`oral`, `injection`, ...), `classes` (every class the drug belongs to: rules match by class), `aliases`, `default_interval_hours`, `default_route`. The schema is the header of the file | An entry with an RxCUI and nothing else: `tests/unit/codes/test_rxnorm_codes_name_their_drug.py::test_every_rxcui_is_current_and_names_its_drug` ("missing from the RxNav snapshot") and `tests/unit/codes/test_drugs_catalog_1792.py::test_every_rxnorm_pointer_resolves_against_rxnorm_yaml` |
| 2 | `clinosim/codes/authoritative/rxnorm_rxnav_snapshot.json` | One `concept` row `{code, status, name, tty}` as RxNav `historystatus` returns it | `test_every_rxcui_is_current_and_names_its_drug` (a retired RxCUI, or a name that shares no word with the drug, fails here too) |
| 3 | `clinosim/codes/data/rxnorm.yaml` | The RxCUI's display, `en` and `ja` (the trade-name decoration of the display is stripped at FHIR emit time) | `test_every_rxnorm_pointer_resolves_against_rxnorm_yaml` |
| 4 | `clinosim/codes/data/yj.yaml` (JP only) | The YJ code with `en` (the generic name) and `ja` (the product name of the MHLW list, verbatim) | `tests/unit/codes/test_jp_yj_class_codes_name_their_drug.py::test_catalog_yj_codes_name_their_drug` and `tests/unit/codes/test_yj_used_subset_4026.py` |
| 5 | `clinosim/codes/authoritative/yj_mhlw_snapshot.json` (JP only) | `codes.<YJ>` = `{ingredient, product}` from the MHLW drug-price list | `test_catalog_yj_codes_name_their_drug` (`KeyError` on the code) |
| 6 | `clinosim/codes/authoritative/yj_medis_hot_used.json` (JP only) | Not edited by hand: `python scripts/refresh_authoritative_yj_used.py --source h<YYYYMMDD>/MEDIS<YYYYMMDD>.TXT --fetched <date>` after step 4, with the MEDIS master downloaded as [`clinosim/codes/authoritative/README.md`](../../clinosim/codes/authoritative/README.md) ("Verifying a new YJ code") describes. It stops without writing when a code is not in the master | `tests/unit/codes/test_yj_used_subset_4026.py::test_every_catalog_and_registry_code_is_in_the_subset` and `::test_gate_answers_match_the_full_file`; `::test_subset_records_its_master_edition` pins the edition and the fetch date, so a refresh on another date edits that pin |
| 7 | `tests/unit/codes/test_codes_yj_hot7_split.py` (JP only) | The pinned total of YJ codes (its docstring lists each earlier change) | `TestFileSeparation::test_split_preserves_total_count` |
| 8 | The table of [`clinosim/codes/authoritative/README.md`](../../clinosim/codes/authoritative/README.md) and [`THIRD_PARTY_TERMINOLOGIES.md`](../../THIRD_PARTY_TERMINOLOGIES.md) | The master edition and fetch date a refresh recorded (step 4 of "Verifying a new YJ code") | Not gated by a test |

What the example did not need, measured:

- `clinosim/locale/us/code_mapping_drug.yaml`: `drug_code("fondaparinux", "US")` returned `("rxnorm", "321208")` with no row there, because the drug code mapping unions the catalog with this file (`clinosim/locale/loaders/demographics.py::load_code_mapping`). Add a row only for an internal drug name that is not the catalog's `names.en`. There is no JP drug mapping file; the JP code comes from `codes.yj`.
- `clinosim/codes/data/rxnorm_scd.yaml`: the table that lets an order's dose pick an RxNorm clinical drug. No test failed without it; build it with `python scripts/refresh_rxnorm_scd.py` when the drug's dose should select a product.
- `clinosim/codes/data/yj_strengths.yaml`: for tablets and capsules (an injection has none).

A drug without a YJ code is not an error: a JP order of it is emitted in the JP-CLINS eCS `nocoded` slice.

## Use it

Name the drug through `drug_id`: in a disease protocol (`drugs.first_line`, `post_op`, `discharge_oral`, ...), in `clinosim/modules/prophylaxis/reference_data/prophylaxis_rules.yaml`, or in a rule file of `clinosim/modules/drug_safety/reference_data/`. A misspelt id (`fondaparinx` in the `hip_fracture` protocol of the example) loads without an error and is caught by `tests/unit/codes/test_catalog_referential_integrity_1792_phase6.py::test_every_drug_id_reference_resolves_against_catalog`, which names the file and line. Using a drug in a protocol changes what is generated: that is a behavior change with its own evidence (cohort comparison, regression goldens).

## Order

1. Read the codes from the authoritative source (RxNav, the MHLW list and the MEDIS master); never write a code from memory.
2. Steps 2, 3 and 5, then 1 and 4, then 6 and 7.
3. Run the check below.

## Check

```bash
pytest tests/unit/codes tests/unit/codes/test_drugs_catalog_1792.py tests/unit/codes/test_catalog_referential_integrity_1792_phase6.py tests/unit/codes/test_codes_yj_hot7_split.py
```

The full unit suite (`pytest tests/unit tests/modules tests/simulator`) passed on the example with rows 1 to 3 (US only: 23500 tests). With the JP rows added, the only failure was the pin of row 7, which was then changed and checked with the targeted tests above.

## Sources the entry must cite

An RxCUI cites RxNav (the snapshot row is the evidence); a YJ code cites the MHLW drug-price list and the MEDIS master edition; a class assignment that a rule depends on cites the label or guideline the rule cites.

## See also

[`clinosim/codes/README.md`](../../clinosim/codes/README.md) (code tables), the header of [`clinosim/codes/data/drugs.yaml`](../../clinosim/codes/data/drugs.yaml) (the schema), [`clinosim/codes/authoritative/README.md`](../../clinosim/codes/authoritative/README.md) (snapshots), and the recipe [add an interaction rule](interaction-rule.md) for a drug that needs a new class.
