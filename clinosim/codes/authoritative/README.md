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
| `rxnorm_rxnav_snapshot.json` | RxNav (NLM) `/REST/rxcui/{code}/historystatus` | 2026-12-12 (RxNav data 2026-12-07) | Status / name / term type for every RxCUI clinosim ships (`rxnorm.yaml`, `drugs.yaml`, US drug mapping); read offline by `tests/unit/codes/test_rxnorm_codes_name_their_drug.py`. |

Snapshot sizes follow clinosim's emit surface and grow with it, so they
are not listed above; count a snapshot's entries with
`len(json.load(open(path))["concept"])`.

## Verifying a new YJ code

A YJ code that clinosim emits must be a row of the MHLW 薬価基準収載品目リスト that clinosim bundles unmodified
(`clinosim/codes/upstream/tp*.xlsx`, source `yj-mhlw-price-list`); a code the list does not hold is not used (a drug
with no listed product is emitted in the JP-CLINS eCS `nocoded` slice or as text only, never with an invented code).
To add a code:

1. Find the product the drug catalog means (ingredient, dosage form and strength) in the list: the 薬価基準収載医薬品コード
   column is the YJ code, 規格 the strength, 品名 the product name. Prefer the original (先発) product, else the
   brand-neutral 統一名収載 row.
2. Add the code to `clinosim/codes/data/yj.yaml` (with clinosim's own `en`; the Japanese name is read from the list, and
   `yj.yaml` carries no `ja`) and to `drugs.yaml` `codes.yj` when a drug uses it.
3. `tests/unit/codes/test_yj_used_subset_4026.py` fails when a registry or catalog code is not in the list.

The other strengths of a catalog drug's tablet or capsule (`codes/data/yj_strengths.yaml`) are read from the 規格 column
of the same list: `python scripts/refresh_yj_strengths.py` rewrites the table, `--check` verifies it, and `--discover`
prints same-family products the table lacks.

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
2. Run `clinosim terminology refresh <source id>` (`--dry-run` first). RxNorm is
   rebuilt by `scripts/refresh_rxnorm_scd.py`, the YJ strengths by
   `scripts/refresh_yj_strengths.py` (see "Verifying a new YJ code"); a source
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
