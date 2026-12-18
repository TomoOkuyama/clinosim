# Code display authoritative sync

**Status**: Active. The display cross-check covers YJ, WHO ICD-10 (English) and MHLW ICD-10 (Japanese). LOINC and ICD-10-CM displays are read from the owner's files, which are bundled unmodified (see "Coverage by code system"); the other code systems are not cross-checked.

## Why

`clinosim/codes/data/*.yaml` ships curated `(code, en, ja, …)` mappings for
every code the simulator emits. Prior to this framework, drift between the
curated `display` strings and the authoritative source (SNOMED CT
International, WHO ICD-10, MHLW YJ / MEDIS terminology, HL7 / IETF language
tags) was only discovered when the FHIR validator flagged a specific
resource, one resource at a time. A full-set validation run reported
thousands of display errors across six code systems, which is why the
displays are now checked systematically against snapshots of the sources.

## Principles

1. **Curated data stays authoritative for what clinosim emits.** The Yaml
   files in `clinosim/codes/data/` continue to be the source of truth for
   the exact display strings that ship. Small clinical overrides — e.g.
   a clinical shorthand where the source's preferred term is long — remain
   possible via a documented allowlist.
2. **Authoritative source is machine-verifiable.** Every ship-time display
   must either match an authoritative preferred term / registered synonym,
   or appear in the override allowlist with a clinical rationale.
3. **Fragment ship stays the norm.** clinosim only ships the codes it
   emits. Authoritative snapshots mirror this scope (a few hundred codes per
   system) so shipped size stays small.
4. **Silent drift fails CI.** The cross-check test is a hard defense layer.
5. **Refresh is a maintainer workflow, not a runtime concern.** The
   simulator never reaches out to a terminology server at generation time.

## Structure

```
clinosim/codes/
  data/*.yaml                           # curated source of truth
  authoritative/
    README.md                           # index + fetch provenance
    icd10_who_tx.json                   # ICD-10 WHO, English displays
    icd10_mhlw_2013_ja.json             # ICD-10 MHLW, Japanese displays
    yj_medis_hot_20261031.json          # YJ (MEDIS HOT master extract)
    yj_medis_hot_used.json              # YJ codes clinosim uses (is_verified_yj)
    <system>_<source>.json              # further snapshots (index in README.md)
  loader.py                             # lookup() unchanged
tests/unit/codes/
  test_display_matches_authoritative.py # the cross-check
  authoritative_override_allowlist.yaml # clinical shorthand overrides
scripts/
  refresh_authoritative_yj_used.py      # extraction script (YJ codes clinosim uses)
```

## Snapshot format

Every snapshot is a JSON document with a `metadata` block and a `concept`
list. The concept list contains only the codes clinosim currently emits, in
sorted order (stable diffs):

```json
{
  "metadata": {
    "source_package": "fhir.tx.support.r4 0.37.0",
    "source_url": "http://hl7.org/fhir/sid/icd-10",
    "source_file": "CodeSystem-icd-10.json",
    "source_content_mode": "complete",
    "extracted_at": "2026-07-19",
    "clinosim_codes_total": 492,
    "clinosim_codes_in_source": 361,
    "clinosim_codes_missing_from_source": ["S67.2"]
  },
  "concept": [{"code": "A04.7", "display": "Enterocolitis due to Clostridium difficile"}]
}
```

The `metadata.clinosim_codes_missing_from_source` array records which clinosim codes the authoritative source does not list at extraction time. They are unverifiable (the test SKIPs them), but the record lets a future refresh decide whether to widen the fetch or accept the gap. The example above is the WHO ICD-10 snapshot (`icd10_who_tx.json`), which also carries `clinosim_codes_in_source`. A snapshot read only by its own code-system test (for example `yj_mhlw_snapshot.json`, `shinryo_koui_ssk_20261013_ja.json`) may carry no such keys and may list its entries under `codes` instead of `concept`.

## Cross-check semantics

For each `(system, code)` pair in the curated YAML:

1. If the code has no snapshot entry, or the curated entry has no display in the
   compared language → **SKIP** (counted as `unverifiable`; not a verification
   failure).
2. If the curated display matches the snapshot's `display` OR any of the
   `designation[].value` synonyms → **PASS**.
3. If the curated display matches an allowlist entry whose `clinosim_display`
   equals the curated string, whose `lang` is the compared language, and which
   has a documented `rationale` + `registered_at` → **PASS (allowlisted)**.
4. Otherwise → **FAIL** with a diagnostic listing every drifted code and
   what the authoritative display was.

