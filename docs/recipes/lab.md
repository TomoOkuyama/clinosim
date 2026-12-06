# Recipe: add a lab

Japanese: [`lab.ja.md`](lab.ja.md). Index: [`README.md`](README.md).

**What you add.** One analyte: its LOINC and JLAC10 codes with their authoritative snapshots, the country code mappings, its constants (unit, variability, reference normal), its reference ranges and its display name. Ordering it is a separate step (name it in a disease protocol's `labs`, a panel, or a monitoring list). The rules a lab follows are in [`docs/design-guides/lab-orders-and-results-spec.md`](../design-guides/lab-orders-and-results-spec.md); this page says where the files are.

**Worked example.** `Zinc`, added on a throw-away copy of this branch that was not committed, US and JP: LOINC `5763-8` ("Zinc [Mass/volume] in Serum or Plasma", read with `$lookup` on tx.fhir.org, LOINC 2.83) and JLAC10 analyte `3I030` (亜鉛, abbreviation Zn, read in the JSLM master v137, sheet 分析物コード). The reference range (60-120 ug/dL) and the reference normal (90) of the example were placeholders and are not a source; a real entry cites one. Zinc is modelled by nothing in `physiology/`, so its value is the reference normal with the usual noise (`baseline_normals`); a lab whose value follows the patient's state (procalcitonin, `physiology/_lab_derivation_thresholds.py`) also needs the model of its curve, see the end.

## Files you touch

| # | File | What goes in it | What fails if it is missing or wrong |
|---|---|---|---|
| 1 | `clinosim/codes/data/loinc.yaml` | `5763-8`: `en` (one of the snapshot's designations, normally the LONG_COMMON_NAME) and `ja` | without row 2: `tests/unit/codes/test_replaced_codes_3157.py::test_every_registered_code_is_in_the_authoritative_snapshot` (`['5763-8'] == []`); an `en` that is not a designation (`Zinc level`): `tests/unit/codes/test_display_matches_authoritative.py::test_curated_displays_match_authoritative` |
| 2 | `clinosim/codes/authoritative/loinc_2_83_tx.json` | A `concept` row (`display`, `short_display`, `designation`, `status`) as `$lookup` returns it, and `metadata.clinosim_codes_total` increased by one | the same `test_replaced_codes_3157.py` test (`assert 373 == 374` until the total was raised) |
| 3 | `clinosim/codes/data/jlac10.yaml` | `3I030`: `en` and `ja`; the `ja` contains the master's name verbatim | `tests/unit/codes/test_jlac10_master_3164.py::test_every_registered_analyte_code_is_in_the_master` |
| 4 | `clinosim/codes/authoritative/jlac10_jslm_137.json` | A `concept` row `{code, display, abbreviation, display_en}` from the JSLM master | the same test |
| 5 | `clinosim/locale/us/code_mapping_lab.yaml`, `clinosim/locale/jp/code_mapping_lab.yaml` | `Zinc: "5763-8"` and `Zinc: "3I030"` (the internal lab name is the key everywhere else) | JP row without row 3: `tests/unit/codes/test_jp_lab_codes_2261.py::test_every_mapped_jp_lab_resolves_and_has_a_jlac10_display` and `tests/unit/codes/test_codes_jlac10.py::TestJLAC10Integrity::test_every_mapped_code_exists`; the US row alone failed nothing |
| 6 | `clinosim/modules/observation/reference_data/lab_constants.yaml` | The example filled `biological_cv`, `analytical_cv`, `precision`, `units` (UCUM) and `baseline_normals`; `physiologic_limits` and `panic_thresholds` only when the lab has them. Every analyte of a section needs a `units` entry (`LabConstants` checks it at load) | **Nothing**: with the lab ordered and this file untouched, a stay generated without an error and without a Zinc result (zero Zinc Observations in the FHIR output) |
| 7 | `clinosim/locale/us/reference_range_lab.yaml`, `clinosim/locale/jp/reference_range_lab.yaml` | The range(s) with unit and the source in `text`; a sex- or age-specific row where the source gives one | **Nothing**: the Observation is emitted with no `referenceRange` and with interpretation `N` |
| 8 | `clinosim/locale/shared/lab_display.yaml` | `zinc: {en: Zinc, ja: 亜鉛}`: the name the narrative, the LLM context and the report conclusion print | Nothing in the FHIR Observation (its text comes from the code tables); the narrative falls back to the internal name |

Not needed for the example: `clinosim/modules/observation/reference_data/lab_aliases.yaml` (only for other spellings of the name), `lab_panels.yaml` (only when the lab belongs to a panel), `pediatric_reference_ranges.yaml` (only when a child has a range of their own).

Rows 6 and 7 fail silently, and that is why they are listed: a lab that is ordered and never resulted, or resulted with no range, is a quality gap that no test names. Check the output (below) every time.

## Order

1. Read the codes from their sources: LOINC (tx.fhir.org or the LOINC browser) and the JSLM master; never write one from memory.
2. Rows 1-5 (codes and snapshots), then 6-8.
3. Order the lab in a protocol, generate a stay (`clinosim test-disease <disease_id> -n 2 --country US --format fhir-r4 --output <dir>`, and `--country JP`) and read the Observation.
4. Run the check below.

## Check

```bash
pytest tests/unit/codes tests/unit/codes/test_codes_jlac10.py tests/unit/codes/test_jp_lab_codes_2261.py tests/unit/locale tests/unit/modules/observation/test_lab_constants_yaml_2302.py
```

In the generated FHIR: the Observation has the LOINC code (US) and the JLAC10 plus LOINC codes (JP), a `valueQuantity` in UCUM, a `referenceRange` and a sensible interpretation. The full unit suite (`pytest tests/unit tests/modules tests/simulator`) passed on the example with all eight rows in place.

## When the value follows the patient

`baseline_normals` is the value of an analyte that physiology does not model. A lab that a disease or a drug moves is derived from the patient's physiological state (`clinosim/modules/physiology/engine.py`, thresholds in `_lab_derivation_thresholds.py`; [`clinosim/modules/physiology/SPEC.md`](../../clinosim/modules/physiology/SPEC.md) is the specification of the model); the lab-orders spec §2 gives the rule.

## Sources the entry must cite

A code cites its authoritative source (the snapshot row is the evidence); a reference range cites the society or the label it comes from, in `text`; a reference normal and a variability cite the paper or table they are taken from (a constant found without a source is listed in the pull request, not changed).