The test emits per-system counts (`verified` / `allowlisted` /
`unverifiable`) as informational output so maintainers can watch coverage
grow across snapshot refreshes. A registration may set `verify_mode: "presence"`
to check only that each code exists in the source (for a system whose curated
displays are deliberate shorthand); no system uses it today.

## Override allowlist

Every allowlist entry MUST carry:

- `lang`: the display-language field the override applies to (`en` / `ja`).
- `clinosim_display`: exactly what `clinosim/codes/data/<system>.yaml` emits.
- `authoritative_display`: what the snapshot has (for reviewer context).
- `rationale`: free-form clinical or curatorial reason. Cite a guideline,
  a professional-society style guide, or a specific clinical convention.
- `registered_at`: date the override was reviewed (ISO YYYY-MM-DD).

The allowlist file has one key per code system. `yj` and `loinc` are empty
(every YJ display equals a MEDIS product name and every LOINC display is a
LOINC designation). `snomed-ct` has two entries, for allergen codes that denote
another concept than the one clinosim means (`227037002`, `256349002`); they
are kept so that old CIF files still load and are tracked for replacement. The
allowlist is read by the cross-check of the systems registered below.

## Refresh workflow (maintainer)

1. Obtain the new edition of the source. The manifest entry of each source
   (`clinosim/codes/sources.yaml`) names its `refresh_script` or its manual
   `refresh_procedure`; `clinosim terminology refresh SOURCE_ID` runs the script
   or prints the procedure ([terminology sources spec](terminology-sources-spec.md) §4d).
2. Run the script (today `scripts/refresh_authoritative_yj_used.py` for the YJ
   codes) or follow the manual procedure for the snapshot of the code system.
3. `git diff clinosim/codes/authoritative/` — inspect each changed entry.
4. Per-code triage:
   - **New authoritative display now matches curated** → no action; the
     display converged from the other direction. The cross-check test now
     covers a previously-drifting code.
   - **Curated needs updating** → edit `clinosim/codes/data/<system>.yaml`
     and update the display; re-run tests.
   - **Deliberate divergence** (JP clinical shorthand vs upstream preferred
     term) → add an allowlist entry with a clinical rationale.
5. Open a single PR containing the snapshot diff + any curated-data /
   allowlist edits. Where each display text of a registry file comes from is
   recorded in `clinosim/codes/display_provenance.yaml`
   ([terminology sources spec](terminology-sources-spec.md) §8a).

## Coverage by code system

| System | Source | Status |
|---|---|---|
| YJ | MEDIS HOT master extract (`yj_medis_hot_20261031.json`) | cross-checked |
| ICD-10 (WHO) | `fhir.tx.support.r4` ICD-10 CS (`icd10_who_tx.json`), `en` displays | cross-checked |
| ICD-10 (MHLW) | MHLW 基本分類表 2013 (`icd10_mhlw_2013_ja.json`), `ja` displays | cross-checked |
| LOINC | LOINC 2.83 release files, bundled unmodified (`clinosim/codes/upstream/`; no snapshot) | read from the owner's files |
| ICD-10-CM | CDC FY2027 code descriptions, bundled unmodified (`clinosim/codes/upstream/`; no snapshot) | read from the owner's file |
| BCP-47, MEDIS keyNo, RxNorm, JLAC10 | not cross-checked by this framework | not covered |

"Cross-checked" means the system is registered in
`_SYSTEMS_UNDER_CROSS_CHECK` (`tests/unit/codes/test_display_matches_authoritative.py`).
Other snapshots in `clinosim/codes/authoritative/` (RxNorm, the MHLW YJ
master, the 医科診療行為 master) are read by their own code-system tests, not by
this cross-check.

Adding a system to the cross-check takes one `authoritative/<system>_<source>.json`, an
entry in `_SYSTEMS_UNDER_CROSS_CHECK`, and (if the schema differs) a small extension
to `_build_authoritative_display_map`.

## What this framework does NOT do

- **Runtime term resolution.** clinosim does not query a terminology server
  at generation time. Verification runs at test time.
- **Adding new codes.** Adding a code without a `display` in the required
  language is a separate coverage concern
  (`tests/unit/codes/test_diagnosis_code_coverage.py` and siblings). Cross-check
  simply verifies displays that ARE present.
- **Translation quality assurance.** The `ja` translation of a `en`-only
  authoritative source (ICD-10 WHO does not ship Japanese) is a clinosim-
  curated field. Downstream reviewers evaluate translation quality; the
  cross-check does not.
